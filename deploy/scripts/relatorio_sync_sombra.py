#!/usr/bin/env python3
"""
Relatório do consumidor de eventos em modo sombra (E3) — só leitura.

Responde ao critério de saída da E3 (docs/PLANO_SYNC_ORIENTADO_A_EVENTOS.md, seção 5):
  - tudo o que o sync atual gravou tinha um evento? (sync_cobertura)
  - a decisão do consumidor teria sido a mesma? (sync_cobertura.concorda e sync_sombra)
  - as diferenças estão explicadas? (lista das divergências e das gravações sem evento)

Uso (com o config/.env do ambiente que se quer ver):
  python deploy/scripts/relatorio_sync_sombra.py --horas 24
  python deploy/scripts/relatorio_sync_sombra.py --horas 168 --detalhes 50
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app" / "backend"))

import pymysql  # noqa: E402

from config_manager import config_manager  # noqa: E402


def _q(cur, sql, params=()):
    cur.execute(sql, params)
    return list(cur.fetchall())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--horas", type=float, default=24.0)
    parser.add_argument("--detalhes", type=int, default=20, help="linhas de detalhe por seção")
    args = parser.parse_args()

    conn = pymysql.connect(
        host=config_manager.get("db_host", "127.0.0.1"),
        port=int(config_manager.get("db_port", 3306)),
        user=config_manager.get("db_user", "usr_sagraweb"),
        password=config_manager.get("db_password") or "",
        database=config_manager.get("db_name", "sagrafulldb"),
        charset="utf8mb4", autocommit=True, read_timeout=120,
    )
    h = args.horas
    n = max(1, args.detalhes)
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            print(f"== Consumidor de eventos — últimas {h:g} h ==\n")
            for row in _q(
                cur,
                "SELECT instancia, modo, versao, heartbeat, TIMESTAMPDIFF(SECOND, heartbeat, NOW(6)), "
                "pendentes, idade_pendente_s, em_erro, os_processadas, eventos_processados, "
                "verificacoes, divergencias, cobertura_sem_evento, erros, ultimo_erro "
                "FROM sync_consumidor_estado ORDER BY heartbeat DESC",
            ):
                print(
                    f"instância {row[0]} modo={row[1]} v{row[2]} heartbeat há {row[4]}s | "
                    f"pendentes={row[5]} (mais antigo {row[6]}s) em_erro={row[7]} | "
                    f"OS={row[8]} eventos={row[9]} verificações={row[10]} divergências={row[11]} "
                    f"sem_evento={row[12]} erros={row[13]}"
                )
                if row[14]:
                    print(f"   último erro: {row[14]}")

            print("\n-- Eventos recebidos por status/origem/tabela --")
            for row in _q(
                cur,
                "SELECT status, origem, tabela, operacao, COUNT(*) FROM sync_eventos "
                "WHERE recebido_em >= NOW() - INTERVAL %s HOUR GROUP BY 1,2,3,4 ORDER BY 5 DESC",
                (h,),
            ):
                print(f"  {row[0]:<10} {row[1]:<13} {row[2]:<20} {row[3]}  {row[4]}")

            print("\n-- Decisões da sombra (por resultado da verificação) --")
            for row in _q(
                cur,
                "SELECT resultado, COUNT(*), SUM(n_acoes), ROUND(AVG(duracao_ms)) FROM sync_sombra "
                "WHERE criado_em >= NOW() - INTERVAL %s HOUR GROUP BY 1 ORDER BY 2 DESC",
                (h,),
            ):
                print(f"  {row[0]:<14} OS={row[1]} ações={row[2]} tempo médio={row[3]} ms")

            print("\n-- Gravações do sync atual × eventos (cobertura) --")
            for row in _q(
                cur,
                "SELECT sentido, tabela, acao, resultado, COUNT(*), SUM(concorda = 1), SUM(concorda = 0) "
                "FROM sync_cobertura WHERE gravado_em >= NOW() - INTERVAL %s HOUR "
                "GROUP BY 1,2,3,4 ORDER BY 1,2,3,4",
                (h,),
            ):
                print(
                    f"  {row[0]:<15} {row[1]:<20} {row[2]:<8} {row[3]:<11} {row[4]:>5}"
                    f"  mesma decisão={row[5] or 0} outra decisão={row[6] or 0}"
                )

            print(f"\n-- Gravações sem evento (até {n}) --")
            for row in _q(
                cur,
                "SELECT gravado_em, tabela, acao, chave, campos, banco FROM sync_cobertura "
                "WHERE resultado = 'sem_evento' AND gravado_em >= NOW() - INTERVAL %s HOUR "
                "ORDER BY id DESC LIMIT %s",
                (h, n),
            ):
                print(f"  {row[0]:%d/%m %H:%M:%S} {row[1]} {row[2]} {row[3]} {row[4] or ''} {row[5] or ''}")

            print(f"\n-- Decisão diferente da do sync atual (até {n}) --")
            for row in _q(
                cur,
                "SELECT gravado_em, tabela, acao, chave, campos, sombra_acao FROM sync_cobertura "
                "WHERE concorda = 0 AND gravado_em >= NOW() - INTERVAL %s HOUR ORDER BY id DESC LIMIT %s",
                (h, n),
            ):
                print(f"  {row[0]:%d/%m %H:%M:%S} {row[1]} {row[2]} {row[3]} {row[4] or ''} -> sombra: {row[5]}")

            print(f"\n-- Verificações 'diferente' (até {n}) --")
            for row in _q(
                cur,
                "SELECT criado_em, nro, ano, acoes, detalhe FROM sync_sombra "
                "WHERE resultado = 'diferente' AND criado_em >= NOW() - INTERVAL %s HOUR "
                "ORDER BY id DESC LIMIT %s",
                (h, n),
            ):
                try:
                    dif = json.loads(row[4] or "{}").get("diferencas") or []
                except ValueError:
                    dif = []
                itens = "; ".join(
                    f"{d.get('t')} {d.get('k')}{'.' + d['c'] if d.get('c') else ''} {d.get('a')}" for d in dif[:5]
                )
                print(f"  {row[0]:%d/%m %H:%M:%S} OS {row[1]}/{row[2]} [{row[3]}] {itens}")

            print(f"\n-- Conflitos (até {n}) --")
            for row in _q(
                cur,
                "SELECT criado_em, nro, ano, tabela, chave, campo, valor_mdb, valor_mysql, valor_baseline "
                "FROM sync_conflitos WHERE criado_em >= NOW() - INTERVAL %s HOUR ORDER BY id DESC LIMIT %s",
                (h, n),
            ):
                print(
                    f"  {row[0]:%d/%m %H:%M:%S} OS {row[1]}/{row[2]} {row[3]} {row[4]} {row[5] or ''}: "
                    f"mdb={str(row[6])[:40]!r} mysql={str(row[7])[:40]!r} base={str(row[8])[:40]!r}"
                )
    except pymysql.err.ProgrammingError as exc:
        print(f"Tabelas do consumidor ainda não existem (SYNC_EVENTOS_MODO=sombra cria): {exc}")
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
