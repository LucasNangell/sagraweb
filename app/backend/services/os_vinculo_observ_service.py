"""Notas de grupo no Observ; vínculos ficam apenas no MySQL."""
from __future__ import annotations

import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

CRLF = "\r\n"  # vbCrLf
SEPARADOR = "-------"
TITULO = "Grupo de OS's"
_BLOCO_AUTOMATICO = re.compile(
    r"(?m)^Grupo de OS's[ \t]*\r?\n"
    r"(?:OS [0-9]+/[0-9]{2} \(\)[ \t]*\r?\n){2,}"
    r"-------[ \t]*(?=\r?$)"
)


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


def acrescentar_observ(observ: Optional[str], nota: str) -> Optional[str]:
    """Substitui apenas blocos automáticos e preserva as demais observações."""
    atual = observ or ""
    if _BLOCO_AUTOMATICO.search(atual):
        trechos = (parte.strip("\r\n") for parte in _BLOCO_AUTOMATICO.split(atual))
        texto = CRLF.join(parte for parte in trechos if parte)
    else:
        texto = atual
    if not texto.strip():
        texto = ""
    depois = (texto + CRLF if texto.strip() and nota else texto) + nota
    if _normalizar(depois) == _normalizar(atual):
        return None
    return depois


def aplicar_grupo_cursor(cursor: Any, *, nro: int, ano: int, ponto: Optional[str] = None) -> list[tuple[int, int]]:
    """Registra a composição atual do componente em cada uma de suas OSs."""
    cursor.execute("""
        SELECT os_principal_numero AS principal_num, os_principal_ano AS principal_ano,
               os_vinculada_numero AS vinc_num, os_vinculada_ano AS vinc_ano
        FROM tabOSVinculadas
    """)
    grafo: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for row in cursor.fetchall():
        a = (int(row['principal_num']), int(row['principal_ano']))
        b = (int(row['vinc_num']), int(row['vinc_ano']))
        grafo.setdefault(a, set()).add(b)
        grafo.setdefault(b, set()).add(a)
    membros: set[tuple[int, int]] = set()
    pendentes = [(nro, ano)]
    while pendentes:
        membro = pendentes.pop()
        if membro not in membros:
            membros.add(membro)
            pendentes.extend(grafo.get(membro, ()))
    ordenados = sorted(membros)
    linhas = [TITULO] + [f"OS {_os_curta(num, yr)} ()" for num, yr in ordenados] + [SEPARADOR]
    nota = CRLF.join(linhas) if len(membros) > 1 else ""
    alterados = []
    for num, yr in sorted(membros):
        if aplicar_nota_grupo_cursor(cursor, alvo_nro=num, alvo_ano=yr, nota=nota, ponto=ponto):
            alterados.append((num, yr))
    return alterados


def aplicar_nota_grupo_cursor(
    cursor: Any,
    *,
    alvo_nro: int,
    alvo_ano: int,
    nota: str,
    ponto: Optional[str] = None,
) -> bool:
    """Põe a nota no Observ da OS alvo (MySQL). True quando o Observ mudou."""
    cursor.execute(
        """
        SELECT Observ FROM tabDetalhesServico
        WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s
        LIMIT 1 FOR UPDATE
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
    depois = acrescentar_observ(antes, nota)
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
