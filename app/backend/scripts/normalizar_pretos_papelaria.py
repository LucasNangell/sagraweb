"""Normaliza preto/cinza para K nos PDFs-base da Papelaria (modelos, logos, partidos).

Uso (na raiz do projeto): python app/backend/scripts/normalizar_pretos_papelaria.py [--aplicar]
Sem --aplicar só lista o que mudaria. Com --aplicar, copia o original para
Modelos/papelaria/_backup_preto_k/<data>/ antes de regravar. Rodar em DEV e em PROD.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "app" / "backend"))

from services.papelaria_pdf_preto_k import normalizar_preto_k  # noqa: E402

BASE = RAIZ / "Modelos" / "papelaria"
PASTAS = ("prova_pdf", "pdfs", "redes", "partidos")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--base", type=Path, default=BASE)
    args = ap.parse_args()
    backup = args.base / "_backup_preto_k" / datetime.now().strftime("%Y%m%d-%H%M%S")
    mudados = 0
    for pasta in PASTAS:
        for pdf in sorted((args.base / pasta).rglob("*.pdf")):
            antes = pdf.read_bytes()
            depois = normalizar_preto_k(antes)
            if depois is antes:
                continue
            mudados += 1
            print(("ALTERADO " if args.aplicar else "ALTERARIA ") + str(pdf.relative_to(args.base)))
            if args.aplicar:
                destino = backup / pdf.relative_to(args.base)
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(pdf, destino)
                tmp = pdf.with_name(pdf.name + ".k.tmp")
                tmp.write_bytes(depois)
                tmp.replace(pdf)
    print(f"{mudados} arquivo(s) " + ("regravado(s)." if args.aplicar else "seriam alterados (use --aplicar)."))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
