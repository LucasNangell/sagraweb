#!/usr/bin/env python3
"""
Diagnóstico SOMENTE LEITURA: componentes da Web x campos legados do Access (tabDetalhesServico).

Lista:
  - OS com componentes cujo legado diverge (provável edição pelo Access) e os campos;
  - memos com LF solto (o Access não exibe bem);
  - descrições com prefixo "Arquivo:" (resíduo de versões antigas da Web);
  - DescAcabamento com linhas repetidas.

Uso:
  python scripts/diag_componentes_legado.py               # resumo
  python scripts/diag_componentes_legado.py --detalhe     # lista as OS
  python scripts/diag_componentes_legado.py --ano 2026 --csv saida.csv
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"
sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

from database import db  # noqa: E402
from services.os_componentes_service import load_componentes_for_os  # noqa: E402
from services.os_especificacao_service import _load_det, _load_snapshot, resolve_especificacao  # noqa: E402
from services.os_legacy_parse import load_legacy_catalogs, norm_key, split_memo_lines  # noqa: E402

MEMOS = ("PapelDescricao", "CoresDescricao", "DescAcabamento", "Observ")
_LF_SOLTO = re.compile(r"(?<!\r)\n|\r(?!\n)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ano", type=int, default=None, help="Filtra pelo ano da OS")
    ap.add_argument("--detalhe", action="store_true")
    ap.add_argument("--csv", default=None, help="Grava as ocorrências em CSV")
    args = ap.parse_args()

    filtro = "WHERE AnoProtocoloLinkDet = %s" if args.ano else ""
    params = (args.ano,) if args.ano else ()
    cat = load_legacy_catalogs()
    ocorrencias: list[dict] = []
    resumo = Counter()

    dets = db.execute_query(
        f"SELECT NroProtocoloLinkDet AS nro, AnoProtocoloLinkDet AS ano, PapelDescricao, CoresDescricao, "
        f"DescAcabamento, Observ FROM tabDetalhesServico {filtro}",
        params,
    ) or []
    for d in dets:
        for campo in MEMOS:
            v = d.get(campo)
            if isinstance(v, str) and _LF_SOLTO.search(v):
                resumo[f"lf_solto:{campo}"] += 1
                ocorrencias.append({"nro": d["nro"], "ano": d["ano"], "tipo": "lf_solto", "campo": campo, "detalhe": ""})
        for campo in ("PapelDescricao", "CoresDescricao"):
            v = d.get(campo) or ""
            if re.search(r"(?im)^\s*arquivo\s*:", v):
                resumo[f"prefixo_arquivo:{campo}"] += 1
                ocorrencias.append({"nro": d["nro"], "ano": d["ano"], "tipo": "prefixo_arquivo", "campo": campo, "detalhe": v[:80]})
        linhas = [norm_key(ln.lstrip("-•* ")) for ln in split_memo_lines(d.get("DescAcabamento")) if ln.strip()]
        rep = [k for k, n in Counter(linhas).items() if n > 1 and k]
        if rep:
            resumo["acabamento_repetido"] += 1
            ocorrencias.append({"nro": d["nro"], "ano": d["ano"], "tipo": "acabamento_repetido", "campo": "DescAcabamento", "detalhe": "; ".join(rep)[:120]})

    comp_filtro = "AND ano_protocolo = %s" if args.ano else ""
    oss = db.execute_query(
        f"SELECT DISTINCT nro_protocolo AS nro, ano_protocolo AS ano FROM tab_os_componentes WHERE ativo = 1 {comp_filtro}",
        params,
    ) or []
    resumo["os_com_componentes"] = len(oss)
    for row in oss:
        nro, ano = int(row["nro"]), int(row["ano"])
        res = resolve_especificacao(
            nro, ano,
            rows=load_componentes_for_os(nro, ano), det=_load_det(nro, ano) or {},
            snapshot=_load_snapshot(nro, ano), catalogs=cat, fetch=False,
        )
        if res["origem"] == "access":
            resumo["componentes_divergentes"] += 1
            ocorrencias.append({"nro": nro, "ano": ano, "tipo": "componentes_divergentes", "campo": ",".join(res["diferencas"]),
                                "detalhe": "snapshot" if res["snapshot"] else "sem snapshot"})

    print("Resumo (somente leitura):")
    for k, v in sorted(resumo.items()):
        print(f"  {k:40s} {v}")
    if args.detalhe:
        for o in ocorrencias:
            print(f"  {o['nro']}/{o['ano']}  {o['tipo']:24s} {o['campo']:30s} {o['detalhe']}")
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=["nro", "ano", "tipo", "campo", "detalhe"], delimiter=";")
            w.writeheader()
            w.writerows(ocorrencias)
        print(f"CSV: {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
