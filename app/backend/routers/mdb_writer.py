"""
Replicação MySQL → MDB (Access).
Fluxo obrigatório:
  1. A rota grava no MySQL e faz commit da transação.
  2. Responde ao usuário e emite WebSocket (MySQL = fonte da verdade).
  3. Replica no MDB em background (retentativas sem bloquear a API).
PKs respeitadas:
  - tabProtocolos: (NroProtocolo, AnoProtocolo)
  - tabDetalhesServico: (NroProtocoloLinkDet, AnoProtocoloLinkDet)
  - tabAndamento: CodStatus (único)
Retry: bloqueios temporários do Access (arquivo em uso, lock, queda de rede) — aguarda e tenta de novo.
"""
from __future__ import annotations
import atexit
import getpass
import logging
import os
import sys
import threading
import time
from datetime import datetime
from queue import Empty, Full, Queue
from typing import Any, Callable, Collection, Dict, List, Optional, Tuple
import pyodbc
from config_manager import config_manager, read_release_info
from database import db
from mdb_helpers import (
    CALC_DETALHES_FIELDS,
    prepare_os_detalhes_params,
    prepare_os_protocol_params,
    resolve_maquina_link_for_mdb,
    to_mdb_bool,
    to_mdb_datetime,
    to_mdb_memo,
    to_mdb_null,
)

# ACE/Jet over UNC/DFS: pooling reuses a dead handle after -1022
# ("network access was interrupted"). Close must release the engine.
pyodbc.pooling = False
logger = logging.getLogger(__name__)

_MDB_SYNC_QUEUE: Queue[Tuple[str, Callable[[], None], dict[str, Any]]] = Queue(maxsize=256)
_MDB_SYNC_WORKER_LOCK = threading.Lock()
_MDB_SYNC_WORKER_STARTED = False
_MDB_SYNC_STOP_EVENT = threading.Event()


def _mdb_env_int(name: str, default: int, minimum: int) -> int:
    try:
        return max(minimum, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


# Overflow: quando a fila (256) enche porque o Access ficou inacessível por muito
# tempo, limitamos quantas threads aguardam espaço — senão elas vazam sem limite
# (uma por gravação), consumindo threads/memória até derrubar o processo.
_MDB_OVERFLOW_MAX = _mdb_env_int("SAGRA_MDB_OVERFLOW_MAX", 64, 4)
_MDB_OVERFLOW_PUT_TIMEOUT = 30.0
_MDB_OVERFLOW_LOCK = threading.Lock()
_MDB_OVERFLOW_ACTIVE = 0
_MDB_OVERFLOW_DROPPED = 0

# Saturação ACE (-1036 / HY000 vazio em SQLDriverConnect): poucas tentativas e
# pausa da fila inteira para não martelar o Jet.
_MDB_SATURATION_MAX_ATTEMPTS = 2
_MDB_SATURATION_WAIT_SECONDS = 60.0
_MDB_CIRCUIT_COOLDOWN_SECONDS = 90.0
_MDB_CIRCUIT_LOCK = threading.Lock()
_MDB_CIRCUIT_OPEN_UNTIL = 0.0


def _parse_dispatch_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on", "sim")


def _mdb_sync_worker() -> None:
    while True:
        if _MDB_SYNC_STOP_EVENT.is_set() and _MDB_SYNC_QUEUE.empty():
            return
        try:
            task_name, callback, context = _MDB_SYNC_QUEUE.get(timeout=0.5)
        except Empty:
            continue
        try:
            callback()
        except Exception as exc:
            handle_mdb_sync_failure(task_name, exc, **context)
        finally:
            _MDB_SYNC_QUEUE.task_done()


def _ensure_mdb_sync_worker() -> None:
    global _MDB_SYNC_WORKER_STARTED
    if _MDB_SYNC_WORKER_STARTED:
        return
    with _MDB_SYNC_WORKER_LOCK:
        if _MDB_SYNC_WORKER_STARTED:
            return
        worker = threading.Thread(
            target=_mdb_sync_worker,
            name="mdb-sync-worker",
            daemon=True,
        )
        worker.start()
        atexit.register(lambda: _MDB_SYNC_STOP_EVENT.set())
        _MDB_SYNC_WORKER_STARTED = True


def _run_mdb_sync_task(
    task_name: str,
    callback: Callable[[], None],
    context: dict[str, Any] | None = None,
) -> None:
    """Executa sync MDB; falha não propaga — alerta administrador."""
    ctx = context or {}
    try:
        callback()
    except Exception as exc:
        handle_mdb_sync_failure(task_name, exc, **ctx)


def _enqueue_mdb_sync_when_queue_full(
    task_name: str,
    callback: Callable[[], None],
    context: dict[str, Any],
) -> None:
    """
    Enfileira tarefa MDB sem bloquear a thread da requisição HTTP.
    Preserva ordem FIFO e o worker único (evita escrita concorrente no Access).
    """
    global _MDB_OVERFLOW_ACTIVE, _MDB_OVERFLOW_DROPPED
    with _MDB_OVERFLOW_LOCK:
        if _MDB_OVERFLOW_ACTIVE >= _MDB_OVERFLOW_MAX:
            _MDB_OVERFLOW_DROPPED += 1
            dropped = _MDB_OVERFLOW_DROPPED
            saturated = True
        else:
            _MDB_OVERFLOW_ACTIVE += 1
            saturated = False

    if saturated:
        # Access inacessível há muito tempo: fila cheia (256) + limite de overflow.
        # MySQL já commitado — não bloqueamos a API nem vazamos threads. A réplica
        # Access desta tarefa fica pendente (reconciliar via sync/probe).
        logger.error(
            "Fila MDB saturada e limite de overflow (%s) atingido — tarefa %s "
            "DESCARTADA (MySQL OK; réplica Access pendente). Total descartado=%s",
            _MDB_OVERFLOW_MAX,
            task_name,
            dropped,
        )
        return

    def _wait_and_enqueue() -> None:
        global _MDB_OVERFLOW_ACTIVE
        try:
            _ensure_mdb_sync_worker()
            try:
                _MDB_SYNC_QUEUE.put(
                    (task_name, callback, context),
                    timeout=_MDB_OVERFLOW_PUT_TIMEOUT,
                )
            except Full:
                logger.error(
                    "Overflow MDB expirou após %.0fs (Access saturado) — tarefa %s "
                    "DESCARTADA (réplica Access pendente).",
                    _MDB_OVERFLOW_PUT_TIMEOUT,
                    task_name,
                )
            except Exception as exc:
                logger.error(
                    "Falha ao enfileirar sync MDB overflow (%s): %s",
                    task_name,
                    exc,
                )
        finally:
            with _MDB_OVERFLOW_LOCK:
                _MDB_OVERFLOW_ACTIVE = max(0, _MDB_OVERFLOW_ACTIVE - 1)

    threading.Thread(
        target=_wait_and_enqueue,
        name=f"mdb-sync-enqueue-{task_name}",
        daemon=True,
    ).start()


def _mdb_sync_context(
    *,
    cod_status: str | None = None,
    nro: int | None = None,
    ano: int | None = None,
) -> dict[str, Any]:
    ctx: dict[str, Any] = {}
    if cod_status:
        ctx["cod_status"] = cod_status
    if nro is not None:
        ctx["nro"] = nro
    if ano is not None:
        ctx["ano"] = ano
    return ctx


def dispatch_mdb_sync(
    task_name: str,
    callback: Callable[[], None],
    *,
    cod_status: str | None = None,
    nro: int | None = None,
    ano: int | None = None,
) -> None:
    """
    Enfileira replicação MDB (padrão) ou executa síncrono se desabilitado.
    MySQL já commitado — não bloqueia resposta HTTP nem WebSocket.
    """
    if not config_manager.is_mdb_write_enabled():
        return

    context = _mdb_sync_context(cod_status=cod_status, nro=nro, ano=ano)
    use_async = _parse_dispatch_bool(
        config_manager.get("mdb_sync_async_enabled"), default=True
    )

    if not use_async:
        _run_mdb_sync_task(task_name, callback, context)
        return

    _ensure_mdb_sync_worker()
    try:
        _MDB_SYNC_QUEUE.put_nowait((task_name, callback, context))
    except Full:
        logger.warning(
            "Fila de sync MDB cheia (%s); enfileirando em background (sem bloquear API).",
            task_name,
        )
        _enqueue_mdb_sync_when_queue_full(task_name, callback, context)

# Colunas opcionais no INSERT de tabProtocolos (podem não existir em MDBs de teste/legado).
_PROTO_INSERT_OPTIONAL_NULL_COLS = (
    "RetiradaNome",
    "RetiradaPonto",
    "RecebimData",
    "PontoEntrega",
    "SetorEntrega",
    "CancelamentoMotivo",
    "CancelamentoSetor",
)

_PROTO_ANDAMENTO_EXTRA_COLS = (
    "DataConclusao",
    "ArmazenadoEm",
    "ContatoRecebim",
    "RetiradaNome",
    "RetiradaPonto",
    "RecebimData",
    "PontoEntrega",
    "SetorEntrega",
    "CancelamentoMotivo",
    "CancelamentoPonto",
    "CancelamentoSetor",
    "CancelamentoData",
)

_PROTO_REQUISICAO_EXTRA_COLS = (
    "ReqEntregue",
)

_PROTO_CORE_WRITE_FIELDS = (
    "CodigoRequisic",
    "CategoriaLink",
    "NomeUsuario",
    "Titular",
    "OrgInteressado",
    "SiglaOrgao",
    "GabSalaUsuario",
    "Andar",
    "Localizacao",
    "RamalUsuario",
    "DataEntrada",
    "ProcessoSolicit",
    "CSnro",
    "EntregPrazoLink",
    "EntregData",
    "ContatoTrab",
    "ResponsavelGrafLink",
    "EntregaFormaLink",
    "EntregPeriodo",
    "CotaRepro",
    "ReqLançada",
)

# Campos que o dual-write pode gravar no MDB (invariante x allowlist do sync).
PROTOCOL_MDB_SYNC_FIELDS = frozenset(
    _PROTO_CORE_WRITE_FIELDS
    + _PROTO_INSERT_OPTIONAL_NULL_COLS
    + _PROTO_ANDAMENTO_EXTRA_COLS
    + _PROTO_REQUISICAO_EXTRA_COLS
)

# Nome lógico MySQL → possíveis nomes físicos no Access (1ª existente vence).
# RetiradaPonto: auditado em MySQL/MDB; Funcionário/Funcionario = rótulo/legado.
_MDB_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "RetiradaPonto": ("RetiradaPonto", "Funcionário", "Funcionario"),
    "RecebimData": ("RecebimData", "DataRecebimento"),
    "DataRecebimento": ("RecebimData", "DataRecebimento"),
}

_MDB_TABLE_COLUMNS_CACHE: dict[tuple[str, str], frozenset[str]] = {}

# Erros típicos do Access quando o .mdb está aberto ou bloqueado por outro processo
_RETRIABLE_MARKERS = (
    "locked",
    "lock violation",
    "could not lock",
    "already opened",
    "already open",
    "exclusively",
    "in use",
    "busy",
    "temporarily",
    "deadlock",
    "network error",
    "network access was interrupted",
    "disk or network",
    "retry",
    "-1022",
    "-1032",
    "-1102",
    "3010",
    "3045",
    "3354",
    "3197",
    "operationalerror",
)

# HY000 genérico não entra em _RETRIABLE_MARKERS: sozinho indica saturação/connect
# morto, não lock de arquivo. Lock/rede continuam cobertos pelos markers acima.
class MdbWriteDisabledError(Exception):
    """Dual-write MDB desligado (MYSQL_ONLY=true)."""

    def __init__(self, operation: str, cod_status: str, nro: int, ano: int):
        self.operation = operation
        self.cod_status = cod_status
        self.nro = nro
        self.ano = ano
        super().__init__(
            f"Gravação MDB desabilitada (MYSQL_ONLY). "
            f"op={operation} codstatus={cod_status} os={nro}/{ano}"
        )


class MdbSyncError(Exception):
    """Falha ao replicar no MDB após esgotar tentativas (MySQL já foi gravado)."""
    def __init__(
        self,
        stage: str,
        nro: int,
        mdb_path: str,
        cause: Exception,
        *,
        attempts: int,
        cod_status: str | None = None,
        ano: int | None = None,
    ):
        self.stage = stage
        self.nro = nro
        self.ano = ano
        self.mdb_path = mdb_path
        self.cause = cause
        self.attempts = attempts
        self.cod_status = cod_status or (
            stage[len("andamento_") :]
            if stage.startswith("andamento_")
            else None
        )
        super().__init__(
            f"MDB sync '{stage}' falhou após {attempts} tentativa(s) "
            f"(OS nro={nro}, arquivo={mdb_path}): {cause}"
        )
def get_mdb_path(nro: int) -> str:
    """Roteia para OS Atual (<5000) ou Papelaria Atual (>=5000)."""
    return config_manager.get_mdb_path_by_nro(nro)


def mdb_dest_label(nro: int) -> str:
    """Rótulo legível do destino MDB conforme NroProtocolo."""
    try:
        return "Papelaria" if int(nro) >= 5000 else "OS_Atual"
    except (TypeError, ValueError):
        return "OS_Atual"


def _ensure_mdb_write_enabled(operation: str, cod_status: str, nro: int, ano: int) -> None:
    if config_manager.is_mdb_write_enabled():
        return
    logger.error(
        "[MDB WRITE] ERROR %s andamento codstatus=%s os=%s/%s destino=%s erro=MYSQL_ONLY ativo",
        operation,
        cod_status,
        nro,
        ano,
        mdb_dest_label(nro),
    )
    raise MdbWriteDisabledError(operation, cod_status, nro, ano)


def _log_mdb_write_start(operation: str, cod_status: str, nro: int, ano: int) -> str:
    path = get_mdb_path(nro)
    logger.info(
        "[MDB WRITE] START %s andamento codstatus=%s os=%s/%s destino=%s path=%s",
        operation,
        cod_status,
        nro,
        ano,
        mdb_dest_label(nro),
        path,
    )
    return path


def _log_mdb_write_ok(operation: str, cod_status: str, nro: int, ano: int) -> None:
    logger.info(
        "[MDB WRITE] OK %s andamento codstatus=%s os=%s/%s destino=%s",
        operation,
        cod_status,
        nro,
        ano,
        mdb_dest_label(nro),
    )


def _log_mdb_write_error(operation: str, cod_status: str, nro: int, ano: int, exc: BaseException) -> None:
    path = get_mdb_path(nro)
    logger.error(
        "[MDB WRITE] ERROR %s andamento codstatus=%s os=%s/%s destino=%s path=%s erro=%s",
        operation,
        cod_status,
        nro,
        ano,
        mdb_dest_label(nro),
        path,
        exc,
        exc_info=True,
    )
def _retry_settings() -> tuple[int, float, int, float]:
    """Retorna (max_attempts, base_wait, rounds, second_round_wait)."""
    try:
        max_attempts = int(config_manager.get("mdb_retry_max_attempts") or 5)
    except (TypeError, ValueError):
        max_attempts = 5
    try:
        base_wait = float(config_manager.get("mdb_retry_base_wait_seconds") or 15)
    except (TypeError, ValueError):
        base_wait = 15.0
    try:
        rounds = int(config_manager.get("mdb_retry_rounds") or 2)
    except (TypeError, ValueError):
        rounds = 2
    try:
        second_round_wait = float(
            config_manager.get("mdb_retry_second_round_wait_seconds") or 120
        )
    except (TypeError, ValueError):
        second_round_wait = 120.0
    return (
        max(1, max_attempts),
        max(0.5, base_wait),
        max(1, rounds),
        max(0.0, second_round_wait),
    )


def _mdb_error_text(exc: BaseException) -> str:
    if isinstance(exc, pyodbc.Error):
        codes = []
        if hasattr(exc, "args") and exc.args:
            codes.append(str(exc.args[0]).lower())
        for part in exc.args[1:] if len(exc.args) > 1 else []:
            codes.append(str(part).lower())
        return " ".join(codes)
    return str(exc).lower()


def classify_mdb_error(exc: BaseException) -> str:
    """
    Classifica falha ODBC/ACE:
    - invalid_conn_str: atributo inválido (ex. Mode=) sem saturação — não retentar
    - saturation: -1036 / too many clients / HY000 vazio em connect
    - permission: -1032 (aberto em modo exclusivo OU conta sem permissão no DFS)
    - retriable: lock, -1022, arquivo em uso
    - fatal: demais
    """
    text = _mdb_error_text(exc)
    has_saturation = "too many client" in text or "-1036" in text
    has_invalid_conn = "invalid connection string attribute" in text
    if has_invalid_conn and not has_saturation:
        return "invalid_conn_str"
    if has_saturation:
        return "saturation"
    if "the driver did not supply an error" in text:
        return "saturation"
    if "hy000" in text and "sqldriverconnect" in text:
        lock_or_net = any(
            marker in text
            for marker in (
                "locked",
                "exclusively",
                "already opened",
                "-1032",
                "-1022",
                "network access was interrupted",
            )
        )
        if not lock_or_net:
            return "saturation"
    if "-1032" in text or "need permission" in text:
        return "permission"
    if any(marker in text for marker in _RETRIABLE_MARKERS):
        return "retriable"
    return "fatal"


def is_retriable_mdb_error(exc: BaseException) -> bool:
    """Indica se vale a pena aguardar e tentar de novo (lock / arquivo ocupado)."""
    return classify_mdb_error(exc) in ("retriable", "saturation", "permission")


def _trip_mdb_circuit() -> None:
    global _MDB_CIRCUIT_OPEN_UNTIL
    with _MDB_CIRCUIT_LOCK:
        _MDB_CIRCUIT_OPEN_UNTIL = time.monotonic() + _MDB_CIRCUIT_COOLDOWN_SECONDS
    logger.warning(
        "MDB circuit aberto por %.0fs (saturação ACE/Jet)",
        _MDB_CIRCUIT_COOLDOWN_SECONDS,
    )


def _wait_if_mdb_circuit_open() -> None:
    with _MDB_CIRCUIT_LOCK:
        until = _MDB_CIRCUIT_OPEN_UNTIL
    remaining = until - time.monotonic()
    if remaining <= 0:
        return
    logger.warning("MDB circuit aberto — fila pausada %.1fs", remaining)
    time.sleep(remaining)


def mdb_circuit_open() -> bool:
    """True enquanto o circuit breaker do MDB está aberto (leituras opcionais devem pular)."""
    with _MDB_CIRCUIT_LOCK:
        return _MDB_CIRCUIT_OPEN_UNTIL > time.monotonic()


def reset_mdb_circuit_for_tests() -> None:
    """Libera o circuit breaker (somente testes)."""
    global _MDB_CIRCUIT_OPEN_UNTIL
    with _MDB_CIRCUIT_LOCK:
        _MDB_CIRCUIT_OPEN_UNTIL = 0.0


def get_mdb_sync_snapshot() -> dict[str, Any]:
    """Estado da fila de dual-write MDB p/ métricas (fila, worker, circuit breaker).

    Observabilidade da Fase 0: expõe saturação do Access/Jet e backlog antes da queda.
    Nunca levanta exceção — métricas não podem derrubar a rota que as consome.
    """
    try:
        with _MDB_CIRCUIT_LOCK:
            open_until = _MDB_CIRCUIT_OPEN_UNTIL
        circuit_remaining = max(0.0, open_until - time.monotonic())
        with _MDB_OVERFLOW_LOCK:
            overflow_active = _MDB_OVERFLOW_ACTIVE
            overflow_dropped = _MDB_OVERFLOW_DROPPED
        return {
            "enabled": config_manager.is_mdb_write_enabled(),
            "queue_size": _MDB_SYNC_QUEUE.qsize(),
            "queue_max": _MDB_SYNC_QUEUE.maxsize,
            "worker_started": _MDB_SYNC_WORKER_STARTED,
            "circuit_open": circuit_remaining > 0,
            "circuit_seconds_left": round(circuit_remaining, 1),
            "overflow_active": overflow_active,
            "overflow_max": _MDB_OVERFLOW_MAX,
            "overflow_dropped_total": overflow_dropped,
            "access_status": get_mdb_access_state().get("status"),
        }
    except Exception as exc:  # pragma: no cover - métricas best-effort
        return {"error": str(exc)[:200]}


def mdb_sync_pending() -> int:
    """Gravações MDB ainda não concluídas (na fila, em execução ou aguardando vaga)."""
    try:
        with _MDB_SYNC_QUEUE.mutex:
            unfinished = int(_MDB_SYNC_QUEUE.unfinished_tasks)
        with _MDB_OVERFLOW_LOCK:
            overflow = int(_MDB_OVERFLOW_ACTIVE)
        return max(0, unfinished) + max(0, overflow)
    except Exception:
        return 0


def wait_mdb_sync_drained(timeout: float, poll: float = 0.25) -> bool:
    """Espera a fila de dual-write MDB esvaziar (deploy/desligamento). Não levanta exceção.

    Retorna True quando não sobra nada pendente dentro do prazo.
    """
    try:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            if mdb_sync_pending() <= 0:
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(poll, remaining))
    except Exception:
        return mdb_sync_pending() <= 0


_MDB_ACCESS_PROBE_INTERVAL_SECONDS = 300.0
_MDB_ACCESS_LOCK = threading.Lock()
_MDB_ACCESS_STATE: dict[str, Any] = {
    "status": "unknown",
    "kind": None,
    "checked_at": None,
    "error": None,
    "path": None,
}
_MDB_ACCESS_PROBE_STARTED = False


def process_identity() -> str:
    """Conta Windows do processo (DOMINIO\\usuario) — define o acesso ao DFS."""
    if sys.platform == "win32":
        try:
            import ctypes

            name_sam_compatible = 2
            size = ctypes.c_ulong(0)
            secur32 = ctypes.windll.secur32
            secur32.GetUserNameExW(name_sam_compatible, None, ctypes.byref(size))
            buf = ctypes.create_unicode_buffer(size.value or 256)
            if secur32.GetUserNameExW(name_sam_compatible, buf, ctypes.byref(size)):
                return buf.value
        except Exception:
            pass
    try:
        user = getpass.getuser()
    except Exception:
        user = "?"
    domain = os.getenv("USERDOMAIN")
    return f"{domain}\\{user}" if domain else user


def _record_mdb_access(path: str | None, exc: BaseException | None = None) -> None:
    with _MDB_ACCESS_LOCK:
        _MDB_ACCESS_STATE.update(
            status="ok" if exc is None else "error",
            kind=None if exc is None else classify_mdb_error(exc),
            checked_at=datetime.now().isoformat(timespec="seconds"),
            error=None if exc is None else str(exc)[:500],
            path=path,
        )


def get_mdb_access_state() -> dict[str, Any]:
    """Último resultado conhecido de acesso ao MDB (probe ou gravação real)."""
    if not config_manager.is_mdb_write_enabled():
        return {"status": "disabled"}
    with _MDB_ACCESS_LOCK:
        return dict(_MDB_ACCESS_STATE)


def _mdb_access_denied() -> bool:
    with _MDB_ACCESS_LOCK:
        return (
            _MDB_ACCESS_STATE["status"] == "error"
            and _MDB_ACCESS_STATE["kind"] == "permission"
        )


def reset_mdb_access_state_for_tests() -> None:
    with _MDB_ACCESS_LOCK:
        _MDB_ACCESS_STATE.update(
            status="unknown", kind=None, checked_at=None, error=None, path=None
        )


def probe_mdb_access() -> dict[str, Any]:
    """Abre e fecha uma conexão ODBC ao MDB OS Atual para validar conta/rede/permissão."""
    if not config_manager.is_mdb_write_enabled():
        return get_mdb_access_state()
    configured, path = _mdb_path_for_connection(1)
    conn: Optional[pyodbc.Connection] = None
    try:
        conn = _mdb_connect(config_manager.get_mdb_connection_string(path))
        _record_mdb_access(configured)
    except Exception as exc:
        _record_mdb_access(configured, exc)
        logger.error(
            "[MDB PROBE] sem acesso ao MDB %s (conta do processo=%s, classe=%s): %s",
            configured,
            process_identity(),
            classify_mdb_error(exc),
            exc,
        )
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
    return get_mdb_access_state()


def start_mdb_access_probe_scheduler() -> None:
    """Probe no startup e a cada 5 min (thread daemon; connect ODBC é bloqueante)."""
    global _MDB_ACCESS_PROBE_STARTED
    with _MDB_ACCESS_LOCK:
        if _MDB_ACCESS_PROBE_STARTED:
            return
        _MDB_ACCESS_PROBE_STARTED = True
    if not config_manager.is_mdb_write_enabled():
        logger.info("[MDB PROBE] desligado (MYSQL_ONLY)")
        return
    logger.info(
        "[MDB PROBE] iniciado intervalo=%.0fs conta do processo=%s",
        _MDB_ACCESS_PROBE_INTERVAL_SECONDS,
        process_identity(),
    )

    def _loop() -> None:
        while not _MDB_SYNC_STOP_EVENT.is_set():
            try:
                probe_mdb_access()
            except Exception as exc:
                logger.warning("[MDB PROBE] ciclo falhou: %s", exc)
            _MDB_SYNC_STOP_EVENT.wait(_MDB_ACCESS_PROBE_INTERVAL_SECONDS)

    threading.Thread(target=_loop, name="mdb-access-probe", daemon=True).start()


def _mdb_path_for_connection(nro: int) -> tuple[str, str]:
    """Retorna (caminho configurado, caminho resolvido para ODBC)."""
    configured = get_mdb_path(nro)
    resolved = config_manager.resolve_mdb_path(configured)
    return configured, resolved


_MDB_CONNECT_TIMEOUT = 30


def _mdb_connect(conn_str: str) -> pyodbc.Connection:
    """Abre ODBC Access com timeout; pooling desligado no import deste módulo."""
    return pyodbc.connect(conn_str, timeout=_MDB_CONNECT_TIMEOUT)


def _execute_mdb_transaction(
    nro: int,
    stage: str,
    callback: Callable[[pyodbc.Connection, pyodbc.Cursor], None],
    *,
    recover_if: Callable[[pyodbc.Cursor], bool] | None = None,
) -> None:
    """
    Abre conexão, executa callback(conn, cursor), commit.
    Em erro recuperável: rollback, fecha, espera (intervalo fixo) e tenta de novo.
    Saturação ACE (-1036 / HY000 vazio): no máximo 2 tentativas com espera longa
    e circuit breaker na fila. Atributo de conexão inválido não retenta.
    recover_if: após falha de escrita, se o cursor ainda ler o andamento já
    replicado pelo sincronizador, trata como sucesso.
    """
    _wait_if_mdb_circuit_open()
    configured_path, path = _mdb_path_for_connection(nro)
    max_attempts, base_wait, rounds, second_round_wait = _retry_settings()
    total_attempts = 0
    saturation_attempts = 0
    round_no = 1
    attempt = 1

    while True:
        _wait_if_mdb_circuit_open()
        total_attempts += 1
        conn: Optional[pyodbc.Connection] = None
        try:
            conn_str = config_manager.get_mdb_connection_string(path)
            conn = _mdb_connect(conn_str)
            cursor = conn.cursor()
            callback(conn, cursor)
            conn.commit()
            _record_mdb_access(configured_path or path)
            if total_attempts > 1:
                logger.info(
                    "MDB '%s' OK na tentativa %s (rodada %s/%s, %s/%s nesta rodada) (%s)",
                    stage,
                    total_attempts,
                    round_no,
                    rounds,
                    attempt,
                    max_attempts,
                    path,
                )
            return
        except Exception as e:
            if conn:
                try:
                    conn.rollback()
                except Exception:
                    pass
            if recover_if is not None and conn is not None:
                try:
                    if recover_if(conn.cursor()):
                        logger.info(
                            "MDB '%s' já replicado após erro (skip idempotente): %s",
                            stage,
                            e,
                        )
                        return
                except Exception as recover_exc:
                    logger.debug(
                        "MDB '%s' recover_if falhou: %s",
                        stage,
                        recover_exc,
                    )

            kind = classify_mdb_error(e)

            if kind == "invalid_conn_str":
                logger.error(
                    "MDB '%s' falhou (tentativa %s, connection string inválida): %s",
                    stage,
                    total_attempts,
                    e,
                )
                raise MdbSyncError(
                    stage,
                    nro,
                    configured_path or path,
                    e,
                    attempts=total_attempts,
                ) from e

            if kind == "saturation":
                saturation_attempts += 1
                logger.warning(
                    "MDB '%s' saturação ACE (%s/%s) na tentativa %s: %s",
                    stage,
                    saturation_attempts,
                    _MDB_SATURATION_MAX_ATTEMPTS,
                    total_attempts,
                    e,
                )
                if saturation_attempts >= _MDB_SATURATION_MAX_ATTEMPTS:
                    _trip_mdb_circuit()
                    raise MdbSyncError(
                        stage,
                        nro,
                        configured_path or path,
                        e,
                        attempts=total_attempts,
                    ) from e
                time.sleep(_MDB_SATURATION_WAIT_SECONDS)
                continue

            if kind == "permission" and _mdb_access_denied():
                # Conta sem acesso já confirmada: retentar só prende a fila; o
                # catch-up do SAGRA-SyncAndamentos replica quando o acesso voltar.
                logger.error(
                    "MDB '%s' sem permissão (conta do processo=%s) — sem retentativa: %s",
                    stage,
                    process_identity(),
                    e,
                )
                raise MdbSyncError(
                    stage,
                    nro,
                    configured_path or path,
                    e,
                    attempts=total_attempts,
                ) from e

            if kind not in ("retriable", "permission"):
                logger.error(
                    "MDB '%s' falhou (tentativa %s, rodada %s/%s, retentável=False): %s",
                    stage,
                    total_attempts,
                    round_no,
                    rounds,
                    e,
                )
                raise MdbSyncError(
                    stage,
                    nro,
                    configured_path or path,
                    e,
                    attempts=total_attempts,
                ) from e

            last_in_round = attempt >= max_attempts
            last_round = round_no >= rounds

            if last_in_round and last_round:
                logger.error(
                    "MDB '%s' falhou após %s tentativa(s) em %s rodada(s): %s",
                    stage,
                    total_attempts,
                    rounds,
                    e,
                )
                if kind == "permission":
                    _record_mdb_access(configured_path or path, e)
                raise MdbSyncError(
                    stage,
                    nro,
                    configured_path or path,
                    e,
                    attempts=total_attempts,
                ) from e

            if last_in_round:
                logger.warning(
                    "MDB '%s' bloqueado/ocupado — rodada %s/%s esgotada; "
                    "nova rodada em %.1fs: %s",
                    stage,
                    round_no,
                    rounds,
                    second_round_wait,
                    e,
                )
                if second_round_wait > 0:
                    time.sleep(second_round_wait)
                round_no += 1
                attempt = 1
            else:
                logger.warning(
                    "MDB '%s' bloqueado/ocupado — rodada %s/%s tentativa %s/%s, "
                    "nova tentativa em %.1fs: %s",
                    stage,
                    round_no,
                    rounds,
                    attempt,
                    max_attempts,
                    base_wait,
                    e,
                )
                time.sleep(base_wait)
                attempt += 1
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
def mdb_numeracao_os(
    ano: int, papelaria: bool, sugerido: Optional[int] = None
) -> Optional[Tuple[int, bool]]:
    """Numeração de OS nova no MDB da faixa (só leitura).

    Retorna (maior NroProtocolo do ano na faixa, sugerido já existe no MDB) ou None quando o
    MDB não pode ser consultado agora (escrita desligada, circuit aberto ou erro). Nunca
    propaga erro: quem chama segue só com o MySQL.
    """
    if not config_manager.is_mdb_write_enabled():
        return None
    with _MDB_CIRCUIT_LOCK:
        aberto = _MDB_CIRCUIT_OPEN_UNTIL > time.monotonic()
    if aberto:
        logger.warning("Numeração de OS nova sem o MDB (circuit aberto) — ano %s", ano)
        return None
    faixa = "NroProtocolo >= 5000" if papelaria else "NroProtocolo < 5000"
    conn: Optional[pyodbc.Connection] = None
    try:
        conn = get_connection(5001 if papelaria else 1)
        cur = conn.cursor()
        cur.execute(
            f"SELECT MAX(NroProtocolo) FROM tabProtocolos WHERE AnoProtocolo = ? AND {faixa}",
            (int(ano),),
        )
        row = cur.fetchone()
        maximo = int(row[0]) if row and row[0] is not None else 0
        existe = False
        if sugerido:
            cur.execute(
                "SELECT COUNT(*) FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
                (int(sugerido), int(ano)),
            )
            existe = bool(cur.fetchone()[0])
        return maximo, existe
    except Exception as exc:
        logger.warning("Numeração de OS nova sem o MDB (ano %s): %s", ano, exc)
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def _mesma_os_criada(mdb_row: Dict[str, Any], mysql_row: Dict[str, Any]) -> bool:
    """True quando a OS já presente no MDB é a mesma criada na Web (gravação repetida)."""

    def _txt(valor: Any) -> str:
        return str(valor or "").strip().casefold()

    def _data(valor: Any) -> Any:
        if isinstance(valor, datetime):
            return valor.date()
        if hasattr(valor, "year") and hasattr(valor, "month"):
            return valor
        texto = str(valor or "").strip()[:10]
        for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(texto, fmt).date()
            except ValueError:
                continue
        return texto

    return (
        _txt(mdb_row.get("NomeUsuario")) == _txt(mysql_row.get("NomeUsuario"))
        and _txt(mdb_row.get("CategoriaLink")) == _txt(mysql_row.get("CategoriaLink"))
        and _data(mdb_row.get("DataEntrada")) == _data(mysql_row.get("DataEntrada"))
    )


def get_connection(nro: int) -> pyodbc.Connection:
    """Conexão direta (preferir _execute_mdb_transaction para escrita)."""
    _configured, path = _mdb_path_for_connection(nro)
    try:
        conn_str = config_manager.get_mdb_connection_string(path)
        return _mdb_connect(conn_str)
    except Exception as e:
        logger.error("Erro conectando ao MDB %s: %s", path, e)
        raise
def _mdb_table_columns(cursor, table: str, mdb_path: str) -> frozenset[str]:
    """Colunas disponíveis no .mdb (cache por arquivo + tabela)."""
    key = (mdb_path, table)
    cached = _MDB_TABLE_COLUMNS_CACHE.get(key)
    if cached is not None:
        return cached
    cursor.execute(f"SELECT * FROM [{table}] WHERE 1=0")
    cols = frozenset(d[0] for d in cursor.description if d[0])
    _MDB_TABLE_COLUMNS_CACHE[key] = cols
    return cols


def _mdb_avail_by_lower(avail: frozenset[str] | set[str]) -> dict[str, str]:
    """Mapa casefold → nome físico exatamente como o ODBC reportou."""
    return {str(name).casefold(): str(name) for name in avail if name}


def _resolve_mdb_column(avail: frozenset[str] | set[str], logical_name: str) -> str | None:
    """Resolve coluna MDB por nome lógico + aliases (case-insensitive)."""
    by_lower = _mdb_avail_by_lower(avail)
    candidates = _MDB_COLUMN_ALIASES.get(logical_name, (logical_name,))
    for candidate in candidates:
        hit = by_lower.get(str(candidate).casefold())
        if hit:
            return hit
    return None


def _map_protocolo_cols_for_mdb(
    avail: frozenset[str] | set[str],
    logical_cols: tuple[str, ...],
    proto_row: Dict[str, Any] | None,
    *,
    null_values: bool = False,
) -> dict[str, Any]:
    """
    Monta {coluna_fisica_mdb: valor} a partir de nomes lógicos MySQL.
    Evita gravar a mesma coluna física duas vezes quando há aliases.
    """
    from mdb_helpers import to_mdb_field

    mapped: dict[str, Any] = {}
    for logical in logical_cols:
        mdb_col = _resolve_mdb_column(avail, logical)
        if not mdb_col or mdb_col in mapped:
            continue
        if null_values or proto_row is None:
            mapped[mdb_col] = None
        else:
            mapped[mdb_col] = to_mdb_field(logical, proto_row.get(logical))
    return mapped


def _mdb_has_table(cursor, table: str, mdb_path: str) -> bool:
    try:
        _mdb_table_columns(cursor, table, mdb_path)
        return True
    except Exception:
        return False


def _ensure_lookup_value(
    cursor,
    table: str,
    column: str,
    value: Any,
    *,
    mdb_path: str,
    insert: bool = True,
) -> None:
    value = to_mdb_null(value)
    if not value:
        return
    if not _mdb_has_table(cursor, table, mdb_path):
        return
    try:
        cursor.execute(f"SELECT COUNT(*) FROM [{table}] WHERE [{column}] = ?", (value,))
        if cursor.fetchone()[0] == 0:
            if not insert:
                logger.info(
                    "Lookup: '%s' fora de %s.%s — gravado só na OS (o Access aceita valor livre)",
                    value, table, column,
                )
                return
            logger.info("Lookup: inserindo '%s' em %s.%s", value, table, column)
            cursor.execute(f"INSERT INTO [{table}] ([{column}]) VALUES (?)", (value,))
    except Exception as e_lookup:
        logger.warning("Erro ao verificar/inserir lookup %s.%s: %s", table, column, e_lookup)
def _ensure_os_lookups(
    cursor,
    proto: Dict[str, Any],
    det: Dict[str, Any],
    *,
    mdb_path: str,
) -> None:
    _ensure_lookup_value(
        cursor, "tabcategorias", "Categoria", proto.get("CategoriaLink"), mdb_path=mdb_path
    )
    # tabPapel/tabCores: os combos do cliente Access leem o AntigaCore, não este MDB; inserir aqui
    # não ajuda e, em tabCores, o Cod não é autonumeração (o 2º insert quebrava a PK).
    _ensure_lookup_value(
        cursor, "tabPapel", "Papel", det.get("PapelLink"), mdb_path=mdb_path, insert=False
    )
    _ensure_lookup_value(
        cursor, "tabProdutos", "Produto", det.get("TipoPublicacaoLink"), mdb_path=mdb_path
    )
    _ensure_lookup_value(cursor, "tabCores", "Cor", det.get("Cores"), mdb_path=mdb_path, insert=False)
    _ensure_lookup_value(
        cursor, "tabEntregaForma", "FormaEntrega", proto.get("EntregaFormaLink"), mdb_path=mdb_path
    )
    _ensure_lookup_value(
        cursor, "tabRespGraf", "ResponsGraf", proto.get("ResponsavelGrafLink"), mdb_path=mdb_path
    )
def _protocolo_exists(cursor, nro: int, ano: int) -> bool:
    return _fetch_protocolo_row(cursor, nro, ano) is not None
def _mdb_row_get(row: Any, name: str, index: int) -> Any:
    if row is None:
        return None
    try:
        return getattr(row, name)
    except Exception:
        pass
    try:
        return row[index]
    except Exception:
        return None


def _row_to_dict(cursor, row: Any) -> Dict[str, Any]:
    if row is None:
        return {}
    if isinstance(row, dict):
        return dict(row)
    names = [d[0] for d in (cursor.description or []) if d and d[0]]
    out: Dict[str, Any] = {}
    for index, name in enumerate(names):
        out[name] = _mdb_row_get(row, name, index)
    return out


def _mdb_value_is_blank(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _filter_null_guard_fields(
    *,
    table: str,
    nro: int,
    ano: int,
    fields: List[str],
    payload: Dict[str, Any],
    current: Optional[Dict[str, Any]],
    explicit_clears: Optional[Collection[str]] = None,
) -> List[str]:
    """R3: NULL do MySQL não apaga valor existente no MDB, salvo explicit_clears."""
    from os_calc_fields import WEB_PROTECTED_FROM_CLEAR

    current = current or {}
    clears = {str(name) for name in (explicit_clears or ())}
    protected = set(WEB_PROTECTED_FROM_CLEAR)
    kept: List[str] = []
    skipped: List[str] = []
    for col in fields:
        new_val = payload.get(col)
        if not _mdb_value_is_blank(new_val):
            kept.append(col)
            continue
        old_val = current.get(col)
        if _mdb_value_is_blank(old_val):
            kept.append(col)
            continue
        if col in clears and col not in protected:
            kept.append(col)
            continue
        skipped.append(col)
    if skipped:
        logger.warning(
            "MDB_NULL_GUARD %s OS %s/%s preservou %s",
            table,
            nro,
            ano,
            ", ".join(skipped),
        )
    return kept


def _fetch_protocolo_row(cursor, nro: int, ano: int) -> Optional[Dict[str, Any]]:
    cursor.execute(
        "SELECT * FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
        (nro, ano),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    return _row_to_dict(cursor, row)


def _fetch_detalhes_row(cursor, nro: int, ano: int) -> Optional[Dict[str, Any]]:
    cursor.execute(
        "SELECT * FROM tabDetalhesServico "
        "WHERE NroProtocoloLinkDet=? AND AnoProtocoloLinkDet=?",
        (nro, ano),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    return _row_to_dict(cursor, row)


def _norm_andamento_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().casefold()


def _andamento_trio_matches(mdb_row: Any, mysql_row: Dict[str, Any]) -> bool:
    if mdb_row is None or not mysql_row:
        return False
    return (
        _norm_andamento_text(_mdb_row_get(mdb_row, "CodStatus", 0))
        == _norm_andamento_text(mysql_row.get("CodStatus"))
        and _norm_andamento_text(_mdb_row_get(mdb_row, "SituacaoLink", 1))
        == _norm_andamento_text(mysql_row.get("SituacaoLink"))
        and _norm_andamento_text(_mdb_row_get(mdb_row, "SetorLink", 2))
        == _norm_andamento_text(mysql_row.get("SetorLink"))
    )


def _fetch_andamento_trio(cursor, cod_status: str) -> Any:
    cursor.execute(
        "SELECT CodStatus, SituacaoLink, SetorLink FROM tabAndamento WHERE CodStatus = ?",
        (cod_status,),
    )
    return cursor.fetchone()


def _andamento_already_synced(cursor, mysql_row: Dict[str, Any]) -> bool:
    cod_status = mysql_row.get("CodStatus")
    if not cod_status:
        return False
    existing = _fetch_andamento_trio(cursor, str(cod_status))
    return _andamento_trio_matches(existing, mysql_row)
def _write_protocolo(
    cursor,
    nro: int,
    ano: int,
    proto: Dict[str, Any],
    *,
    mdb_path: str,
    fields: Optional[Collection[str]] = None,
    explicit_clears: Optional[Collection[str]] = None,
    update_fields_required: bool = False,
) -> None:
    avail = _mdb_table_columns(cursor, "tabProtocolos", mdb_path)
    proto_fields = (
        "CodigoRequisic", "CategoriaLink", "NomeUsuario",
        "Titular", "OrgInteressado", "SiglaOrgao",
        "GabSalaUsuario", "Andar", "Localizacao", "RamalUsuario",
        "DataEntrada", "ProcessoSolicit", "CSnro",
        "EntregPrazoLink", "EntregData", "ContatoTrab",
        "ResponsavelGrafLink", "EntregaFormaLink", "EntregPeriodo",
    )
    from os_calc_fields import cota_protocolo_column

    cota_col = cota_protocolo_column(nro)
    if cota_col in avail:
        proto_fields = (*proto_fields, cota_col)
    if "ReqLançada" in avail:
        proto_fields = (*proto_fields, "ReqLançada")
    current = _fetch_protocolo_row(cursor, nro, ano)
    if current is not None:
        selected = [col for col in proto_fields if col in avail]
        if update_fields_required and fields is None:
            selected = []
        elif fields is not None:
            wanted = {str(name) for name in fields}
            selected = [col for col in selected if col in wanted]
        selected = _filter_null_guard_fields(
            table="tabProtocolos",
            nro=nro,
            ano=ano,
            fields=selected,
            payload=proto,
            current=current,
            explicit_clears=explicit_clears,
        )
        if not selected:
            return
        set_sql = ", ".join(f"{col}=?" for col in selected)
        params = tuple(proto.get(f) for f in selected)
        cursor.execute(
            f"UPDATE tabProtocolos SET {set_sql} WHERE NroProtocolo=? AND AnoProtocolo=?",
            params + (nro, ano),
        )
        return
    else:
        base_cols = [
            "NroProtocolo",
            "AnoProtocolo",
            "CodigoRequisic",
            "CategoriaLink",
            "NomeUsuario",
            "Titular",
            "OrgInteressado",
            "SiglaOrgao",
            "GabSalaUsuario",
            "Andar",
            "Localizacao",
            "RamalUsuario",
            "DataEntrada",
            "ProcessoSolicit",
            "CSnro",
            "EntregPrazoLink",
            "EntregData",
            "ContatoTrab",
            "ResponsavelGrafLink",
            "EntregaFormaLink",
            "EntregPeriodo",
        ]
        if cota_col in avail:
            base_cols.append(cota_col)
        if "ReqLançada" in avail:
            base_cols.append("ReqLançada")
        optional_mapped = _map_protocolo_cols_for_mdb(
            avail,
            _PROTO_INSERT_OPTIONAL_NULL_COLS,
            None,
            null_values=True,
        )
        optional_cols = list(optional_mapped.keys())
        insert_cols = base_cols + optional_cols
        placeholders = ", ".join("?" * len(insert_cols))
        col_sql = ", ".join(insert_cols)
        insert_values: list[Any] = [nro, ano]
        for col in proto_fields:
            if col in insert_cols:
                insert_values.append(proto.get(col))
        for col in optional_cols:
            insert_values.append(None)
        values = tuple(insert_values)
        cursor.execute(
            f"INSERT INTO tabProtocolos ({col_sql}) VALUES ({placeholders})",
            values,
        )
_DETALHES_WRITE_FIELDS = (
    "Titulo",
    "TipoPublicacaoLink",
    "FormatoLink",
    "MaquinaLink",
    "Tiragem",
    "Pags",
    "FrenteVerso",
    "ModelosArq",
    "PapelLink",
    "PapelDescricao",
    "Cores",
    "CoresDescricao",
    "DescAcabamento",
    "Observ",
    "TiragemSolicitada",
    "CotaTotal",
    "MaterialFornecido",
    "Fotolito",
    "ModeloDobra",
    "ProvaImpressa",
    "InsumosFornecidos",
    "ElemGrafBrasao",
    "ElemGrafTimbre",
    "ElemGrafArteGab",
    "ElemGrafAssinatura",
    "Mult4",
    *CALC_DETALHES_FIELDS,
)
DETALHES_MDB_SYNC_FIELDS = frozenset(_DETALHES_WRITE_FIELDS)


def _fetch_tab_maquinas(cursor) -> list[str]:
    """Nomes canônicos de tabMaquinas. Nunca insere linhas nessa lookup."""
    try:
        cursor.execute(
            "SELECT Maquina FROM tabMaquinas WHERE Maquina IS NOT NULL"
        )
        rows = cursor.fetchall() or []
    except Exception as exc:
        logger.warning("Não foi possível ler tabMaquinas: %s", exc)
        return []
    names: list[str] = []
    for row in rows:
        raw = _mdb_row_get(row, "Maquina", 0)
        label = str(raw).strip() if raw is not None else ""
        if label:
            names.append(label)
    return names


def _fetch_detalhes_maquina(cursor, nro: int, ano: int) -> tuple[bool, Any]:
    current = _fetch_detalhes_row(cursor, nro, ano)
    if current is None:
        return False, None
    return True, current.get("MaquinaLink")


CRLF_MEMO = chr(13) + chr(10)
_DETALHES_MEMO_FIELDS = ("PapelDescricao", "CoresDescricao", "DescAcabamento", "Observ")
# Limites de texto do tabDetalhesServico (Access). Fallback quando o valor não cabe.
_DETALHES_TEXT_LIMITS = {
    "PapelLink": (20, "Diversos", "PapelDescricao"),
    "Cores": (16, "Diversas", "CoresDescricao"),
}
_CALC_COR_LIMIT = 10


def sanitize_detalhes_for_mdb(
    payload: Dict[str, Any], write_fields: List[str], *, avail: Collection[str], nro: int, ano: int
) -> List[str]:
    """
    Ajusta o payload ao formato do Access antes de gravar (muta ``payload``):
    memos com CRLF; PapelLink/Cores que não cabem viram "Diversos"/"Diversas" com o texto
    original preservado na descrição; CalcCor cortado em 10. Retorna os campos a gravar.
    """
    from services.os_legacy_format import normalize_line_endings

    fields = list(write_fields)
    for field in _DETALHES_MEMO_FIELDS:
        if field in fields and isinstance(payload.get(field), str):
            payload[field] = normalize_line_endings(payload[field])
    for field, (limit, fallback, desc_field) in _DETALHES_TEXT_LIMITS.items():
        value = payload.get(field)
        if field not in fields or not isinstance(value, str) or len(value.strip()) <= limit:
            continue
        original = value.strip()
        logger.warning(
            "MDB OS %s/%s: %s com %d caracteres (limite %d) — gravando %r e o texto em %s",
            nro, ano, field, len(original), limit, fallback, desc_field,
        )
        payload[field] = fallback
        desc = str(payload.get(desc_field) or "")
        if original.lower() not in desc.lower() and desc_field in avail:
            payload[desc_field] = (original + (CRLF_MEMO + desc if desc else "")).strip()
            if desc_field not in fields:
                fields.append(desc_field)
    for idx in (1, 2, 3):
        field = f"CalcCor{idx}"
        value = payload.get(field)
        if field in fields and isinstance(value, str) and len(value) > _CALC_COR_LIMIT:
            logger.warning("MDB OS %s/%s: %s=%r cortado em %d", nro, ano, field, value, _CALC_COR_LIMIT)
            payload[field] = value[:_CALC_COR_LIMIT]
    return fields


def _write_detalhes(
    cursor,
    nro: int,
    ano: int,
    det: Dict[str, Any],
    *,
    mdb_path: str,
    fields: Optional[Collection[str]] = None,
    explicit_clears: Optional[Collection[str]] = None,
    update_fields_required: bool = False,
) -> None:
    avail = _mdb_table_columns(cursor, "tabDetalhesServico", mdb_path)
    write_fields = [f for f in _DETALHES_WRITE_FIELDS if f in avail]
    current = _fetch_detalhes_row(cursor, nro, ano)
    exists = current is not None
    current_maquina = (current or {}).get("MaquinaLink")
    payload = dict(det)
    if exists:
        if update_fields_required and fields is None:
            write_fields = []
        elif fields is not None:
            wanted = {str(name) for name in fields}
            write_fields = [f for f in write_fields if f in wanted]
    if "MaquinaLink" in write_fields:
        resolution = resolve_maquina_link_for_mdb(
            payload.get("MaquinaLink"),
            _fetch_tab_maquinas(cursor),
            current_mdb_value=current_maquina,
        )
        log_fn = logger.info if resolution.action == "canonical" else logger.warning
        log_fn(
            "MDB MaquinaLink OS %s/%s mysql=%r acao=%s gravar=%r atual_mdb=%r",
            nro,
            ano,
            payload.get("MaquinaLink"),
            resolution.action,
            resolution.value,
            current_maquina,
        )
        if resolution.omit:
            write_fields = [f for f in write_fields if f != "MaquinaLink"]
        else:
            payload["MaquinaLink"] = resolution.value
    if exists:
        write_fields = _filter_null_guard_fields(
            table="tabDetalhesServico",
            nro=nro,
            ano=ano,
            fields=write_fields,
            payload=payload,
            current=current,
            explicit_clears=explicit_clears,
        )
    write_fields = sanitize_detalhes_for_mdb(payload, write_fields, avail=avail, nro=nro, ano=ano)
    values = [payload.get(f) for f in write_fields]

    if exists:
        if not write_fields:
            return
        set_sql = ", ".join(f"{col}=?" for col in write_fields)
        cursor.execute(
            f"UPDATE tabDetalhesServico SET {set_sql} "
            "WHERE NroProtocoloLinkDet=? AND AnoProtocoloLinkDet=?",
            tuple(values) + (nro, ano),
        )
    else:
        cols = ["NroProtocoloLinkDet", "AnoProtocoloLinkDet", *write_fields]
        placeholders = ", ".join("?" * len(cols))
        col_sql = ", ".join(cols)
        cursor.execute(
            f"INSERT INTO tabDetalhesServico ({col_sql}) VALUES ({placeholders})",
            (nro, ano) + tuple(values),
        )
def _upsert_andamento_row(cursor, row: Dict[str, Any], nro_fk: int, ano_fk: int) -> str:
    """Insere ou atualiza andamento. Retorna skipped|updated|inserted."""
    cod_status = row["CodStatus"]
    existing = _fetch_andamento_trio(cursor, cod_status)
    if existing is not None and _andamento_trio_matches(existing, row):
        logger.info(
            "MDB andamento %s já presente (CodStatus/SituacaoLink/SetorLink) — skip dual-write",
            cod_status,
        )
        return "skipped"

    ultimo = to_mdb_bool(row.get("UltimoStatus"))
    if ultimo:
        cursor.execute(
            """
            UPDATE tabAndamento SET UltimoStatus = ?
            WHERE NroProtocoloLink = ? AND AnoProtocoloLink = ?
            """,
            (to_mdb_bool(False), nro_fk, ano_fk),
        )
    params = (
        to_mdb_null(row.get("SituacaoLink")),
        to_mdb_null(row.get("SetorLink")),
        to_mdb_datetime(row.get("Data")) or datetime.now(),
        ultimo,
        to_mdb_memo(row.get("Observaçao")) or "",
        to_mdb_null(row.get("Ponto")) or "",
        cod_status,
        nro_fk,
        ano_fk,
    )
    if existing is not None:
        cursor.execute(
            """
            UPDATE tabAndamento
            SET SituacaoLink = ?, SetorLink = ?, Data = ?, UltimoStatus = ?,
                Observaçao = ?, Ponto = ?
            WHERE CodStatus = ? AND NroProtocoloLink = ? AND AnoProtocoloLink = ?
            """,
            params,
        )
        return "updated"
    cursor.execute(
        """
        INSERT INTO tabAndamento
        (CodStatus, NroProtocoloLink, AnoProtocoloLink, SituacaoLink, SetorLink,
         Data, UltimoStatus, Observaçao, Ponto)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            cod_status, nro_fk, ano_fk,
            params[0], params[1], params[2], params[3], params[4], params[5],
        ),
    )
    return "inserted"
def _ensure_protocolo_in_mdb(cursor, nro: int, ano: int) -> tuple[int, int]:
    cursor.execute(
        "SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
        (nro, ano),
    )
    protocolo = cursor.fetchone()
    if not protocolo:
        raise ValueError(
            f"Protocolo {nro}/{ano} ausente em tabProtocolos do MDB {get_mdb_path(nro)}"
        )
    return protocolo.NroProtocolo, protocolo.AnoProtocolo


def _cod_status_seq_key(cod: object) -> tuple:
    """Chave de desempate alinhada ao MySQL (sufixo numérico, depois string)."""
    text = str(cod or "")
    try:
        seq = int(text.rsplit("-", 1)[-1])
    except ValueError:
        seq = -1
    return (seq, text)


def _fix_ultimo_status_mdb(
    cursor,
    nro: int,
    ano: int,
    *,
    promoted_cod: Optional[str] = None,
) -> Optional[str]:
    """
    Alinha UltimoStatus no MDB com o canônico do MySQL.
    Prefere `promoted_cod` / UltimoStatus=1 do MySQL; fallback: maior CodStatus
    (sufixo numérico) no Access, excluindo espelhos Sub OS.

    Lê a OS uma vez e só grava as linhas cujo UltimoStatus diverge do canônico
    (0.139.0). O resultado final é o mesmo de antes (zerar a OS e marcar o
    escolhido), mas a OS já correta — quase todas — não recebe nenhuma gravação.
    """
    from services.andamento_operacional import (
        get_mirror_cod_statuses_for_os,
        get_ultimo_operacional_cod_mysql,
    )

    target = (promoted_cod or "").strip() or None
    if not target:
        target = get_ultimo_operacional_cod_mysql(nro, ano)

    mirror_cods = set(get_mirror_cod_statuses_for_os(nro, ano))

    cursor.execute(
        """
        SELECT CodStatus, UltimoStatus, Data FROM tabAndamento
        WHERE NroProtocoloLink = ? AND AnoProtocoloLink = ?
        """,
        (nro, ano),
    )
    rows: list[tuple[str, bool, Any]] = []
    for row in cursor.fetchall() or []:
        cod = str(getattr(row, "CodStatus", None) or "").strip()
        if not cod:
            continue
        rows.append(
            (cod, _mdb_flag_true(getattr(row, "UltimoStatus", None)), getattr(row, "Data", None))
        )

    chosen: Optional[str] = None
    if target and target not in mirror_cods and any(cod == target for cod, _f, _d in rows):
        chosen = target
    else:
        # Maior sufixo primeiro; Data só como desempate (alinhado ao MySQL).
        candidates = [
            (_cod_status_seq_key(cod), data or datetime.min, cod)
            for cod, _flag, data in rows
            if cod not in mirror_cods
        ]
        if candidates:
            candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
            chosen = candidates[0][2]

    wrong_true = [cod for cod, flag, _d in rows if flag and cod != chosen]
    chosen_missing = chosen is not None and not any(
        flag for cod, flag, _d in rows if cod == chosen
    )
    if len(wrong_true) > _ULTIMO_MDB_BULK_RESET:
        # Muitas linhas erradas (raro): o UPDATE único da OS é mais barato que N por PK.
        cursor.execute(
            """
            UPDATE tabAndamento SET UltimoStatus = ?
            WHERE NroProtocoloLink = ? AND AnoProtocoloLink = ?
            """,
            (to_mdb_bool(False), nro, ano),
        )
        chosen_missing = chosen is not None
    else:
        for cod in wrong_true:
            cursor.execute(
                "UPDATE tabAndamento SET UltimoStatus = ? WHERE CodStatus = ?",
                (to_mdb_bool(False), cod),
            )
    if chosen_missing:
        cursor.execute(
            "UPDATE tabAndamento SET UltimoStatus = ? WHERE CodStatus = ?",
            (to_mdb_bool(True), chosen),
        )
    return chosen


# Acima disso, _fix_ultimo_status_mdb zera a OS com um UPDATE só (comportamento antigo).
_ULTIMO_MDB_BULK_RESET = 20


def _mdb_flag_true(value: Any) -> bool:
    """Sim/Não do Access via ODBC: True/False, -1/0 ou texto."""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "-1", "true", "sim", "yes", "verdadeiro")
    return bool(value)


def push_os_ultimo_status_to_mdb(
    nro: int,
    ano: int,
    *,
    promoted_cod: Optional[str] = None,
) -> Optional[str]:
    """Espelha o UltimoStatus canônico (MySQL) em toda a OS no MDB."""
    operation = "fix_ultimo_status"
    _ensure_mdb_write_enabled(operation, promoted_cod or "", nro, ano)
    _log_mdb_write_start(operation, promoted_cod or "", nro, ano)
    stage = f"fix_ultimo_status_{nro}_{ano}"
    result: dict[str, Optional[str]] = {"cod": None}

    def _work(_conn, cursor):
        result["cod"] = _fix_ultimo_status_mdb(
            cursor, nro, ano, promoted_cod=promoted_cod
        )

    try:
        _execute_mdb_transaction(nro, stage, _work)
    except Exception as exc:
        _log_mdb_write_error(operation, promoted_cod or "", nro, ano, exc)
        raise
    _log_mdb_write_ok(operation, result["cod"] or promoted_cod or "", nro, ano)
    return result["cod"]
def _write_os_to_mdb_cursor(
    cursor,
    nro: int,
    ano: int,
    proto_rows: List[Dict],
    det_raw: Dict,
    *,
    sync_andamentos: bool,
    cod_statuses: Optional[List[str]],
    proto_fields: Optional[Collection[str]] = None,
    det_fields: Optional[Collection[str]] = None,
    explicit_clears: Optional[Collection[str]] = None,
    nova_os: bool = False,
    midia_rows: Optional[list] = None,
) -> None:
    mdb_path = get_mdb_path(nro)
    if nova_os:
        existente = _fetch_protocolo_row(cursor, nro, ano)
        if existente is not None and not _mesma_os_criada(existente, proto_rows[0]):
            # O mesmo número foi usado por uma OS criada no Access: não toca em nada dela
            # (nem dados, nem andamentos / UltimoStatus).
            logger.error(
                "[MDB] OS nova %s/%s da Web já existe no MDB com outra OS (solicitante "
                "MDB=%r, Web=%r) — nada gravado no MDB",
                nro, ano, existente.get("NomeUsuario"), proto_rows[0].get("NomeUsuario"),
            )
            return
    proto = prepare_os_protocol_params(proto_rows[0])
    det = prepare_os_detalhes_params(det_raw or {})
    _ensure_os_lookups(cursor, proto, det, mdb_path=mdb_path)
    _write_protocolo(
        cursor,
        nro,
        ano,
        proto,
        mdb_path=mdb_path,
        fields=proto_fields,
        explicit_clears=explicit_clears,
        update_fields_required=True,
    )
    _write_detalhes(
        cursor,
        nro,
        ano,
        det,
        mdb_path=mdb_path,
        fields=det_fields,
        explicit_clears=explicit_clears,
        update_fields_required=True,
    )
    if midia_rows is not None:
        from services.os_midia_digital_service import reconciliar_midia_mdb_cursor

        reconciliar_midia_mdb_cursor(cursor, nro, ano, midia_rows)
    if not sync_andamentos:
        return
    codes = cod_statuses
    if not codes:
        and_rows = db.execute_query(
            """
            SELECT CodStatus FROM tabAndamento
            WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s
            ORDER BY CodStatus
            """,
            (nro, ano),
        )
        codes = [r["CodStatus"] for r in and_rows if r.get("CodStatus")]
    nro_fk, ano_fk = _ensure_protocolo_in_mdb(cursor, nro, ano)
    for cod in codes:
        rows = db.execute_query(
            """
            SELECT * FROM tabAndamento
            WHERE CodStatus = %s AND NroProtocoloLink = %s AND AnoProtocoloLink = %s
            """,
            (cod, nro, ano),
        )
        if not rows:
            logger.warning("Andamento %s não encontrado no MySQL — ignorado no MDB", cod)
            continue
        _upsert_andamento_row(cursor, rows[0], nro_fk, ano_fk)
def sync_os_from_mysql_to_mdb(
    nro: int,
    ano: int,
    *,
    sync_andamentos: bool = False,
    cod_statuses: Optional[list[str]] = None,
    proto_fields: Optional[Collection[str]] = None,
    det_fields: Optional[Collection[str]] = None,
    explicit_clears: Optional[Collection[str]] = None,
    nova_os: bool = False,
    sync_midia: bool = False,
) -> bool:
    """Replica OS do MySQL para o MDB (após commit no MySQL), com retry em lock.

    Em UPDATE, `proto_fields`/`det_fields` None = não gravar colunas (fail-safe).
    INSERT (linha ausente no MDB) grava o conjunto completo.
    `sync_midia`: deixa tabMidiaDigital do MDB igual à do MySQL (só o que difere).
    """
    if not config_manager.is_mdb_write_enabled():
        return False
    proto_rows = db.execute_query(
        "SELECT * FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
        (nro, ano),
    )
    if not proto_rows:
        raise ValueError(f"Protocolo {nro}/{ano} não encontrado no MySQL — replicação MDB abortada")
    det_rows = db.execute_query(
        "SELECT * FROM tabDetalhesServico WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
        (nro, ano),
    )
    det_raw = det_rows[0] if det_rows else {}
    midia_rows = None
    if sync_midia:
        from services.os_midia_digital_service import ler_midia_mysql

        midia_rows = ler_midia_mysql(nro, ano)
    stage = f"os_{nro}_{ano}"
    def _work(_conn, cursor):
        _write_os_to_mdb_cursor(
            cursor, nro, ano, proto_rows, det_raw,
            sync_andamentos=sync_andamentos,
            cod_statuses=cod_statuses,
            proto_fields=proto_fields,
            det_fields=det_fields,
            explicit_clears=explicit_clears,
            nova_os=nova_os,
            midia_rows=midia_rows,
        )
    _execute_mdb_transaction(nro, stage, _work)
    logger.info("Replicação MySQL→MDB concluída para OS %s/%s", nro, ano)
    return True
def sync_os_to_mdb(data, final_id: int, current_year: int, is_update: bool = False) -> bool:
    if not config_manager.is_mdb_write_enabled():
        logger.debug(
            "sync_os_to_mdb ignorado (MYSQL_ONLY): OS %s/%s permanece somente no MySQL",
            final_id, current_year,
        )
        return False
    initial_cod = f"{final_id:05d}{current_year}-01"
    return sync_os_from_mysql_to_mdb(
        final_id,
        current_year,
        sync_andamentos=not is_update,
        cod_statuses=[initial_cod] if not is_update else None,
        nova_os=not is_update,
    )
def sync_andamento_from_mysql_to_mdb(
    cod_status: str,
    nro: int,
    ano: int,
    *,
    operation: str = "upsert",
    sync_protocolo_extra: bool = False,
) -> bool:
    """Replica andamento do MySQL para o MDB pela PK CodStatus, com retry.

    Se sync_protocolo_extra=True (Entregue/Cancelado), grava também os campos de
    entrega/cancelamento em tabProtocolos na mesma transação Access.
    """
    _ensure_mdb_write_enabled(operation, cod_status, nro, ano)
    _log_mdb_write_start(operation, cod_status, nro, ano)
    rows = db.execute_query(
        """
        SELECT * FROM tabAndamento
        WHERE CodStatus = %s AND NroProtocoloLink = %s AND AnoProtocoloLink = %s
        """,
        (cod_status, nro, ano),
    )
    if not rows:
        err = ValueError(
            f"Andamento {cod_status} não encontrado no MySQL — replicação MDB abortada"
        )
        _log_mdb_write_error(operation, cod_status, nro, ano, err)
        raise err

    proto_extra: Dict[str, Any] | None = None
    if sync_protocolo_extra:
        proto_rows = db.execute_query(
            "SELECT * FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
            (nro, ano),
        )
        if not proto_rows:
            err = ValueError(
                f"Protocolo {nro}/{ano} ausente no MySQL — sync entrega MDB abortado"
            )
            _log_mdb_write_error(operation, cod_status, nro, ano, err)
            raise err
        proto_extra = proto_rows[0]

    stage = f"andamento_{cod_status}"

    def _work(_conn, cursor):
        nro_fk, ano_fk = _ensure_protocolo_in_mdb(cursor, nro, ano)
        upserted = _upsert_andamento_row(cursor, rows[0], nro_fk, ano_fk)
        if upserted != "skipped":
            # Sempre realinha a OS inteira — upsert de uma linha não basta.
            _fix_ultimo_status_mdb(cursor, nro_fk, ano_fk)
        if proto_extra is not None:
            mdb_path = get_mdb_path(nro)
            written = _write_protocolo_andamento_extra(
                cursor,
                nro,
                ano,
                proto_extra,
                mdb_path=mdb_path,
            )
            if written <= 0:
                raise ValueError(
                    f"Campos de entrega/cancelamento não gravados em tabProtocolos "
                    f"do MDB para OS {nro}/{ano} (nenhuma coluna resolvida)"
                )

    def _recover(cursor) -> bool:
        return _andamento_already_synced(cursor, rows[0])

    try:
        _execute_mdb_transaction(nro, stage, _work, recover_if=_recover)
    except MdbSyncError as exc:
        raise MdbSyncError(
            exc.stage,
            exc.nro,
            exc.mdb_path,
            exc.cause,
            attempts=exc.attempts,
            cod_status=cod_status,
            ano=ano,
        ) from exc
    except Exception as exc:
        _log_mdb_write_error(operation, cod_status, nro, ano, exc)
        raise
    _log_mdb_write_ok(operation, cod_status, nro, ano)
    return True


def sync_andamento_to_mdb(
    cod_status: str,
    nro: int,
    ano: int,
    situacao: str = None,
    setor: str = None,
    obs: str = None,
    ponto: str = None,
    data: Optional[datetime] = None,
    ultimo_status: bool = True,
) -> bool:
    return sync_andamento_from_mysql_to_mdb(cod_status, nro, ano)


def sync_andamento_update_to_mdb(
    cod_status: str,
    nro: int,
    ano: int,
    situacao: str = None,
    setor: str = None,
    obs: str = None,
    ponto: str = None,
) -> bool:
    return sync_andamento_from_mysql_to_mdb(cod_status, nro, ano)


def sync_andamento_delete_to_mdb(cod_status: str, nro: int, ano: int) -> bool:
    """
    Replica exclusão de andamento no MDB (após DELETE no MySQL).
    Remove pela PK CodStatus e recalcula UltimoStatus nos registros restantes.
    """
    operation = "delete"
    _ensure_mdb_write_enabled(operation, cod_status, nro, ano)
    _log_mdb_write_start(operation, cod_status, nro, ano)
    stage = f"delete_andamento_{cod_status}"

    def _work(_conn, cursor):
        cursor.execute(
            "SELECT COUNT(*) FROM tabAndamento WHERE CodStatus = ?",
            (cod_status,),
        )
        if cursor.fetchone()[0] == 0:
            logger.warning(
                "[MDB WRITE] delete: andamento %s ausente no MDB %s (já removido?)",
                cod_status,
                get_mdb_path(nro),
            )
        else:
            cursor.execute("DELETE FROM tabAndamento WHERE CodStatus = ?", (cod_status,))
        # Sempre realinha flags — mesmo se a linha já não existia no Access.
        _fix_ultimo_status_mdb(cursor, nro, ano)

    def _recover(cursor) -> bool:
        cursor.execute(
            "SELECT COUNT(*) FROM tabAndamento WHERE CodStatus = ?",
            (cod_status,),
        )
        return cursor.fetchone()[0] == 0

    try:
        _execute_mdb_transaction(nro, stage, _work, recover_if=_recover)
    except Exception as exc:
        _log_mdb_write_error(operation, cod_status, nro, ano, exc)
        raise
    _log_mdb_write_ok(operation, cod_status, nro, ano)
    return True


def push_andamento_to_mdb_after_mysql(
    cod_status: str,
    nro: int,
    ano: int,
    *,
    operation: str = "insert",
    task_name: str | None = None,
) -> None:
    """Replica andamento no MDB após commit MySQL (background por padrão)."""
    name = task_name or f"andamento_{operation}"

    def _work() -> None:
        sync_andamento_from_mysql_to_mdb(
            cod_status, nro, ano, operation=operation
        )

    dispatch_mdb_sync(name, _work, cod_status=cod_status, nro=nro, ano=ano)


def fetch_andamento_alert_context(
    cod_status: str | None,
    nro: int | None,
    ano: int | None,
) -> dict[str, str | int | None]:
    """Dados do registro em tabAndamento (MySQL) para alerta ao administrador."""
    if not cod_status or nro is None or ano is None:
        return {}
    rows = db.execute_query(
        """
        SELECT CodStatus, NroProtocoloLink, AnoProtocoloLink,
               SituacaoLink, SetorLink, Ponto, Observaçao
        FROM tabAndamento
        WHERE CodStatus = %s AND NroProtocoloLink = %s AND AnoProtocoloLink = %s
        LIMIT 1
        """,
        (cod_status, nro, ano),
    )
    if not rows:
        return {
            "cod_status": cod_status,
            "nro": nro,
            "ano": ano,
            "situacao": None,
            "setor": None,
            "ponto": None,
            "obs": None,
        }
    row = rows[0]
    return {
        "cod_status": str(row.get("CodStatus") or cod_status),
        "nro": int(row.get("NroProtocoloLink") or nro),
        "ano": int(row.get("AnoProtocoloLink") or ano),
        "situacao": str(row.get("SituacaoLink") or "") or None,
        "setor": str(row.get("SetorLink") or "") or None,
        "ponto": str(row.get("Ponto") or "") or None,
        "obs": str(row.get("Observaçao") or "") or None,
    }


def _format_andamento_alert_lines(record: dict[str, str | int | None]) -> list[str]:
    if not record:
        return []
    lines = ["--- Registro com erro (MySQL) ---"]
    if record.get("cod_status"):
        lines.append(f"CodStatus: {record['cod_status']}")
    nro = record.get("nro")
    ano = record.get("ano")
    if nro is not None and ano is not None:
        lines.append(f"OS: {nro}/{ano}")
    for label, key in (
        ("Situação", "situacao"),
        ("Setor", "setor"),
        ("Ponto", "ponto"),
        ("Obs", "obs"),
    ):
        value = record.get(key)
        if value is not None and str(value).strip():
            lines.append(f"{label}: {value}")
    return lines


def format_mdb_failure_detail(
    exc: Exception,
    *,
    task_name: str | None = None,
    cod_status: str | None = None,
    nro: int | None = None,
    ano: int | None = None,
    andamento: dict[str, str | int | None] | None = None,
) -> str:
    """Texto técnico completo da falha MDB (para log e alerta ao administrador)."""
    lines: list[str] = []
    if task_name:
        lines.append(f"Operação: {task_name}")

    record = andamento or {}
    if isinstance(exc, MdbSyncError):
        nro = nro if nro is not None else exc.nro
        ano = ano if ano is not None else exc.ano
        cod_status = cod_status or exc.cod_status
    elif isinstance(exc, MdbWriteDisabledError):
        nro = nro if nro is not None else exc.nro
        ano = ano if ano is not None else exc.ano
        cod_status = cod_status or exc.cod_status

    if not record and cod_status and nro is not None and ano is not None:
        record = fetch_andamento_alert_context(cod_status, nro, ano)

    if cod_status:
        lines.append(f"CodStatus: {cod_status}")

    if isinstance(exc, MdbSyncError):
        root = exc.cause or exc
        if nro is not None:
            lines.append(f"OS: {nro}" + (f"/{ano}" if ano is not None else ""))
        lines.extend(_format_andamento_alert_lines(record))
        lines.append(f"Arquivo MDB (config): {exc.mdb_path}")
        resolved = config_manager.resolve_mdb_path(exc.mdb_path)
        if resolved and resolved != exc.mdb_path:
            lines.append(f"Arquivo MDB (resolvido): {resolved}")
        lines.append(f"Tentativas: {exc.attempts}")
        lines.append(f"Conta do processo: {process_identity()}")
        lines.append(f"Release: {read_release_info().get('release') or '(fora de releases/ — API iniciada pela raiz?)'}")
        kind = classify_mdb_error(root)
        if kind == "saturation":
            lines.append("Classe: MDB saturado / driver sem detalhe")
        elif kind == "invalid_conn_str":
            lines.append("Classe: connection string ODBC inválida")
        elif kind == "permission":
            lines.append(
                "Classe: sem permissão ou MDB aberto em modo exclusivo (-1032). "
                "Se persistir, confira se a API roda pelo serviço SAGRA-Api com a conta "
                "REDECAMARA\\usr_sefoc (a mesma do SAGRA-SyncAndamentos)."
            )
        lines.append(f"Detalhe: {root}")
    elif isinstance(exc, MdbWriteDisabledError):
        lines.append(f"OS: {exc.nro}/{exc.ano}")
        lines.append(f"CodStatus: {exc.cod_status}")
        lines.extend(_format_andamento_alert_lines(record))
        lines.append("MYSQL_ONLY=true — gravação Access desativada.")
        lines.append(f"Detalhe: {exc}")
    else:
        if nro is not None and ano is not None:
            lines.append(f"OS: {nro}/{ano}")
        lines.extend(_format_andamento_alert_lines(record))
        lines.append(f"Detalhe: {exc}")
    return "\n".join(lines)


def handle_mdb_sync_failure(
    task_name: str,
    exc: Exception,
    *,
    cod_status: str | None = None,
    nro: int | None = None,
    ano: int | None = None,
) -> None:
    """
    Registra falha de sync MDB após commit MySQL.

    O usuário final não deve ver detalhes técnicos; o administrador é alertado
    via mensagens de suporte.
    """
    if isinstance(exc, MdbSyncError):
        if nro is None:
            nro = exc.nro
        if ano is None:
            ano = exc.ano
        if cod_status is None:
            cod_status = exc.cod_status
    if isinstance(exc, MdbWriteDisabledError):
        if nro is None:
            nro = exc.nro
        if ano is None:
            ano = exc.ano
        if cod_status is None:
            cod_status = exc.cod_status

    andamento = fetch_andamento_alert_context(cod_status, nro, ano)

    logger.error(
        "Falha sync MDB pós-MySQL (%s): %s",
        task_name,
        exc,
        exc_info=True,
    )
    try:
        from services.support_message_service import create_system_mdb_alert

        create_system_mdb_alert(
            task_name=task_name,
            exc=exc,
            cod_status=cod_status,
            nro=nro,
            ano=ano,
            andamento=andamento,
        )
    except Exception as notify_exc:
        logger.warning(
            "Não foi possível alertar administrador sobre falha MDB (%s): %s",
            task_name,
            notify_exc,
        )


def mdb_sync_http_exception(task_name: str, exc: Exception):
    """Compatibilidade: alerta admin e não expõe detalhes técnicos ao usuário."""
    handle_mdb_sync_failure(task_name, exc)
    from fastapi import HTTPException

    return HTTPException(
        status_code=502,
        detail=(
            "Não foi possível concluir a sincronização com o sistema legado. "
            "Seus dados foram registrados no SAGRA Web. "
            "O suporte técnico foi notificado."
        ),
    )


def format_mdb_failure_message(exc: Exception) -> str:
    """Mensagem técnica resumida quando MySQL OK mas MDB falhou (uso interno/admin)."""
    detail = ""
    root = exc
    if isinstance(exc, MdbSyncError):
        root = exc.cause or exc
        detail = f" Arquivo: {exc.mdb_path}."
    cause_text = str(root).strip()
    if cause_text:
        if len(cause_text) > 180:
            cause_text = cause_text[:177] + "..."
        detail += f" Detalhe: {cause_text}"

    if isinstance(exc, MdbSyncError):
        if is_retriable_mdb_error(root):
            return (
                " (Aviso: gravado no sistema web, mas o Access (MDB) estava ocupado ou bloqueado."
                f"{detail} Salve novamente em alguns segundos.)"
            )
        return (
            " (Aviso: gravado no sistema web, mas o Access (MDB) não atualizou após "
            f"{exc.attempts} tentativa(s).{detail})"
        )
    if is_retriable_mdb_error(exc):
        return (
            " (Aviso: gravado no sistema web, mas o Access (MDB) estava ocupado."
            f"{detail} Salve novamente.)"
        )
    return (
        " (Aviso: gravado no sistema web, mas não foi possível atualizar o banco Access/MDB."
        f"{detail})"
    )


def _write_protocolo_extra_cols(
    cursor,
    nro: int,
    ano: int,
    proto_row: Dict[str, Any],
    extra_cols: tuple[str, ...],
    *,
    mdb_path: str,
) -> int:
    """
    Atualiza colunas extras de tabProtocolos no MDB.
    Retorna quantas colunas físicas foram gravadas (0 = nada escrito).
    """
    current = _fetch_protocolo_row(cursor, nro, ano)
    if current is None:
        logger.warning(
            "Protocolo %s/%s ausente no MDB %s — sync extra tabProtocolos ignorado",
            nro,
            ano,
            mdb_path,
        )
        return 0
    avail = _mdb_table_columns(cursor, "tabProtocolos", mdb_path)
    mapped = _map_protocolo_cols_for_mdb(avail, extra_cols, proto_row)
    if not mapped:
        logger.warning(
            "Nenhuma coluna extra de tabProtocolos disponível no MDB %s para OS %s/%s "
            "(solicitadas=%s; avail_tem_retirada=%s)",
            mdb_path,
            nro,
            ano,
            list(extra_cols),
            bool(_resolve_mdb_column(avail, "RetiradaPonto") or _resolve_mdb_column(avail, "RetiradaNome")),
        )
        return 0

    cols = _filter_null_guard_fields(
        table="tabProtocolos",
        nro=nro,
        ano=ano,
        fields=list(mapped.keys()),
        payload=mapped,
        current=current,
    )
    if not cols:
        return 0
    values = [mapped[col] for col in cols]
    # Colchetes: seguro para nomes acentuados (ex.: Funcionário) no Access.
    set_sql = ", ".join(f"[{col}]=?" for col in cols)
    cursor.execute(
        f"UPDATE tabProtocolos SET {set_sql} WHERE NroProtocolo=? AND AnoProtocolo=?",
        tuple(values) + (nro, ano),
    )
    logger.info(
        "tabProtocolos MDB atualizado OS %s/%s cols=%s",
        nro,
        ano,
        cols,
    )
    return len(cols)


def _write_protocolo_andamento_extra(
    cursor,
    nro: int,
    ano: int,
    proto_row: Dict[str, Any],
    *,
    mdb_path: str,
) -> int:
    return _write_protocolo_extra_cols(
        cursor,
        nro,
        ano,
        proto_row,
        _PROTO_ANDAMENTO_EXTRA_COLS,
        mdb_path=mdb_path,
    )


def sync_protocolo_andamento_fields_to_mdb(nro: int, ano: int) -> bool:
    """Replica campos de entrega/cancelamento de tabProtocolos (MySQL → MDB)."""
    if not config_manager.is_mdb_write_enabled():
        return False
    proto_rows = db.execute_query(
        "SELECT * FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
        (nro, ano),
    )
    if not proto_rows:
        logger.warning(
            "Protocolo %s/%s ausente no MySQL — sync extra tabProtocolos ignorado",
            nro,
            ano,
        )
        return False
    stage = f"protocolo_andamento_extra_{nro}_{ano}"
    written = {"n": 0}

    def _work(_conn, cursor):
        mdb_path = get_mdb_path(nro)
        written["n"] = _write_protocolo_andamento_extra(
            cursor,
            nro,
            ano,
            proto_rows[0],
            mdb_path=mdb_path,
        )

    _execute_mdb_transaction(nro, stage, _work)
    if written["n"] <= 0:
        logger.error(
            "Campos entrega/cancelamento NÃO gravados no MDB para OS %s/%s "
            "(0 colunas — verifique schema/alias tabProtocolos)",
            nro,
            ano,
        )
        return False
    logger.info(
        "Campos entrega/cancelamento replicados no MDB para OS %s/%s (%s colunas)",
        nro,
        ano,
        written["n"],
    )
    return True


def sync_protocolo_req_entregue_to_mdb(nro: int, ano: int) -> bool:
    """Replica ReqEntregue de tabProtocolos (MySQL → MDB) após lançamento CotasGraf."""
    if not config_manager.is_mdb_write_enabled():
        return False
    proto_rows = db.execute_query(
        "SELECT * FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
        (nro, ano),
    )
    if not proto_rows:
        logger.warning(
            "Protocolo %s/%s ausente no MySQL — sync ReqEntregue ignorado",
            nro,
            ano,
        )
        return False
    stage = f"protocolo_req_entregue_{nro}_{ano}"
    written = {"n": 0}

    def _work(_conn, cursor):
        mdb_path = get_mdb_path(nro)
        written["n"] = _write_protocolo_extra_cols(
            cursor,
            nro,
            ano,
            proto_rows[0],
            _PROTO_REQUISICAO_EXTRA_COLS,
            mdb_path=mdb_path,
        )

    _execute_mdb_transaction(nro, stage, _work)
    if written["n"] <= 0:
        logger.error("ReqEntregue NÃO gravado no MDB para OS %s/%s", nro, ano)
        return False
    logger.info("ReqEntregue replicado no MDB para OS %s/%s", nro, ano)
    return True



# ---------------------------------------------------------------------------
# Excluir OS (botão Excluir do Access: só a última OS do MDB da faixa)
# ---------------------------------------------------------------------------

def _mdb_faixa_sql(papelaria: bool) -> str:
    return "NroProtocolo >= 5000" if papelaria else "NroProtocolo < 5000"


def _mdb_ultima_os_cursor(cursor, papelaria: bool) -> Optional[Tuple[int, int]]:
    """Última OS como o Access a vê (consProtocolosComDetalhes: ORDER BY Ano, Nro)."""
    cursor.execute(
        "SELECT TOP 1 NroProtocolo, AnoProtocolo FROM tabProtocolos "
        f"WHERE {_mdb_faixa_sql(papelaria)} "
        "ORDER BY AnoProtocolo DESC, NroProtocolo DESC"
    )
    row = cursor.fetchone()
    if not row or row[0] is None:
        return None
    return int(row[0]), int(row[1])


def mdb_ultima_os(papelaria: bool) -> Optional[Tuple[int, int]]:
    """(nro, ano) da última OS no MDB da faixa. Propaga erro de acesso (quem chama decide)."""
    conn = get_connection(5001 if papelaria else 1)
    try:
        return _mdb_ultima_os_cursor(conn.cursor(), papelaria)
    finally:
        try:
            conn.close()
        except Exception:
            pass


class MdbOsNaoEUltimaError(RuntimeError):
    """No MDB existe OS mais recente na faixa: exclusão recusada (regra do Access)."""

    def __init__(self, nro: int, ano: int, ultima: Optional[Tuple[int, int]]):
        self.ultima = ultima
        alvo = f"{ultima[0]}/{ultima[1]}" if ultima else "nenhuma"
        super().__init__(
            f"OS {nro}/{ano} não é a última do MDB (última: {alvo})."
        )


def delete_os_from_mdb(nro: int, ano: int) -> Dict[str, int]:
    """Apaga a OS do MDB da faixa numa transação, revalidando que é a última.

    Andamentos (pendências/contatos saem em cascata), mídia, material entregue,
    detalhes, selecionados e protocolo — tabDetalhesServico/tabMidiaDigital também têm cascata no Access.
    Retorna a contagem de linhas removidas por tabela.
    """
    nro = int(nro)
    ano = int(ano)
    papelaria = nro >= 5000
    stage = f"delete_os_{nro}_{ano}"
    _configured, path = _mdb_path_for_connection(nro)
    removidos: Dict[str, int] = {}
    _OPCIONAIS = ("tabMaterialEntregue", "tabSelecionados")

    def _work(_conn, cursor):
        removidos.clear()
        ultima = _mdb_ultima_os_cursor(cursor, papelaria)
        if ultima is not None and ultima != (nro, ano):
            cursor.execute(
                "SELECT COUNT(*) FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
                (nro, ano),
            )
            if cursor.fetchone()[0]:
                raise MdbOsNaoEUltimaError(nro, ano, ultima)
        alvos = [
            ("tabAndamento", "NroProtocoloLink", "AnoProtocoloLink"),
            ("tabMidiaDigital", "NroProtocoloLinkMidia", "AnoProtocoloLinkMidia"),
            ("tabMaterialEntregue", "NroProtocoloLinkMat", "AnoProtocoloLinkMat"),
            ("tabDetalhesServico", "NroProtocoloLinkDet", "AnoProtocoloLinkDet"),
            ("tabSelecionados", "NroProtocoloLinkSel", "AnoProtocoloLinkSel"),
            ("tabProtocolos", "NroProtocolo", "AnoProtocolo"),
        ]
        for tabela, col_nro, col_ano in alvos:
            if tabela in _OPCIONAIS and not _mdb_has_table(cursor, tabela, path):
                continue
            cursor.execute(
                f"DELETE FROM [{tabela}] WHERE [{col_nro}] = ? AND [{col_ano}] = ?",
                (nro, ano),
            )
            removidos[tabela] = max(int(cursor.rowcount or 0), 0)

    def _recover(cursor) -> bool:
        cursor.execute(
            "SELECT COUNT(*) FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
            (nro, ano),
        )
        return cursor.fetchone()[0] == 0

    logger.info("[MDB WRITE] START delete_os os=%s/%s destino=%s", nro, ano, mdb_dest_label(nro))
    try:
        _execute_mdb_transaction(nro, stage, _work, recover_if=_recover)
    except MdbSyncError as exc:
        if isinstance(exc.__cause__, MdbOsNaoEUltimaError):
            raise exc.__cause__ from None
        raise
    logger.info("[MDB WRITE] OK delete_os os=%s/%s removidos=%s", nro, ano, removidos)
    return dict(removidos)
