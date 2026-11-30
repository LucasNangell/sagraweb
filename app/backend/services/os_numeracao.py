"""Numeração de OS nova igual à do Access.

O Access (``NovoProtocolo``) usa o maior número do ano no próprio MDB + 1, com a faixa da
Papelaria a partir de 5001. A Web precisa olhar o MySQL **e** o MDB da faixa para não
reusar um número que o Access já deu (ou vai dar) a outra OS.

Consulta ao MDB é só leitura e nunca derruba a criação: se o MDB não responder, segue
só com o MySQL (a gravação no MDB tem a proteção contra colisão).
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional, Tuple

logger = logging.getLogger(__name__)

PAPELARIA_LIMITE = 5000
PAPELARIA_INICIO = 5001
NORMAL_INICIO = 1

ConsultaMdb = Optional[Tuple[int, bool]]


def e_papelaria(nro: Optional[int]) -> bool:
    try:
        return nro is not None and int(nro) >= PAPELARIA_LIMITE
    except (TypeError, ValueError):
        return False


def consultar_mdb(ano: int, papelaria: bool, sugerido: Optional[int] = None) -> ConsultaMdb:
    """(maior número do ano na faixa no MDB, sugerido existe no MDB) ou None se indisponível."""
    try:
        from routers.mdb_writer import mdb_numeracao_os

        return mdb_numeracao_os(int(ano), papelaria, sugerido)
    except Exception as exc:  # pragma: no cover - defensivo
        logger.warning("Numeração de OS sem o MDB: %s", exc)
        return None


def _faixa_sql(papelaria: bool) -> str:
    return f"NroProtocolo >= {PAPELARIA_LIMITE}" if papelaria else f"NroProtocolo < {PAPELARIA_LIMITE}"


def _sugestao_na_faixa(sugerido: Optional[int], papelaria: bool) -> bool:
    if not sugerido:
        return False
    sugerido = int(sugerido)
    if papelaria:
        return sugerido >= PAPELARIA_INICIO
    return NORMAL_INICIO <= sugerido < PAPELARIA_LIMITE


def proximo_numero_os(
    consultar: Callable[[str, tuple], Optional[dict]],
    ano: int,
    papelaria: bool,
    sugerido: Optional[int] = None,
    mdb: Any = "consultar",
) -> Tuple[int, bool]:
    """Número da OS nova e se a sugestão foi aceita.

    ``consultar(sql, params)`` devolve a primeira linha (dict) do MySQL. ``mdb`` é o resultado
    de :func:`consultar_mdb` já obtido (ou None); por padrão consulta aqui.
    A sugestão só é aceita se estiver na faixa e livre no MySQL e no MDB.
    """
    ano = int(ano)
    if mdb == "consultar":
        mdb = consultar_mdb(ano, papelaria, sugerido)

    row = consultar(
        f"SELECT MAX(NroProtocolo) AS max_id FROM tabProtocolos WHERE AnoProtocolo = %s AND {_faixa_sql(papelaria)}",
        (ano,),
    )
    max_mysql = int(row["max_id"]) if row and row.get("max_id") is not None else 0
    max_mdb = int(mdb[0]) if mdb else 0
    inicio = PAPELARIA_INICIO if papelaria else NORMAL_INICIO
    proximo = max(max_mysql + 1, max_mdb + 1, inicio)

    if _sugestao_na_faixa(sugerido, papelaria):
        sugerido = int(sugerido)
        livre_mdb = not (mdb and mdb[1])
        if livre_mdb:
            ocupado = consultar(
                "SELECT 1 AS ok FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
                (sugerido, ano),
            )
            if not ocupado:
                return sugerido, True
    return proximo, False


def consultar_por_cursor(cursor) -> Callable[[str, tuple], Optional[dict]]:
    def _consultar(sql: str, params: tuple) -> Optional[dict]:
        cursor.execute(sql, params)
        return cursor.fetchone()

    return _consultar
