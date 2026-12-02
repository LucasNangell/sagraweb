"""
Consumidor de ``sync_eventos`` — etapas E3 (sombra) e E5 (ativo) do PLANO_SYNC_ORIENTADO_A_EVENTOS.

Roda como thread dentro do SAGRA-SyncAndamentos, com conexões próprias. Em modo
``sombra`` ele:

  1. lê os eventos pendentes (``status='pendente'``) e agrupa por OS;
  2. lê a OS nos dois lados (andamentos, protocolo e detalhes) e as baselines;
  3. decide em 3 vias (MDB × MySQL × baseline) o que gravaria, campo a campo;
  4. registra a decisão em ``sync_sombra`` (conflitos em ``sync_conflitos``) e marca os
     eventos como ``sombra``;
  5. depois de ``SYNC_EVENTOS_VERIFICAR_APOS`` segundos relê a OS e confere se o estado
     final é o que ele teria produzido (o sync antigo continua gravando);
  6. confere se cada gravação do sync antigo tinha evento (``sync_cobertura``).

Em modo ``sombra`` **nunca grava em tabAndamento, tabProtocolos, tabDetalhesServico nem
no MDB**: só nas tabelas de controle acima e em ``sync_eventos`` (status/nro/ano).

Em modo ``ativo`` (E5), além do registro acima, o consumidor passa a sincronizar a OS
avisada **com as regras do sync atual**, sem reescrevê-las:

* **tabProtocolos/tabDetalhesServico (MDB → MySQL):** as mesmas regras da reconciliação
  estável (``_related_patch_for_record`` + ``_apply_related_candidates`` do serviço):
  política (``sync_policy``), OS excluída (``deleted_os``), ano mínimo, allowlist (inclusive
  os campos Calc*) e colunas só da web protegidas, ``decide_related_column`` (MDB vence,
  NULL guard, NULL só com baseline convergente, adiamento por edição recente da web) e as
  N confirmações estáveis — aqui N leituras seguidas da OS com ~1 s de intervalo, em vez
  de N passadas da tabela inteira. Grava com ``SELECT ... FOR UPDATE`` e conferência do
  valor vivo, atualiza a baseline na mesma transação. MySQL → MDB continua sendo do
  dual-write da web (política ``uni``), como hoje.
* **tabAndamento:** acorda o ciclo principal na hora. Ele continua sendo o único escritor
  de andamentos (exclusões verificadas, tombstones, trava de exclusões, catch-up,
  UltimoStatus, formatação, notificação da web).

E5.1 (sombra **e** ativo): quando a decisão de andamentos não é "nada", o consumidor pede
ao ciclo principal (``pedir_os_alvo``) que sincronize a OS inteira, sem a janela de dias,
só MDB → MySQL, com as exclusões recentes do cliente Access (``exclusoes_do_cliente``).
Quem grava é o ciclo, com as mesmas proteções; o consumidor só aponta a OS.

O ciclo antigo e a reconciliação de 5 s seguem rodando como rede de segurança: depois da
gravação do consumidor eles encontram os dois lados iguais e não fazem nada.
Qualquer erro fica no log e na própria fila (retentativa com espera crescente): nada sobe
para o ciclo principal do sync e nada aparece para o usuário.

``SYNC_EVENTOS_MODO``: ``desligado`` (padrão) | ``sombra`` | ``ativo``.
"""
from __future__ import annotations

import collections
import hashlib
import json
import logging
import os
import re
import socket
import threading
import time
import traceback
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

VERSAO = "1.152.0"
MODOS = ("desligado", "sombra", "ativo")
LOCK_NOME = "sagra_sync_consumidor"
AUSENTE = "-"  # valor esperado para "linha não deve existir"

_CODSTATUS_RE = re.compile(r"^(\d{5,8})(\d{4})-\d{1,4}$")
_NRO_ANO_RE = re.compile(r"^(\d{1,6})/(\d{4})$")
_ESPERAS_ERRO = (5, 30, 120, 600)

# Ações que o sync antigo grava × ações aceitas como "mesma decisão" do consumidor.
_ACOES_EQUIVALENTES = {
    "ins_m2y": {"inserir_mysql"},
    "upd_m2y": {"mdb_para_mysql", "conflito"},
    "del_y": {"excluir_mysql"},
    "ins_y2m": {"inserir_mdb"},
    "upd_y2m": {"mysql_para_mdb"},
    "del_m": {"excluir_mdb"},
    "rel_ins": {"inserir_mysql"},
    "rel_upd": {"mdb_para_mysql", "conflito"},
}
_ACOES_SEM_VERIFICACAO = {"nada", "bloqueado", "nulo_protegido"}
_PRIORIDADE_RESULTADO = ("diferente", "nao_convergiu", "substituido", "igual")


def _env_float(nome: str, padrao: float) -> float:
    try:
        bruto = (os.getenv(nome) or "").strip()
        return float(bruto) if bruto else padrao
    except ValueError:
        return padrao


def _env_int(nome: str, padrao: int) -> int:
    try:
        bruto = (os.getenv(nome) or "").strip()
        return int(bruto) if bruto else padrao
    except ValueError:
        return padrao


def modo_configurado() -> str:
    bruto = (os.getenv("SYNC_EVENTOS_MODO") or "desligado").strip().lower()
    return bruto if bruto in MODOS else "desligado"


# ---------------------------------------------------------------------------
# Funções puras (testadas sem banco)
# ---------------------------------------------------------------------------

def os_da_chave(tabela: str, chave: str) -> Optional[Tuple[int, int]]:
    """(nro, ano) a partir da chave do evento: CodStatus (NNNNNAAAA-SS) ou "Nro/Ano"."""
    texto = (chave or "").strip()
    m = _NRO_ANO_RE.match(texto)
    if m:
        return int(m.group(1)), int(m.group(2))
    if (tabela or "").lower() == "tabandamento":
        m = _CODSTATUS_RE.match(texto)
        if m:
            return int(m.group(1)), int(m.group(2))
    return None


def banco_do_nro(nro: int) -> str:
    return "OS_Atual" if int(nro) < 5000 else "Papelaria"


def resumo_valor(valor: Optional[str], limite: int = 120) -> Optional[str]:
    if valor is None:
        return None
    texto = str(valor)
    return texto if len(texto) <= limite else texto[: limite - 1] + "…"


def hash_valor(valor: Optional[str]) -> str:
    if valor is None:
        return AUSENTE
    return hashlib.sha1(str(valor).encode("utf-8")).hexdigest()[:16]


def decidir_andamento(
    h_mdb: Optional[str],
    h_mysql: Optional[str],
    h_base: Optional[str],
    *,
    tombstone: bool = False,
    evento_d: bool = False,
    os_excluida: bool = False,
) -> Tuple[str, str, Optional[str]]:
    """Decisão em 3 vias de um andamento: (ação, motivo, hash esperado ao final).

    ``None`` em ``h_mdb``/``h_mysql`` = linha ausente naquele lado. O hash esperado é
    ``AUSENTE`` quando a decisão é excluir.
    """
    if h_mdb is None and h_mysql is None:
        return "nada", "inexistente", None
    if h_mdb is not None and h_mdb == h_mysql:
        return "nada", "igual", h_mdb
    if os_excluida:
        return "bloqueado", "os_excluida", None
    if h_mdb is not None and h_mysql is not None:
        if not h_base:
            return "mdb_para_mysql", "sem_baseline", h_mdb
        mdb_mudou = h_mdb != h_base
        mysql_mudou = h_mysql != h_base
        if mdb_mudou and not mysql_mudou:
            return "mdb_para_mysql", "so_mdb", h_mdb
        if mysql_mudou and not mdb_mudou:
            return "mysql_para_mdb", "so_mysql", h_mysql
        return "conflito", "mdb_vence", h_mdb
    if h_mysql is None:
        if tombstone:
            return "excluir_mdb", "tombstone", AUSENTE
        if h_base:
            return "excluir_mdb", "excluido_no_mysql", AUSENTE
        return "inserir_mysql", "novo_no_mdb", h_mdb
    if evento_d:
        return "excluir_mysql", "evento_d", AUSENTE
    if tombstone:
        return "excluir_mysql", "tombstone", AUSENTE
    if h_base:
        return "excluir_mysql", "excluido_no_mdb", AUSENTE
    return "inserir_mdb", "novo_no_mysql", h_mysql


def exclusoes_do_cliente(eventos: Iterable[Dict[str, Any]]) -> Tuple[Set[str], Set[str]]:
    """Por CodStatus, em ordem de id: (excluidos, apagaveis) — ver ``_pedir_os_alvo``.

    Uma exclusão do cliente Access só conta se nenhum evento de outra origem (web, trigger
    do MySQL, varredura) vier depois dela. ``apagaveis`` exige também que a exclusão seja o
    último evento da chave (o Access não recriou o andamento depois).
    """
    vistos: Dict[int, Dict[str, Any]] = {}
    sem_id: List[Dict[str, Any]] = []
    for ev in eventos:
        try:
            vistos[int(ev["id"])] = ev
        except (KeyError, TypeError, ValueError):
            sem_id.append(ev)
    estado: Dict[str, Tuple[bool, str]] = {}
    for ev in [vistos[i] for i in sorted(vistos)] + sem_id:
        chave = str(ev.get("chave") or "").strip()
        if not chave:
            continue
        operacao = str(ev.get("operacao") or "").upper()
        if str(ev.get("origem") or "cliente_mdb") != "cliente_mdb":
            estado[chave] = (False, operacao)
        elif operacao == "D":
            estado[chave] = (True, "D")
        else:
            excluido, _ = estado.get(chave, (False, ""))
            estado[chave] = (excluido, operacao)
    excluidos = {c for c, (exc, _) in estado.items() if exc}
    apagaveis = {c for c, (exc, op) in estado.items() if exc and op == "D"}
    return excluidos, apagaveis


def decidir_campo(
    v_mdb: str, v_mysql: str, v_base: Optional[str]
) -> Tuple[str, str, Optional[str]]:
    """Decisão em 3 vias de uma coluna de Protocolos/Detalhes (valores normalizados, '' = vazio)."""
    if v_mdb == v_mysql:
        return "nada", "igual", v_mdb
    if v_base is None:
        if v_mdb and not v_mysql:
            return "mdb_para_mysql", "sem_baseline", v_mdb
        if v_mysql and not v_mdb:
            return "nulo_protegido", "sem_baseline", None
        return "conflito", "sem_baseline", v_mdb
    if v_mdb == v_base:
        return "mysql_para_mdb", "so_mysql", v_mysql
    if v_mysql == v_base:
        return "mdb_para_mysql", ("nulo_confirmar" if not v_mdb else "so_mdb"), v_mdb
    return "conflito", "mdb_vence", v_mdb


def classificar_verificacao(
    decisoes: Sequence[Dict[str, Any]],
    atual_mdb: Dict[Tuple[str, str], str],
    atual_mysql: Dict[Tuple[str, str], str],
    *,
    houve_evento_depois: bool,
) -> Tuple[str, Dict[str, int], List[Dict[str, Any]]]:
    """Compara o esperado de cada decisão com o estado relido.

    ``atual_*`` mapeia (tipo+chave, campo) para o hash atual (``AUSENTE`` = linha ausente).
    Retorna (resultado geral, contagem por resultado, itens que não bateram).
    """
    contagem: Dict[str, int] = collections.Counter()
    diferencas: List[Dict[str, Any]] = []
    for dec in decisoes:
        esperado = dec.get("e")
        if dec.get("a") in _ACOES_SEM_VERIFICACAO or esperado is None:
            continue
        alvo = (f"{dec.get('t')}:{dec.get('k')}", dec.get("c") or "")
        h_mdb = atual_mdb.get(alvo, AUSENTE)
        h_mysql = atual_mysql.get(alvo, AUSENTE)
        if h_mdb == h_mysql == esperado:
            res = "igual"
        elif h_mdb == h_mysql:
            res = "substituido" if houve_evento_depois else "diferente"
        else:
            res = "nao_convergiu"
        contagem[res] += 1
        if res != "igual":
            diferencas.append(
                {
                    "t": dec.get("t"),
                    "k": dec.get("k"),
                    "c": dec.get("c"),
                    "a": dec.get("a"),
                    "r": res,
                    "fj": dec.get("fj"),
                }
            )
    if not contagem:
        return "sem_acao", {}, []
    for res in _PRIORIDADE_RESULTADO:
        if contagem.get(res):
            return res, dict(contagem), diferencas
    return "sem_acao", dict(contagem), diferencas


def concordancia(acao_sync: str, acoes_sombra: Iterable[str]) -> Optional[int]:
    """1 = o consumidor teria feito o mesmo; 0 = não; None = sem decisão para comparar."""
    aceitas = _ACOES_EQUIVALENTES.get(acao_sync)
    lista = [a for a in acoes_sombra if a]
    if not aceitas or not lista:
        return None
    return 1 if all(a in aceitas for a in lista) else 0


# ---------------------------------------------------------------------------
# Schema (idempotente; espelho de deploy/sql/sync_eventos_e3_sombra.sql)
# ---------------------------------------------------------------------------

_DDL_TABELAS = (
    """
    CREATE TABLE IF NOT EXISTS sync_sombra (
        id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
        criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        banco VARCHAR(12) NOT NULL,
        nro INT NOT NULL,
        ano SMALLINT NOT NULL,
        eventos VARCHAR(255) NOT NULL,
        evento_max_id BIGINT NOT NULL,
        n_eventos INT NOT NULL,
        n_acoes INT NOT NULL,
        acoes VARCHAR(255) NULL,
        decisoes LONGTEXT NULL,
        duracao_ms INT NOT NULL DEFAULT 0,
        verificar_em DATETIME(6) NULL,
        verificado_em DATETIME(6) NULL,
        resultado ENUM('pendente','sem_acao','igual','substituido','diferente','nao_convergiu','erro')
            NOT NULL DEFAULT 'pendente',
        detalhe LONGTEXT NULL,
        KEY idx_sync_sombra_verificar (resultado, verificar_em),
        KEY idx_sync_sombra_os (nro, ano, id),
        KEY idx_sync_sombra_criado (criado_em)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_conflitos (
        id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
        criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        modo VARCHAR(10) NOT NULL,
        banco VARCHAR(12) NULL,
        nro INT NULL,
        ano SMALLINT NULL,
        tabela VARCHAR(40) NOT NULL,
        chave VARCHAR(40) NOT NULL,
        campo VARCHAR(64) NULL,
        valor_mdb TEXT NULL,
        valor_mysql TEXT NULL,
        valor_baseline TEXT NULL,
        regra VARCHAR(40) NOT NULL,
        vencedor VARCHAR(10) NOT NULL,
        evento_id BIGINT NULL,
        sombra_id BIGINT NULL,
        KEY idx_sync_conflitos_os (nro, ano),
        KEY idx_sync_conflitos_criado (criado_em)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_consumidor_estado (
        instancia VARCHAR(80) NOT NULL PRIMARY KEY,
        modo VARCHAR(10) NOT NULL,
        versao VARCHAR(20) NOT NULL,
        iniciado_em DATETIME(6) NOT NULL,
        heartbeat DATETIME(6) NOT NULL,
        ultimo_id BIGINT NULL,
        pendentes INT NOT NULL DEFAULT 0,
        idade_pendente_s INT NOT NULL DEFAULT 0,
        em_erro INT NOT NULL DEFAULT 0,
        os_processadas BIGINT NOT NULL DEFAULT 0,
        eventos_processados BIGINT NOT NULL DEFAULT 0,
        verificacoes BIGINT NOT NULL DEFAULT 0,
        divergencias BIGINT NOT NULL DEFAULT 0,
        cobertura_sem_evento BIGINT NOT NULL DEFAULT 0,
        erros BIGINT NOT NULL DEFAULT 0,
        ultimo_erro VARCHAR(255) NULL,
        ultimo_erro_em DATETIME(6) NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    """
    CREATE TABLE IF NOT EXISTS sync_cobertura (
        id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
        gravado_em DATETIME(6) NOT NULL,
        conferido_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
        tabela VARCHAR(40) NOT NULL,
        acao VARCHAR(20) NOT NULL,
        sentido VARCHAR(16) NOT NULL,
        chave VARCHAR(40) NOT NULL,
        campos VARCHAR(500) NULL,
        nro INT NOT NULL,
        ano SMALLINT NOT NULL,
        banco VARCHAR(12) NULL,
        resultado ENUM('com_evento','sem_evento','web') NOT NULL,
        evento_id BIGINT NULL,
        sombra_id BIGINT NULL,
        sombra_acao VARCHAR(60) NULL,
        concorda TINYINT NULL,
        KEY idx_sync_cobertura_gravado (gravado_em),
        KEY idx_sync_cobertura_resultado (resultado, gravado_em),
        KEY idx_sync_cobertura_os (nro, ano)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
)

_ENUM_ORIGEM = "enum('cliente_mdb','mysql_trigger','web','varredura')"
_ENUM_STATUS = "enum('pendente','processado','ignorado','erro','sombra')"


def garantir_schema(cur) -> List[str]:
    """Aplica o que faltar de 3.1 do plano. Retorna o que foi feito. Cursor sem dictionary."""
    feito: List[str] = []
    cur.execute(
        "SELECT COUNT(*) FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sync_eventos'"
    )
    if not int((cur.fetchone() or [0])[0] or 0):
        raise RuntimeError("sync_eventos não existe (deploy/sql/create_sync_eventos.sql)")
    cur.execute("SET SESSION lock_wait_timeout = 5")

    cur.execute(
        "SELECT COLUMN_NAME, COLUMN_TYPE FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sync_eventos'"
    )
    colunas = {str(r[0]).lower(): str(r[1]).lower().replace(" ", "") for r in cur.fetchall()}
    alteracoes: List[str] = []
    if colunas.get("origem") != _ENUM_ORIGEM:
        alteracoes.append(
            "MODIFY COLUMN origem ENUM('cliente_mdb','mysql_trigger','web','varredura') "
            "NOT NULL DEFAULT 'cliente_mdb'"
        )
    if colunas.get("status") != _ENUM_STATUS:
        alteracoes.append(
            "MODIFY COLUMN status ENUM('pendente','processado','ignorado','erro','sombra') "
            "NOT NULL DEFAULT 'pendente'"
        )
    if "nro" not in colunas:
        alteracoes.append("ADD COLUMN nro INT NULL AFTER chave_anterior")
    if "ano" not in colunas:
        alteracoes.append("ADD COLUMN ano SMALLINT NULL AFTER nro")
    if "proxima_tentativa" not in colunas:
        alteracoes.append("ADD COLUMN proxima_tentativa DATETIME(6) NULL AFTER tentativas")
    if alteracoes:
        cur.execute("ALTER TABLE sync_eventos " + ", ".join(alteracoes))
        feito.extend(alteracoes)

    cur.execute(
        "SELECT COUNT(*) FROM information_schema.STATISTICS WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = 'sync_eventos' AND INDEX_NAME = 'idx_sync_eventos_os'"
    )
    if not int((cur.fetchone() or [0])[0] or 0):
        cur.execute("ALTER TABLE sync_eventos ADD INDEX idx_sync_eventos_os (nro, ano, id)")
        feito.append("ADD INDEX idx_sync_eventos_os")

    for ddl in _DDL_TABELAS:
        cur.execute(ddl)
    return feito


# ---------------------------------------------------------------------------
# Consumidor
# ---------------------------------------------------------------------------

_SPECS = {
    "P": {
        "tabela": "tabProtocolos",
        "pk": ("NroProtocolo", "AnoProtocolo"),
    },
    "D": {
        "tabela": "tabDetalhesServico",
        "pk": ("NroProtocoloLinkDet", "AnoProtocoloLinkDet"),
    },
}
_COLS_ANDAMENTO = (
    "CodStatus, NroProtocoloLink, AnoProtocoloLink, SituacaoLink, SetorLink, Data, "
    "UltimoStatus, Observaçao, Ponto"
)


class ConsumidorEventos:
    """Consumidor em modo sombra. ``regras`` é o ResilientSynchronizer (só funções puras).

    ``abrir_mysql()`` devolve uma conexão mysql.connector nova (autocommit ligado);
    ``abrir_mdb(banco)`` devolve uma conexão pyodbc nova para 'OS_Atual' ou 'Papelaria'.
    """

    def __init__(
        self,
        regras: Any,
        abrir_mysql: Callable[[], Any],
        abrir_mdb: Callable[[str], Any],
        log: logging.Logger,
        *,
        modo: Optional[str] = None,
        gravar: bool = True,
        escritas_sync: Optional[collections.deque] = None,
        allowlists: Optional[Dict[str, Set[str]]] = None,
        decisao_antiga: Optional[Callable[..., str]] = None,
        portao: Any = None,
        specs_relacionadas: Sequence[Dict[str, Any]] = (),
        ano_minimo: int = 2024,
    ):
        self.regras = regras
        self._abrir_mysql = abrir_mysql
        self._abrir_mdb = abrir_mdb
        self.log = log
        modo = modo or modo_configurado()
        if modo == "ativo" and (portao is None or not specs_relacionadas):
            log.warning("[EVENTOS] modo ativo sem as regras do serviço: rodando em sombra")
            modo = "sombra"
        self.modo = modo
        self.ativo = modo == "ativo"
        self.portao = portao  # StableRelatedMismatchGate próprio (N confirmações)
        self.specs_relacionadas = list(specs_relacionadas)
        self.ano_minimo = int(ano_minimo)
        self.rotulo = "ATIVO" if self.ativo else "SOMBRA"
        self.gravar = gravar
        self.escritas_sync = escritas_sync
        self.allowlists = allowlists or {}
        self.decisao_antiga = decisao_antiga

        self.intervalo = max(0.2, _env_float("SYNC_EVENTOS_INTERVALO", 1.0))
        self.intervalo_fila = max(0.05, _env_float("SYNC_EVENTOS_INTERVALO_FILA", 0.2))
        self.lote = max(1, _env_int("SYNC_EVENTOS_LOTE", 200))
        # A reconciliação antiga de Protocolos/Detalhes só grava depois de o valor ficar
        # estável no MDB: numa OS sendo digitada isso leva minutos.
        # No ativo a gravação é do consumidor (segundos); a verificação só confirma.
        self.verificar_apos = max(
            10.0, _env_float("SYNC_EVENTOS_VERIFICAR_APOS", 60.0 if self.ativo else 600.0)
        )
        # O driver Access (Jet) guarda páginas lidas por ~5s em cada conexão aberta: a gravação
        # de outro processo só aparece depois disso (medido; PageTimeout é ignorado). Um evento
        # lido logo que chega veria o valor antigo, então só é processado com esta idade.
        self.atraso_leitura_s = max(0.0, _env_float("SYNC_EVENTOS_ATRASO_LEITURA_S", 6.0))
        # Intervalo entre as leituras de confirmação de Protocolos/Detalhes (modo ativo).
        self.confirmar_s = max(0.2, _env_float("SYNC_EVENTOS_CONFIRMAR_S", 1.0))
        # Edição recente da web adia a coluna (regra atual): tenta de novo depois disso.
        self.adiar_web_s = max(5.0, _env_float("SYNC_EVENTOS_ADIAR_WEB_S", 30.0))
        # Evento adiado por mais que isso é encerrado; a reconciliação antiga assume.
        self.adiar_max_s = max(60.0, _env_float("SYNC_EVENTOS_ADIAR_MAX_S", 900.0))
        self.max_tentativas = max(1, _env_int("SYNC_EVENTOS_MAX_TENTATIVAS", 8))
        self.retencao_dias = max(1, _env_int("SYNC_EVENTOS_RETENCAO_DIAS", 30))
        self.janela_cobertura = max(30, _env_int("SYNC_EVENTOS_JANELA_COBERTURA", 600))
        self.reciclar_s = max(60.0, _env_float("SYNC_CONN_RECYCLE_SECONDS", 900.0))
        dias = getattr(getattr(regras, "config", None), "dias_monitoramento", 15) or 15
        self.dias_janela_sync = int(dias)

        self.instancia = f"{socket.gethostname()}:{os.getpid()}"[:80]
        self._mysql = None
        self._mysql_desde = 0.0
        self._tem_lock = False
        self._mdb: Dict[str, Any] = {}
        self._mdb_desde: Dict[str, float] = {}
        self._mdb_uso: Dict[str, float] = {}
        self._schema_ok = False
        self._schema_retry_mono = 0.0
        self._estado_mono = 0.0
        self._poda_mono = 0.0
        self._iniciado_em = datetime.now()
        self._stats = collections.Counter()
        self._ultimo_id: Optional[int] = None
        self._ultimo_erro: Optional[str] = None
        self._ultimo_erro_em: Optional[datetime] = None
        self._lock_aviso_mono = 0.0
        self._colunas_e3: Optional[bool] = None
        self._politicas: Optional[Dict[str, Dict[str, Any]]] = None
        self._politicas_mono = 0.0

    # -- conexões ---------------------------------------------------------
    def _fechar(self, conn) -> None:
        try:
            if conn is not None:
                conn.close()
        except Exception:
            pass

    def _fechar_mysql(self) -> None:
        self._fechar(self._mysql)
        self._mysql = None
        self._tem_lock = False

    def _fechar_mdb(self, banco: Optional[str] = None) -> None:
        for nome in [banco] if banco else list(self._mdb):
            self._fechar(self._mdb.pop(nome, None))
            self._mdb_desde.pop(nome, None)

    def fechar_tudo(self) -> None:
        self._fechar_mdb()
        self._fechar_mysql()

    def _cursor(self, dicionario: bool = False):
        if self._mysql is None:
            self._mysql = self._abrir_mysql()
            self._mysql_desde = time.monotonic()
            self._tem_lock = False
        return self._mysql.cursor(buffered=True, dictionary=dicionario)

    def _mdb_conn(self, banco: str):
        agora = time.monotonic()
        conn = self._mdb.get(banco)
        if conn is not None and agora - self._mdb_desde.get(banco, agora) > self.reciclar_s:
            self._fechar_mdb(banco)
            conn = None
        if conn is None:
            conn = self._abrir_mdb(banco)
            self._mdb[banco] = conn
            self._mdb_desde[banco] = agora
        self._mdb_uso[banco] = agora
        return conn

    def _fechar_mdb_ociosos(self) -> None:
        agora = time.monotonic()
        for banco in list(self._mdb):
            if agora - self._mdb_uso.get(banco, agora) > 300:
                self._fechar_mdb(banco)

    def _garantir_lock(self) -> bool:
        if self._tem_lock and self._mysql is not None:
            return True
        cur = self._cursor()
        try:
            cur.execute("SELECT GET_LOCK(%s, 0)", (LOCK_NOME,))
            row = cur.fetchone()
            self._tem_lock = bool(row and row[0] == 1)
        finally:
            cur.close()
        if not self._tem_lock and time.monotonic() - self._lock_aviso_mono > 600:
            self._lock_aviso_mono = time.monotonic()
            self.log.warning("[EVENTOS] outra instância do consumidor está ativa (GET_LOCK); aguardando")
        return self._tem_lock

    # -- laço -------------------------------------------------------------
    def executar(self, parar: Callable[[], bool]) -> None:
        self.log.info(
            "[EVENTOS] consumidor iniciado: modo=%s versao=%s intervalo=%.1fs atraso_leitura=%.1fs "
            "verificar_apos=%.0fs",
            self.modo, VERSAO, self.intervalo, self.atraso_leitura_s, self.verificar_apos,
        )
        espera_erro = 0.0
        while not parar():
            try:
                espera = self.passo()
                espera_erro = 0.0
            except Exception as exc:
                espera_erro = 5.0 if espera_erro <= 0 else min(espera_erro * 2, 120.0)
                espera = espera_erro
                self._registrar_erro("laço", exc)
                self.fechar_tudo()
            fim = time.monotonic() + espera
            while not parar() and time.monotonic() < fim:
                time.sleep(min(0.1, max(0.0, fim - time.monotonic())))
        self.fechar_tudo()
        self.log.info("[EVENTOS] consumidor encerrado")

    def _registrar_erro(self, onde: str, exc: BaseException) -> None:
        self._stats["erros"] += 1
        self._ultimo_erro = f"{onde}: {exc}"[:255]
        self._ultimo_erro_em = datetime.now()
        self.log.warning("[EVENTOS] erro em %s: %s", onde, exc)
        self.log.debug(traceback.format_exc())

    def passo(self) -> float:
        """Uma passada. Devolve quantos segundos esperar até a próxima."""
        if self._mysql is not None and time.monotonic() - self._mysql_desde > self.reciclar_s:
            self._fechar_mysql()
        if not self._schema_ok:
            if time.monotonic() < self._schema_retry_mono:
                return 30.0
            cur = self._cursor()
            try:
                feito = garantir_schema(cur) if self.gravar else []
                self._schema_ok = True
                if self.gravar:
                    self._colunas_e3 = True
                if feito:
                    self.log.info("[EVENTOS] schema ajustado: %s", "; ".join(feito))
            except Exception as exc:
                self._schema_retry_mono = time.monotonic() + 300
                self._registrar_erro("schema", exc)
                return 30.0
            finally:
                cur.close()
        if self.gravar and not self._garantir_lock():
            return 30.0

        eventos = self.buscar_pendentes()
        if eventos:
            for chave_os, grupo in self.agrupar(eventos):
                self.processar_os(chave_os, grupo)
        if self.gravar:
            self.verificar_vencidas()
            self.conferir_cobertura()
            self._talvez_estado()
            self._talvez_podar()
        self._fechar_mdb_ociosos()
        return self.intervalo_fila if len(eventos) >= self.lote else self.intervalo

    # -- eventos ----------------------------------------------------------
    def _tem_colunas_e3(self) -> bool:
        if self._colunas_e3 is None:
            cur = self._cursor()
            try:
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'sync_eventos' AND COLUMN_NAME = 'proxima_tentativa'"
                )
                self._colunas_e3 = bool(int((cur.fetchone() or [0])[0] or 0))
            finally:
                cur.close()
        return bool(self._colunas_e3)

    def buscar_pendentes(self) -> List[Dict[str, Any]]:
        e3 = self._tem_colunas_e3()
        espera = "AND (proxima_tentativa IS NULL OR proxima_tentativa <= NOW(6))" if e3 else ""
        extras = ", nro, ano" if e3 else ""
        parametros: List[Any] = []
        if self.atraso_leitura_s > 0:
            espera += " AND recebido_em <= NOW(6) - INTERVAL %s MICROSECOND"
            parametros.append(int(self.atraso_leitura_s * 1_000_000))
        parametros.append(self.lote)
        cur = self._cursor(dicionario=True)
        try:
            cur.execute(
                f"""
                SELECT id, origem, banco, tabela, operacao, chave, chave_anterior, recebido_em,
                       tentativas{extras}
                FROM sync_eventos
                WHERE status = 'pendente' {espera}
                ORDER BY id
                LIMIT %s
                """,
                tuple(parametros),
            )
            return list(cur.fetchall() or [])
        finally:
            cur.close()

    def agrupar(
        self, eventos: Sequence[Dict[str, Any]]
    ) -> List[Tuple[Optional[Tuple[int, int]], List[Dict[str, Any]]]]:
        """Agrupa por OS na ordem do primeiro evento. Chave sem OS vai em grupo próprio (None)."""
        grupos: "collections.OrderedDict[Any, List[Dict[str, Any]]]" = collections.OrderedDict()
        for ev in eventos:
            chave_os = self._os_do_evento(ev)
            grupos.setdefault(chave_os if chave_os else ("sem_os", ev["id"]), []).append(ev)
        saida = []
        for chave, grupo in grupos.items():
            saida.append((None if chave[0] == "sem_os" else chave, grupo))
        return saida

    def _os_do_evento(self, ev: Dict[str, Any]) -> Optional[Tuple[int, int]]:
        # Trigger do MySQL já grava a OS do evento (inclusive a antiga, quando o andamento muda de OS)
        if ev.get("nro") is not None and ev.get("ano") is not None:
            try:
                return int(ev["nro"]), int(ev["ano"])
            except (TypeError, ValueError):
                pass
        tabela = str(ev.get("tabela") or "")
        chave = str(ev.get("chave") or "")
        if tabela.lower() == "tabandamento" and str(ev.get("operacao") or "") != "O":
            achado = self._os_do_codstatus(chave, str(ev.get("banco") or ""))
            if achado:
                return achado
        return os_da_chave(tabela, chave)

    def _os_do_codstatus(self, codstatus: str, banco: str) -> Optional[Tuple[int, int]]:
        """OS real do andamento (MySQL pela PK); se ainda não existe lá, a chave decide."""
        if not codstatus:
            return None
        cur = self._cursor()
        try:
            cur.execute(
                "SELECT NroProtocoloLink, AnoProtocoloLink FROM tabandamento WHERE CodStatus = %s",
                (codstatus,),
            )
            row = cur.fetchone()
        finally:
            cur.close()
        if row and row[0] is not None and row[1] is not None:
            return int(row[0]), int(row[1])
        return None

    def processar_os(
        self, chave_os: Optional[Tuple[int, int]], eventos: List[Dict[str, Any]]
    ) -> None:
        ids = [int(e["id"]) for e in eventos]
        if chave_os is None:
            self._marcar(ids, None, None, erro="chave sem OS")
            return
        nro, ano = chave_os
        # Mesmo corte do sync antigo (get_mdb_by_nro): o MDB é escolhido pelo número.
        banco = banco_do_nro(nro)
        inicio = time.monotonic()
        aplicacao: Optional[Dict[str, Any]] = None
        try:
            estado = self.ler_os(nro, ano, banco)
            decisoes, conflitos = self.decidir_estado(estado, nro, ano, eventos)
            if self.gravar:
                self._pedir_os_alvo(estado, nro, ano, eventos, decisoes)
            if self.ativo and self.gravar:
                aplicacao = self.aplicar(estado, nro, ano, banco, decisoes)
        except Exception as exc:
            self._reagendar(eventos, exc)
            if _erro_de_conexao_mdb(exc):
                self._fechar_mdb(banco)
            return
        if aplicacao and aplicacao.get("adiar"):
            if self._idade_s(eventos) < self.adiar_max_s:
                self._adiar(ids, float(aplicacao["adiar"]))
                return
            self.log.warning(
                "[EVENTOS][ATIVO] OS %s/%s: adiada por mais de %.0fs (%s); a reconciliação "
                "antiga assume", nro, ano, self.adiar_max_s, aplicacao.get("motivo") or "-",
            )
        duracao_ms = int((time.monotonic() - inicio) * 1000)
        acoes = collections.Counter(
            d["a"] for d in decisoes if d.get("a") not in ("nada",)
        )
        if acoes:
            self.log.info(
                "[EVENTOS][%s] OS %s/%s (%s) eventos=%s %s: %s",
                self.rotulo, nro, ano, banco, len(ids),
                "decidiu" if self.ativo else "faria",
                ", ".join(f"{k}={v}" for k, v in sorted(acoes.items())),
            )
        self._stats["os_processadas"] += 1
        self._stats["eventos_processados"] += len(ids)
        self._ultimo_id = max(ids + [self._ultimo_id or 0])
        if not self.gravar:
            self._imprimir_decisao(nro, ano, banco, eventos, decisoes, conflitos)
            return
        acionaveis = [d for d in decisoes if d.get("a") != "nada"]
        cur = self._cursor()
        try:
            cur.execute(
                """
                INSERT INTO sync_sombra
                    (banco, nro, ano, eventos, evento_max_id, n_eventos, n_acoes, acoes,
                     decisoes, duracao_ms, verificar_em, resultado)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        NOW(6) + INTERVAL %s SECOND, %s)
                """,
                (
                    banco, nro, ano,
                    _ids_texto(ids), max(ids), len(ids), sum(acoes.values()),
                    (", ".join(f"{k}={v}" for k, v in sorted(acoes.items())) or None),
                    json.dumps(acionaveis, ensure_ascii=False, separators=(",", ":")),
                    duracao_ms, int(self.verificar_apos),
                    "pendente" if _tem_verificavel(acionaveis) else "sem_acao",
                ),
            )
            sombra_id = cur.lastrowid
            for c in conflitos:
                cur.execute(
                    """
                    INSERT INTO sync_conflitos
                        (modo, banco, nro, ano, tabela, chave, campo, valor_mdb, valor_mysql,
                         valor_baseline, regra, vencedor, evento_id, sombra_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'mdb', %s, %s)
                    """,
                    (
                        self.modo, banco, nro, ano, c["tabela"], c["chave"], c.get("campo"),
                        c.get("mdb"), c.get("mysql"), c.get("base"), c["regra"],
                        max(ids), sombra_id,
                    ),
                )
        finally:
            cur.close()
        if not self.ativo:
            status = "sombra"
        elif acionaveis or (aplicacao or {}).get("gravados"):
            status = "processado"
        else:
            status = "ignorado"
        self._marcar(ids, nro, ano, status=status)

    def _marcar(
        self, ids: List[int], nro: Optional[int], ano: Optional[int], erro: Optional[str] = None,
        status: Optional[str] = None,
    ) -> None:
        if not self.gravar or not ids:
            return
        status = status or ("sombra" if not self.ativo else "ignorado")
        if status not in ("sombra", "processado", "ignorado"):
            status = "sombra"
        cur = self._cursor()
        try:
            marcadores = ", ".join(["%s"] * len(ids))
            cur.execute(
                f"""
                UPDATE sync_eventos
                SET status = '{status}', processado_em = NOW(6), nro = %s, ano = %s,
                    proxima_tentativa = NULL, erro = %s
                WHERE id IN ({marcadores}) AND status = 'pendente'
                """,
                [nro, ano, erro] + ids,
            )
        finally:
            cur.close()

    def _adiar(self, ids: List[int], segundos: float) -> None:
        """Mantém os eventos pendentes para nova leitura em ``segundos`` (não conta tentativa)."""
        if not self.gravar or not ids:
            return
        cur = self._cursor()
        try:
            marcadores = ", ".join(["%s"] * len(ids))
            cur.execute(
                f"""
                UPDATE sync_eventos
                SET proxima_tentativa = NOW(6) + INTERVAL %s MICROSECOND
                WHERE id IN ({marcadores}) AND status = 'pendente'
                """,
                [int(max(0.05, segundos) * 1_000_000)] + ids,
            )
        finally:
            cur.close()

    @staticmethod
    def _idade_s(eventos: Sequence[Dict[str, Any]]) -> float:
        datas = [e.get("recebido_em") for e in eventos if isinstance(e.get("recebido_em"), datetime)]
        if not datas:
            return 0.0
        return max(0.0, (datetime.now() - min(datas)).total_seconds())

    # -- modo ativo (E5) --------------------------------------------------
    def aplicar(
        self, estado: Dict[str, Any], nro: int, ano: int, banco: str,
        decisoes: Sequence[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Sincroniza a OS com as regras do sync atual. Erro propaga (o evento é reagendado)."""
        resultado: Dict[str, Any] = {"adiar": 0.0, "motivo": None, "gravados": []}
        if any(d.get("t") == "A" and d.get("a") != "nada" for d in decisoes):
            self._acordar_ciclo()
        self._aplicar_relacionadas(estado, nro, ano, banco, resultado)
        return resultado

    def _pedir_os_alvo(
        self, estado: Dict[str, Any], nro: int, ano: int, eventos: Sequence[Dict[str, Any]],
        decisoes: Sequence[Dict[str, Any]],
    ) -> None:
        """E5.1 (sombra e ativo): o ciclo principal sincroniza a OS inteira, sem a janela.

        O ciclo continua o único escritor de tabAndamento; aqui só se avisa qual OS olhar e,
        por CodStatus, o que a fila de eventos das últimas 72 h diz (a exclusão pode ter vindo
        num lote anterior ao do reaproveitamento da chave):

        * ``excluidos``: houve exclusão por um cliente Access e nenhum evento da web/MySQL
          depois dela — se a chave voltou no MDB, a linha do MySQL é a antiga (MDB vence);
        * ``apagaveis``: além disso, o último evento da chave é essa exclusão — só esses
          podem ser apagados do MySQL (e o ciclo ainda confere no MDB antes).

        Nunca propaga erro.
        """
        pedir = getattr(self.regras, "pedir_os_alvo", None)
        if not callable(pedir):
            return
        if not any(d.get("t") == "A" and d.get("a") != "nada" for d in decisoes):
            return
        try:
            codigos = sorted(
                set((estado.get("mdb") or {}).get("A") or {})
                | set((estado.get("mysql") or {}).get("A") or {})
            )
            linhas: List[Dict[str, Any]] = [
                e for e in eventos if str(e.get("tabela") or "").lower() == "tabandamento"
            ]
            if codigos:
                cur = self._cursor(dicionario=True)
                try:
                    marcadores = ", ".join(["%s"] * len(codigos))
                    cur.execute(
                        "SELECT id, chave, operacao, origem FROM sync_eventos "
                        f"WHERE tabela = 'tabAndamento' AND chave IN ({marcadores}) "
                        "AND recebido_em >= NOW() - INTERVAL 72 HOUR",
                        codigos,
                    )
                    linhas.extend(cur.fetchall() or [])
                except Exception as exc:  # segue só com o lote
                    self.log.warning(
                        "[EVENTOS] OS %s/%s: leitura das exclusões recentes falhou: %s",
                        nro, ano, exc,
                    )
                finally:
                    cur.close()
            excluidos, apagaveis = exclusoes_do_cliente(linhas)
            if pedir(nro, ano, sorted(excluidos), apagaveis=sorted(apagaveis)):
                self._stats["os_alvo_pedidas"] += 1
        except Exception as exc:
            self._stats["os_alvo_falhas"] += 1
            self.log.warning("[EVENTOS] OS %s/%s: pedido ao ciclo falhou: %s", nro, ano, exc)

    def _acordar_ciclo(self) -> None:
        """Andamentos: o ciclo principal (único escritor de tabAndamento) roda agora."""
        evento = getattr(self.regras, "_acordar_ciclo", None)
        if evento is not None:
            try:
                evento.set()
                self._stats["ciclos_acordados"] += 1
            except Exception:
                pass

    def _politicas_relacionadas(self) -> Dict[str, Dict[str, Any]]:
        agora = time.monotonic()
        if self._politicas is None or agora - self._politicas_mono > 60:
            self._cursor().close()  # garante a conexão aberta
            politicas = self.regras._load_related_policies(self._mysql)
            if politicas is None:  # falha fechado, como a reconciliação atual
                raise RuntimeError("políticas de sync indisponíveis")
            self._politicas = politicas
            self._politicas_mono = agora
        return self._politicas

    @staticmethod
    def _adiar_resultado(resultado: Dict[str, Any], segundos: float, motivo: str) -> None:
        atual = float(resultado.get("adiar") or 0.0)
        resultado["adiar"] = segundos if not atual else min(atual, segundos)
        resultado["motivo"] = resultado.get("motivo") or motivo

    def _aplicar_relacionadas(
        self, estado: Dict[str, Any], nro: int, ano: int, banco: str, resultado: Dict[str, Any]
    ) -> None:
        if int(ano) < self.ano_minimo or estado.get("os_excluida"):
            return
        politicas = self._politicas_relacionadas()
        recente = bool(estado.get("web_recente"))
        regras = self.regras
        for spec in self.specs_relacionadas:
            tabela = spec["table"]
            tipo = "P" if tabela.lower() == "tabprotocolos" else "D"
            identidade = ("eventos", tabela, int(nro), int(ano))
            politica = politicas.get(tabela) or {}
            if not politica.get("enabled", True) or politica.get("mode", "uni") != "uni":
                self.portao.discard(identidade)
                continue
            r_mdb = estado["mdb"].get(tipo)
            r_mysql = estado["mysql"].get(tipo)
            if r_mdb is None:  # o sync atual nunca apaga Protocolos/Detalhes por ausência no MDB
                self.portao.discard(identidade)
                continue
            pk = list(spec["pk_fields"])
            colunas_mdb = (estado.get("colunas_mdb") or {}).get(tipo) or list(r_mdb)
            colunas = regras._sync_allowed_columns(
                list(colunas_mdb), self.allowlists.get(tabela) or set(), pk
            )
            if any(c not in colunas for c in pk):
                raise ValueError(f"chave ausente no MDB de {tabela}")
            mutaveis = [c for c in colunas if c not in pk]
            chave = tuple(r_mdb.get(c) for c in pk)
            if r_mysql is None:
                desejado = regras._related_row_hash(r_mdb, colunas)
                atual = None
                candidato = {
                    "record": r_mdb, "key": chave, "identity": identidade,
                    "current_hash": None, "patch": {}, "hash_columns": colunas,
                    "baseline_after": {
                        c: regras._related_normalize(r_mdb.get(c)) for c in mutaveis
                    },
                }
            else:
                base = (estado.get("base_rel") or {}).get(tabela)
                plano = regras._related_patch_for_record(
                    tabela, (nro, ano), r_mdb, r_mysql, mutaveis, base, recente
                )
                if plano["deferred"]:
                    self._adiar_resultado(resultado, self.adiar_web_s, "edição recente da web")
                if plano["baseline_changed"] and not plano["patch"] and not plano["deferred"]:
                    cur = self._cursor()
                    try:
                        regras._upsert_related_baseline(cur, tabela, nro, ano, plano["baseline"])
                    finally:
                        cur.close()
                if not plano["patch"]:
                    self.portao.discard(identidade)
                    continue
                desejado, atual = plano["desired_hash"], plano["current_hash"]
                candidato = {
                    "record": r_mdb, "key": chave, "identity": identidade,
                    "current_hash": atual, "patch": plano["patch"],
                    "hash_columns": plano["hash_columns"], "baseline_after": plano["baseline"],
                }
            if not self.portao.observe(identidade, desejado, atual):
                self._adiar_resultado(resultado, self.confirmar_s, "confirmação")
                continue
            conn = self._mysql
            iniciar = getattr(conn, "start_transaction", None)
            if callable(iniciar):
                iniciar()
            gravados = regras._apply_related_candidates(
                conn, spec, banco, [candidato], colunas,
                gate=self.portao, registrar=False, rotulo="EVENTOS",
            ) or []
            if gravados:
                resultado["gravados"].extend(gravados)
                self._stats["gravacoes"] += len(gravados)
            else:  # o MySQL mudou durante a confirmação: lê e decide de novo
                self._adiar_resultado(resultado, self.confirmar_s, "mudou durante a confirmação")

    def _reagendar(self, eventos: List[Dict[str, Any]], exc: BaseException) -> None:
        self._registrar_erro("OS", exc)
        if not self.gravar:
            return
        cur = self._cursor()
        try:
            for ev in eventos:
                tentativas = int(ev.get("tentativas") or 0) + 1
                espera = _ESPERAS_ERRO[min(tentativas, len(_ESPERAS_ERRO)) - 1]
                status = "erro" if tentativas >= self.max_tentativas else "pendente"
                cur.execute(
                    """
                    UPDATE sync_eventos
                    SET tentativas = %s, status = %s, erro = %s,
                        proxima_tentativa = NOW(6) + INTERVAL %s SECOND
                    WHERE id = %s AND status = 'pendente'
                    """,
                    (tentativas, status, str(exc)[:255], espera, int(ev["id"])),
                )
        finally:
            cur.close()

    # -- leitura da OS ----------------------------------------------------
    def ler_os(self, nro: int, ano: int, banco: str) -> Dict[str, Any]:
        """Estado da OS nos dois lados + baselines + tombstones. Só leitura."""
        estado: Dict[str, Any] = {"mysql": {}, "mdb": {}}
        cur = self._cursor(dicionario=True)
        try:
            cur.execute(
                f"SELECT {_COLS_ANDAMENTO} FROM tabandamento "
                "WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s",
                (nro, ano),
            )
            estado["mysql"]["A"] = {str(r["CodStatus"]): r for r in cur.fetchall() or [] if r.get("CodStatus")}
            for tipo, spec in _SPECS.items():
                pk_nro, pk_ano = spec["pk"]
                cur.execute(
                    f"SELECT * FROM `{spec['tabela']}` WHERE `{pk_nro}` = %s AND `{pk_ano}` = %s",
                    (nro, ano),
                )
                linhas = list(cur.fetchall() or [])
                estado["mysql"][tipo] = linhas[0] if linhas else None
            codigos = sorted(estado["mysql"]["A"])
        finally:
            cur.close()

        conn = self._mdb_conn(banco)
        mcur = conn.cursor()
        try:
            mcur.execute(
                f"SELECT {_COLS_ANDAMENTO} FROM tabAndamento "
                "WHERE NroProtocoloLink = ? AND AnoProtocoloLink = ?",
                (nro, ano),
            )
            estado["mdb"]["A"] = {
                str(r["CodStatus"]): r for r in _linhas_odbc(mcur) if r.get("CodStatus")
            }
            for tipo, spec in _SPECS.items():
                pk_nro, pk_ano = spec["pk"]
                mcur.execute(
                    f"SELECT * FROM {spec['tabela']} WHERE {pk_nro} = ? AND {pk_ano} = ?",
                    (nro, ano),
                )
                # Valor cru (sem strip), como a reconciliação atual grava no MySQL.
                linhas = _linhas_odbc(mcur, limpar=False)
                estado["mdb"][tipo] = linhas[0] if linhas else None
                estado.setdefault("colunas_mdb", {})[tipo] = [
                    d[0] for d in (mcur.description or [])
                ]
        finally:
            try:
                mcur.close()
            except Exception:
                pass
            try:
                conn.rollback()
            except Exception:
                pass

        todos = sorted(set(codigos) | set(estado["mdb"]["A"]))
        cur = self._cursor()
        try:
            estado["base_A"] = {}
            if todos:
                marcadores = ", ".join(["%s"] * len(todos))
                estado["base_A"] = {
                    str(r[0]): str(r[1])
                    for r in _consulta_opcional(
                        cur,
                        f"SELECT CodStatus, payload_hash FROM sync_andamento_baseline "
                        f"WHERE CodStatus IN ({marcadores})",
                        todos,
                    )
                }
            base_rel: Dict[str, Dict[str, Any]] = {}
            for nome, valores in _consulta_opcional(
                cur,
                "SELECT table_name, values_json FROM sync_related_baseline WHERE nro = %s AND ano = %s",
                (nro, ano),
            ):
                try:
                    dados = json.loads(valores or "{}")
                except (TypeError, ValueError):
                    dados = {}
                base_rel[str(nome)] = dados if isinstance(dados, dict) else {}
            estado["base_rel"] = base_rel
            cur.execute("SELECT codstatus FROM deleted_andamentos WHERE nro = %s AND ano = %s", (nro, ano))
            estado["tombstones"] = {str(r[0]) for r in cur.fetchall() or []}
            cur.execute("SELECT COUNT(*) FROM deleted_os WHERE nro = %s AND ano = %s", (nro, ano))
            estado["os_excluida"] = bool(int((cur.fetchone() or [0])[0] or 0))
            try:
                from sync_policy import OS_DELETE_AUDIT_GRACE_SECONDS, SQL_AUDIT_EDICAO_WEB

                cur.execute(
                    "SELECT COUNT(*) FROM tab_os_audit_log WHERE ano_protocolo = %s "
                    "AND nro_protocolo = %s AND evento_em >= NOW() - INTERVAL %s SECOND "
                    f"AND {SQL_AUDIT_EDICAO_WEB}",
                    (ano, nro, OS_DELETE_AUDIT_GRACE_SECONDS),
                )
                estado["web_recente"] = bool(int((cur.fetchone() or [0])[0] or 0))
            except Exception:
                estado["web_recente"] = True
        finally:
            cur.close()
        return estado

    # -- decisão ----------------------------------------------------------
    def _hash_andamento(self, rec: Optional[Dict[str, Any]]) -> Optional[str]:
        return None if rec is None else self.regras._payload_hash(rec)

    def _norm(self, valor: Any) -> str:
        return self.regras._related_normalize(valor)

    def _colunas_rel(self, tipo: str, estado: Dict[str, Any]) -> List[str]:
        spec = _SPECS[tipo]
        colunas = (estado.get("colunas_mdb") or {}).get(tipo) or []
        if not colunas:
            linha = estado["mysql"].get(tipo) or {}
            colunas = list(linha)
        permitidas = self.allowlists.get(spec["tabela"]) or set()
        usar = self.regras._sync_allowed_columns(list(colunas), permitidas, list(spec["pk"]))
        return [c for c in usar if c not in spec["pk"]]

    def _fora_janela(self, rec: Optional[Dict[str, Any]]) -> int:
        try:
            data = self.regras._data_for_format((rec or {}).get("Data"))
        except Exception:
            data = None
        if data is None:
            return 0
        return 1 if data < datetime.now() - timedelta(days=self.dias_janela_sync) else 0

    def decidir(
        self, nro: int, ano: int, banco: str, eventos: List[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        estado = self.ler_os(nro, ano, banco)
        return self.decidir_estado(estado, nro, ano, eventos)

    def decidir_estado(
        self, estado: Dict[str, Any], nro: int, ano: int, eventos: Sequence[Dict[str, Any]]
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        decisoes: List[Dict[str, Any]] = []
        conflitos: List[Dict[str, Any]] = []
        excluidos_cliente = {
            str(e.get("chave")) for e in eventos
            if str(e.get("tabela") or "").lower() == "tabandamento" and e.get("operacao") == "D"
        }
        a_mdb = estado["mdb"].get("A") or {}
        a_mysql = estado["mysql"].get("A") or {}
        base_a = estado.get("base_A") or {}
        for cod in sorted(set(a_mdb) | set(a_mysql)):
            r_mdb, r_mysql = a_mdb.get(cod), a_mysql.get(cod)
            h_mdb, h_mysql = self._hash_andamento(r_mdb), self._hash_andamento(r_mysql)
            acao, motivo, esperado = decidir_andamento(
                h_mdb, h_mysql, base_a.get(cod),
                tombstone=cod in (estado.get("tombstones") or set()),
                evento_d=cod in excluidos_cliente,
                os_excluida=bool(estado.get("os_excluida")),
            )
            dec = {"t": "A", "k": cod, "a": acao, "m": motivo, "e": esperado}
            if acao != "nada":
                dec["fj"] = self._fora_janela(r_mdb or r_mysql)
            decisoes.append(dec)
            if acao == "conflito":
                conflitos.append({
                    "tabela": "tabAndamento", "chave": cod, "campo": None,
                    "mdb": h_mdb, "mysql": h_mysql, "base": base_a.get(cod), "regra": motivo,
                })

        chave_os = f"{nro}/{ano}"
        for tipo, spec in _SPECS.items():
            r_mdb = estado["mdb"].get(tipo)
            r_mysql = estado["mysql"].get(tipo)
            if r_mdb is None and r_mysql is None:
                continue
            if r_mdb is None or r_mysql is None:
                acao = "inserir_mysql" if r_mysql is None else "inserir_mdb"
                if estado.get("os_excluida"):
                    acao = "bloqueado"
                decisoes.append({
                    "t": tipo, "k": chave_os, "a": acao,
                    "m": "linha_so_no_" + ("mdb" if r_mysql is None else "mysql"),
                    "e": None,
                })
                continue
            base = (estado.get("base_rel") or {}).get(spec["tabela"])
            recente = bool(estado.get("web_recente"))
            for col in self._colunas_rel(tipo, estado):
                v_mdb, v_mysql = self._norm(r_mdb.get(col)), self._norm(r_mysql.get(col))
                if v_mdb == v_mysql:
                    continue
                v_base = None
                if base is not None and base.get(col) is not None:
                    v_base = str(base.get(col))
                acao, motivo, esperado = decidir_campo(v_mdb, v_mysql, v_base)
                antigo = self._decisao_antiga(v_mdb, v_mysql, v_base, recente)
                decisoes.append({
                    "t": tipo, "k": chave_os, "c": col, "a": acao, "m": motivo,
                    "e": hash_valor(esperado) if esperado is not None else None,
                    "o": antigo,
                    "vm": resumo_valor(v_mdb), "vy": resumo_valor(v_mysql),
                })
                if acao == "conflito":
                    conflitos.append({
                        "tabela": spec["tabela"], "chave": chave_os, "campo": col,
                        "mdb": v_mdb, "mysql": v_mysql, "base": v_base, "regra": motivo,
                    })
        return decisoes, conflitos

    def hashes_atuais(self, estado: Dict[str, Any]) -> Tuple[Dict, Dict]:
        """(tipo:chave, campo) -> hash atual, nos dois lados, no formato das decisões."""
        lados = []
        for lado in ("mdb", "mysql"):
            mapa: Dict[Tuple[str, str], str] = {}
            for cod, rec in (estado[lado].get("A") or {}).items():
                mapa[(f"A:{cod}", "")] = self._hash_andamento(rec)
            lados.append(mapa)
        return lados[0], lados[1]

    def _hashes_rel(
        self, estado: Dict[str, Any], decisoes: Sequence[Dict[str, Any]]
    ) -> Tuple[Dict, Dict]:
        mdb: Dict[Tuple[str, str], str] = {}
        mysql: Dict[Tuple[str, str], str] = {}
        for dec in decisoes:
            tipo, col = dec.get("t"), dec.get("c")
            if tipo not in _SPECS or not col:
                continue
            alvo = (f"{tipo}:{dec.get('k')}", col)
            r_mdb, r_mysql = estado["mdb"].get(tipo), estado["mysql"].get(tipo)
            mdb[alvo] = hash_valor(self._norm(r_mdb.get(col))) if r_mdb is not None else AUSENTE
            mysql[alvo] = hash_valor(self._norm(r_mysql.get(col))) if r_mysql is not None else AUSENTE
        return mdb, mysql

    def _decisao_antiga(self, v_mdb: str, v_mysql: str, v_base: Optional[str], recente: bool) -> str:
        """O que a reconciliação atual (só MDB → MySQL) faria com a coluna."""
        if self.decisao_antiga is None:
            return "?"
        try:
            return str(self.decisao_antiga(v_mdb, v_mysql, v_base, recent_web=recente))
        except Exception:
            return "?"

    # -- verificação ------------------------------------------------------
    def verificar_vencidas(self, limite: int = 20) -> int:
        cur = self._cursor(dicionario=True)
        try:
            cur.execute(
                """
                SELECT id, banco, nro, ano, evento_max_id, decisoes
                FROM sync_sombra
                WHERE resultado = 'pendente' AND verificar_em <= NOW(6)
                ORDER BY id
                LIMIT %s
                """,
                (limite,),
            )
            linhas = list(cur.fetchall() or [])
        finally:
            cur.close()
        for linha in linhas:
            self._verificar(linha)
        return len(linhas)

    def _verificar(self, linha: Dict[str, Any]) -> None:
        nro, ano, banco = int(linha["nro"]), int(linha["ano"]), str(linha["banco"])
        try:
            if self._tem_sombra_mais_nova(int(linha["id"]), nro, ano):
                self._gravar_verificacao(
                    int(linha["id"]), "substituido", {"motivo": "decisão mais nova da mesma OS"}
                )
                return
            decisoes = json.loads(linha.get("decisoes") or "[]")
            estado = self.ler_os(nro, ano, banco)
            atual_mdb, atual_mysql = self.hashes_atuais(estado)
            rel_mdb, rel_mysql = self._hashes_rel(estado, decisoes)
            atual_mdb.update(rel_mdb)
            atual_mysql.update(rel_mysql)
            cur = self._cursor()
            try:
                cur.execute(
                    "SELECT COUNT(*) FROM sync_eventos WHERE nro = %s AND ano = %s AND id > %s",
                    (nro, ano, int(linha["evento_max_id"])),
                )
                depois = bool(int((cur.fetchone() or [0])[0] or 0))
            finally:
                cur.close()
            resultado, contagem, diferencas = classificar_verificacao(
                decisoes, atual_mdb, atual_mysql, houve_evento_depois=depois
            )
            detalhe = {"contagem": contagem, "diferencas": diferencas[:50]}
        except Exception as exc:
            if _erro_de_conexao_mdb(exc):
                self._fechar_mdb(banco)
            self._registrar_erro("verificação", exc)
            resultado, detalhe = "erro", {"erro": str(exc)[:500]}
        self._stats["verificacoes"] += 1
        if resultado == "diferente":
            self._stats["divergencias"] += 1
            self.log.warning(
                "[EVENTOS][SOMBRA] OS %s/%s: o sync antigo chegou a outro resultado: %s",
                nro, ano, json.dumps(detalhe.get("diferencas"), ensure_ascii=False)[:500],
            )
        self._gravar_verificacao(int(linha["id"]), resultado, detalhe)

    def _tem_sombra_mais_nova(self, sombra_id: int, nro: int, ano: int) -> bool:
        cur = self._cursor()
        try:
            cur.execute(
                "SELECT COUNT(*) FROM sync_sombra WHERE nro = %s AND ano = %s AND id > %s",
                (nro, ano, sombra_id),
            )
            return bool(int((cur.fetchone() or [0])[0] or 0))
        finally:
            cur.close()

    def _gravar_verificacao(self, sombra_id: int, resultado: str, detalhe: Dict[str, Any]) -> None:
        cur = self._cursor()
        try:
            cur.execute(
                "UPDATE sync_sombra SET resultado = %s, verificado_em = NOW(6), detalhe = %s "
                "WHERE id = %s",
                (resultado, json.dumps(detalhe, ensure_ascii=False, separators=(",", ":")), sombra_id),
            )
        finally:
            cur.close()

    # -- cobertura (gravações do sync antigo × eventos) -------------------
    def conferir_cobertura(self, atraso_s: float = 60.0, limite: int = 200) -> int:
        fila = self.escritas_sync
        if fila is None:
            return 0
        limite_ts = datetime.now() - timedelta(seconds=atraso_s)
        feitos = 0
        while fila and feitos < limite:
            item = fila[0]
            if item[0] > limite_ts:
                break
            fila.popleft()
            feitos += 1
            try:
                self._conferir_escrita(*item)
            except Exception as exc:
                self._registrar_erro("cobertura", exc)
                break
        return feitos

    def _conferir_escrita(
        self, quando: datetime, tabela: str, acao: str, chave: str, nro: int, ano: int,
        banco: Optional[str], campos: Optional[Sequence[str]] = None,
    ) -> None:
        sentido = "mysql_para_mdb" if acao in ("ins_y2m", "upd_y2m", "del_m") else "mdb_para_mysql"
        evento_id = sombra_id = None
        sombra_acao = None
        concorda = None
        cur = self._cursor(dicionario=True)
        try:
            cur.execute(
                """
                SELECT id FROM sync_eventos
                WHERE nro = %s AND ano = %s AND recebido_em >= %s - INTERVAL %s SECOND
                  AND recebido_em <= %s + INTERVAL 60 SECOND
                ORDER BY id DESC LIMIT 1
                """,
                (nro, ano, quando, self.janela_cobertura, quando),
            )
            row = cur.fetchone()
            if row:
                evento_id = int(row["id"])
            cur.execute(
                """
                SELECT id, decisoes FROM sync_sombra
                WHERE nro = %s AND ano = %s AND criado_em >= %s - INTERVAL %s SECOND
                  AND criado_em <= %s
                ORDER BY id DESC LIMIT 3
                """,
                (nro, ano, quando, self.janela_cobertura, quando),
            )
            for linha in cur.fetchall() or []:
                acoes = _acoes_da_sombra(linha.get("decisoes"), tabela, chave, campos)
                if acoes:
                    sombra_id = int(linha["id"])
                    sombra_acao = ",".join(sorted(set(acoes)))[:60]
                    concorda = concordancia(acao, acoes)
                    break
        finally:
            cur.close()
        if sentido == "mysql_para_mdb":
            resultado = "web"
        else:
            resultado = "com_evento" if evento_id else "sem_evento"
            if not evento_id:
                self._stats["cobertura_sem_evento"] += 1
        cur = self._cursor()
        try:
            cur.execute(
                """
                INSERT INTO sync_cobertura
                    (gravado_em, tabela, acao, sentido, chave, campos, nro, ano, banco,
                     resultado, evento_id, sombra_id, sombra_acao, concorda)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    quando, tabela, acao, sentido, str(chave)[:40],
                    (",".join(campos)[:500] if campos else None),
                    nro, ano, banco, resultado, evento_id, sombra_id, sombra_acao, concorda,
                ),
            )
        finally:
            cur.close()

    # -- estado e retenção ------------------------------------------------
    def _talvez_estado(self) -> None:
        if time.monotonic() - self._estado_mono < 10:
            return
        self._estado_mono = time.monotonic()
        cur = self._cursor()
        try:
            cur.execute(
                "SELECT COUNT(*), COALESCE(TIMESTAMPDIFF(SECOND, MIN(recebido_em), NOW(6)), 0) "
                "FROM sync_eventos WHERE status = 'pendente'"
            )
            pendentes, idade = cur.fetchone() or (0, 0)
            cur.execute("SELECT COUNT(*) FROM sync_eventos WHERE status = 'erro'")
            em_erro = int((cur.fetchone() or [0])[0] or 0)
            cur.execute(
                """
                INSERT INTO sync_consumidor_estado
                    (instancia, modo, versao, iniciado_em, heartbeat, ultimo_id, pendentes,
                     idade_pendente_s, em_erro, os_processadas, eventos_processados, verificacoes,
                     divergencias, cobertura_sem_evento, erros, ultimo_erro, ultimo_erro_em)
                VALUES (%s, %s, %s, %s, NOW(6), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    modo = VALUES(modo), versao = VALUES(versao), heartbeat = NOW(6),
                    ultimo_id = VALUES(ultimo_id), pendentes = VALUES(pendentes),
                    idade_pendente_s = VALUES(idade_pendente_s), em_erro = VALUES(em_erro),
                    os_processadas = VALUES(os_processadas),
                    eventos_processados = VALUES(eventos_processados),
                    verificacoes = VALUES(verificacoes), divergencias = VALUES(divergencias),
                    cobertura_sem_evento = VALUES(cobertura_sem_evento), erros = VALUES(erros),
                    ultimo_erro = VALUES(ultimo_erro), ultimo_erro_em = VALUES(ultimo_erro_em)
                """,
                (
                    self.instancia, self.modo, VERSAO, self._iniciado_em, self._ultimo_id,
                    int(pendentes or 0), int(idade or 0), em_erro,
                    self._stats["os_processadas"], self._stats["eventos_processados"],
                    self._stats["verificacoes"], self._stats["divergencias"],
                    self._stats["cobertura_sem_evento"], self._stats["erros"],
                    self._ultimo_erro, self._ultimo_erro_em,
                ),
            )
            # Instâncias antigas (reinícios do serviço) somem depois de 1 dia sem heartbeat.
            cur.execute(
                "DELETE FROM sync_consumidor_estado WHERE heartbeat < NOW(6) - INTERVAL 1 DAY"
            )
        finally:
            cur.close()

    def _talvez_podar(self) -> None:
        if time.monotonic() - self._poda_mono < 3600:
            return
        self._poda_mono = time.monotonic()
        cur = self._cursor()
        try:
            for tabela, coluna in (("sync_sombra", "criado_em"), ("sync_cobertura", "gravado_em")):
                cur.execute(
                    f"DELETE FROM {tabela} WHERE {coluna} < NOW() - INTERVAL %s DAY LIMIT 5000",
                    (self.retencao_dias,),
                )
        finally:
            cur.close()

    # -- modo de teste (linha de comando) ---------------------------------
    def _imprimir_decisao(self, nro, ano, banco, eventos, decisoes, conflitos) -> None:
        print(f"\nOS {nro}/{ano} ({banco}) eventos={[e['id'] for e in eventos]}")
        acionaveis = [d for d in decisoes if d.get("a") != "nada"]
        if not acionaveis:
            print("  nada a fazer (MDB e MySQL iguais)")
        for d in acionaveis:
            alvo = d["k"] + (f".{d['c']}" if d.get("c") else "")
            extra = f" antigo={d['o']}" if d.get("o") else ""
            print(f"  {d['t']} {alvo}: {d['a']} ({d['m']}){extra} fora_janela={d.get('fj', 0)}")
        for c in conflitos:
            print(f"  CONFLITO {c['tabela']} {c['chave']} {c.get('campo') or ''}: mdb vence")


# ---------------------------------------------------------------------------
# Auxiliares
# ---------------------------------------------------------------------------

def _linhas_odbc(cur, limpar: bool = True) -> List[Dict[str, Any]]:
    colunas = [d[0] for d in (cur.description or [])]
    saida = []
    for row in cur.fetchall() or []:
        reg = {}
        for i, col in enumerate(colunas):
            val = row[i]
            reg[col] = val.strip() if limpar and isinstance(val, str) else val
        saida.append(reg)
    return saida


def _consulta_opcional(cur, sql: str, params) -> List[tuple]:
    """Baseline que ainda não existe (sync nunca rodou no banco) = baseline vazia."""
    try:
        cur.execute(sql, params)
        return list(cur.fetchall() or [])
    except Exception as exc:
        if getattr(exc, "errno", None) == 1146 or "1146" in str(exc):
            return []
        raise


def _ids_texto(ids: Sequence[int]) -> str:
    texto = ",".join(str(i) for i in ids)
    return texto if len(texto) <= 255 else texto[:240] + f",…({len(ids)})"


def _tem_verificavel(decisoes: Sequence[Dict[str, Any]]) -> bool:
    return any(
        d.get("a") not in _ACOES_SEM_VERIFICACAO and d.get("e") is not None for d in decisoes
    )


def _acoes_da_sombra(
    decisoes_json: Optional[str], tabela: str, chave: str, campos: Optional[Sequence[str]]
) -> List[str]:
    try:
        decisoes = json.loads(decisoes_json or "[]")
    except (TypeError, ValueError):
        return []
    tipo = {"tabandamento": "A", "tabprotocolos": "P", "tabdetalhesservico": "D"}.get(
        (tabela or "").lower()
    )
    if not tipo:
        return []
    acoes = []
    for d in decisoes:
        if d.get("t") != tipo or str(d.get("k")) != str(chave):
            continue
        if campos and d.get("c") and d.get("c") not in campos:
            continue
        acoes.append(str(d.get("a")))
    return acoes


def _erro_de_conexao_mdb(exc: BaseException) -> bool:
    texto = str(exc).lower()
    return any(m in texto for m in ("-1812", "hy001", "08s01", "communication link", "hy000"))


def criar_escritas_sync() -> collections.deque:
    """Fila (thread-safe para append/popleft) onde o sync antigo anota o que gravou."""
    return collections.deque(maxlen=20000)


def iniciar_thread(sync: Any, log: logging.Logger, svc: Any) -> Optional[threading.Thread]:
    """Liga o consumidor dentro do SAGRA-SyncAndamentos. Nunca propaga exceção.

    ``svc`` é o módulo do serviço já carregado (no serviço ele é ``__main__``; importá-lo
    de novo executaria o bootstrap outra vez).
    """
    try:
        try:  # garante o config/.env carregado antes de ler SYNC_EVENTOS_MODO
            import config_manager  # noqa: F401
        except Exception:
            pass
        modo = modo_configurado()
        if modo == "desligado":
            log.info("[EVENTOS] consumidor desligado (SYNC_EVENTOS_MODO=desligado)")
            return None
        consumidor = _criar_para_servico(sync, log, svc, modo=modo, gravar=True)
        sync._escritas_sync = consumidor.escritas_sync
        thread = threading.Thread(
            target=consumidor.executar,
            args=(lambda: not getattr(sync, "running", False),),
            daemon=True,
            name="consumidor_eventos",
        )
        thread.start()
        return thread
    except Exception as exc:
        log.warning("[EVENTOS] consumidor não iniciado: %s", exc)
        return None


def _criar_para_servico(
    sync: Any, log: logging.Logger, svc: Any, *, modo: str, gravar: bool
) -> ConsumidorEventos:
    import mysql.connector

    config = sync.config
    conexoes = svc.ResilientConnectionManager(config)

    def abrir_mysql():
        conn = mysql.connector.connect(
            host=config.mysql_host,
            port=config.mysql_port,
            user=config.mysql_user,
            password=config.mysql_password,
            database=config.mysql_database,
            charset="utf8mb4",
            autocommit=True,
            connection_timeout=svc.SYNC_CONNECT_TIMEOUT,
        )
        cur = conn.cursor()
        try:
            cur.execute("SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED")
            cur.execute("SET @sagra_origem = 'sync'")  # triggers (E4) ignoram esta conexão
        finally:
            cur.close()
        return conn

    def abrir_mdb(banco: str):
        caminho = config.mdb_os_atual_path if banco == "OS_Atual" else config.mdb_papelaria_path
        return conexoes._connect_mdb(caminho)

    allowlists = {
        spec["table"]: svc.ResilientSynchronizer._effective_related_allowlist(spec)
        for spec in svc._RELATED_TABLE_SPECS
    }
    try:
        from sync_policy import OS_MIN_YEAR
    except Exception:
        OS_MIN_YEAR = 2024
    return ConsumidorEventos(
        sync, abrir_mysql, abrir_mdb, log,
        modo=modo, gravar=gravar, escritas_sync=criar_escritas_sync(), allowlists=allowlists,
        decisao_antiga=svc.decide_related_column,
        portao=svc.StableRelatedMismatchGate(svc.SYNC_RELATED_RECONCILE_STABLE_CYCLES),
        specs_relacionadas=svc._RELATED_TABLE_SPECS,
        ano_minimo=OS_MIN_YEAR,
    )


def _main(argv: Optional[Sequence[str]] = None) -> int:
    """Teste manual só de leitura: mostra o que o consumidor faria com os pendentes."""
    import argparse

    parser = argparse.ArgumentParser(description="Consumidor de sync_eventos (só leitura)")
    parser.add_argument("--limite", type=int, default=50, help="máximo de eventos pendentes lidos")
    parser.add_argument(
        "--todos", action="store_true",
        help="lê os últimos eventos de qualquer status (não só pendentes)",
    )
    args = parser.parse_args(argv)

    import sync_andamentos_service as svc

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("consumidor_eventos")
    sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    sync.config = svc.core.Config.load()
    sync._svc_log = log
    consumidor = _criar_para_servico(sync, log, svc, modo="sombra", gravar=False)
    consumidor.lote = max(1, args.limite)
    try:
        if args.todos:
            cur = consumidor._cursor(dicionario=True)
            try:
                cur.execute(
                    "SELECT id, origem, banco, tabela, operacao, chave, chave_anterior, "
                    "recebido_em, tentativas FROM sync_eventos ORDER BY id DESC LIMIT %s",
                    (consumidor.lote,),
                )
                eventos = list(reversed(cur.fetchall() or []))
            finally:
                cur.close()
        else:
            eventos = consumidor.buscar_pendentes()
        print(f"{len(eventos)} evento(s) lidos")
        for chave_os, grupo in consumidor.agrupar(eventos):
            if chave_os is None:
                print(f"\neventos {[e['id'] for e in grupo]}: chave sem OS")
                continue
            consumidor.processar_os(chave_os, grupo)
    finally:
        consumidor.fechar_tudo()
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
