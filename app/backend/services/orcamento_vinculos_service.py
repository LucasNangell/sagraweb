"""Vínculos de matéria-prima do orçamento (aba Custos).

Liga o papel escolhido em Detalhes Técnicos (rótulo de texto, como fica gravado na OS)
e os acabamentos do catálogo do sistema aos insumos com preço (``tab_orcamento_insumo``).

Tudo aqui é MySQL-only: ``tabPapel`` e o MDB são apenas lidos, nunca alterados.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any, Optional

from database import db
from services.orcamento_engine import match_papel, normalize_text

logger = logging.getLogger(__name__)

PAPEL_CHAVE_MAX = 191

ORIGENS_PAPEL = ("manual", "sugerido")

# Regras de consumo de um acabamento. As cinco primeiras reproduzem as fórmulas
# atuais do motor (parâmetros bopp_metros, cola_kg, grampos_por_exemplar…), trocando
# só o insumo; as genéricas multiplicam o preço unitário do insumo pelo ``fator``.
REGRAS_ACABAMENTO: dict[str, str] = {
    "laminacao_bopp": "Laminação (fórmula BOPP)",
    "cola_lombada": "Cola de lombada (fórmula da cola)",
    "grampo": "Grampo (fórmula do grampo)",
    "espiral": "Espiral (1 por exemplar)",
    "capa_pvc": "Capa PVC (1 por exemplar)",
    "por_exemplar": "Fator × exemplares",
    "por_folha_matriz": "Fator × folhas matriz",
    "por_a4": "Fator × A4 equivalentes",
    "fixo_por_os": "Fator × 1 (valor fixo por OS)",
}

TECNOLOGIAS = ("qualquer", "digital", "offset")


def _f(value: Any, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _iso(value: Any) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    text = str(value).strip()
    return text or None


def _rotulo(value: Any) -> str:
    return " ".join(str(value or "").split())


def papel_chave(rotulo: Any) -> str:
    """Chave de comparação do papel: sem acento, minúsculas e espaços únicos."""
    return normalize_text(_rotulo(rotulo))


# ------------------------------------------------------------------ insumos


def _get_insumo_basico(insumo_id: int) -> Optional[dict]:
    rows = db.execute_query(
        "SELECT id, codigo, categoria, especificacao, ativo "
        "FROM tab_orcamento_insumo WHERE id = %s",
        (insumo_id,),
    )
    return dict(rows[0]) if rows else None


def _require_insumo(insumo_id: Any, *, categoria: Optional[str] = None) -> dict:
    try:
        iid = int(insumo_id)
    except (TypeError, ValueError):
        raise ValueError("Insumo inválido.") from None
    item = _get_insumo_basico(iid)
    if not item:
        raise ValueError("Insumo não encontrado.")
    if categoria and str(item.get("categoria") or "").lower() != categoria:
        raise ValueError(
            f"O insumo {item.get('codigo')} não é da categoria {categoria}."
        )
    if not bool(item.get("ativo", 1)):
        raise ValueError(f"O insumo {item.get('codigo')} está inativo.")
    return item


# ------------------------------------------------------------------ papel


_VINCULO_PAPEL_SELECT = """
SELECT v.id, v.papel_chave, v.papel_rotulo, v.cod_papel, v.insumo_id, v.origem,
       v.criado_em, v.criado_por, v.atualizado_em, v.atualizado_por,
       i.codigo AS insumo_codigo, i.especificacao AS insumo_especificacao,
       i.ativo AS insumo_ativo
FROM tab_orcamento_vinculo_papel v
LEFT JOIN tab_orcamento_insumo i ON i.id = v.insumo_id
"""


def _vinculo_papel_row(row: dict) -> dict:
    return {
        "id": int(row["id"]),
        "papel_chave": row.get("papel_chave") or "",
        "papel_rotulo": row.get("papel_rotulo") or "",
        "cod_papel": int(row["cod_papel"]) if row.get("cod_papel") is not None else None,
        "insumo_id": int(row["insumo_id"]),
        "insumo_codigo": row.get("insumo_codigo"),
        "insumo_especificacao": row.get("insumo_especificacao"),
        "insumo_ativo": bool(row.get("insumo_ativo", 1)) if row.get("insumo_codigo") else False,
        "origem": row.get("origem") or "manual",
        "criado_em": _iso(row.get("criado_em")),
        "criado_por": row.get("criado_por"),
        "atualizado_em": _iso(row.get("atualizado_em")),
        "atualizado_por": row.get("atualizado_por"),
    }


def list_vinculos_papel() -> list[dict]:
    rows = db.execute_query(_VINCULO_PAPEL_SELECT + " ORDER BY v.papel_rotulo ASC") or []
    return [_vinculo_papel_row(r) for r in rows]


def get_vinculo_papel(vinculo_id: int) -> dict:
    rows = db.execute_query(_VINCULO_PAPEL_SELECT + " WHERE v.id = %s", (vinculo_id,))
    if not rows:
        raise KeyError("Vínculo de papel não encontrado.")
    return _vinculo_papel_row(rows[0])


def _validar_papel(papel_rotulo: Any, origem: str) -> tuple[str, str]:
    rotulo = _rotulo(papel_rotulo)
    if not rotulo:
        raise ValueError("Informe o papel.")
    if len(rotulo) > 255:
        raise ValueError("Nome do papel muito longo (máx. 255).")
    chave = papel_chave(rotulo)
    if not chave or len(chave) > PAPEL_CHAVE_MAX:
        raise ValueError(f"Nome do papel inválido para vínculo (máx. {PAPEL_CHAVE_MAX}).")
    if origem not in ORIGENS_PAPEL:
        raise ValueError("Origem inválida.")
    return rotulo, chave


_UPSERT_PAPEL_SQL = """
INSERT INTO tab_orcamento_vinculo_papel
    (papel_chave, papel_rotulo, cod_papel, insumo_id, origem, criado_por, atualizado_por)
VALUES (%s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    papel_rotulo = VALUES(papel_rotulo),
    cod_papel = COALESCE(VALUES(cod_papel), cod_papel),
    insumo_id = VALUES(insumo_id),
    origem = VALUES(origem),
    atualizado_por = VALUES(atualizado_por)
"""


def salvar_vinculo_papel(
    *,
    papel_rotulo: str,
    insumo_id: int,
    cod_papel: Optional[int] = None,
    origem: str = "manual",
    ponto: Optional[str] = None,
) -> dict:
    """Cria ou troca o insumo do papel (um vínculo por papel normalizado)."""
    rotulo, chave = _validar_papel(papel_rotulo, origem)
    insumo = _require_insumo(insumo_id, categoria="papel")
    db.execute_query(
        _UPSERT_PAPEL_SQL,
        (chave, rotulo, cod_papel, int(insumo["id"]), origem, ponto, ponto),
    )
    rows = db.execute_query(
        _VINCULO_PAPEL_SELECT + " WHERE v.papel_chave = %s", (chave,)
    )
    if not rows:
        raise RuntimeError("Falha ao gravar vínculo de papel.")
    return _vinculo_papel_row(rows[0])


def salvar_vinculos_papel_lote(itens: list[dict], *, ponto: Optional[str] = None) -> list[dict]:
    """Grava vários vínculos numa transação (ex.: aceitar sugestões). Tudo ou nada."""
    if not itens:
        return list_vinculos_papel()
    validados: list[tuple] = []
    vistos: set[str] = set()
    for raw in itens:
        origem = str(raw.get("origem") or "manual")
        rotulo, chave = _validar_papel(raw.get("papel_rotulo"), origem)
        if chave in vistos:
            raise ValueError(f"Papel repetido no lote: {rotulo}.")
        vistos.add(chave)
        insumo = _require_insumo(raw.get("insumo_id"), categoria="papel")
        cod = raw.get("cod_papel")
        validados.append(
            (chave, rotulo, int(cod) if cod is not None else None, int(insumo["id"]), origem, ponto, ponto)
        )

    def _tx(cursor):
        for params in validados:
            cursor.execute(_UPSERT_PAPEL_SQL, params)
        return len(validados)

    db.execute_transaction([_tx])
    return list_vinculos_papel()


def excluir_vinculo_papel(vinculo_id: int) -> None:
    get_vinculo_papel(vinculo_id)
    db.execute_query("DELETE FROM tab_orcamento_vinculo_papel WHERE id = %s", (vinculo_id,))


def _papeis_cadastro() -> list[dict]:
    """Papéis da lista da OS (mesma fonte de /aux/papeis), com CodPapel quando houver."""
    from services.system_catalog_service import _fetch_dynamic_labels, merge_catalog_labels

    labels = merge_catalog_labels("papel", _fetch_dynamic_labels("papel"))
    cods: dict[str, int] = {}
    try:
        for row in db.execute_query("SELECT CodPapel, Papel FROM tabPapel") or []:
            chave = papel_chave(row.get("Papel"))
            cod = row.get("CodPapel")
            if chave and cod is not None and chave not in cods:
                try:
                    cods[chave] = int(cod)
                except (TypeError, ValueError):
                    pass
    except Exception as exc:
        logger.warning("Vínculos: CodPapel indisponível (%s)", exc)
    return [{"papel_rotulo": lab, "cod_papel": cods.get(papel_chave(lab))} for lab in labels]


def _insumos_papel_ativos() -> list[dict]:
    from services import orcamento_admin_service as admin_svc

    return [
        i
        for i in admin_svc.list_insumos(include_inactive=False, overlay=False)
        if i.get("categoria") == "papel"
    ]


def list_papeis_status() -> list[dict]:
    """Papéis do cadastro + vínculos existentes, com status e sugestão automática.

    status: ``vinculado`` (há vínculo), ``sugerido`` (sem vínculo, mas a busca
    aproximada achou um insumo) ou ``sem_vinculo``.
    """
    vinculos = {v["papel_chave"]: v for v in list_vinculos_papel()}
    insumos = _insumos_papel_ativos()
    out: list[dict] = []
    vistos: set[str] = set()
    for papel in _papeis_cadastro():
        chave = papel_chave(papel["papel_rotulo"])
        if not chave or chave in vistos:
            continue
        vistos.add(chave)
        out.append(_status_papel(papel["papel_rotulo"], papel["cod_papel"], vinculos.get(chave), insumos, True))
    # Vínculos de papéis que não estão (mais) na lista: continuam valendo para OS antigas.
    for chave, vinc in vinculos.items():
        if chave not in vistos:
            out.append(_status_papel(vinc["papel_rotulo"], vinc["cod_papel"], vinc, insumos, False))
    out.sort(key=lambda r: r["papel_rotulo"].casefold())
    return out


def _status_papel(
    rotulo: str,
    cod_papel: Optional[int],
    vinculo: Optional[dict],
    insumos: list[dict],
    no_cadastro: bool,
) -> dict:
    sugestao = None
    if vinculo is None:
        match = match_papel(rotulo, insumos)
        if match:
            sugestao = {
                "insumo_id": int(match["id"]),
                "insumo_codigo": match.get("codigo"),
                "insumo_especificacao": match.get("especificacao"),
            }
    status = "vinculado" if vinculo else ("sugerido" if sugestao else "sem_vinculo")
    return {
        "papel_rotulo": rotulo,
        "papel_chave": papel_chave(rotulo),
        "cod_papel": cod_papel,
        "no_cadastro": no_cadastro,
        "status": status,
        "vinculo": vinculo,
        "sugestao": sugestao,
    }


def list_papeis_em_uso(*, desde_ano: Optional[int] = None, limite: int = 300) -> list[dict]:
    """Papéis gravados em OS a partir de ``desde_ano`` (só sob demanda: varre tabDetalhesServico)."""
    ano = int(desde_ano or (date.today().year - 1))
    limite = max(1, min(int(limite or 300), 1000))
    rows = db.execute_query(
        """
        SELECT PapelLink AS papel, COUNT(*) AS n
        FROM tabDetalhesServico
        WHERE AnoProtocoloLinkDet >= %s
          AND PapelLink IS NOT NULL AND TRIM(PapelLink) <> ''
        GROUP BY PapelLink
        ORDER BY n DESC
        LIMIT %s
        """,
        (ano, limite),
    ) or []
    vinculos = {v["papel_chave"]: v for v in list_vinculos_papel()}
    agregado: dict[str, dict] = {}
    for row in rows:
        rotulo = _rotulo(row.get("papel"))
        chave = papel_chave(rotulo)
        if not chave:
            continue
        item = agregado.setdefault(
            chave,
            {"papel_rotulo": rotulo, "papel_chave": chave, "qtd_os": 0, "vinculo": vinculos.get(chave)},
        )
        item["qtd_os"] += int(row.get("n") or 0)
    return sorted(agregado.values(), key=lambda r: -r["qtd_os"])


# ------------------------------------------------------------------ acabamento


_VINCULO_ACAB_SELECT = """
SELECT v.id, v.catalog_id, v.variacao_id, v.insumo_id, v.regra, v.fator, v.tecnologia,
       v.ativo, v.criado_em, v.criado_por, v.atualizado_em, v.atualizado_por,
       i.codigo AS insumo_codigo, i.especificacao AS insumo_especificacao,
       i.categoria AS insumo_categoria, i.ativo AS insumo_ativo,
       c.Rotulo AS acabamento_rotulo, va.Rotulo AS variacao_rotulo
FROM tab_orcamento_vinculo_acabamento v
LEFT JOIN tab_orcamento_insumo i ON i.id = v.insumo_id
LEFT JOIN tabSystemCatalog c ON c.ID = v.catalog_id
LEFT JOIN tabSystemCatalogVariacao va ON va.ID = v.variacao_id AND v.variacao_id <> 0
"""


def _vinculo_acab_row(row: dict) -> dict:
    variacao_id = int(row.get("variacao_id") or 0)
    return {
        "id": int(row["id"]),
        "catalog_id": int(row["catalog_id"]),
        "variacao_id": variacao_id or None,
        "acabamento_rotulo": row.get("acabamento_rotulo"),
        "variacao_rotulo": row.get("variacao_rotulo") if variacao_id else None,
        "insumo_id": int(row["insumo_id"]),
        "insumo_codigo": row.get("insumo_codigo"),
        "insumo_especificacao": row.get("insumo_especificacao"),
        "insumo_categoria": row.get("insumo_categoria"),
        "insumo_ativo": bool(row.get("insumo_ativo", 1)) if row.get("insumo_codigo") else False,
        "regra": row.get("regra") or "",
        "regra_label": REGRAS_ACABAMENTO.get(str(row.get("regra") or ""), row.get("regra") or ""),
        "fator": _f(row.get("fator"), 1.0),
        "tecnologia": row.get("tecnologia") or "qualquer",
        "ativo": bool(row.get("ativo", 1)),
        "orfao": not row.get("acabamento_rotulo") or (bool(variacao_id) and not row.get("variacao_rotulo")),
        "criado_em": _iso(row.get("criado_em")),
        "criado_por": row.get("criado_por"),
        "atualizado_em": _iso(row.get("atualizado_em")),
        "atualizado_por": row.get("atualizado_por"),
    }


def list_vinculos_acabamento(*, somente_ativos: bool = False) -> list[dict]:
    sql = _VINCULO_ACAB_SELECT
    if somente_ativos:
        sql += " WHERE v.ativo = 1"
    sql += " ORDER BY c.Ordem ASC, c.Rotulo ASC, v.variacao_id ASC, v.id ASC"
    return [_vinculo_acab_row(r) for r in (db.execute_query(sql) or [])]


def get_vinculo_acabamento(vinculo_id: int) -> dict:
    rows = db.execute_query(_VINCULO_ACAB_SELECT + " WHERE v.id = %s", (vinculo_id,))
    if not rows:
        raise KeyError("Vínculo de acabamento não encontrado.")
    return _vinculo_acab_row(rows[0])


def _validar_acabamento(catalog_id: Any, variacao_id: Any) -> tuple[int, int]:
    try:
        cid = int(catalog_id)
    except (TypeError, ValueError):
        raise ValueError("Acabamento inválido.") from None
    rows = db.execute_query(
        "SELECT ID, Categoria FROM tabSystemCatalog WHERE ID = %s", (cid,)
    )
    if not rows or str(rows[0].get("Categoria") or "").lower() != "acabamento":
        raise ValueError("Acabamento não encontrado no catálogo.")
    vid = int(variacao_id or 0)
    if vid:
        vrows = db.execute_query(
            "SELECT ID FROM tabSystemCatalogVariacao WHERE ID = %s AND CatalogID = %s",
            (vid, cid),
        )
        if not vrows:
            raise ValueError("Variação não pertence a este acabamento.")
    return cid, vid


def salvar_vinculo_acabamento(
    *,
    vinculo_id: Optional[int] = None,
    catalog_id: int,
    variacao_id: Optional[int] = None,
    insumo_id: int,
    regra: str,
    fator: float = 1.0,
    tecnologia: str = "qualquer",
    ativo: bool = True,
    ponto: Optional[str] = None,
) -> dict:
    regra = str(regra or "").strip()
    if regra not in REGRAS_ACABAMENTO:
        raise ValueError("Regra de consumo inválida.")
    tecnologia = str(tecnologia or "qualquer").strip().lower()
    if tecnologia not in TECNOLOGIAS:
        raise ValueError("Tecnologia inválida.")
    fator_f = _f(fator, -1.0)
    if fator_f < 0 or fator_f > 1_000_000:
        raise ValueError("Fator deve ser um número entre 0 e 1.000.000.")
    cid, vid = _validar_acabamento(catalog_id, variacao_id)
    insumo = _require_insumo(insumo_id)
    iid = int(insumo["id"])

    dup = db.execute_query(
        "SELECT id FROM tab_orcamento_vinculo_acabamento "
        "WHERE catalog_id = %s AND variacao_id = %s AND insumo_id = %s",
        (cid, vid, iid),
    ) or []
    dup_ids = {int(r["id"]) for r in dup}
    if vinculo_id:
        get_vinculo_acabamento(int(vinculo_id))
        dup_ids.discard(int(vinculo_id))
    if dup_ids:
        raise ValueError(f"O insumo {insumo.get('codigo')} já está vinculado a este acabamento.")

    if vinculo_id:
        db.execute_query(
            """
            UPDATE tab_orcamento_vinculo_acabamento SET
                catalog_id=%s, variacao_id=%s, insumo_id=%s, regra=%s, fator=%s,
                tecnologia=%s, ativo=%s, atualizado_por=%s
            WHERE id=%s
            """,
            (cid, vid, iid, regra, fator_f, tecnologia, 1 if ativo else 0, ponto, int(vinculo_id)),
        )
        return get_vinculo_acabamento(int(vinculo_id))

    def _tx(cursor):
        cursor.execute(
            """
            INSERT INTO tab_orcamento_vinculo_acabamento
                (catalog_id, variacao_id, insumo_id, regra, fator, tecnologia, ativo,
                 criado_por, atualizado_por)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (cid, vid, iid, regra, fator_f, tecnologia, 1 if ativo else 0, ponto, ponto),
        )
        return int(cursor.lastrowid)

    new_id = int(db.execute_transaction([_tx])[0])
    return get_vinculo_acabamento(new_id)


def set_vinculo_acabamento_ativo(vinculo_id: int, ativo: bool, ponto: Optional[str] = None) -> dict:
    get_vinculo_acabamento(vinculo_id)
    db.execute_query(
        "UPDATE tab_orcamento_vinculo_acabamento SET ativo=%s, atualizado_por=%s WHERE id=%s",
        (1 if ativo else 0, ponto, vinculo_id),
    )
    return get_vinculo_acabamento(vinculo_id)


def excluir_vinculo_acabamento(vinculo_id: int) -> None:
    get_vinculo_acabamento(vinculo_id)
    db.execute_query(
        "DELETE FROM tab_orcamento_vinculo_acabamento WHERE id = %s", (vinculo_id,)
    )


def list_acabamentos_status() -> list[dict]:
    """Acabamentos ativos do catálogo (com variações) e seus vínculos."""
    from services.system_catalog_service import list_acabamentos_operacionais

    vinculos = list_vinculos_acabamento()
    por_item: dict[int, list[dict]] = {}
    for v in vinculos:
        por_item.setdefault(v["catalog_id"], []).append(v)
    out: list[dict] = []
    ids: set[int] = set()
    for item in list_acabamentos_operacionais():
        ids.add(int(item["id"]))
        out.append({**item, "vinculos": por_item.get(int(item["id"]), [])})
    orfaos = [v for v in vinculos if v["catalog_id"] not in ids]
    return out + ([{"id": None, "label": "Acabamentos inativos ou removidos", "variacoes": [], "vinculos": orfaos}] if orfaos else [])


# ------------------------------------------------------------------ motor


def load_vinculos() -> dict:
    """Vínculos para o cálculo. Nunca quebra o orçamento: falha → sem vínculos."""
    try:
        papel = {v["papel_chave"]: v for v in list_vinculos_papel() if v.get("insumo_codigo")}
    except Exception as exc:
        logger.warning("Orçamento: vínculos de papel indisponíveis (%s)", exc)
        papel = {}
    try:
        acabamento = [
            v for v in list_vinculos_acabamento(somente_ativos=True) if v.get("insumo_codigo")
        ]
    except Exception as exc:
        logger.warning("Orçamento: vínculos de acabamento indisponíveis (%s)", exc)
        acabamento = []
    return {"papel": papel, "acabamento": acabamento}


def metadados() -> dict:
    return {
        "regras": [{"id": k, "label": v} for k, v in REGRAS_ACABAMENTO.items()],
        "tecnologias": list(TECNOLOGIAS),
        "origens_papel": list(ORIGENS_PAPEL),
    }
