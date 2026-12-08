"""Bloqueio de saída ao SEFOC para produtos que exigem máquina de impressão."""
from __future__ import annotations

import unicodedata

from fastapi import HTTPException


def _normalize(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).casefold().split())


def validate_maquina_saida_sefoc(cursor, nro: int, ano: int, situacao: str, setor: str) -> None:
    """Valida com os dados persistidos, na mesma transação do andamento."""
    if _normalize(situacao) != "saida p/" or _normalize(setor) != "sefoc":
        return

    cursor.execute(
        """
        SELECT d.TipoPublicacaoLink, d.MaquinaLink
        FROM tabDetalhesServico d
        WHERE d.NroProtocoloLinkDet = %s AND d.AnoProtocoloLinkDet = %s
        """,
        (nro, ano),
    )
    for row in cursor.fetchall() or []:
        if _normalize(row.get("MaquinaLink")) not in ("", "ignorada"):
            continue
        # Parâmetro usa a collation do catálogo, mesmo que os detalhes legados usem outra.
        produto = " ".join(str(row.get("TipoPublicacaoLink") or "").split())
        cursor.execute(
            """
            SELECT 1 FROM tabSystemCatalog
            WHERE Categoria = 'produto' AND Rotulo = %s AND MaquinaObrigatoria = 1
            LIMIT 1
            """,
            (produto,),
        )
        if cursor.fetchone():
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "MAQUINA_OBRIGATORIA",
                    "nr_os": nro,
                    "ano": ano,
                    "produto": produto,
                    "message": (
                        f"OS {nro}/{ano}: o produto {produto} exige máquina definida. "
                        "Defina a máquina em que o trabalho será impresso ou dê saída para o setor "
                        "SEGEP, responsável por essa definição, antes de dar saída para o SEFOC."
                    ),
                },
            )
