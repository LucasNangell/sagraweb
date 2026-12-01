"""Atualiza tabProtocolos quando andamento é Entregue ou Cancelado/Cancelada.

Segue o Access (formEntregaDeTrab / formCancelamento + CriarTramitaçao):

- Entregue: grava RetiradaNome, RetiradaPonto, RecebimData, PontoEntrega e SetorEntrega
  (DataConclusao é do botão "Conclusão" e não é tocada); o andamento leva o texto
  "Entregue para: ... / Ponto: ... / Em: ... / Entregue por: ... / Setor: ..." + Obs.
- Cancelado: grava CancelamentoMotivo, CancelamentoPonto, CancelamentoSetor e
  CancelamentoData (data do cancelamento).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel

from mdb_helpers import to_mdb_date
from routers.andamento_helpers import format_andamento_obs, format_ponto

_CANCELED = frozenset({"Cancelado", "Cancelada"})
_DELIVERED = frozenset({"Entregue"})

CRLF = chr(13) + chr(10)  # vbCrLf

# Tamanhos dos campos Texto no MDB (tabProtocolos) — o driver do Access corta calado.
_LIMITES = {
    "RetiradaNome": 50,
    "RetiradaPonto": 9,
    "PontoEntrega": 9,
    "SetorEntrega": 20,
    "ArmazenadoEm": 10,
    "ContatoRecebim": 50,
    "CancelamentoPonto": 9,
    "CancelamentoSetor": 20,
}


class ProtocoloEntregaInput(BaseModel):
    data: Optional[str] = None  # DataConclusao: ignorado (Access só grava no botão Conclusão)
    armazenado_em: Optional[str] = None
    recado_com: Optional[str] = None
    entregue_para: Optional[str] = None
    nr_ponto: Optional[str] = None
    data_entrega: Optional[str] = None
    entregue_por: Optional[str] = None
    setor: Optional[str] = None


def is_protocolo_andamento_situacao(situacao: str) -> bool:
    situ = (situacao or "").strip()
    return situ in _CANCELED or situ in _DELIVERED


def requires_protocolo_entrega_payload(situacao: str) -> bool:
    return (situacao or "").strip() in _DELIVERED


def _parse_date_for_mysql(value: Optional[str]):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return to_mdb_date(text)


def _format_ponto_field(raw: Optional[str]) -> str:
    if not raw:
        return ""
    clean = "".join(filter(str.isdigit, str(raw)))
    if clean:
        return format_ponto(clean)
    return str(raw).strip()


def _texto(campo: str, valor: Any) -> Optional[str]:
    """Texto limpo, cortado no tamanho do MDB; vazio vira NULL (como o Access)."""
    texto = str(valor or "").strip()
    limite = _LIMITES.get(campo)
    if limite:
        texto = texto[:limite].strip()
    return texto or None


def campos_entrega(entrega: "ProtocoloEntregaInput", setor: str = "") -> Dict[str, Any]:
    """Valores de tabProtocolos gravados na entrega (mesmos usados no texto do andamento)."""
    recebim = _parse_date_for_mysql(entrega.data_entrega) or date.today()
    return {
        "RetiradaNome": _texto("RetiradaNome", entrega.entregue_para),
        "RetiradaPonto": _texto("RetiradaPonto", _format_ponto_field(entrega.nr_ponto)),
        "RecebimData": recebim,
        "PontoEntrega": _texto("PontoEntrega", _format_ponto_field(entrega.entregue_por)),
        "SetorEntrega": _texto("SetorEntrega", entrega.setor or setor),
        "ArmazenadoEm": _texto("ArmazenadoEm", entrega.armazenado_em),
        "ContatoRecebim": _texto("ContatoRecebim", entrega.recado_com),
    }


def texto_andamento_entregue(
    entrega: "ProtocoloEntregaInput",
    obs: str = "",
    setor: str = "",
    agora: Optional[datetime] = None,
) -> str:
    """Observação do andamento Entregue no formato do Access (CriarTramitaçao)."""
    agora = agora or datetime.now()
    c = campos_entrega(entrega, setor)
    recebim = c["RecebimData"]
    em = recebim.strftime("%d/%m/%Y") if hasattr(recebim, "strftime") else str(recebim or "")
    hora = f"{agora.hour:02d}h{agora.minute:02d}"
    linhas = [
        f"Entregue para: {c['RetiradaNome'] or ''}",
        f"Ponto: {c['RetiradaPonto'] or ''}",
        f"Em: {em}    {hora}",
        f"Entregue por: {c['PontoEntrega'] or ''}",
        f"Setor: {c['SetorEntrega'] or ''}",
        (obs or "").replace(CRLF, "\n").replace("\r", "\n").replace("\n", CRLF),
    ]
    return CRLF.join(linhas)


def obs_andamento(
    situacao: str,
    obs: str,
    *,
    setor: str = "",
    entrega: Optional[Any] = None,
) -> str:
    """Observação gravada no andamento: Entregue no formato do Access; demais com a hora."""
    if (situacao or "").strip() in _DELIVERED and entrega is not None:
        if not isinstance(entrega, ProtocoloEntregaInput):
            dados = entrega.model_dump() if hasattr(entrega, "model_dump") else dict(entrega)
            entrega = ProtocoloEntregaInput.model_validate(dados)
        return texto_andamento_entregue(entrega, obs, setor)
    return format_andamento_obs(obs)


def apply_protocolo_on_andamento(
    cursor,
    nro: int,
    ano: int,
    situacao: str,
    *,
    obs: str = "",
    ponto: str = "",
    setor: str = "",
    entrega: Optional[ProtocoloEntregaInput] = None,
) -> bool:
    """
    Grava campos de entrega/cancelamento em tabProtocolos.
    Retorna True se houve UPDATE aplicável à situação.
    """
    situ = (situacao or "").strip()

    if situ in _CANCELED:
        cursor.execute(
            """
            UPDATE tabProtocolos SET
                CancelamentoMotivo = %s,
                CancelamentoPonto = %s,
                CancelamentoSetor = %s,
                CancelamentoData = %s
            WHERE NroProtocolo = %s AND AnoProtocolo = %s
            """,
            (
                (obs or "").strip(),
                _texto("CancelamentoPonto", ponto),
                _texto("CancelamentoSetor", setor),
                date.today(),
                nro,
                ano,
            ),
        )
        return True

    if situ in _DELIVERED:
        if entrega is None:
            raise ValueError(
                "Dados de entrega (protocolo_entrega) são obrigatórios para andamento Entregue."
            )
        c = campos_entrega(entrega, setor)
        # ArmazenadoEm / ContatoRecebim: só quando informados (no Access são da Conclusão).
        cursor.execute(
            """
            UPDATE tabProtocolos SET
                RetiradaNome = %s,
                RetiradaPonto = %s,
                RecebimData = %s,
                PontoEntrega = %s,
                SetorEntrega = %s,
                ArmazenadoEm = COALESCE(%s, ArmazenadoEm),
                ContatoRecebim = COALESCE(%s, ContatoRecebim)
            WHERE NroProtocolo = %s AND AnoProtocolo = %s
            """,
            (
                c["RetiradaNome"],
                c["RetiradaPonto"],
                c["RecebimData"],
                c["PontoEntrega"],
                c["SetorEntrega"],
                c["ArmazenadoEm"],
                c["ContatoRecebim"],
                nro,
                ano,
            ),
        )
        return True

    return False
