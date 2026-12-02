#!/usr/bin/env python3
"""
Saneamento de papel/cores/acabamentos em tabDetalhesServico (MySQL → MDB).

Corrige só resíduos da Web antiga (ver app/backend/services/os_legacy_saneamento.py):
  - LF/CR soltos nos memos → CRLF;
  - prefixo "Arquivo:" em PapelDescricao/CoresDescricao e invólucro "Arquivo:" no DescAcabamento;
  - itens repetidos em DescAcabamento (lista simples).
OS Entregue/Cancelada ficam de fora (a menos que --incluir-finalizadas).

Uso:
  python scripts/sanear_legado_detalhes.py --dry-run [--ano 2026] [--csv relatorio.csv] [--detalhe]
  python scripts/sanear_legado_detalhes.py --apply --backup backup.csv [--ano 2026] [--ponto 918713]
  python scripts/sanear_legado_detalhes.py --dry-run --config-dir "//servidor/Sagra Web/shared/config"

--apply grava, por OS e numa transação: os campos no MySQL (só se ainda estiverem iguais ao
lido), uma linha de auditoria por campo em tab_os_audit_log e, se havia snapshot legado
coerente, o snapshot novo. Depois replica no MDB só os campos alterados.
O CSV de backup (valores anteriores) é gravado ANTES de qualquer alteração.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"
CWD = Path.cwd()  # caminhos de --csv/--backup são relativos a quem chamou

# --config-dir precisa valer antes de importar config_manager/database.
for _i, _arg in enumerate(sys.argv):
    if _arg == "--config-dir" and _i + 1 < len(sys.argv):
        os.environ["SAGRA_CONFIG_DIR"] = str((CWD / sys.argv[_i + 1]).resolve())
    elif _arg.startswith("--config-dir="):
        os.environ["SAGRA_CONFIG_DIR"] = str((CWD / _arg.split("=", 1)[1]).resolve())
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from database import db  # noqa: E402
from routers.os_audit_service import _entry, ensure_audit_table, insert_entries  # noqa: E402
from services.os_especificacao_service import (  # noqa: E402
    SNAPSHOT_FIELDS,
    _load_snapshot,
    save_legacy_snapshot,
)
from services.os_legacy_saneamento import (  # noqa: E402
    MEMO_FIELDS,
    sanear_detalhes,
    snapshot_deve_acompanhar,
)

CAMPOS = tuple(dict.fromkeys((*SNAPSHOT_FIELDS, *MEMO_FIELDS)))
FINALIZADAS = ("Entregue", "Cancelada", "Cancelado")


def _carregar(ano: int | None, incluir_finalizadas: bool) -> list[dict]:
    cols = ", ".join(f"d.{c}" for c in CAMPOS)
    where = []
    params: list = []
    if ano:
        where.append("d.AnoProtocoloLinkDet = %s")
        params.append(ano)
    if not incluir_finalizadas:
        where.append(
            "NOT EXISTS (SELECT 1 FROM tabAndamento a WHERE a.NroProtocoloLink = d.NroProtocoloLinkDet "
            "AND a.AnoProtocoloLink = d.AnoProtocoloLinkDet AND a.UltimoStatus = 1 "
            f"AND a.SituacaoLink IN ({', '.join(['%s'] * len(FINALIZADAS))}))"
        )
        params.extend(FINALIZADAS)
    sql = (
        f"SELECT d.NroProtocoloLinkDet AS nro, d.AnoProtocoloLinkDet AS ano, {cols} "
        f"FROM tabDetalhesServico d {'WHERE ' + ' AND '.join(where) if where else ''} "
        "ORDER BY d.AnoProtocoloLinkDet, d.NroProtocoloLinkDet"
    )
    return db.execute_query(sql, tuple(params)) or []


def _aplicar_os(row: dict, novos: dict, ponto: str | None) -> bool:
    nro, ano = int(row["nro"]), int(row["ano"])
    antes = {c: row.get(c) for c in CAMPOS}
    snapshot = _load_snapshot(nro, ano)
    acompanha = snapshot_deve_acompanhar(snapshot, antes)

    def _txn(cursor):
        cursor.execute(
            f"SELECT {', '.join(novos)} FROM tabDetalhesServico "
            "WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s FOR UPDATE",
            (nro, ano),
        )
        atual = cursor.fetchone() or {}
        if any(atual.get(c) != row.get(c) for c in novos):
            return False  # alguém alterou a OS depois da leitura: não sobrescreve
        sets = ", ".join(f"{c} = %s" for c in novos)
        cursor.execute(
            f"UPDATE tabDetalhesServico SET {sets} WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
            (*novos.values(), nro, ano),
        )
        ensure_audit_table(cursor)
        insert_entries(cursor, [
            _entry(nro=nro, ano=ano, acao="UPDATE", entidade="detalhes", ponto=ponto, campo=c,
                   valor_anterior=row.get(c), valor_novo=v, origem="SANEAMENTO",
                   descricao="Saneamento do formato legado (papel/cores/acabamentos)",
                   rotina="sanear_legado_detalhes")
            for c, v in novos.items()
        ])
        if acompanha:
            save_legacy_snapshot(cursor, nro=nro, ano=ano, campos={**antes, **novos}, ponto=ponto)
        return True

    (ok,) = db.execute_transaction([_txn])
    if not ok:
        print(f"  {nro}/{ano}: alterada durante o saneamento — ignorada")
        return False
    try:
        from routers.mdb_writer import sync_os_from_mysql_to_mdb

        sync_os_from_mysql_to_mdb(nro, ano, proto_fields=None, det_fields=list(novos))
    except Exception as exc:  # o MySQL já está saneado; o MDB pode ser reenviado depois
        print(f"  {nro}/{ano}: MySQL atualizado, falha ao replicar no MDB: {exc}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modo = ap.add_mutually_exclusive_group(required=True)
    modo.add_argument("--dry-run", action="store_true", help="Só relata (não grava nada)")
    modo.add_argument("--apply", action="store_true", help="Grava as correções")
    ap.add_argument("--ano", type=int, default=None)
    ap.add_argument("--incluir-finalizadas", action="store_true")
    ap.add_argument("--csv", default=None, help="Relatório das correções propostas")
    ap.add_argument("--backup", default=None, help="CSV com os valores anteriores (obrigatório no --apply)")
    ap.add_argument("--ponto", default=None, help="Ponto de quem executa (auditoria)")
    ap.add_argument("--detalhe", action="store_true")
    ap.add_argument("--config-dir", default=None,
                    help="Pasta de config (.env/config.json) a usar, ex.: a shared/config da produção")
    args = ap.parse_args()

    if args.apply and not args.backup:
        ap.error("--apply exige --backup ARQUIVO.csv")

    from config_manager import ENV_FILE, config_manager

    print(f"Config: {ENV_FILE.parent}  |  MySQL: {config_manager.get('db_host')}/{config_manager.get('db_name')}"
          f"  |  MDB: {config_manager.get_mdb_path_by_nro(1)}  |  replica MDB: {config_manager.is_mdb_write_enabled()}")
    rows = _carregar(args.ano, args.incluir_finalizadas)
    plano = []
    revisar = []
    for row in rows:
        novos, motivos, rev = sanear_detalhes(row)
        if novos:
            plano.append((row, novos, motivos))
        if rev:
            revisar.append((row, rev))

    contagem: dict[str, int] = {}
    for _, _, motivos in plano:
        for m in motivos:
            contagem[m] = contagem.get(m, 0) + 1
    print(f"OS analisadas: {len(rows)}  |  a corrigir: {len(plano)}  |  revisar manualmente: {len(revisar)}")
    for k, v in sorted(contagem.items()):
        print(f"  {k:40s} {v}")
    if args.detalhe:
        for row, novos, motivos in plano:
            print(f"  {row['nro']}/{row['ano']}  {', '.join(motivos)}")
        for row, rev in revisar:
            print(f"  {row['nro']}/{row['ano']}  REVISAR: {'; '.join(rev)}")

    linhas_csv = [
        {"nro": row["nro"], "ano": row["ano"], "campo": c, "valor_anterior": row.get(c), "valor_novo": v,
         "motivos": ",".join(motivos)}
        for row, novos, motivos in plano for c, v in novos.items()
    ]
    campos_csv = ["nro", "ano", "campo", "valor_anterior", "valor_novo", "motivos"]
    destino = args.backup if args.apply else args.csv
    if destino:
        destino = str((CWD / destino).resolve())
    if destino:
        with open(destino, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=campos_csv, delimiter=";")
            w.writeheader()
            w.writerows(linhas_csv)
        print(f"{'Backup' if args.apply else 'Relatório'}: {destino} ({len(linhas_csv)} campos)")

    if not args.apply:
        print("Dry-run: nada foi gravado.")
        return 0

    inicio = datetime.now()
    ok = 0
    for row, novos, _ in plano:
        if _aplicar_os(row, novos, args.ponto):
            ok += 1
    print(f"Aplicado em {ok}/{len(plano)} OS ({(datetime.now() - inicio).total_seconds():.1f}s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
