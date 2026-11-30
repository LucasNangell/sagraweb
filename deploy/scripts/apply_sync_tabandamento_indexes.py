#!/usr/bin/env python3
"""
Índices de tabAndamento para o sync (0.139.0) — idempotente e com espera curta de lock.

  1. Cria idx_andamento_data (Data): janela de 15 dias do sync, formatação e monitor.
  2. Remove idx_andamento_os_ultimo_data, que tem exatamente as mesmas colunas de
     idx_andamento_os_operacional (só remove depois de conferir as colunas).

As duas operações são online (ALGORITHM=INPLACE, LOCK=NONE), mas precisam de um
metadata lock exclusivo por um instante. Enquanto esperam por ele, novas consultas
em tabAndamento também esperam. Para a web não sentir:
  - antes de cada tentativa o script observa a tabela por --observar segundos e só
    executa se nenhuma transação segurar tabAndamento por mais de --lock-wait s
    (senão nem tenta: não há espera nenhuma para a web);
  - cada tentativa espera no máximo --lock-wait segundos; depois --pausa e repete.

Pré-requisito: o SAGRA-SyncAndamentos 0.139.0+ em execução. As versões anteriores
mantêm uma transação de leitura aberta por ~30 s e a espera sempre estoura.

Uso (no servidor ou em máquina com o config/.env de produção):
  python deploy/scripts/apply_sync_tabandamento_indexes.py --dry-run
  python deploy/scripts/apply_sync_tabandamento_indexes.py
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app" / "backend"))

import pymysql  # noqa: E402

from config_manager import config_manager  # noqa: E402

NOVO = ("idx_andamento_data", "Data")
DUPLICADO = "idx_andamento_os_ultimo_data"
REFERENCIA = "idx_andamento_os_operacional"


def _indices(cur) -> dict[str, str]:
    cur.execute(
        """
        SELECT INDEX_NAME, GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX)
        FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabandamento'
        GROUP BY INDEX_NAME
        """
    )
    return {str(r[0]): str(r[1]) for r in cur.fetchall()}


def _transacoes_longas(cur) -> list[tuple]:
    cur.execute(
        """
        SELECT x.trx_mysql_thread_id, TIMESTAMPDIFF(SECOND, x.trx_started, NOW()), p.HOST, p.COMMAND
        FROM information_schema.innodb_trx x
        LEFT JOIN information_schema.PROCESSLIST p ON p.ID = x.trx_mysql_thread_id
        WHERE x.trx_started < NOW() - INTERVAL 5 SECOND
        ORDER BY x.trx_started
        """
    )
    return list(cur.fetchall())


def _idade_max_holders(cur) -> int | None:
    """Maior idade (s) de transação que segura metadata lock em tabandamento.

    None = sem acesso a performance_schema; usa então qualquer transação aberta.
    """
    try:
        cur.execute(
            """
            SELECT COALESCE(MAX(TIMESTAMPDIFF(SECOND, x.trx_started, NOW())), 0)
            FROM performance_schema.metadata_locks m
            JOIN performance_schema.threads t ON t.THREAD_ID = m.OWNER_THREAD_ID
            JOIN information_schema.innodb_trx x ON x.trx_mysql_thread_id = t.PROCESSLIST_ID
            WHERE m.OBJECT_TYPE = 'TABLE' AND m.OBJECT_SCHEMA = DATABASE()
              AND m.OBJECT_NAME = 'tabandamento' AND m.LOCK_STATUS = 'GRANTED'
              AND t.PROCESSLIST_ID <> CONNECTION_ID()
            """
        )
    except pymysql.err.MySQLError:
        cur.execute(
            """
            SELECT COALESCE(MAX(TIMESTAMPDIFF(SECOND, trx_started, NOW())), 0)
            FROM information_schema.innodb_trx WHERE trx_mysql_thread_id <> CONNECTION_ID()
            """
        )
    return int(cur.fetchone()[0] or 0)


def _tabela_livre(cur, observar: float, limite: int) -> bool:
    """Observa a tabela e diz se as transações que a seguram são todas curtas."""
    pior = 0
    fim = time.time() + max(0.0, observar)
    while True:
        pior = max(pior, _idade_max_holders(cur))
        if pior > limite or time.time() >= fim:
            break
        time.sleep(2)
    if pior > limite:
        print(f"    tabela segura por transação de {pior}s (> {limite}s): não executa para não travar a web")
        for trx in _transacoes_longas(cur):
            print(f"      transação aberta: thread={trx[0]} idade={trx[1]}s host={trx[2]} cmd={trx[3]}")
        return False
    print(f"    tabela livre (maior transação observada: {pior}s)")
    return True


def _ddl_com_retentativa(
    cur, ddl: str, tentativas: int, pausa: float, observar: float, limite: int
) -> bool:
    for n in range(1, tentativas + 1):
        if not _tabela_livre(cur, observar, limite):
            if n < tentativas:
                print(f"    tentativa {n}/{tentativas} adiada; nova observação em {pausa:.0f}s")
                time.sleep(pausa)
            continue
        inicio = time.time()
        try:
            cur.execute(ddl)
            print(f"    ok em {time.time() - inicio:.1f}s")
            return True
        except pymysql.err.OperationalError as exc:
            if exc.args and exc.args[0] == 1205:
                print(f"    tentativa {n}/{tentativas}: tabela ocupada (lock wait); nova tentativa em {pausa:.0f}s")
                for trx in _transacoes_longas(cur):
                    print(f"      transação aberta: thread={trx[0]} idade={trx[1]}s host={trx[2]} cmd={trx[3]}")
                time.sleep(pausa)
                continue
            raise
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--dry-run", action="store_true", help="só mostra o que faria")
    parser.add_argument("--lock-wait", type=int, default=8, help="espera máxima por lock em cada tentativa (s)")
    parser.add_argument("--tentativas", type=int, default=6)
    parser.add_argument("--pausa", type=float, default=20.0)
    parser.add_argument(
        "--observar", type=float, default=40.0,
        help="segundos observando a tabela antes de cada tentativa (cobre um ciclo do sync)",
    )
    args = parser.parse_args()

    password = config_manager.get("db_password") or ""
    host = config_manager.get("db_host", "127.0.0.1")
    port = int(config_manager.get("db_port", 3306))
    user = config_manager.get("db_user", "usr_sagraweb")
    db_name = config_manager.get("db_name", "sagrafulldb")
    print(f"Conectando em {host}:{port}/{db_name} como {user}...")
    conn = pymysql.connect(
        host=host, port=port, user=user, password=password, database=db_name,
        charset="utf8mb4", autocommit=True, read_timeout=1800,
    )
    ok = True
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION lock_wait_timeout = %s", (max(1, args.lock_wait),))
            idx = _indices(cur)
            print(f"Índices atuais: {sorted(idx)}")

            nome, coluna = NOVO
            if nome in idx:
                print(f"  OK já existe: {nome} ({idx[nome]})")
            else:
                ddl = f"ALTER TABLE tabAndamento ADD INDEX {nome} (`{coluna}`), ALGORITHM=INPLACE, LOCK=NONE"
                print(f"  + {ddl}")
                if not args.dry_run:
                    ok = _ddl_com_retentativa(
                        cur, ddl, args.tentativas, args.pausa, args.observar, args.lock_wait
                    ) and ok

            idx = _indices(cur)
            dup, ref = idx.get(DUPLICADO), idx.get(REFERENCIA)
            if not dup:
                print(f"  OK já removido: {DUPLICADO}")
            elif dup != ref:
                print(f"  NÃO remove {DUPLICADO}: colunas diferentes de {REFERENCIA} ({dup} x {ref})")
            else:
                ddl = f"ALTER TABLE tabAndamento DROP INDEX {DUPLICADO}, ALGORITHM=INPLACE, LOCK=NONE"
                print(f"  - {ddl}  (igual a {REFERENCIA}: {ref})")
                if not args.dry_run:
                    ok = _ddl_com_retentativa(
                        cur, ddl, args.tentativas, args.pausa, args.observar, args.lock_wait
                    ) and ok

            if not args.dry_run:
                print(f"Índices finais: {_indices(cur)}")
    finally:
        conn.close()
    print("CONCLUÍDO" if ok else "INCOMPLETO: rode de novo mais tarde (veja as transações abertas acima)")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
