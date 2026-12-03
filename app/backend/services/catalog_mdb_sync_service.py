"""Gravação no Access (MDB) dos cadastros NOVOS da aba Sistema — Fase 2 do plano
docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md.

Só os itens incluídos pela web depois de o módulo ser ligado vão para o Access. Itens que já
existiam no catálogo ficam com ``EstadoAccess = 'legado'`` e nunca são enviados.

Modos (``CATALOGO_MDB_MODO`` no .env):
  - ``desligado`` (padrão): comportamento de antes — nada vai ao Access, nenhuma regra nova;
  - ``simulacao``: valida e registra em ``tabCatalogoMdbOperacao`` o que SERIA incluído em cada
    base (lendo as MDBs só para leitura); o item fica visível na web como antes;
  - ``ativo``: o item nasce ``pendente`` (invisível nas listas), é incluído nas 4 bases na ordem
    OS Atual → Papelaria Atual → Papelaria Antiga → OS AntigaCore e só então vira
    ``sincronizado`` (visível). Fila durável no MySQL, retentativa com espera crescente.

Segurança: nunca DELETE/UPDATE no MDB, uma transação por base, rechecagem "já existe?" dentro da
transação (idempotente), falha numa base interrompe as seguintes. Erros nunca chegam ao usuário
como erro: viram estado do item + log + alerta ao administrador.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from services.catalog_mdb_policy import (
    NOMES_BASES,
    ORDEM_BASES,
    PREFERENCIA_MODELO,
    PoliticaLista,
    backoff_segundos,
    chave,
    colunas_de_maximo,
    montar_linha,
    politica,
)

logger = logging.getLogger(__name__)

MODOS = ("desligado", "simulacao", "ativo")
LOCK_NAME = "sagra_catalogo_mdb"
INTERVALO_LOOP_S = 30
MAX_TENTATIVAS_ANTES_DE_ALERTAR = 6

# Estados do item (tabSystemCatalog.EstadoAccess)
ESTADO_LEGADO = "legado"            # existia antes do módulo: nunca vai ao Access
ESTADO_NAO_APLICA = "nao_aplica"    # lista sem Access ou criado com o módulo desligado
ESTADO_SIMULADO = "simulado"        # criado em simulação (visível; não vai ao Access)
ESTADO_PENDENTE = "pendente"        # aguardando gravação no Access (invisível nas listas)
ESTADO_SINCRONIZADO = "sincronizado"
ESTADO_FALHOU = "falhou"            # erro definitivo; admin pode tentar de novo (invisível)
ESTADOS_INVISIVEIS = (ESTADO_PENDENTE, ESTADO_FALHOU)
ESTADOS_NO_ACCESS = (ESTADO_PENDENTE, ESTADO_SINCRONIZADO, ESTADO_FALHOU)


def modo() -> str:
    valor = (os.getenv("CATALOGO_MDB_MODO") or "desligado").strip().lower()
    return valor if valor in MODOS else "desligado"


def regras_ativas() -> bool:
    """Validação/bloqueios novos só valem com o módulo ligado (desligado = igual a antes)."""
    return modo() != "desligado"


def _mdb_ligado() -> bool:
    try:
        from config_manager import config_manager

        return bool(config_manager.is_mdb_write_enabled())
    except Exception:
        return False


def estado_inicial(categoria: str) -> str:
    """Estado de um item recém-incluído pela web."""
    if politica(categoria) is None:
        return ESTADO_NAO_APLICA
    m = modo()
    if m == "simulacao":
        return ESTADO_SIMULADO
    if m == "ativo" and _mdb_ligado():
        return ESTADO_PENDENTE
    return ESTADO_NAO_APLICA


# --------------------------------------------------------------------------- esquema

_schema_ok = False
_schema_lock = threading.Lock()

_CREATE_OPERACAO = """
CREATE TABLE IF NOT EXISTS tabCatalogoMdbOperacao (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    CatalogID INT NULL,
    Categoria VARCHAR(32) NOT NULL,
    Rotulo VARCHAR(255) NOT NULL,
    Acao VARCHAR(16) NOT NULL DEFAULT 'incluir',
    Modo VARCHAR(16) NOT NULL,
    Estado VARCHAR(16) NOT NULL,
    EstadoPorMdb MEDIUMTEXT NULL,
    Tentativas INT NOT NULL DEFAULT 0,
    ProximaTentativaEm DATETIME NULL,
    UltimoErro TEXT NULL,
    AlertaEnviado TINYINT(1) NOT NULL DEFAULT 0,
    CriadoPorPonto VARCHAR(32) NULL,
    CriadoEm TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    AtualizadoEm TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_catmdb_estado (Estado, ProximaTentativaEm),
    KEY idx_catmdb_catalog (CatalogID)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def ensure_schema() -> None:
    """Fila + coluna de estado. ADD COLUMN com DEFAULT 'legado': tudo que já existe vira legado."""
    global _schema_ok
    if _schema_ok:
        return
    with _schema_lock:
        if _schema_ok:
            return
        from database import db
        from system_catalog_schema import ensure_system_catalog_schema

        ensure_system_catalog_schema()
        db.execute_query(_CREATE_OPERACAO)
        cols = db.execute_query("SHOW COLUMNS FROM tabSystemCatalog LIKE 'EstadoAccess'")
        if not cols:
            db.execute_query(
                "ALTER TABLE tabSystemCatalog "
                "ADD COLUMN EstadoAccess VARCHAR(16) NOT NULL DEFAULT 'legado'"
            )
            logger.info("[CATALOGO MDB] coluna EstadoAccess criada (itens existentes = legado)")
        _schema_ok = True


def schema_ok() -> bool:
    """A coluna EstadoAccess já existe? (falha ao criar não pode derrubar o catálogo)."""
    return _schema_ok


def reset_for_tests() -> None:
    global _schema_ok
    _schema_ok = False


# --------------------------------------------------------------------------- fila


def enfileirar_no_cursor(cur, catalog_id: int, categoria: str, rotulo: str, estado_item: str,
                         *, ponto: Optional[str]) -> bool:
    """Registra a operação NA MESMA TRANSAÇÃO da inclusão do item (nunca fica item pendente sem
    operação). Devolve True se algo foi enfileirado — chame ``acordar()`` depois do commit."""
    if estado_item == ESTADO_PENDENTE:
        modo_op, estado_op = "ativo", "pendente"
    elif estado_item == ESTADO_SIMULADO:
        modo_op, estado_op = "simulacao", "simular"
    else:
        return False
    cur.execute(
        """
        INSERT INTO tabCatalogoMdbOperacao
            (CatalogID, Categoria, Rotulo, Acao, Modo, Estado, CriadoPorPonto)
        VALUES (%s, %s, %s, 'incluir', %s, %s, %s)
        """,
        (catalog_id, categoria, rotulo, modo_op, estado_op, ponto),
    )
    return True


def reenviar(catalog_id: int) -> bool:
    """Admin: tenta de novo um item que falhou. Devolve False se não havia o que reenviar."""
    from database import db

    ensure_schema()
    rows = db.execute_query(
        "SELECT ID FROM tabCatalogoMdbOperacao WHERE CatalogID = %s AND Modo = 'ativo' "
        "AND Estado IN ('falhou', 'pendente') ORDER BY ID DESC LIMIT 1",
        (catalog_id,),
    )
    if not rows:
        return False
    db.execute_query(
        "UPDATE tabCatalogoMdbOperacao SET Estado = 'pendente', Tentativas = 0, "
        "ProximaTentativaEm = NULL, AlertaEnviado = 0 WHERE ID = %s",
        (rows[0]["ID"],),
    )
    db.execute_query(
        "UPDATE tabSystemCatalog SET EstadoAccess = %s WHERE ID = %s",
        (ESTADO_PENDENTE, catalog_id),
    )
    acordar()
    return True


def cancelar_simulacoes(catalog_id: int) -> None:
    from database import db

    db.execute_query(
        "UPDATE tabCatalogoMdbOperacao SET Estado = 'cancelado' "
        "WHERE CatalogID = %s AND Estado IN ('simular')",
        (catalog_id,),
    )


def ja_foi_ao_access(catalog_id: int) -> bool:
    """True se alguma base já recebeu (ou pode estar recebendo) o item — não excluir."""
    from database import db

    rows = db.execute_query(
        "SELECT Estado, EstadoPorMdb FROM tabCatalogoMdbOperacao WHERE CatalogID = %s AND Modo = 'ativo'",
        (catalog_id,),
    )
    for r in rows or []:
        if r.get("Estado") in ("pendente", "aplicando", "concluido"):
            return True
        por = _json(r.get("EstadoPorMdb"))
        if any(v.get("estado") in ("incluido", "ja_existia") for v in por.values()):
            return True
    return False


def _json(valor: Any) -> Dict[str, Any]:
    if not valor:
        return {}
    try:
        dados = json.loads(valor)
        return dados if isinstance(dados, dict) else {}
    except Exception:
        return {}


def _dump(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, default=lambda v: v.isoformat() if hasattr(v, "isoformat") else str(v))


# --------------------------------------------------------------------------- acesso ao MDB


class FalhaDefinitiva(Exception):
    """Erro que não se resolve esperando (esquema, permissão do arquivo, caminho)."""


def _caminhos() -> Dict[str, str]:
    from config_manager import config_manager

    paths = config_manager.get_mdb_paths()
    saida = {}
    for base in ORDEM_BASES:
        p = paths.get(base)
        if not p:
            raise FalhaDefinitiva(f"caminho da base {NOMES_BASES[base]} não configurado")
        saida[base] = config_manager.resolve_mdb_path(p)
    return saida


def _conectar(caminho: str, *, leitura: bool):
    import pyodbc
    from config_manager import config_manager

    conn_str = config_manager.get_mdb_connection_string(caminho)
    if leitura:
        return pyodbc.connect(conn_str, readonly=True, autocommit=True, timeout=30)
    return pyodbc.connect(conn_str, autocommit=False, timeout=30)


def _colunas(cur, tabela: str) -> List[str]:
    cur.execute(f"SELECT TOP 1 * FROM [{tabela}]")
    cols = [d[0] for d in cur.description]
    cur.fetchall()
    return cols


def _linha_existente(cur, pol: PoliticaLista, nome: str) -> Optional[Dict[str, Any]]:
    # '=' no Access já ignora maiúsculas e espaço no fim — mesma regra da integridade referencial.
    cur.execute(f"SELECT * FROM [{pol.tabela}] WHERE [{pol.coluna}] = ?", (nome,))
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row))


def _maximos(cur, pol: PoliticaLista) -> Dict[str, Any]:
    out = {}
    for col in colunas_de_maximo(pol):
        cur.execute(f"SELECT MAX([{col}]) FROM [{pol.tabela}]")
        out[col] = cur.fetchone()[0]
    return out


def _classificar(exc: BaseException) -> str:
    """'esperar' (lock, rede, saturação) ou 'definitivo'."""
    if isinstance(exc, FalhaDefinitiva):
        return "definitivo"
    try:
        from routers.mdb_writer import classify_mdb_error

        tipo = classify_mdb_error(exc)
    except Exception:
        tipo = "retriable"
    if tipo in ("retriable", "saturation", "permission"):
        return "esperar"
    texto = str(exc).lower()
    if any(m in texto for m in ("08001", "08s01", "network", "rede", "não foi possível", "could not", "timeout")):
        return "esperar"
    return "definitivo"


def _circuito_aberto() -> bool:
    try:
        from routers.mdb_writer import mdb_circuit_open

        return bool(mdb_circuit_open())
    except Exception:
        return False


def _ler_modelo(caminhos: Dict[str, str], pol: PoliticaLista, nome: str) -> Tuple[Optional[Dict[str, Any]], Dict[str, bool]]:
    """Leitura prévia (só leitura): linha-modelo de outra base e onde o nome já existe."""
    existe: Dict[str, bool] = {}
    modelos: Dict[str, Dict[str, Any]] = {}
    for base in ORDEM_BASES:
        conn = _conectar(caminhos[base], leitura=True)
        try:
            linha = _linha_existente(conn.cursor(), pol, nome)
        finally:
            conn.close()
        existe[base] = linha is not None
        if linha is not None:
            modelos[base] = linha
    modelo = next((modelos[b] for b in PREFERENCIA_MODELO if b in modelos), None)
    return modelo, existe


def incluir_na_base(caminho: str, pol: PoliticaLista, nome: str,
                    modelo: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Inclui ``nome`` numa base, numa transação. Idempotente.

    Devolve {"estado": "incluido"|"ja_existia", "linha": {...}}.
    """
    conn = _conectar(caminho, leitura=False)
    try:
        cur = conn.cursor()
        if _linha_existente(cur, pol, nome) is not None:
            conn.rollback()
            return {"estado": "ja_existia"}
        cols = _colunas(cur, pol.tabela)
        linha = montar_linha(pol, nome, cols, _maximos(cur, pol), modelo)
        campos = list(linha)
        cur.execute(
            f"INSERT INTO [{pol.tabela}] (" + ", ".join(f"[{c}]" for c in campos) + ") VALUES ("
            + ", ".join("?" for _ in campos) + ")",
            tuple(linha[c] for c in campos),
        )
        cur.execute(f"SELECT COUNT(*) FROM [{pol.tabela}] WHERE [{pol.coluna}] = ?", (nome,))
        if int(cur.fetchone()[0]) != 1:
            raise FalhaDefinitiva(f"conferência falhou em {pol.tabela}")
        conn.commit()
        return {"estado": "incluido", "linha": linha}
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            conn.close()
        except Exception:
            pass


def simular(caminhos: Dict[str, str], pol: PoliticaLista, nome: str) -> Dict[str, Any]:
    """O que seria incluído em cada base (só leitura)."""
    modelo, existe = _ler_modelo(caminhos, pol, nome)
    plano: Dict[str, Any] = {}
    for base in ORDEM_BASES:
        if existe[base]:
            plano[base] = {"estado": "ja_existe"}
            continue
        conn = _conectar(caminhos[base], leitura=True)
        try:
            cur = conn.cursor()
            linha = montar_linha(pol, nome, _colunas(cur, pol.tabela), _maximos(cur, pol), modelo)
        finally:
            conn.close()
        plano[base] = {"estado": "incluiria", "linha": linha}
    return plano


# --------------------------------------------------------------------------- executor


def _atualizar_op(op_id: int, **campos: Any) -> None:
    from database import db

    sets = ", ".join(f"{k} = %s" for k in campos)
    db.execute_query(f"UPDATE tabCatalogoMdbOperacao SET {sets} WHERE ID = %s", (*campos.values(), op_id))


def _estado_item(catalog_id: Optional[int], estado: str) -> None:
    if not catalog_id:
        return
    from database import db

    db.execute_query("UPDATE tabSystemCatalog SET EstadoAccess = %s WHERE ID = %s", (estado, catalog_id))


def _alertar(op: Dict[str, Any], exc: BaseException) -> None:
    logger.error("[CATALOGO MDB] %s/%s não foi ao Access: %s", op["Categoria"], op["Rotulo"], exc)
    try:
        from services.support_message_service import create_system_mdb_alert

        create_system_mdb_alert(
            task_name=f"catálogo {op['Categoria']} '{op['Rotulo']}' → Access",
            exc=exc, cod_status=None, nro=None, ano=None, andamento=None,
        )
    except Exception as notify_exc:
        logger.warning("[CATALOGO MDB] alerta ao administrador falhou: %s", notify_exc)


def processar_operacao(op: Dict[str, Any], caminhos: Optional[Dict[str, str]] = None) -> str:
    """Processa uma operação da fila. Devolve o novo Estado. Nunca propaga exceção."""
    op_id = int(op["ID"])
    pol = politica(op["Categoria"])
    nome = op["Rotulo"]
    if pol is None or not pol.permite_incluir:
        _atualizar_op(op_id, Estado="cancelado", UltimoErro="lista sem gravação no Access")
        return "cancelado"
    try:
        caminhos = caminhos or _caminhos()
    except Exception as exc:
        return _falha(op, exc)

    if op["Estado"] == "simular":
        try:
            plano = simular(caminhos, pol, nome)
            _atualizar_op(op_id, Estado="simulado", EstadoPorMdb=_dump(plano), UltimoErro=None)
            logger.info("[CATALOGO MDB] simulação %s/%s: %s", op["Categoria"], nome,
                        {NOMES_BASES[b]: v["estado"] for b, v in plano.items()})
            return "simulado"
        except Exception as exc:
            return _falha(op, exc)

    if not _mdb_ligado():
        _atualizar_op(op_id, ProximaTentativaEm=datetime.now() + timedelta(minutes=10),
                      UltimoErro="gravação no MDB desligada (MYSQL_ONLY)")
        return "pendente"
    if _circuito_aberto():
        _atualizar_op(op_id, ProximaTentativaEm=datetime.now() + timedelta(minutes=2))
        return "pendente"

    por_base = _json(op.get("EstadoPorMdb"))
    _atualizar_op(op_id, Estado="aplicando")
    try:
        modelo, _ = _ler_modelo(caminhos, pol, nome)
        for base in ORDEM_BASES:
            if por_base.get(base, {}).get("estado") in ("incluido", "ja_existia"):
                continue
            resultado = incluir_na_base(caminhos[base], pol, nome, modelo)
            resultado["em"] = datetime.now().isoformat(timespec="seconds")
            por_base[base] = resultado
            if modelo is None and resultado.get("linha"):
                modelo = resultado["linha"]  # demais bases copiam a primeira linha incluída
            _atualizar_op(op_id, EstadoPorMdb=_dump(por_base))
            logger.info("[CATALOGO MDB] %s/%s em %s: %s", op["Categoria"], nome, NOMES_BASES[base], resultado["estado"])
    except Exception as exc:
        _atualizar_op(op_id, EstadoPorMdb=_dump(por_base))
        return _falha(op, exc)

    _atualizar_op(op_id, Estado="concluido", UltimoErro=None, ProximaTentativaEm=None)
    _estado_item(op.get("CatalogID"), ESTADO_SINCRONIZADO)
    return "concluido"


def _falha(op: Dict[str, Any], exc: BaseException) -> str:
    op_id = int(op["ID"])
    tentativas = int(op.get("Tentativas") or 0) + 1
    tipo = _classificar(exc)
    erro = f"{exc.__class__.__name__}: {exc}"[:2000]
    simulacao = op["Estado"] == "simular"
    if tipo == "esperar":
        alertar = tentativas >= MAX_TENTATIVAS_ANTES_DE_ALERTAR and not op.get("AlertaEnviado")
        _atualizar_op(
            op_id,
            Estado="simular" if simulacao else "pendente",
            Tentativas=tentativas,
            ProximaTentativaEm=datetime.now() + timedelta(seconds=backoff_segundos(tentativas)),
            UltimoErro=erro,
            AlertaEnviado=1 if (alertar or op.get("AlertaEnviado")) else 0,
        )
        logger.warning("[CATALOGO MDB] %s/%s: Access ocupado/inacessível (tentativa %s): %s",
                       op["Categoria"], op["Rotulo"], tentativas, exc)
        if alertar and not simulacao:
            _alertar(op, exc)
        return "simular" if simulacao else "pendente"
    _atualizar_op(op_id, Estado="falhou", Tentativas=tentativas, UltimoErro=erro, ProximaTentativaEm=None)
    if not simulacao:
        _estado_item(op.get("CatalogID"), ESTADO_FALHOU)
        _alertar(op, exc)
    else:
        logger.error("[CATALOGO MDB] simulação %s/%s falhou: %s", op["Categoria"], op["Rotulo"], exc)
    return "falhou"


_proc_lock = threading.Lock()


def processar_pendentes(limite: int = 20) -> int:
    """Processa a fila. Uma instância por vez (lock no processo + GET_LOCK no MySQL — duas
    instâncias da API convivem durante a publicação sem queda). Nunca propaga exceção."""
    if modo() == "desligado":
        return 0
    if not _proc_lock.acquire(blocking=False):
        return 0
    conn = None
    lock_ok = False
    try:
        from database import db

        ensure_schema()
        conn = db.pool.get_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT GET_LOCK(%s, 0) AS ok", (LOCK_NAME,))
            lock_ok = bool((cur.fetchone() or {}).get("ok"))
        if not lock_ok:
            return 0
        # Operação que ficou 'aplicando' (processo caiu no meio) volta para a fila: os passos são
        # idempotentes e o estado por base diz de onde continuar.
        db.execute_query(
            "UPDATE tabCatalogoMdbOperacao SET Estado = 'pendente' "
            "WHERE Estado = 'aplicando' AND AtualizadoEm < NOW() - INTERVAL 10 MINUTE"
        )
        ops = db.execute_query(
            """
            SELECT * FROM tabCatalogoMdbOperacao
            WHERE Estado IN ('pendente', 'simular')
              AND (ProximaTentativaEm IS NULL OR ProximaTentativaEm <= NOW())
            ORDER BY ID LIMIT %s
            """,
            (limite,),
        )
        feitos = 0
        for op in ops or []:
            try:
                processar_operacao(op)
            except Exception as exc:  # defesa extra: nada sobe
                logger.error("[CATALOGO MDB] operação %s: %s", op.get("ID"), exc, exc_info=True)
            feitos += 1
        return feitos
    except Exception as exc:
        logger.error("[CATALOGO MDB] ciclo falhou: %s", exc, exc_info=True)
        return 0
    finally:
        if conn is not None:
            try:
                if lock_ok:
                    with conn.cursor() as cur:
                        cur.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))
            except Exception:
                pass
            try:
                from database import db

                db.pool.return_connection(conn)
            except Exception:
                pass
        _proc_lock.release()


def acordar() -> None:
    """Processa a fila já, em segundo plano (não segura a requisição HTTP)."""
    if modo() == "desligado":
        return
    try:
        threading.Thread(target=processar_pendentes, name="catalogo-mdb-agora", daemon=True).start()
    except Exception as exc:
        logger.warning("[CATALOGO MDB] não foi possível acordar o executor: %s", exc)


# --------------------------------------------------------------------------- agendador

_task = None
_started = False
_start_lock = threading.Lock()


def _is_leader() -> bool:
    try:
        from services.scheduler_leader import is_scheduler_leader

        return is_scheduler_leader()
    except Exception:
        return True


async def _loop() -> None:
    import asyncio

    logger.info("[CATALOGO MDB] agendador iniciado (modo=%s, intervalo=%ss)", modo(), INTERVALO_LOOP_S)
    while True:
        try:
            if modo() != "desligado" and _is_leader():
                await asyncio.to_thread(processar_pendentes)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.error("[CATALOGO MDB] ciclo: %s", exc, exc_info=True)
        await asyncio.sleep(INTERVALO_LOOP_S)


def start_scheduler() -> None:
    global _task, _started
    import asyncio

    with _start_lock:
        if _started:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning("[CATALOGO MDB] sem event loop — agendador não iniciado")
            return
        _task = loop.create_task(_loop())
        _started = True


def resumo_para_admin() -> Dict[str, Any]:
    """Modo atual e contagem da fila (para a tela)."""
    out: Dict[str, Any] = {"modo": modo(), "pendentes": 0, "falhas": 0}
    if out["modo"] == "desligado":
        return out
    try:
        from database import db

        ensure_schema()
        rows = db.execute_query(
            "SELECT Estado, COUNT(*) AS n FROM tabCatalogoMdbOperacao "
            "WHERE Modo = 'ativo' AND Estado IN ('pendente', 'aplicando', 'falhou') GROUP BY Estado"
        )
        for r in rows or []:
            if r["Estado"] == "falhou":
                out["falhas"] += int(r["n"])
            else:
                out["pendentes"] += int(r["n"])
    except Exception as exc:
        logger.warning("[CATALOGO MDB] resumo indisponível: %s", exc)
    return out


__all__ = [
    "ESTADOS_INVISIVEIS",
    "ESTADOS_NO_ACCESS",
    "chave",
    "enfileirar_no_cursor",
    "estado_inicial",
    "ensure_schema",
    "modo",
    "processar_pendentes",
    "reenviar",
    "regras_ativas",
    "schema_ok",
    "start_scheduler",
]
