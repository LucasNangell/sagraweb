"""Excluir OS como o botão Excluir do Access (funcoesDesenv, Case "Excluir").

Regras:
- Só a última OS do MDB da faixa pode sair ("Só é permitido eliminar a última OS!"):
  maior (AnoProtocolo, NroProtocolo) entre NroProtocolo < 5000 (OS Atual) ou >= 5000
  (Papelaria). Vale no MySQL e, com a escrita no MDB ligada, também no MDB.
- Sai a OS inteira: andamentos (com pendências/contatos), mídia digital, material
  entregue, selecionados, detalhes e protocolo. No Access, detalhes/mídia saem em
  cascata do protocolo e as pendências em cascata do andamento.
- OS com vínculos/sub-OS/cotas/provas/jobs/orçamentos/estoque/gravações não sai:
  esses dados apontam para a OS e o número volta a ser usado pela próxima OS.
- O MDB é apagado dentro da transação MySQL: falha no MDB desfaz tudo.
- Fica registro em tab_os_exclusao_log (quem, IP, quando, snapshot) e na auditoria.
- Os tombstones/caches do sync para nro/ano são limpos (o número será reutilizado).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.os_numeracao import e_papelaria

logger = logging.getLogger(__name__)

OsKey = Tuple[int, int]

CREATE_LOG_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS tab_os_exclusao_log (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nro INT NOT NULL,
    ano INT NOT NULL,
    faixa VARCHAR(20) NOT NULL,
    ponto VARCHAR(20) NULL,
    usuario VARCHAR(120) NULL,
    client_ip VARCHAR(64) NULL,
    excluido_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    andamentos INT NOT NULL DEFAULT 0,
    mdb VARCHAR(20) NOT NULL,
    dados_json LONGTEXT NULL,
    KEY idx_os_exclusao_log_os (ano, nro),
    KEY idx_os_exclusao_log_em (excluido_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

# (rótulo, tabela, WHERE com %s para nro e ano, quantos pares nro/ano)
BLOQUEIOS: List[Tuple[str, str, str, int]] = [
    ("vínculos com outras OS", "tabOSVinculadas",
     "(os_principal_numero = %s AND os_principal_ano = %s) OR "
     "(os_vinculada_numero = %s AND os_vinculada_ano = %s)", 2),
    ("sub-OS", "tab_os_sub_os", "nro_protocolo = %s AND ano_protocolo = %s", 1),
    ("movimentos de cota", "tabCotaMovimento", "NroProtocolo = %s AND AnoProtocolo = %s", 1),
    ("provas web", "tabProvaWeb", "NroProtocolo = %s AND AnoProtocolo = %s", 1),
    ("jobs de papelaria", "tabPapelariaJobs", "NroProtocolo = %s AND AnoProtocolo = %s", 1),
    ("orçamentos", "tab_orcamento", "nro_protocolo = %s AND ano_protocolo = %s", 1),
    ("orçamentos realizados", "tab_orcamento_realizado",
     "nro_protocolo = %s AND ano_protocolo = %s", 1),
    ("gravações de chapa pendentes", "tab_os_gravacao_pendente", "OsNro = %s AND OsAno = %s", 1),
    ("gravações externas", "tab_os_gravacao_externa", "OsNro = %s AND OsAno = %s", 1),
    ("pedidos de estoque", "tab_estoque_pedido", "os_nro = %s AND os_ano = %s", 1),
    ("movimentos de estoque", "tab_estoque_movimento",
     "referencia_os_nro = %s AND referencia_os_ano = %s", 1),
    ("pedidos de credenciais", "tabCredenciaisDepolPedidos",
     "NroProtocolo = %s AND AnoProtocolo = %s", 1),
    ("sessões da Análise Lab", "tabAnaliseLabSessao", "NroProtocolo = %s AND AnoProtocolo = %s", 1),
]

# Dados da OS que existem também no MDB (ordem: filhos antes dos pais).
TABELAS_OS: List[Tuple[str, str, str]] = [
    ("tabandamento", "NroProtocoloLink", "AnoProtocoloLink"),
    ("tabMidiaDigital", "NroProtocoloLinkMidia", "AnoProtocoloLinkMidia"),
    ("tabMaterialEntregue", "NroProtocoloLinkMat", "AnoProtocoloLinkMat"),
    ("tabSelecionados", "NroProtocoloLinkSel", "AnoProtocoloLinkSel"),
    ("tabDetalhesServico", "NroProtocoloLinkDet", "AnoProtocoloLinkDet"),
    ("tabProtocolos", "NroProtocolo", "AnoProtocolo"),
]

# Tabelas só da web, presas ao número da OS (tokens incluídos: o número volta a ser usado).
TABELAS_WEB: List[Tuple[str, str, str]] = [
    ("tab_os_ultimo_andamento_operacional", "nro_protocolo", "ano_protocolo"),
    ("tab_os_edit_lock", "nro_protocolo", "ano_protocolo"),
    ("tab_os_fluxo_baseline", "nro_protocolo", "ano_protocolo"),
    ("tab_os_componentes", "nro_protocolo", "ano_protocolo"),
    ("tabCalculosOS", "os_numero", "os_ano"),
    ("tabOsSequenciaProducao", "NroProtocolo", "AnoProtocolo"),
    ("tabOsNotificacaoWatch", "NroProtocolo", "AnoProtocolo"),
    ("tabOsVinculoExcecoes", "NroProtocolo", "AnoProtocolo"),
    ("tabProofTokens", "NroProtocolo", "AnoProtocolo"),
    ("tabPortalPtEnvios", "NroProtocolo", "AnoProtocolo"),
    ("tabClientTokens", "NroProtocolo", "AnoProtocolo"),
    ("tabOsArquivosTokens", "NroProtocolo", "AnoProtocolo"),
    ("tabPapelariaOsCdrCampos", "NroProtocolo", "AnoProtocolo"),
    ("tab_pre_analise_snapshot", "NroProtocolo", "AnoProtocolo"),
]

# Estado do sync por nro/ano: sem limpar, a próxima OS com o mesmo número seria
# ignorada (tombstone) ou vista como "excluída no MDB" (cache).
TABELAS_SYNC: List[Tuple[str, str, str]] = [
    ("deleted_andamentos", "nro", "ano"),
    ("deleted_os", "nro", "ano"),
    ("cache_andamentos_mdb", "nro", "ano"),
    ("cache_os_mdb", "nro", "ano"),
    ("sync_os_baseline", "nro", "ano"),
    ("sync_os_pending_delete", "nro", "ano"),
    ("sync_related_baseline", "nro", "ano"),
]


_TABELAS_PRONTAS = False


def _garantir_tabelas(db_obj) -> None:
    """DDL fora da transação da exclusão (CREATE TABLE faz commit implícito no MySQL)."""
    global _TABELAS_PRONTAS
    if _TABELAS_PRONTAS:
        return
    from routers import os_audit_service as audit

    def _op(cursor):
        cursor.execute(CREATE_LOG_TABLE_SQL)
        audit.ensure_audit_table(cursor)

    db_obj.execute_transaction([_op])
    _TABELAS_PRONTAS = True


class OsExclusaoError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class ExclusaoPreview:
    nro: int
    ano: int
    faixa: str
    existe: bool
    titulo: Optional[str] = None
    solicitante: Optional[str] = None
    andamentos: List[Dict[str, Any]] = field(default_factory=list)
    ultima_mysql: Optional[OsKey] = None
    ultima_mdb: Optional[OsKey] = None
    mdb_status: str = "desligado"  # desligado | ok | erro
    mdb_erro: Optional[str] = None
    bloqueios: List[str] = field(default_factory=list)
    motivos: List[str] = field(default_factory=list)

    @property
    def pode_excluir(self) -> bool:
        return self.existe and not self.motivos

    def as_dict(self) -> Dict[str, Any]:
        def _k(k: Optional[OsKey]) -> Optional[Dict[str, int]]:
            return {"nro": k[0], "ano": k[1]} if k else None

        return {
            "nro": self.nro,
            "ano": self.ano,
            "faixa": self.faixa,
            "existe": self.existe,
            "titulo": self.titulo,
            "solicitante": self.solicitante,
            "andamentos": self.andamentos,
            "ultima_mysql": _k(self.ultima_mysql),
            "ultima_mdb": _k(self.ultima_mdb),
            "mdb_status": self.mdb_status,
            "mdb_erro": self.mdb_erro,
            "bloqueios": self.bloqueios,
            "motivos": self.motivos,
            "pode_excluir": self.pode_excluir,
            "confirmacao_esperada": texto_confirmacao(self.nro),
        }


def faixa_label(nro: int) -> str:
    return "Papelaria" if e_papelaria(nro) else "OS Atual"


def texto_confirmacao(nro: int) -> str:
    return f"EXCLUIR {int(nro)}"


def confirmacao_valida(texto: Optional[str], nro: int) -> bool:
    return " ".join((texto or "").split()).upper() == texto_confirmacao(nro)


def _faixa_where(nro: int) -> str:
    return "NroProtocolo >= 5000" if e_papelaria(nro) else "NroProtocolo < 5000"


def _fmt(k: Optional[OsKey]) -> str:
    return f"{k[0]}/{k[1]}" if k else "nenhuma"


def ultima_os_mysql(cursor, nro: int, *, lock: bool = False) -> Optional[OsKey]:
    cursor.execute(
        "SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos "
        f"WHERE {_faixa_where(nro)} "
        "ORDER BY AnoProtocolo DESC, NroProtocolo DESC LIMIT 1"
        + (" FOR UPDATE" if lock else "")
    )
    row = cursor.fetchone()
    if not row:
        return None
    return int(row["NroProtocolo"]), int(row["AnoProtocolo"])


def _andamentos(cursor, nro: int, ano: int) -> List[Dict[str, Any]]:
    cursor.execute(
        "SELECT * FROM tabandamento WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s "
        "ORDER BY Data, CodStatus",
        (nro, ano),
    )
    return list(cursor.fetchall() or [])


def _andamento_publico(row: Dict[str, Any]) -> Dict[str, Any]:
    obs = row.get("Observação")
    if obs is None:
        obs = next((v for k, v in row.items() if str(k).lower().startswith("observa")), None)
    data = row.get("Data")
    return {
        "cod_status": row.get("CodStatus"),
        "situacao": row.get("SituacaoLink"),
        "setor": row.get("SetorLink"),
        "data": data.isoformat() if hasattr(data, "isoformat") else data,
        "ponto": row.get("Ponto"),
        "observacao": obs,
    }


def _bloqueios(cursor, nro: int, ano: int) -> List[str]:
    achados: List[str] = []
    for rotulo, tabela, where, pares in BLOQUEIOS:
        try:
            cursor.execute(f"SELECT COUNT(*) AS n FROM {tabela} WHERE {where}", (nro, ano) * pares)
            row = cursor.fetchone() or {}
            n = int(row.get("n") or 0)
        except Exception as exc:  # tabela ausente neste ambiente
            logger.debug("[OS_EXCLUIR] bloqueio %s ignorado: %s", tabela, exc)
            continue
        if n:
            achados.append(f"{n} {rotulo}")
    return achados


def _motivos(preview: ExclusaoPreview) -> List[str]:
    motivos: List[str] = []
    alvo = (preview.nro, preview.ano)
    if not preview.existe:
        return ["OS não encontrada."]
    if preview.ultima_mysql != alvo:
        motivos.append(
            f"Só é permitido eliminar a última OS da faixa {preview.faixa} "
            f"(última: {_fmt(preview.ultima_mysql)})."
        )
    if preview.mdb_status == "erro":
        motivos.append(
            "MDB indisponível para confirmar a regra da última OS; tente novamente."
        )
    elif preview.mdb_status == "ok" and preview.ultima_mdb not in (alvo, None):
        motivos.append(
            f"No MDB a última OS da faixa {preview.faixa} é {_fmt(preview.ultima_mdb)}."
        )
    if preview.bloqueios:
        motivos.append("Remova antes: " + ", ".join(preview.bloqueios) + ".")
    return motivos


def _ultima_mdb(nro: int) -> Tuple[str, Optional[OsKey], Optional[str]]:
    from config_manager import config_manager

    if not config_manager.is_mdb_write_enabled():
        return "desligado", None, None
    try:
        from routers.mdb_writer import mdb_ultima_os

        return "ok", mdb_ultima_os(e_papelaria(nro)), None
    except Exception as exc:
        logger.warning("[OS_EXCLUIR] MDB indisponível para %s: %s", nro, exc)
        return "erro", None, str(exc)[:300]


def _montar_preview(cursor, nro: int, ano: int, *, lock: bool) -> Tuple[ExclusaoPreview, List[Dict[str, Any]]]:
    preview = ExclusaoPreview(nro=nro, ano=ano, faixa=faixa_label(nro), existe=False)
    cursor.execute(
        "SELECT p.NroProtocolo, p.Solicitante, p.NomeUsuario, d.Titulo "
        "FROM tabProtocolos p LEFT JOIN tabDetalhesServico d "
        "ON d.NroProtocoloLinkDet = p.NroProtocolo AND d.AnoProtocoloLinkDet = p.AnoProtocolo "
        "WHERE p.NroProtocolo = %s AND p.AnoProtocolo = %s",
        (nro, ano),
    )
    row = cursor.fetchone()
    andamentos: List[Dict[str, Any]] = []
    if row:
        preview.existe = True
        preview.titulo = row.get("Titulo")
        preview.solicitante = row.get("Solicitante") or row.get("NomeUsuario")
        preview.ultima_mysql = ultima_os_mysql(cursor, nro, lock=lock)
        andamentos = _andamentos(cursor, nro, ano)
        preview.andamentos = [_andamento_publico(a) for a in andamentos]
        preview.bloqueios = _bloqueios(cursor, nro, ano)
    return preview, andamentos


def preview_exclusao(nro: int, ano: int, *, db_obj=None) -> ExclusaoPreview:
    if db_obj is None:
        from database import db as db_obj

    def _op(cursor):
        return _montar_preview(cursor, nro, ano, lock=False)[0]

    preview = db_obj.execute_transaction([_op])[0]
    if preview.existe:
        preview.mdb_status, preview.ultima_mdb, preview.mdb_erro = _ultima_mdb(nro)
    preview.motivos = _motivos(preview)
    return preview


def _select_all(cursor, tabela: str, col_nro: str, col_ano: str, nro: int, ano: int) -> List[Dict[str, Any]]:
    try:
        cursor.execute(f"SELECT * FROM {tabela} WHERE {col_nro} = %s AND {col_ano} = %s", (nro, ano))
        return list(cursor.fetchall() or [])
    except Exception:
        return []


def _pendencias(cursor, codigos: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not codigos:
        return [], []
    marcas = ",".join(["%s"] * len(codigos))
    try:
        cursor.execute(f"SELECT * FROM tabAnd1TipoPend WHERE CodStatusLink IN ({marcas})", tuple(codigos))
        pend = list(cursor.fetchall() or [])
    except Exception as exc:  # legado: no Access fica na AntigaCore; aqui pode não existir
        logger.debug("[OS_EXCLUIR] tabAnd1TipoPend indisponível: %s", exc)
        return [], []
    contatos: List[Dict[str, Any]] = []
    ids = [p["CodAndamTipoPend"] for p in pend if p.get("CodAndamTipoPend") is not None]
    if ids:
        marcas_ids = ",".join(["%s"] * len(ids))
        cursor.execute(
            f"SELECT * FROM tabAnd2Contatos WHERE CodAndamTipoPendLink IN ({marcas_ids})", tuple(ids)
        )
        contatos = list(cursor.fetchall() or [])
    return pend, contatos


def _delete(cursor, sql: str, params: tuple, *, tolerante: bool) -> int:
    try:
        cursor.execute(sql, params)
        return max(int(cursor.rowcount or 0), 0)
    except Exception as exc:
        if not tolerante:
            raise
        logger.debug("[OS_EXCLUIR] limpeza ignorada (%s): %s", sql[:60], exc)
        return 0


def excluir_os(
    nro: int,
    ano: int,
    *,
    confirmacao: str,
    ponto: Optional[str],
    usuario: Optional[str],
    client_ip: Optional[str],
    db_obj=None,
    mdb_delete: Optional[Callable[[int, int], Dict[str, int]]] = None,
) -> Dict[str, Any]:
    """Exclui a OS (MySQL + MDB). Lança OsExclusaoError com o status HTTP."""
    from config_manager import config_manager

    if db_obj is None:
        from database import db as db_obj
    nro, ano = int(nro), int(ano)
    if not confirmacao_valida(confirmacao, nro):
        raise OsExclusaoError(400, f'Digite "{texto_confirmacao(nro)}" para confirmar.')

    _garantir_tabelas(db_obj)
    mdb_ligado = config_manager.is_mdb_write_enabled()
    if mdb_ligado and mdb_delete is None:
        from routers.mdb_writer import delete_os_from_mdb as mdb_delete

    def _op(cursor):
        preview, andamentos = _montar_preview(cursor, nro, ano, lock=True)
        preview.mdb_status = "ok" if mdb_ligado else "desligado"
        preview.motivos = _motivos(preview)
        if not preview.existe:
            raise OsExclusaoError(404, "OS não encontrada.")
        if preview.motivos:
            raise OsExclusaoError(409, " ".join(preview.motivos))

        codigos = [a["CodStatus"] for a in andamentos if a.get("CodStatus")]
        pend, contatos = _pendencias(cursor, codigos)
        snapshot: Dict[str, Any] = {"andamentos": andamentos, "pendencias": pend, "contatos": contatos}
        for tabela, cn, ca in TABELAS_OS[1:]:
            snapshot[tabela] = _select_all(cursor, tabela, cn, ca, nro, ano)

        removidos: Dict[str, int] = {}
        if contatos:
            ids = [p["CodAndamTipoPend"] for p in pend]
            removidos["tabAnd2Contatos"] = _delete(
                cursor,
                f"DELETE FROM tabAnd2Contatos WHERE CodAndamTipoPendLink IN ({','.join(['%s'] * len(ids))})",
                tuple(ids),
                tolerante=False,
            )
        if pend:
            removidos["tabAnd1TipoPend"] = _delete(
                cursor,
                f"DELETE FROM tabAnd1TipoPend WHERE CodStatusLink IN ({','.join(['%s'] * len(codigos))})",
                tuple(codigos),
                tolerante=False,
            )
        for tabela, cn, ca in TABELAS_OS:
            removidos[tabela] = _delete(
                cursor,
                f"DELETE FROM {tabela} WHERE {cn} = %s AND {ca} = %s",
                (nro, ano),
                tolerante=tabela in ("tabSelecionados", "tabMaterialEntregue"),
            )
        for tabela, cn, ca in TABELAS_WEB + TABELAS_SYNC:
            n = _delete(cursor, f"DELETE FROM {tabela} WHERE {cn} = %s AND {ca} = %s", (nro, ano), tolerante=True)
            if n:
                removidos[tabela] = n
        if codigos:
            marcas = ",".join(["%s"] * len(codigos))
            for tabela, col in (("deleted_andamentos", "codstatus"), ("sync_andamento_baseline", "CodStatus")):
                _delete(cursor, f"DELETE FROM {tabela} WHERE {col} IN ({marcas})", tuple(codigos), tolerante=True)

        dados = {"titulo": preview.titulo, "solicitante": preview.solicitante, "removidos": removidos, **snapshot}
        cursor.execute(
            "INSERT INTO tab_os_exclusao_log "
            "(nro, ano, faixa, ponto, usuario, client_ip, andamentos, mdb, dados_json) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                nro, ano, preview.faixa, ponto, usuario, client_ip, len(andamentos),
                "excluido" if mdb_ligado else "desligado",
                json.dumps(dados, ensure_ascii=False, default=str),
            ),
        )
        from routers import os_audit_service as audit

        audit.insert_entries(cursor, [audit._entry(
            nro=nro,
            ano=ano,
            acao="OS_DELETE",
            entidade="protocolo",
            ponto=audit.normalize_ponto(ponto),
            descricao=(
                f"OS {nro}/{ano} excluída por {usuario or ponto or '?'} "
                f"({len(andamentos)} andamento(s); MDB {'excluído' if mdb_ligado else 'desligado'})"
            ),
            client_ip=client_ip,
        )])

        removidos_mdb: Dict[str, int] = {}
        if mdb_ligado:
            # Por último, ainda dentro da transação: se o MDB falhar, o MySQL volta.
            try:
                removidos_mdb = mdb_delete(nro, ano)
            except Exception as exc:
                from routers.mdb_writer import MdbOsNaoEUltimaError

                if isinstance(exc, MdbOsNaoEUltimaError):
                    raise OsExclusaoError(409, f"{exc} Nada foi excluído.") from exc
                logger.error("[OS_EXCLUIR] MDB falhou %s/%s: %s", nro, ano, exc)
                raise OsExclusaoError(
                    503, "Não foi possível excluir no MDB; nada foi excluído. Tente novamente."
                ) from exc
        return {
            "nro": nro,
            "ano": ano,
            "andamentos": len(andamentos),
            "removidos": removidos,
            "removidos_mdb": removidos_mdb,
            "mdb": "excluido" if mdb_ligado else "desligado",
        }

    resultado = db_obj.execute_transaction([_op])[0]
    logger.warning(
        "[OS_EXCLUIR] OS %s/%s excluída por ponto=%s ip=%s (MySQL=%s MDB=%s)",
        nro, ano, ponto, client_ip, resultado["removidos"], resultado["removidos_mdb"],
    )
    return resultado
