"""Nota "Grupo de OS's" que o Access põe no Observ ao vincular (botão Desmembrar/Vincular).

Access (formPrincipalDetalhesAndInicial, intDuplicarDesmembrarOS = 2):

    "Grupo de OS's" & vbCrLf &
    "OS " & strOSatual & " ()" & vbCrLf &
    "OS " & nova & "/" & Right$(ano, 2) & " () " & vbCrLf &
    "-------"

no início do Observ (tabDetalhesServico) da OS nova. Só o Observ vai para o MDB;
o vínculo (tabOSVinculadas) é exclusivo do MySQL.
"""
from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

CRLF = "\r\n"  # vbCrLf
SEPARADOR = "-------"
TITULO = "Grupo de OS's"


def _os_curta(nro: int, ano: int) -> str:
    return f"{int(nro)}/{str(int(ano))[-2:]}"


def nota_grupo_os(atual_nro: int, atual_ano: int, nova_nro: int, nova_ano: int) -> str:
    """Texto exato do Access (inclusive o espaço depois do segundo "()")."""
    return (
        TITULO
        + CRLF
        + f"OS {_os_curta(atual_nro, atual_ano)} ()"
        + CRLF
        + f"OS {_os_curta(nova_nro, nova_ano)} () "
        + CRLF
        + SEPARADOR
    )


def _normalizar(texto: str) -> str:
    return texto.replace("\r\n", "\n").replace("\r", "\n")


def prefixar_observ(observ: Optional[str], nota: str) -> Optional[str]:
    """Observ com a nota no topo, como o Access; None se a nota já estiver lá."""
    atual = observ or ""
    if _normalizar(nota).strip() in _normalizar(atual):
        return None
    if not atual.strip():
        return nota
    return nota + CRLF + atual


def aplicar_nota_grupo_cursor(
    cursor: Any,
    *,
    alvo_nro: int,
    alvo_ano: int,
    atual_nro: int,
    atual_ano: int,
    ponto: Optional[str] = None,
) -> bool:
    """Põe a nota no Observ da OS alvo (MySQL). True quando o Observ mudou."""
    cursor.execute(
        """
        SELECT Observ FROM tabDetalhesServico
        WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s
        LIMIT 1
        """,
        (int(alvo_nro), int(alvo_ano)),
    )
    row = cursor.fetchone()
    if row is None:
        logger.warning(
            "Vínculo: OS %s/%s sem tabDetalhesServico; nota do grupo não gravada.",
            alvo_nro,
            alvo_ano,
        )
        return False
    antes = row.get("Observ") if isinstance(row, dict) else row[0]
    nota = nota_grupo_os(atual_nro, atual_ano, alvo_nro, alvo_ano)
    depois = prefixar_observ(antes, nota)
    if depois is None:
        return False
    cursor.execute(
        """
        UPDATE tabDetalhesServico SET Observ = %s
        WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s
        """,
        (depois, int(alvo_nro), int(alvo_ano)),
    )
    from routers.os_audit_service import log_observ_grupo

    log_observ_grupo(
        cursor,
        nro=int(alvo_nro),
        ano=int(alvo_ano),
        antes=antes or "",
        depois=depois,
        ponto=ponto,
    )
    return True
