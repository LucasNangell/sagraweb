"""
Importa a biblioteca da Análise (tabProblemasPadrao, só leitura) para a biblioteca
própria do Análise Lab (tabAnaliseLabProblema*), em campos estruturados.

  python scripts/migrar_problemas_padrao.py                      # dry-run: só lê o banco
  python scripts/migrar_problemas_padrao.py --apply ARQUIVO.json # grava o JSON revisado

O dry-run gera <saida>/problemas_padrao.json (editável) e problemas_padrao.md (leitura).
O --apply grava só nas tabelas do Lab (criadas por ensure_analise_lab_schema) e recusa
rodar se a biblioteca do Lab já tiver dados, salvo com --substituir.
Rodar a partir de app/backend.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from database import db  # noqa: E402
from services.problemas_padrao_estrutura import (  # noqa: E402
    CATEGORIAS,
    TIPOS_PROVIDENCIA,
    categoria_por_titulo,
    parse_problema_html,
)

SAIDA_PADRAO = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "docs", "revisao_problemas_padrao"
)


def extrair() -> list[dict]:
    rows = db.execute_query("SELECT ID, TituloPT, Categoria, ProbTecHTML FROM tabProblemasPadrao ORDER BY ID")
    usos = {
        int(r["p"]): int(r["n"])
        for r in db.execute_query(
            "SELECT ID_ProblemaPadrao p, COUNT(*) n FROM tabAnaliseItens WHERE ID_ProblemaPadrao IS NOT NULL GROUP BY 1"
        )
        or []
    }
    out = []
    for r in rows or []:
        dados = parse_problema_html(r.get("ProbTecHTML") or "", r.get("TituloPT") or "")
        categoria = categoria_por_titulo(r.get("TituloPT") or "")
        if not categoria:
            dados["avisos"].append("categoria não deduzida do título")
        out.append(
            {
                "id": int(r["ID"]),
                "titulo": r.get("TituloPT") or "",
                "categoria_atual": r.get("Categoria") or "",
                "categoria": categoria,
                "usos": usos.get(int(r["ID"]), 0),
                "ativo": True,
                "substituido_por": None,
                **dados,
            }
        )
    return out


def validar(itens: list[dict]) -> list[str]:
    erros = []
    ids = {i["id"] for i in itens}
    for i in itens:
        pref = f"#{i['id']}"
        if i.get("categoria") not in CATEGORIAS:
            erros.append(f"{pref}: categoria inválida {i.get('categoria')!r}")
        sub = i.get("substituido_por")
        if sub is not None and (sub not in ids or sub == i["id"]):
            erros.append(f"{pref}: substituido_por inválido {sub!r}")
        for p in i.get("providencias") or []:
            if p.get("tipo") not in TIPOS_PROVIDENCIA:
                erros.append(f"{pref}: tipo de providência inválido {p.get('tipo')!r}")
            if not (p.get("texto") or "").strip():
                erros.append(f"{pref}: providência vazia")
        for campo in ("descricao", "observacoes", "nota_interna"):
            if "##" in (i.get(campo) or ""):
                erros.append(f"{pref}: '##' em {campo}; use {{{{nome}}}}")
        if any("##" in (p.get("texto") or "") for p in i.get("providencias") or []):
            erros.append(f"{pref}: '##' em providência; use {{{{nome}}}}")
    return erros


def gravar_revisao(itens: list[dict], saida: str) -> None:
    os.makedirs(saida, exist_ok=True)
    with open(os.path.join(saida, "problemas_padrao.json"), "w", encoding="utf-8") as f:
        json.dump(itens, f, ensure_ascii=False, indent=2)
    linhas = [
        "# Revisão da biblioteca de problemas técnicos",
        "",
        "Gerado por `app/backend/scripts/migrar_problemas_padrao.py`. Edite o **JSON** (este arquivo é só leitura).",
        "Cada providência é uma opção («ou» entre elas); linhas dentro de uma opção são passos da mesma opção.",
        "",
    ]
    for cat in list(CATEGORIAS) + [None]:
        grupo = [i for i in itens if i["categoria"] == cat]
        if not grupo:
            continue
        linhas += [f"## {cat or 'Sem categoria'}", ""]
        for i in sorted(grupo, key=lambda x: x["titulo"].lower()):
            linhas.append(f"### #{i['id']} — {i['titulo']} ({i['usos']} usos)")
            if i["avisos"]:
                linhas.append("> ⚠ " + "; ".join(i["avisos"]))
            linhas.append("")
            linhas.append("**Descrição:** " + re.sub(r"<[^>]+>", " ", i["descricao"]).strip())
            linhas.append("")
            for n, p in enumerate(i["providencias"], 1):
                passos = p["texto"].replace("\n", "<br>")
                linhas.append(f"{n}. `{p['tipo']}` {passos}")
            if i["observacoes"]:
                linhas += ["", "**Observações ao cliente:** " + re.sub(r"<[^>]+>", " ", i["observacoes"]).strip()]
            if i["nota_interna"]:
                linhas += ["", "**Nota interna (SEFOC):** " + i["nota_interna"].replace("\n", " / ")]
            linhas.append("")
    with open(os.path.join(saida, "problemas_padrao.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(linhas))


def aplicar(itens: list[dict], substituir: bool = False) -> None:
    from analise_lab_schema import ensure_analise_lab_schema

    ensure_analise_lab_schema()
    existentes = int(db.execute_query("SELECT COUNT(*) AS n FROM tabAnaliseLabProblema")[0]["n"])
    if existentes and not substituir:
        raise SystemExit(
            f"A biblioteca do Lab já tem {existentes} problemas; use --substituir para sobrescrever os importados."
        )

    def gravar(cursor):
        for ordem, nome in enumerate(CATEGORIAS):
            cursor.execute(
                "INSERT INTO tabAnaliseLabProblemaCategoria (Nome, Ordem) VALUES (%s, %s) "
                "ON DUPLICATE KEY UPDATE Ordem = VALUES(Ordem)",
                (nome, (ordem + 1) * 10),
            )
        cursor.execute("SELECT ID, Nome FROM tabAnaliseLabProblemaCategoria")
        cat_ids = {r["Nome"]: int(r["ID"]) for r in cursor.fetchall()}

        lab_ids: dict[int, int] = {}
        for i in itens:
            valores = (
                i["titulo"],
                cat_ids[i["categoria"]],
                i.get("descricao") or None,
                i.get("observacoes") or None,
                i.get("nota_interna") or None,
                1 if i.get("ativo", True) else 0,
            )
            cursor.execute("SELECT ID FROM tabAnaliseLabProblema WHERE OrigemProblemaPadraoID = %s", (i["id"],))
            row = cursor.fetchone()
            if row:
                lab_id = int(row["ID"])
                cursor.execute(
                    "UPDATE tabAnaliseLabProblema SET Titulo=%s, CategoriaID=%s, Descricao=%s, Observacoes=%s, "
                    "NotaInterna=%s, Ativo=%s WHERE ID=%s",
                    valores + (lab_id,),
                )
            else:
                cursor.execute(
                    "INSERT INTO tabAnaliseLabProblema (Titulo, CategoriaID, Descricao, Observacoes, NotaInterna, "
                    "Ativo, OrigemProblemaPadraoID) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    valores + (i["id"],),
                )
                lab_id = int(cursor.lastrowid)
            lab_ids[i["id"]] = lab_id
            cursor.execute("DELETE FROM tabAnaliseLabProblemaProvidencia WHERE ProblemaID = %s", (lab_id,))
            for ordem, p in enumerate(i.get("providencias") or []):
                cursor.execute(
                    "INSERT INTO tabAnaliseLabProblemaProvidencia (ProblemaID, Ordem, Texto, Tipo, SelecionadaPadrao) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (lab_id, ordem, p["texto"].strip(), p["tipo"], 1 if p.get("selecionada_padrao", True) else 0),
                )
        # substituido_por no JSON usa IDs da Análise; no Lab vira o ID do Lab.
        for i in itens:
            sub = i.get("substituido_por")
            cursor.execute(
                "UPDATE tabAnaliseLabProblema SET SubstituidoPorID = %s WHERE ID = %s",
                (lab_ids.get(sub) if sub is not None else None, lab_ids[i["id"]]),
            )

    db.execute_transaction([gravar])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", metavar="JSON", help="grava o JSON revisado no banco")
    ap.add_argument("--substituir", action="store_true", help="sobrescreve problemas já importados no Lab")
    ap.add_argument("--saida", default=SAIDA_PADRAO, help="pasta do dry-run")
    args = ap.parse_args()

    if args.apply:
        with open(args.apply, encoding="utf-8") as f:
            itens = json.load(f)
        erros = validar(itens)
        if erros:
            raise SystemExit("JSON inválido:\n  " + "\n  ".join(erros))
        aplicar(itens, substituir=args.substituir)
        print(f"Importados {len(itens)} problemas na biblioteca do Lab.")
        return

    itens = extrair()
    gravar_revisao(itens, os.path.abspath(args.saida))
    erros = validar(itens)
    com_aviso = [i for i in itens if i["avisos"]]
    print(f"{len(itens)} problemas lidos; {len(com_aviso)} com avisos; {len(erros)} erros de validação.")
    for e in erros:
        print("  ", e)
    print(f"Revisão em {os.path.abspath(args.saida)}")


if __name__ == "__main__":
    main()
