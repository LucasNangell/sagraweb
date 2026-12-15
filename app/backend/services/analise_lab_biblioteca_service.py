"""
Biblioteca própria do Análise Lab (tabAnaliseLabProblema*), independente de
tabProblemasPadrao (usada pela Análise). Ver docs/PLANO_BIBLIOTECA_PROBLEMAS_PADRAO.md §6.
"""
from __future__ import annotations

from typing import Any, Optional

from database import db
from security.html_sanitize import sanitize_html_snapshot
from services.problemas_padrao_estrutura import TIPOS_PROVIDENCIA, render_problema_html


def _providencias_por_problema(ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    out: dict[int, list[dict[str, Any]]] = {i: [] for i in ids}
    if not ids:
        return out
    marks = ", ".join(["%s"] * len(ids))
    rows = db.execute_query(
        f"""
        SELECT ID, ProblemaID, Ordem, Texto, Tipo, SelecionadaPadrao
        FROM tabAnaliseLabProblemaProvidencia
        WHERE ProblemaID IN ({marks})
        ORDER BY ProblemaID, Ordem, ID
        """,
        tuple(ids),
    )
    for r in rows or []:
        out.setdefault(int(r["ProblemaID"]), []).append(
            {
                "id": int(r["ID"]),
                "texto": r.get("Texto") or "",
                "tipo": r.get("Tipo") or TIPOS_PROVIDENCIA[0],
                "ordem": int(r.get("Ordem") or 0),
                "selecionadaPadrao": bool(int(r.get("SelecionadaPadrao") or 0)),
            }
        )
    return out


def _to_dict(row: dict[str, Any], providencias: list[dict[str, Any]]) -> dict[str, Any]:
    titulo = row.get("Titulo") or ""
    descricao = row.get("Descricao") or ""
    observacoes = row.get("Observacoes") or ""
    return {
        # ID/TituloPT/ProbTecHTML/Categoria: mesmo formato que o frontend já usa.
        "ID": int(row["ID"]),
        "TituloPT": titulo,
        "Categoria": row.get("CategoriaNome") or "",
        "ProbTecHTML": render_problema_html(titulo, descricao, providencias, observacoes),
        "categoriaId": int(row["CategoriaID"]) if row.get("CategoriaID") is not None else None,
        "categoriaOrdem": int(row.get("CategoriaOrdem") or 0),
        "descricao": descricao,
        "observacoes": observacoes,
        "notaInterna": row.get("NotaInterna") or "",
        "resolucaoObrigatoriaPadrao": bool(int(row.get("ResolucaoObrigatoriaPadrao") or 0)),
        "ativo": bool(int(row.get("Ativo") or 0)),
        "origemProblemaPadraoId": (
            int(row["OrigemProblemaPadraoID"]) if row.get("OrigemProblemaPadraoID") is not None else None
        ),
        "providencias": providencias,
    }


_SELECT = """
    SELECT p.ID, p.Titulo, p.CategoriaID, p.Descricao, p.Observacoes, p.NotaInterna,
           p.ResolucaoObrigatoriaPadrao, p.Ativo, p.OrigemProblemaPadraoID, c.Nome AS CategoriaNome, c.Ordem AS CategoriaOrdem
    FROM tabAnaliseLabProblema p
    LEFT JOIN tabAnaliseLabProblemaCategoria c ON c.ID = p.CategoriaID
"""


def list_problemas(incluir_inativos: bool = False) -> list[dict[str, Any]]:
    where = "" if incluir_inativos else "WHERE p.Ativo = 1"
    rows = db.execute_query(f"{_SELECT} {where} ORDER BY c.Ordem, p.Ordem, p.Titulo") or []
    provs = _providencias_por_problema([int(r["ID"]) for r in rows])
    return [_to_dict(r, provs.get(int(r["ID"]), [])) for r in rows]


def get_problema(problema_id: int) -> Optional[dict[str, Any]]:
    rows = db.execute_query(f"{_SELECT} WHERE p.ID = %s LIMIT 1", (int(problema_id),))
    if not rows:
        return None
    return _to_dict(rows[0], _providencias_por_problema([int(problema_id)])[int(problema_id)])


def list_categorias() -> list[dict[str, Any]]:
    rows = db.execute_query(
        "SELECT ID, Nome, Ordem FROM tabAnaliseLabProblemaCategoria WHERE Ativo = 1 ORDER BY Ordem, Nome"
    )
    return [{"id": int(r["ID"]), "nome": r["Nome"], "ordem": int(r["Ordem"] or 0)} for r in rows or []]


def salvar_problema(problema_id: Optional[int], dados: dict[str, Any]) -> dict[str, Any]:
    """Cria (problema_id=None) ou atualiza um problema e substitui suas providências."""
    titulo = (dados.get("titulo") or "").strip()[:255]
    if not titulo:
        raise ValueError("Título obrigatório.")
    categoria_id = dados.get("categoria_id")
    providencias = []
    for p in dados.get("providencias") or []:
        texto = (p.get("texto") or "").strip()
        if not texto:
            continue
        tipo = p.get("tipo") or TIPOS_PROVIDENCIA[0]
        if tipo not in TIPOS_PROVIDENCIA:
            raise ValueError(f"Tipo de providência inválido: {tipo}.")
        providencias.append((texto[:4000], tipo, 1 if p.get("selecionada_padrao", True) else 0))
    valores = (
        titulo,
        categoria_id,
        sanitize_html_snapshot((dados.get("descricao") or "").strip()) or None,
        sanitize_html_snapshot((dados.get("observacoes") or "").strip()) or None,
        (dados.get("nota_interna") or "").strip() or None,
        1 if dados.get("resolucao_obrigatoria_padrao") else 0,
    )
    salvo: dict[str, int] = {}

    def gravar(cursor):
        if categoria_id is not None:
            cursor.execute("SELECT ID FROM tabAnaliseLabProblemaCategoria WHERE ID = %s", (categoria_id,))
            if not cursor.fetchone():
                raise ValueError("Categoria não encontrada.")
        if problema_id is None:
            cursor.execute(
                "INSERT INTO tabAnaliseLabProblema (Titulo, CategoriaID, Descricao, Observacoes, NotaInterna, "
                "ResolucaoObrigatoriaPadrao) VALUES (%s, %s, %s, %s, %s, %s)",
                valores,
            )
            salvo["id"] = int(cursor.lastrowid)
        else:
            cursor.execute("SELECT ID FROM tabAnaliseLabProblema WHERE ID = %s FOR UPDATE", (int(problema_id),))
            if not cursor.fetchone():
                raise LookupError("Problema não encontrado.")
            cursor.execute(
                "UPDATE tabAnaliseLabProblema SET Titulo=%s, CategoriaID=%s, Descricao=%s, Observacoes=%s, "
                "NotaInterna=%s, ResolucaoObrigatoriaPadrao=%s WHERE ID=%s",
                valores + (int(problema_id),),
            )
            salvo["id"] = int(problema_id)
        cursor.execute("DELETE FROM tabAnaliseLabProblemaProvidencia WHERE ProblemaID = %s", (salvo["id"],))
        for ordem, (texto, tipo, sel) in enumerate(providencias):
            cursor.execute(
                "INSERT INTO tabAnaliseLabProblemaProvidencia (ProblemaID, Ordem, Texto, Tipo, SelecionadaPadrao) "
                "VALUES (%s, %s, %s, %s, %s)",
                (salvo["id"], ordem, texto, tipo, sel),
            )

    db.execute_transaction([gravar])
    return get_problema(salvo["id"]) or {}


def desativar_problema(problema_id: int) -> None:
    """Nunca apaga: itens do Lab já registrados continuam apontando para o problema."""
    rows = db.execute_query("SELECT ID FROM tabAnaliseLabProblema WHERE ID = %s", (int(problema_id),))
    if not rows:
        raise LookupError("Problema não encontrado.")
    db.execute_query("UPDATE tabAnaliseLabProblema SET Ativo = 0 WHERE ID = %s", (int(problema_id),))
