"""
Especificação técnica da OS (componentes) com detecção de edição feita no Access.

A Web guarda o modelo rico em ``tab_os_componentes``; o Access só vê ``tabDetalhesServico``.
A cada gravação pela Web guardamos um *snapshot* (hash) dos campos legados gravados
(``tab_os_componentes_legado``). Na leitura:

- hash atual == snapshot → ``origem="web"``: componentes valem.
- hash diferente → o Access alterou a OS: ``origem="access"``; os componentes são
  reconstruídos a partir de tabDetalhesServico, preservando ids/nomes/páginas quando compatível.
- OS sem snapshot (gravada antes desta versão) → compara o conteúdo (papel/cores/páginas)
  com tolerância ao formato antigo da Web.
- OS sem componentes → ``origem="access"`` com o TechSpec lido dos memos.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
from typing import Any, Dict, List, Optional, Sequence

from services.os_legacy_format import (
    _cores_sig_match,
    _papel_sig,
    componente_label,
    format_acabamento_label,
    techspec_to_dict,
)
from services.os_legacy_parse import (
    CRLF,
    LegacyCatalogs,
    acabamento_line_key,
    acabamento_text_key,
    is_diversos,
    load_legacy_catalogs,
    norm_key,
    normalize_crlf,
    papel_key,
    parse_impressao,
    split_labeled_lines,
    split_memo_lines,
    techspec_from_legacy,
)

logger = logging.getLogger(__name__)

SNAPSHOT_FIELDS = (
    "PapelLink",
    "PapelDescricao",
    "Cores",
    "CoresDescricao",
    "DescAcabamento",
    "FrenteVerso",
    "Pags",
)
_FIELD_MAX = {"PapelLink": 20, "Cores": 16}

CREATE_LEGADO_SQL = """
CREATE TABLE IF NOT EXISTS tab_os_componentes_legado (
    nro_protocolo INT NOT NULL,
    ano_protocolo INT NOT NULL,
    hash_legado CHAR(64) NOT NULL,
    campos_json JSON NULL,
    gerado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    gerado_por VARCHAR(32) NULL,
    PRIMARY KEY (ano_protocolo, nro_protocolo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
"""

_TABLE_READY = False


def ensure_legado_table(cursor) -> None:
    global _TABLE_READY
    if not _TABLE_READY:
        cursor.execute(CREATE_LEGADO_SQL)
        _TABLE_READY = True


# ---------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------

def _norm_bool(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if value is None:
        return "0"
    text = str(value).strip().lower()
    return "1" if text in ("1", "true", "sim", "s", "-1", "yes") else "0"


def _norm_int(value: Any) -> str:
    try:
        return str(int(float(str(value).replace(",", "."))))
    except (TypeError, ValueError):
        return ""


def normalized_legacy_fields(row: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Campos legados normalizados (CRLF, espaços, caixa, limites do MDB) para comparação."""
    row = row or {}
    out: Dict[str, str] = {}
    for field in SNAPSHOT_FIELDS:
        value = row.get(field)
        if field == "FrenteVerso":
            out[field] = _norm_bool(value)
        elif field == "Pags":
            out[field] = _norm_int(value)
        else:
            text = normalize_crlf(value) if value is not None else ""
            if field in _FIELD_MAX:
                text = text[: _FIELD_MAX[field]]
            out[field] = " ".join(norm_key(ln) for ln in text.split(CRLF) if ln.strip())
    return out


def legacy_hash(row: Optional[Dict[str, Any]]) -> str:
    payload = json.dumps(normalized_legacy_fields(row), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def save_legacy_snapshot(cursor, *, nro: int, ano: int, campos: Dict[str, Any], ponto: Optional[str]) -> None:
    """Grava o snapshot na mesma transação da OS."""
    ensure_legado_table(cursor)
    snap = {f: campos.get(f) for f in SNAPSHOT_FIELDS}
    cursor.execute(
        """
        INSERT INTO tab_os_componentes_legado
            (nro_protocolo, ano_protocolo, hash_legado, campos_json, gerado_em, gerado_por)
        VALUES (%s, %s, %s, %s, NOW(), %s)
        ON DUPLICATE KEY UPDATE hash_legado = VALUES(hash_legado),
            campos_json = VALUES(campos_json), gerado_em = NOW(), gerado_por = VALUES(gerado_por)
        """,
        (nro, ano, legacy_hash(snap), json.dumps(snap, ensure_ascii=False, default=str), ponto),
    )


def diff_legacy_fields(antes: Optional[Dict[str, Any]], depois: Optional[Dict[str, Any]]) -> List[str]:
    a = normalized_legacy_fields(antes)
    b = normalized_legacy_fields(depois)
    return [f for f in SNAPSHOT_FIELDS if a[f] != b[f]]


# ---------------------------------------------------------------------------
# OS sem snapshot: o conteúdo bate?
# ---------------------------------------------------------------------------

def _total_paginas(spec: Dict[str, Any]) -> int:
    total = 0
    for comp in spec.get("componentes") or []:
        for lote in comp.get("lotes") or []:
            try:
                total += int(lote.get("paginas") or 0)
            except (TypeError, ValueError):
                pass
    return total


def _papel_compativel(a: str, b: str) -> bool:
    """"ap 75gr" e "ap 75gr BB" descrevem o mesmo papel (a Web só refinou pelo catálogo)."""
    ka, kb = papel_key(a), papel_key(b)
    return ka == kb or ka.startswith(kb + " ") or kb.startswith(ka + " ")


def _valor_os_antigo(values: List[str], diversos: str) -> Optional[str]:
    """O que a Web antiga gravava no campo da OS: o valor único dos lotes ou Diversos/Diversas."""
    uniq: List[str] = []
    for v in values:
        v = (v or "").strip()
        if v and norm_key(v) not in [norm_key(u) for u in uniq]:
            uniq.append(v)
    if not uniq:
        return None
    return uniq[0] if len(uniq) == 1 else diversos


def conteudo_compativel(
    spec: Dict[str, Any], det: Dict[str, Any], cat: LegacyCatalogs
) -> List[str]:
    """OS sem snapshot: campos em que o Access contradiz o que a Web teria gravado.

    A Web antiga só gravava PapelLink, Cores e Pags a partir dos componentes (as descrições
    ficavam como estavam), então só esses campos servem de evidência de edição no Access.
    """
    lotes = [l for c in spec.get("componentes") or [] for l in c.get("lotes") or []]
    divergencias: List[str] = []

    esperado = _valor_os_antigo(
        [(l.get("papel_link") or l.get("papel_desc") or "") for l in lotes], "Diversos"
    )
    link = str(det.get("PapelLink") or "").strip()
    if esperado and link and norm_key(link) != norm_key(esperado):
        if is_diversos(link) or is_diversos(esperado) or not _papel_compativel(link, esperado):
            divergencias.append("PapelLink")

    esperado = _valor_os_antigo(
        [(l.get("cores_link") or l.get("cores_desc") or "") for l in lotes], "Diversas"
    )
    cores = str(det.get("Cores") or "").strip()
    if esperado and cores and norm_key(cores) != norm_key(esperado):
        divergencias.append("Cores")

    pags = _norm_int(det.get("Pags"))
    total = _total_paginas(spec)
    if pags and int(pags) > 0 and total > 0 and int(pags) != total:
        divergencias.append("Pags")
    return divergencias


# ---------------------------------------------------------------------------
# Mescla: Access vence, preservando a estrutura da Web quando compatível
# ---------------------------------------------------------------------------

_PAPEL_KEYS = ("papel_link", "papel_desc")
_CORES_KEYS = ("cores_link", "cores_desc")


def _apply_lote_values(dest: Dict[str, Any], src: Dict[str, Any], keys: Sequence[str]) -> None:
    if not any(src.get(k) for k in keys):
        return
    for k in keys:
        dest[k] = src.get(k) or ""


def _apply_cores(dest: Dict[str, Any], src: Dict[str, Any]) -> None:
    if not any(src.get(k) for k in _CORES_KEYS):
        return
    antes = (norm_key(dest.get("cores_link")), norm_key(dest.get("cores_desc")))
    _apply_lote_values(dest, src, _CORES_KEYS)
    if src.get("impressao"):
        dest["impressao"] = src["impressao"]
    elif antes != (norm_key(dest.get("cores_link")), norm_key(dest.get("cores_desc"))):
        dest["impressao"] = ""  # a tela recalcula a partir da cor + F/V


def _apply_frente_verso(spec: Dict[str, Any], fv: bool) -> None:
    comps = spec.get("componentes") or []
    for comp in comps:
        if comp.get("tipo") == "CAPA" and len(comps) > 1:
            continue
        for lote in comp.get("lotes") or []:
            imp = parse_impressao(lote.get("impressao"))
            if imp:
                frente = imp[0]
                verso = (imp[1] or frente) if fv else 0
                lote["impressao"] = f"{frente}/{verso}"
            lote["frente_verso"] = fv


def _merge_acabamentos(spec: Dict[str, Any], memo: Any) -> None:
    """Mantém itens da Web que continuam no memo do Access; o resto do memo vira item geral."""
    comps = spec.get("componentes") or []
    labels = [componente_label(c) for c in comps]
    access_keys = set()
    access_lines: List[str] = []
    for line in split_memo_lines(memo):
        if not line.strip():
            continue
        label, key = acabamento_line_key(line, labels)
        if key:
            access_keys.add(key)
            access_lines.append((line, key))
    usados = set()

    def _keep(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        kept = []
        for item in items or []:
            key = acabamento_text_key(format_acabamento_label(item))
            linhas = [acabamento_text_key(ln.lstrip("-•* ")) for ln in split_memo_lines(format_acabamento_label(item))]
            if key in access_keys or (len(linhas) > 1 and all(k in access_keys for k in linhas if k)):
                kept.append(item)
                usados.update(linhas or [key])
                usados.add(key)
        return kept

    spec["acabamentosGerais"] = _keep(spec.get("acabamentosGerais") or [])
    for comp in comps:
        comp["acabamentos"] = _keep(comp.get("acabamentos") or [])
        for lote in comp.get("lotes") or []:
            lote["acabamentos"] = _keep(lote.get("acabamentos") or [])
    restantes = [line for line, key in access_lines if key not in usados]
    if restantes:
        spec["acabamentosGerais"].append({"label": CRLF.join(restantes)})


def merge_access_into_spec(
    web_spec: Dict[str, Any],
    det: Dict[str, Any],
    *,
    campos_alterados: Sequence[str],
    catalogs: Optional[LegacyCatalogs] = None,
) -> Dict[str, Any]:
    """TechSpec com os dados do Access aplicados sobre os componentes da Web."""
    cat = catalogs or load_legacy_catalogs()
    spec = copy.deepcopy(web_spec)
    comps = spec.get("componentes") or []
    labels = [componente_label(c) for c in comps]
    parsed = techspec_from_legacy(det, catalogs=cat, known_labels=labels).techspec
    alterados = set(campos_alterados)
    parsed_comps = parsed["componentes"]
    rotulados = [c for c in parsed_comps if c.get("nome") != "Arquivo"]

    pags = int(_norm_int(det.get("Pags")) or 0)
    total = _total_paginas(spec)
    if not comps or ("Pags" in alterados and pags > 0 and total > 0 and pags != total and not rotulados and len(comps) > 1):
        # Estrutura da Web não corresponde mais ao que o Access descreve.
        novo = parsed
        for comp in novo["componentes"]:
            for lote in comp["lotes"]:
                if not lote.get("maquina_link") and comps:
                    lote["maquina_link"] = (comps[0].get("lotes") or [{}])[0].get("maquina_link", "")
        return novo

    papel_mudou = alterados & {"PapelLink", "PapelDescricao"}
    cores_mudou = alterados & {"Cores", "CoresDescricao"}
    by_key = {norm_key(componente_label(c)): c for c in comps}
    by_tipo = {c.get("tipo"): c for c in comps if c.get("tipo")}

    if rotulados:
        for pc in rotulados:
            alvo = by_key.get(norm_key(pc["nome"])) or (by_tipo.get(pc.get("tipo")) if pc.get("tipo") else None)
            if alvo is None:
                comps.append(pc)
                continue
            src = pc["lotes"][0]
            for lote in alvo.get("lotes") or []:
                if papel_mudou:
                    _apply_lote_values(lote, src, _PAPEL_KEYS)
                if cores_mudou:
                    _apply_cores(lote, src)
    else:
        src = parsed_comps[0]["lotes"][0] if parsed_comps else {}
        link = str(det.get("PapelLink") or "").strip()
        cores = str(det.get("Cores") or "").strip()
        for comp in comps:
            for lote in comp.get("lotes") or []:
                if papel_mudou and link and not is_diversos(link):
                    _apply_lote_values(lote, src, _PAPEL_KEYS)
                if cores_mudou and cores and not is_diversos(cores):
                    _apply_cores(lote, src)
        if "Pags" in alterados and pags > 0 and len(comps) == 1 and len(comps[0].get("lotes") or []) == 1:
            comps[0]["lotes"][0]["paginas"] = pags

    if "Pags" in alterados and rotulados and pags > 0:
        total = _total_paginas(spec)
        alvo = next((c for c in comps if c.get("tipo") == "MIOLO"), comps[-1] if comps else None)
        if alvo is not None and alvo.get("lotes") and total != pags:
            lote = alvo["lotes"][0]
            novo = int(lote.get("paginas") or 0) + (pags - total)
            if novo > 0:
                lote["paginas"] = novo

    if "FrenteVerso" in alterados:
        _apply_frente_verso(spec, _norm_bool(det.get("FrenteVerso")) == "1")
    if "DescAcabamento" in alterados:
        _merge_acabamentos(spec, det.get("DescAcabamento"))
    spec["componentes"] = comps
    return spec


def _spec_core(spec: Dict[str, Any], cat: LegacyCatalogs) -> Any:
    """Conteúdo técnico comparável (papel/cor/impressão/páginas/acabamentos)."""
    from services.os_legacy_format import _comp_cores, _desc_acabamento_lines

    comps = []
    for comp in spec.get("componentes") or []:
        lotes = []
        for lote in comp.get("lotes") or []:
            papel = lote.get("papel_link") or lote.get("papel_desc") or ""
            cores = _comp_cores({"lotes": [lote]}, cat)
            imp = parse_impressao(lote.get("impressao"))
            lotes.append((
                int(lote.get("paginas") or 0),
                papel_key(cat.papel_canonico(papel) or papel),
                norm_key(cores[0][1]) if cores else "",
                f"{imp[0]}/{imp[1]}" if imp else "",
            ))
        comps.append((norm_key(componente_label(comp)), tuple(lotes)))
    acab = sorted(
        norm_key(ln.lstrip("-•* "))
        for bloco in _desc_acabamento_lines({"componentes": spec.get("componentes") or [], "acabamentosGerais": spec.get("acabamentosGerais") or []})
        for ln in bloco.split(CRLF)
        if ln.strip()
    )
    return (tuple(comps), tuple(acab))


# ---------------------------------------------------------------------------
# Leitura para a tela
# ---------------------------------------------------------------------------

_DET_COLS = (
    "PapelLink, PapelDescricao, Cores, CoresDescricao, DescAcabamento, FrenteVerso, Pags, "
    "MaquinaLink, CalcPgs1, CalcPgs2, CalcPgs3"
)


def _load_det(nro: int, ano: int) -> Optional[Dict[str, Any]]:
    from database import db

    rows = db.execute_query(
        f"SELECT {_DET_COLS} FROM tabDetalhesServico "
        "WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
        (nro, ano),
    )
    return rows[0] if rows else None


_TABLE_EXISTS: Optional[bool] = None


def _snapshot_table_exists() -> bool:
    global _TABLE_EXISTS
    if _TABLE_EXISTS or _TABLE_READY:
        return True
    from database import db

    try:
        rows = db.execute_query(
            "SELECT 1 AS ok FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name = 'tab_os_componentes_legado'"
        )
        _TABLE_EXISTS = bool(rows)
    except Exception:
        _TABLE_EXISTS = False
    return bool(_TABLE_EXISTS)


def _load_snapshot(nro: int, ano: int) -> Optional[Dict[str, Any]]:
    from database import db

    if not _snapshot_table_exists():
        return None
    try:
        rows = db.execute_query(
            "SELECT hash_legado, campos_json, gerado_em FROM tab_os_componentes_legado "
            "WHERE nro_protocolo = %s AND ano_protocolo = %s",
            (nro, ano),
        )
    except Exception as exc:  # tabela ainda não criada
        logger.debug("Snapshot legado indisponível: %s", exc)
        return None
    if not rows:
        return None
    row = rows[0]
    campos = row.get("campos_json")
    if isinstance(campos, str):
        try:
            campos = json.loads(campos)
        except json.JSONDecodeError:
            campos = None
    return {"hash": row.get("hash_legado"), "campos": campos or {}, "gerado_em": row.get("gerado_em")}


def _techspec_from_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    from services.os_componentes_service import techspec_from_componentes_rows

    spec = techspec_from_componentes_rows(rows)
    for comp, row in zip(spec["componentes"], rows):
        comp["acabamentos"] = row.get("acabamentos") or []
        if row.get("verso_em_branco"):
            comp["verso_em_branco"] = True
    return spec


def resolve_especificacao(
    nro: int,
    ano: int,
    *,
    rows: Optional[List[Dict[str, Any]]] = None,
    det: Optional[Dict[str, Any]] = None,
    snapshot: Optional[Dict[str, Any]] = None,
    catalogs: Optional[LegacyCatalogs] = None,
    fetch: bool = True,
) -> Dict[str, Any]:
    """Resposta de ``GET /os/{ano}/{id}/especificacao``."""
    if fetch:
        from services.os_componentes_service import load_componentes_for_os

        rows = load_componentes_for_os(nro, ano) if rows is None else rows
        det = _load_det(nro, ano) if det is None else det
        snapshot = _load_snapshot(nro, ano) if snapshot is None else snapshot
    rows = rows or []
    det = det or {}
    cat = catalogs or load_legacy_catalogs()

    base = {
        "techspec": None,
        "origem": "web",
        "diferencas": [],
        "snapshot": bool(snapshot),
    }
    if not rows:
        if not any(det.get(f) for f in ("PapelLink", "PapelDescricao", "Cores", "CoresDescricao", "DescAcabamento", "Pags")):
            return {**base, "origem": "vazio"}
        parsed = techspec_from_legacy(det, catalogs=cat).techspec
        return {**base, "techspec": parsed, "origem": "access"}

    web_spec = {"version": 1, **techspec_to_dict(_techspec_from_rows(rows))}
    if snapshot and snapshot.get("hash"):
        if legacy_hash(det) == snapshot["hash"]:
            return {**base, "techspec": web_spec}
        diferencas = diff_legacy_fields(snapshot.get("campos"), det)
        if not diferencas:
            return {**base, "techspec": web_spec}
    else:
        diferencas = conteudo_compativel(web_spec, det, cat)
        if not diferencas:
            return {**base, "techspec": web_spec}

    merged = merge_access_into_spec(web_spec, det, campos_alterados=diferencas, catalogs=cat)
    if _spec_core(merged, cat) == _spec_core(web_spec, cat):
        # O Access diz o mesmo com outras palavras: nada a revisar.
        return {**base, "techspec": web_spec}
    return {
        **base,
        "techspec": merged,
        "origem": "access",
        "diferencas": diferencas,
        "techspec_web": web_spec,
    }
