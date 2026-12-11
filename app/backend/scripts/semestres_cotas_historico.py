#!/usr/bin/env python3
"""Cria semestres de cota passados como 'fechado' e recalcula o consumo a partir de tabProtocolos.

Uso: python scripts/semestres_cotas_historico.py --de 2021/1 --ate 2025/2 [--force] [--dry-run]

Só grava no MySQL (tabCotaSemestre/Movimento/Cliente). Não altera o semestre aberto:
recusa semestres que terminem depois do início dele. Gráfica Rápida não existe no histórico.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


def _parse_semestre(texto: str) -> tuple[int, int]:
    ano, _, numero = texto.partition("/")
    if not ano.isdigit() or numero not in ("1", "2"):
        raise argparse.ArgumentTypeError(f"Semestre inválido: {texto!r} (use AAAA/1 ou AAAA/2)")
    return int(ano), int(numero)


def semestres_entre(de: tuple[int, int], ate: tuple[int, int]) -> list[tuple[int, int]]:
    result = []
    ano, numero = de
    while (ano, numero) <= ate:
        result.append((ano, numero))
        ano, numero = (ano, 2) if numero == 1 else (ano + 1, 1)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--de", type=_parse_semestre, required=True)
    parser.add_argument("--ate", type=_parse_semestre, required=True)
    parser.add_argument("--force", action="store_true", help="recalcula semestres já preenchidos")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    from database import db
    from services.cliente_cota_service import (
        LIMITE_OS_DEPUTADO_PADRAO,
        LIMITE_SP_DEPUTADO_PADRAO,
        _semestre_bounds,
        _semestre_has_backfill,
        backfill_consumo_cotas,
        id_semestre_aberto,
    )

    aberto_id = id_semestre_aberto()
    inicio_aberto = None
    if aberto_id is not None:
        rows = db.execute_query(
            "SELECT DataInicio FROM tabCotaSemestre WHERE ID = %s", (aberto_id,)
        )
        inicio_aberto = rows[0]["DataInicio"] if rows else None

    for ano, numero in semestres_entre(args.de, args.ate):
        rotulo = f"{ano}/{numero}"
        inicio, fim = _semestre_bounds(ano, numero)
        if inicio_aberto is not None and fim >= inicio_aberto:
            print(f"{rotulo}: ignorado (sobrepõe o semestre aberto)")
            continue

        rows = db.execute_query(
            "SELECT ID, Status FROM tabCotaSemestre WHERE Ano = %s AND NumeroSemestre = %s",
            (ano, numero),
        )
        if rows and str(rows[0]["Status"]) == "aberto":
            print(f"{rotulo}: ignorado (está aberto)")
            continue
        if rows and not args.force and _semestre_has_backfill(int(rows[0]["ID"])):
            print(f"{rotulo}: já preenchido (use --force para recalcular)")
            continue
        if args.dry_run:
            print(f"{rotulo}: seria {'recalculado' if rows else 'criado'} ({inicio} a {fim})")
            continue

        if not rows:
            db.execute_query(
                """
                INSERT INTO tabCotaSemestre (
                    Ano, NumeroSemestre, DataInicio, DataFim,
                    LimiteOsDeputado, LimiteSpDeputado, Status
                ) VALUES (%s, %s, %s, %s, %s, %s, 'fechado')
                """,
                (ano, numero, inicio, fim, LIMITE_OS_DEPUTADO_PADRAO, LIMITE_SP_DEPUTADO_PADRAO),
            )
            rows = db.execute_query(
                "SELECT ID FROM tabCotaSemestre WHERE Ano = %s AND NumeroSemestre = %s",
                (ano, numero),
            )
        semestre_id = int(rows[0]["ID"])
        result = backfill_consumo_cotas(
            semestre_id=semestre_id, data_inicio=inicio, data_fim=fim, force=True
        )
        print(
            f"{rotulo}: {result.protocolos_lidos} protocolos, "
            f"{result.movimentos_inseridos} movimentos, {result.clientes_atualizados} clientes"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
