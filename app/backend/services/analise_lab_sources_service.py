"""
Fontes N:N e crop por página/arquivo/componente do Análise Lab.

Isolado da Prova WEB: concatena PDFs por componente e resolve a hierarquia
de crop. O render compartilhado continua recebendo 1 ou 2 arquivos.
"""
from __future__ import annotations

import json
import logging
import os
import time
from typing import Any, Optional

from services.prova_web_crop_service import empty_crop, normalize_crop_sides
from services.prova_web_render_service import (
    LAB_PASTA_RENDER,
    MODE_CAPA_MIOLO,
    MODE_UNICO,
    _apply_mm_crop,
    ensure_web_render_dir,
    resolve_os_relative_pdf,
    resolve_web_render_dir,
)

logger = logging.getLogger(__name__)

COMP_CAPA = "Capa"
COMP_MIOLO = "Miolo"
COMP_UNICO = "Arq. Único"
COMPONENTES = frozenset({COMP_CAPA, COMP_MIOLO, COMP_UNICO})

CROP_SCOPES = frozenset({"page", "file", "component", "all", "miolo_central"})

_MAX_FONTES = 40
_PAGE_MAP_NAME = "pageMap.json"
_LAB_SOURCES_DIR = "_lab_sources"

Fonte = dict[str, Any]


def normalize_rel_path(path: str) -> str:
    return (path or "").strip().replace("\\", "/")


def page_crop_key(path: str, source_page: int) -> str:
    return f"{normalize_rel_path(path)}#{int(source_page)}"


def normalize_fontes(
    raw: Any,
    *,
    modo: str,
) -> list[Fonte]:
    """Valida e ordena fontes. Aceita lista ou None."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("fontes deve ser uma lista.")
    if len(raw) > _MAX_FONTES:
        raise ValueError(f"Máximo de {_MAX_FONTES} arquivos por sessão.")

    modo_norm = (modo or MODE_UNICO).strip()
    items: list[Fonte] = []
    seen: set[str] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Cada fonte deve ser um objeto.")
        path = normalize_rel_path(str(entry.get("path") or ""))
        if not path:
            raise ValueError("Fonte sem caminho.")
        if path in seen:
            raise ValueError(f"Arquivo repetido nas fontes: {path}")
        seen.add(path)
        componente = (entry.get("componente") or "").strip()
        if componente not in COMPONENTES:
            raise ValueError(f"Componente inválido: {componente or '—'}")
        if modo_norm == MODE_CAPA_MIOLO and componente == COMP_UNICO:
            raise ValueError("Modo capa+miolo não aceita arquivo único.")
        if modo_norm != MODE_CAPA_MIOLO and componente in (COMP_CAPA, COMP_MIOLO):
            raise ValueError("Modo arquivo único não aceita capa/miolo.")
        try:
            ordem = int(entry.get("ordem") if entry.get("ordem") is not None else 0)
        except (TypeError, ValueError) as exc:
            raise ValueError("Ordem de fonte inválida.") from exc
        if ordem < 0:
            raise ValueError("Ordem de fonte inválida.")
        items.append({"path": path, "componente": componente, "ordem": ordem})

    items.sort(key=lambda f: (f["componente"], f["ordem"], f["path"]))
    by_comp: dict[str, int] = {}
    ordered: list[Fonte] = []
    for fonte in items:
        seq = by_comp.get(fonte["componente"], 0)
        ordered.append({**fonte, "ordem": seq})
        by_comp[fonte["componente"]] = seq + 1
    return ordered


def fontes_from_legacy(
    *,
    modo: str,
    arquivo_unico: Optional[str],
    arquivo_capa: Optional[str],
    arquivo_miolo: Optional[str],
) -> list[Fonte]:
    modo_norm = (modo or MODE_UNICO).strip()
    if modo_norm == MODE_CAPA_MIOLO:
        raw: list[dict[str, Any]] = []
        if arquivo_capa:
            raw.append({"path": arquivo_capa, "componente": COMP_CAPA, "ordem": 0})
        if arquivo_miolo:
            raw.append({"path": arquivo_miolo, "componente": COMP_MIOLO, "ordem": 0})
        return normalize_fontes(raw, modo=MODE_CAPA_MIOLO)
    if arquivo_unico:
        return normalize_fontes(
            [{"path": arquivo_unico, "componente": COMP_UNICO, "ordem": 0}],
            modo=MODE_UNICO,
        )
    return []


def fontes_from_session(session: dict[str, Any]) -> list[Fonte]:
    modo = (session.get("modo") or MODE_UNICO).strip()
    raw = session.get("fontes")
    if isinstance(raw, list) and raw:
        return normalize_fontes(raw, modo=modo)
    return fontes_from_legacy(
        modo=modo,
        arquivo_unico=session.get("arquivoUnico"),
        arquivo_capa=session.get("arquivoCapa"),
        arquivo_miolo=session.get("arquivoMiolo"),
    )


def derive_legacy_paths(
    fontes: list[Fonte], modo: str
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Primeiro arquivo de cada slot — colunas legado."""
    unico = capa = miolo = None
    for fonte in fontes:
        if fonte["componente"] == COMP_UNICO and unico is None:
            unico = fonte["path"]
        elif fonte["componente"] == COMP_CAPA and capa is None:
            capa = fonte["path"]
        elif fonte["componente"] == COMP_MIOLO and miolo is None:
            miolo = fonte["path"]
    if (modo or "").strip() == MODE_CAPA_MIOLO:
        return None, capa, miolo
    return unico, None, None


def validate_fontes_for_modo(fontes: list[Fonte], modo: str) -> None:
    modo_norm = (modo or MODE_UNICO).strip()
    if modo_norm == MODE_CAPA_MIOLO:
        has_capa = any(f["componente"] == COMP_CAPA for f in fontes)
        has_miolo = any(f["componente"] == COMP_MIOLO for f in fontes)
        if not has_capa:
            raise ValueError("Selecione ao menos um arquivo de capa.")
        if not has_miolo:
            raise ValueError("Selecione ao menos um arquivo de miolo.")
        return
    if not any(f["componente"] == COMP_UNICO for f in fontes):
        raise ValueError("Selecione ao menos um arquivo da prova.")


def _lab_section(crop_json: Optional[dict[str, Any]]) -> dict[str, Any]:
    raw = crop_json.get("lab") if isinstance(crop_json, dict) else None
    if not isinstance(raw, dict):
        return {"all": None, "files": {}, "pages": {}, "mioloCentral": False}
    files = raw.get("files") if isinstance(raw.get("files"), dict) else {}
    pages = raw.get("pages") if isinstance(raw.get("pages"), dict) else {}
    return {
        "all": raw.get("all"),
        "files": dict(files),
        "pages": dict(pages),
        "mioloCentral": bool(raw.get("mioloCentral")),
    }


def swap_crop_left_right(crop: dict[str, Any]) -> dict[str, Any]:
    swapped = dict(crop)
    swapped["left"] = float(crop.get("right") or 0)
    swapped["right"] = float(crop.get("left") or 0)
    return swapped


def identity_crop_sides() -> dict[str, Any]:
    return empty_crop("manual")


def identity_lab_crop_json(modo: str) -> dict[str, Any]:
    zero = identity_crop_sides()
    lab = {"all": None, "files": {}, "pages": {}, "mioloCentral": False}
    if (modo or "").strip() == MODE_CAPA_MIOLO:
        return {
            "miolo": zero,
            "capa": {
                "layout": "pages",
                "lombadaMm": 0.0,
                "orelhaEsquerdaMm": 0.0,
                "orelhaDireitaMm": 0.0,
                "crop": zero,
                "sheets": [],
            },
            "lab": lab,
        }
    return {"unico": zero, "lab": lab}


def resolve_page_crop(
    crop_json: Optional[dict[str, Any]],
    *,
    path: str,
    source_page: int,
    componente: str,
    sequence_page: Optional[int] = None,
) -> dict[str, Any]:
    """página → arquivo → componente → lab.all → identidade (sem TrimBox)."""
    lab = _lab_section(crop_json)
    pages = lab["pages"]
    key = page_crop_key(path, source_page)
    page_raw = pages.get(key)
    if page_raw is not None:
        return normalize_crop_sides(page_raw) or identity_crop_sides()

    npath = normalize_rel_path(path)
    file_raw = lab["files"].get(npath)
    if file_raw is not None:
        crop = normalize_crop_sides(file_raw) or identity_crop_sides()
    else:
        crop_json = crop_json if isinstance(crop_json, dict) else {}
        crop = None
        if componente == COMP_CAPA:
            capa = crop_json.get("capa")
            if isinstance(capa, dict) and capa.get("crop") is not None:
                crop = normalize_crop_sides(capa.get("crop")) or identity_crop_sides()
        elif componente == COMP_MIOLO and crop_json.get("miolo") is not None:
            crop = normalize_crop_sides(crop_json.get("miolo")) or identity_crop_sides()
        elif componente == COMP_UNICO and crop_json.get("unico") is not None:
            crop = normalize_crop_sides(crop_json.get("unico")) or identity_crop_sides()
        if crop is None and lab.get("all") is not None:
            crop = normalize_crop_sides(lab.get("all")) or identity_crop_sides()
        if crop is None:
            crop = identity_crop_sides()

    if (
        componente == COMP_MIOLO
        and lab.get("mioloCentral")
        and sequence_page is not None
        and int(sequence_page) >= 1
        and int(sequence_page) % 2 == 0
    ):
        return swap_crop_left_right(crop)
    return crop


def apply_crop_scope(
    crop_json: Optional[dict[str, Any]],
    *,
    scope: str,
    crop: dict[str, Any],
    path: Optional[str] = None,
    source_page: Optional[int] = None,
    componente: Optional[str] = None,
    fontes: Optional[list[Fonte]] = None,
    sequence_page: Optional[int] = None,
) -> dict[str, Any]:
    """Grava o crop na camada do escopo e limpa overrides mais específicos."""
    if scope not in CROP_SCOPES:
        raise ValueError("Escopo de crop inválido.")
    crop_n = normalize_crop_sides(crop)
    if crop_n is None:
        raise ValueError("Crop inválido.")

    out: dict[str, Any] = dict(crop_json) if isinstance(crop_json, dict) else {}
    lab = _lab_section(out)
    files: dict[str, Any] = dict(lab["files"])
    pages: dict[str, Any] = dict(lab["pages"])
    fontes = fontes or []
    miolo_central = bool(lab.get("mioloCentral"))

    def _paths_for_component(comp: str) -> set[str]:
        return {normalize_rel_path(f["path"]) for f in fontes if f["componente"] == comp}

    def _clear_pages_for_paths(target_paths: set[str]) -> dict[str, Any]:
        kept: dict[str, Any] = {}
        for key, value in pages.items():
            file_part = str(key).rsplit("#", 1)[0]
            if normalize_rel_path(file_part) not in target_paths:
                kept[key] = value
        return kept

    if scope == "page":
        npath = normalize_rel_path(path or "")
        if not npath or source_page is None or int(source_page) < 1:
            raise ValueError("Informe o arquivo e a página de origem.")
        pages[page_crop_key(npath, int(source_page))] = crop_n
    elif scope == "file":
        npath = normalize_rel_path(path or "")
        if not npath:
            raise ValueError("Informe o arquivo.")
        files[npath] = crop_n
        pages = _clear_pages_for_paths({npath})
    elif scope == "component":
        comp = (componente or "").strip()
        if comp not in COMPONENTES:
            raise ValueError("Componente inválido para o crop.")
        if comp == COMP_CAPA:
            capa = dict(out["capa"]) if isinstance(out.get("capa"), dict) else {}
            capa["crop"] = crop_n
            if "layout" not in capa:
                capa["layout"] = "pages"
            out["capa"] = capa
        elif comp == COMP_MIOLO:
            out["miolo"] = crop_n
            miolo_central = False
        else:
            out["unico"] = crop_n
        target = _paths_for_component(comp)
        files = {k: v for k, v in files.items() if normalize_rel_path(k) not in target}
        pages = _clear_pages_for_paths(target)
    elif scope == "miolo_central":
        stored = crop_n
        if sequence_page is not None and int(sequence_page) >= 1 and int(sequence_page) % 2 == 0:
            stored = swap_crop_left_right(crop_n)
        out["miolo"] = stored
        miolo_central = True
        target = _paths_for_component(COMP_MIOLO)
        files = {k: v for k, v in files.items() if normalize_rel_path(k) not in target}
        pages = _clear_pages_for_paths(target)
    else:
        lab["all"] = crop_n
        out["unico"] = crop_n
        out["miolo"] = crop_n
        capa = dict(out["capa"]) if isinstance(out.get("capa"), dict) else {}
        capa["crop"] = crop_n
        if "layout" not in capa:
            capa["layout"] = "pages"
        out["capa"] = capa
        files = {}
        pages = {}
        miolo_central = False

    lab["files"] = files
    lab["pages"] = pages
    lab["mioloCentral"] = miolo_central
    if scope != "all":
        lab["all"] = lab.get("all")
    out["lab"] = lab
    return out


def merge_capa_config(
    crop_json: Optional[dict[str, Any]], capa: Optional[dict[str, Any]]
) -> dict[str, Any]:
    out: dict[str, Any] = dict(crop_json) if isinstance(crop_json, dict) else {}
    if not isinstance(capa, dict):
        return out
    current = dict(out["capa"]) if isinstance(out.get("capa"), dict) else {}
    for key in (
        "layout",
        "lombadaMm",
        "orelhaEsquerdaMm",
        "orelhaDireitaMm",
        "sheets",
        "crop",
    ):
        if key in capa:
            current[key] = capa[key]
    out["capa"] = current
    return out


def remove_crop_scope(crop_json: dict[str, Any], *, scope: str, path: str | None, source_page: int | None, componente: str | None) -> dict[str, Any]:
    out = dict(crop_json)
    lab = _lab_section(out)
    if scope == "page":
        if not path or not source_page:
            raise ValueError("Informe o arquivo e a página para remover o ajuste.")
        lab["pages"].pop(page_crop_key(path, source_page), None)
    elif scope == "file":
        if not path:
            raise ValueError("Informe o arquivo para remover o ajuste.")
        lab["files"].pop(normalize_rel_path(path), None)
    else:
        if scope == "all":
            lab["all"] = None
        if scope == "miolo_central":
            componente = COMP_MIOLO
        if scope == "component" and componente not in COMPONENTES:
            raise ValueError("Componente inválido para remover o ajuste.")
        if scope == "all" or componente == COMP_MIOLO:
            out.pop("miolo", None)
            lab["mioloCentral"] = False
        if scope == "all" or componente == COMP_UNICO:
            out.pop("unico", None)
        if scope == "all" or componente == COMP_CAPA:
            cover = dict(out.get("capa") or {})
            cover.pop("crop", None)
            out["capa"] = cover
    out["lab"] = lab
    return out


def _capa_num(val: Any) -> float:
    try:
        return float(val or 0)
    except (TypeError, ValueError):
        return 0.0


def capa_layout_changed(
    before: Optional[dict[str, Any]], after: Optional[dict[str, Any]]
) -> bool:
    """True se layout ou sheets mudaram (montagem do livro muda)."""
    b = before if isinstance(before, dict) else {}
    a = after if isinstance(after, dict) else {}
    if (b.get("layout") or "pages") != (a.get("layout") or "pages"):
        return True
    b_sheets = b.get("sheets") if isinstance(b.get("sheets"), list) else []
    a_sheets = a.get("sheets") if isinstance(a.get("sheets"), list) else []
    if (b.get("layout") or "pages") == "pages" and not b_sheets and not a_sheets:
        return False
    return b_sheets != a_sheets


def capa_mm_geometry_changed(
    before: Optional[dict[str, Any]], after: Optional[dict[str, Any]]
) -> bool:
    """True se lombada/orelhas mudaram (recorte de imagem nas faces da capa)."""
    b = before if isinstance(before, dict) else {}
    a = after if isinstance(after, dict) else {}
    for key in ("lombadaMm", "orelhaEsquerdaMm", "orelhaDireitaMm"):
        if abs(_capa_num(b.get(key)) - _capa_num(a.get(key))) > 1e-6:
            return True
    return False


def capa_structural_changed(
    before: Optional[dict[str, Any]], after: Optional[dict[str, Any]]
) -> bool:
    """True se layout/sheets ou lombada/orelhas mudaram."""
    return capa_layout_changed(before, after) or capa_mm_geometry_changed(
        before, after
    )


def resolve_dirty_lab_pages(
    *,
    scope: str,
    path: Optional[str],
    source_page: Optional[int],
    componente: Optional[str],
    fontes: list[Fonte],
    page_map: Optional[dict[str, Any]],
    crop_json: Optional[dict[str, Any]],
    modo: str,
    manifest_pages: list[dict[str, Any]],
    sequence_page: Optional[int] = None,
) -> Optional[set[int]]:
    """
    Retorna números de página do livro a regenerar, ou None para full regen.
    """
    if scope == "all":
        return None
    if not manifest_pages or not page_map:
        return None

    enriched = enrich_manifest_pages(
        list(manifest_pages),
        page_map,
        modo=modo,
        crop_json=crop_json,
    )
    dirty: set[int] = set()
    npath = normalize_rel_path(path or "") if path else ""
    comp = (componente or "").strip()
    seq = int(sequence_page) if sequence_page is not None else None

    for page in enriched:
        try:
            number = int(page.get("page") or 0)
        except (TypeError, ValueError):
            continue
        if number < 1:
            continue
        if page.get("blank"):
            continue
        role = str(page.get("role") or "")
        page_path = normalize_rel_path(str(page.get("sourcePath") or ""))
        page_comp = str(page.get("componente") or "")
        try:
            page_src = int(page.get("sourcePage") or 0)
        except (TypeError, ValueError):
            page_src = 0
        try:
            page_seq = int(page.get("sourceSequence") or 0)
        except (TypeError, ValueError):
            page_seq = 0

        if scope == "page":
            path_match = bool(npath) and page_path == npath
            src_match = source_page is not None and page_src == int(source_page)
            seq_match = seq is not None and page_seq == seq
            if (path_match and src_match) or (path_match and seq_match) or (
                not npath and src_match and (not comp or page_comp == comp)
            ):
                dirty.add(number)
                # Spread: mesma folha PDF alimenta duas faces.
                if _capa_is_spread(crop_json) and role.startswith("cover"):
                    for other in enriched:
                        if (
                            normalize_rel_path(str(other.get("sourcePath") or ""))
                            == npath
                            and int(other.get("sourcePage") or 0) == int(source_page or 0)
                        ):
                            try:
                                dirty.add(int(other["page"]))
                            except (TypeError, ValueError, KeyError):
                                pass
        elif scope == "file":
            if npath and page_path == npath:
                dirty.add(number)
        elif scope in ("component", "miolo_central"):
            target = comp or (
                COMP_MIOLO if scope == "miolo_central" else ""
            )
            if target and page_comp == target:
                dirty.add(number)
            elif target == COMP_CAPA and role.startswith("cover"):
                dirty.add(number)
            elif target == COMP_MIOLO and role == "page":
                dirty.add(number)

    return dirty if dirty else None


def _spread_side_for_role(role: str) -> Optional[str]:
    """Meia-página esquerda/direita na capa aberta."""
    r = str(role or "")
    if r in ("cover-back", "cover-front-inside"):
        return "left"
    if r in ("cover-front", "cover-back-inside"):
        return "right"
    return None


def _capa_mm_fields(crop_json: Optional[dict[str, Any]]) -> dict[str, float]:
    capa = crop_json.get("capa") if isinstance(crop_json, dict) else None
    if not isinstance(capa, dict):
        return {"lombadaMm": 0.0, "orelhaEsquerdaMm": 0.0, "orelhaDireitaMm": 0.0}
    return {
        "lombadaMm": _capa_num(capa.get("lombadaMm")),
        "orelhaEsquerdaMm": _capa_num(capa.get("orelhaEsquerdaMm")),
        "orelhaDireitaMm": _capa_num(capa.get("orelhaDireitaMm")),
    }


def ensure_lab_masters_for_pages(
    *,
    os_folder: str,
    pasta_render: str,
    pages: list[dict[str, Any]],
    scale: float,
    progress_callback: Optional[Any] = None,
    should_abort: Optional[Any] = None,
) -> int:
    """Garante mestras para as páginas do manifesto (fonte PDF → masters/)."""
    from services.analise_lab_render_engine_facade import ensure_master
    from services.prova_web_render_service import ProvaWebRenderCancelled

    cache_dir = ensure_web_render_dir(os_folder, pasta_render)
    targets = [
        p
        for p in pages
        if not p.get("blank") and p.get("sourcePath") and p.get("sourcePage")
    ]
    total = len(targets)
    done = 0
    seen: set[str] = set()
    for info in targets:
        if should_abort and should_abort():
            raise ProvaWebRenderCancelled("Render cancelado.")
        key = f"{normalize_rel_path(str(info.get('sourcePath')))}#{int(info['sourcePage'])}"
        if key in seen:
            done += 1
            if progress_callback:
                try:
                    progress_callback(done, total)
                except Exception:
                    pass
            continue
        seen.add(key)
        abs_pdf = resolve_os_relative_pdf(os_folder, str(info["sourcePath"]))
        ensure_master(
            cache_dir=cache_dir,
            abs_pdf=abs_pdf,
            rel_path=str(info["sourcePath"]),
            source_page=int(info["sourcePage"]),
            scale=float(scale),
        )
        done += 1
        if progress_callback:
            try:
                progress_callback(done, total)
            except Exception:
                pass
    return len(seen)


def rerender_lab_pages(
    *,
    session: dict[str, Any],
    os_folder: str,
    pasta_render: str,
    page_numbers: list[int],
    prepared: dict[str, Any],
    progress_callback: Optional[Any] = None,
    should_abort: Optional[Any] = None,
) -> dict[str, Any]:
    """
    Regenera páginas sujas a partir das mestras (recorte de imagem).
    Só abre o PDF quando a mestra daquela página-fonte ainda não existe.
    """
    from services.analise_lab_render_engine_facade import (
        crop_image_to_png,
        ensure_master,
        master_path,
    )
    from services.prova_web_render_service import (
        ProvaWebRenderCancelled,
        _write_manifest_json,
        render_scale,
    )

    def _check_abort() -> None:
        if should_abort and should_abort():
            raise ProvaWebRenderCancelled("Render cancelado.")

    def _progress(done: int, total: int) -> None:
        if progress_callback:
            try:
                progress_callback(max(0, int(done)), max(0, int(total)))
            except Exception:
                logger.debug("Análise Lab: progresso parcial falhou", exc_info=True)

    modo = (session.get("modo") or MODE_UNICO).strip()
    crop_json = (
        session.get("cropJson") if isinstance(session.get("cropJson"), dict) else None
    )
    page_map = prepared.get("page_map") or load_page_map(os_folder, pasta_render)
    manifest = load_ready_lab_manifest(os_folder, pasta_render)
    if not manifest or not isinstance(manifest.get("pages"), list):
        raise ValueError("Manifesto indisponível para regeneração parcial.")

    cache_dir = ensure_web_render_dir(os_folder, pasta_render)
    pages = list(manifest["pages"])
    enriched = enrich_manifest_pages(
        pages, page_map, modo=modo, crop_json=crop_json
    )
    by_number = {int(p["page"]): p for p in enriched if p.get("page") is not None}
    targets = sorted({int(n) for n in page_numbers if int(n) >= 1 and int(n) in by_number})
    if not targets:
        raise ValueError("Nenhuma página válida para regeneração parcial.")

    stored = manifest.get("renderScale")
    try:
        scale = float(stored)
    except (TypeError, ValueError):
        scale = 0.0
    if scale <= 0:
        stored_pages = manifest.get("totalSourcePages") or manifest.get("pageCount")
        try:
            page_count = int(stored_pages) if stored_pages is not None else None
        except (TypeError, ValueError):
            page_count = None
        scale = render_scale(page_count)

    capa_mm = _capa_mm_fields(crop_json)
    is_spread = _capa_is_spread(crop_json)
    total = len(targets)
    _progress(0, total)
    done = 0
    rev_stamp = int(time.time())

    for number in targets:
        _check_abort()
        info = by_number[number]
        if info.get("blank"):
            done += 1
            _progress(done, total)
            continue
        src_path = info.get("sourcePath")
        src_page = info.get("sourcePage")
        role = str(info.get("role") or "page")
        comp = info.get("componente") or (
            COMP_CAPA
            if role.startswith("cover")
            else (COMP_MIOLO if modo == MODE_CAPA_MIOLO else COMP_UNICO)
        )
        if not src_path or not src_page:
            raise ValueError(f"Página {number} sem mapeamento de origem.")
        crop = resolve_page_crop(
            crop_json,
            path=str(src_path),
            source_page=int(src_page),
            componente=str(comp),
            sequence_page=info.get("sourceSequence"),
        )
        abs_pdf = resolve_os_relative_pdf(os_folder, str(src_path))
        master_meta = ensure_master(
            cache_dir=cache_dir,
            abs_pdf=abs_pdf,
            rel_path=str(src_path),
            source_page=int(src_page),
            scale=float(scale),
        )
        dest = os.path.join(cache_dir, f"page_{number}.png")
        spread_side = _spread_side_for_role(role) if is_spread else None
        orelha = 0.0
        lombada = 0.0
        if spread_side == "left":
            orelha = capa_mm["orelhaEsquerdaMm"]
            lombada = capa_mm["lombadaMm"]
        elif spread_side == "right":
            orelha = capa_mm["orelhaDireitaMm"]
            lombada = capa_mm["lombadaMm"]
        dims = crop_image_to_png(
            master_png=master_path(cache_dir, master_meta),
            dest_png=dest,
            width_pt=float(master_meta["widthPt"]),
            height_pt=float(master_meta["heightPt"]),
            crop_mm=crop,
            spread_side=spread_side,
            lombada_mm=lombada,
            orelha_mm=orelha,
        )
        page_meta = {
            "page": number,
            "file": f"page_{number}.png",
            "width": dims["width"],
            "height": dims["height"],
            "widthPt": dims["widthPt"],
            "heightPt": dims["heightPt"],
            "role": role,
            "blank": False,
            "rev": rev_stamp,
            "crop": {
                "top": float(crop.get("top") or 0),
                "right": float(crop.get("right") or 0),
                "bottom": float(crop.get("bottom") or 0),
                "left": float(crop.get("left") or 0),
            },
            "masterWidthPt": float(master_meta["widthPt"]),
            "masterHeightPt": float(master_meta["heightPt"]),
            "masterKey": master_meta.get("key"),
            "sourcePath": normalize_rel_path(str(src_path)),
            "sourcePage": int(src_page),
            "sourceSequence": info.get("sourceSequence"),
            "componente": comp,
        }
        for i, p in enumerate(pages):
            if int(p.get("page") or 0) == number:
                pages[i] = {**p, **page_meta}
                break
        done += 1
        _progress(done, total)

    manifest = dict(manifest)
    manifest["pages"] = pages
    manifest["pageCount"] = len(pages)
    manifest["partial"] = False
    manifest["renderScale"] = float(scale)
    # Mantém cacheKey estável; bust por página via rev
    path = os.path.join(cache_dir, "manifest.json")
    _write_manifest_json(path, manifest)
    _progress(total, total)
    return manifest


_DEFAULT_SPREAD_SHEETS = [
    {"pageIndex": 0, "leftRole": "cover-back", "rightRole": "cover-front"},
    {
        "pageIndex": 1,
        "leftRole": "cover-front-inside",
        "rightRole": "cover-back-inside",
    },
]


def build_lab_book_page_specs(
    session: dict[str, Any],
    os_folder: str | None,
    *,
    page_map: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Monta a lista ordenada de páginas do livro (role + origem + crop)
    sem rasterizar. Usada pelo job do servidor e pelo plano local.
    """
    modo = (session.get("modo") or MODE_UNICO).strip()
    fontes = fontes_from_session(session)
    validate_fontes_for_modo(fontes, modo)
    crop_json = (
        session.get("cropJson") if isinstance(session.get("cropJson"), dict) else None
    )
    if page_map is None:
        if os_folder is None:
            raise ValueError("Informe a pasta ou o mapa de páginas.")
        page_map = build_source_page_map(fontes, os_folder)
    by_comp = page_map.get("byComponent") or {}
    specs: list[dict[str, Any]] = []

    def _spec(
        *,
        role: str,
        src: dict[str, Any],
        spread_side: Optional[str] = None,
        blank: bool = False,
    ) -> dict[str, Any]:
        if blank:
            return {"role": role, "blank": True}
        path = str(src.get("path") or "")
        source_page = int(src.get("sourcePage") or 0)
        comp = str(src.get("componente") or COMP_UNICO)
        seq = int(src.get("mergedIndex") or 0) + 1
        crop = resolve_page_crop(
            crop_json,
            path=path,
            source_page=source_page,
            componente=comp,
            sequence_page=seq,
        )
        abs_pdf = resolve_os_relative_pdf(os_folder, path) if os_folder is not None else None
        return {
            "role": role,
            "blank": False,
            "path": normalize_rel_path(path),
            "absPath": abs_pdf,
            "sourcePage": source_page,
            "sourceSequence": seq,
            "componente": comp,
            "crop": crop,
            "spreadSide": spread_side,
        }

    if modo != MODE_CAPA_MIOLO:
        for src in list(by_comp.get(COMP_UNICO) or []):
            specs.append(_spec(role="page", src=src))
        if len(specs) >= 2:
            specs[0]["role"] = "cover-front"
            specs[-1]["role"] = "cover-back"
        return specs

    capa_list = list(by_comp.get(COMP_CAPA) or [])
    miolo_list = list(by_comp.get(COMP_MIOLO) or [])
    capa_mm = _capa_mm_fields(crop_json)
    is_spread = _capa_is_spread(crop_json)

    cover_entries: list[dict[str, Any]] = []
    if is_spread:
        capa_cfg = crop_json.get("capa") if isinstance(crop_json, dict) else {}
        sheets = (
            capa_cfg.get("sheets")
            if isinstance(capa_cfg, dict) and isinstance(capa_cfg.get("sheets"), list)
            else None
        ) or list(_DEFAULT_SPREAD_SHEETS)
        for sheet in sheets:
            try:
                page_index = int(sheet.get("pageIndex", 0))
            except (TypeError, ValueError):
                continue
            if page_index < 0 or page_index >= len(capa_list):
                continue
            src = capa_list[page_index]
            left_role = str(sheet.get("leftRole") or "cover-back")
            right_role = str(sheet.get("rightRole") or "cover-front")
            cover_entries.append(
                _spec(role=left_role, src=src, spread_side="left")
            )
            cover_entries.append(
                _spec(role=right_role, src=src, spread_side="right")
            )
    else:
        roles = (
            # Duas páginas soltas: 1ª e 4ª capa.
            ["cover-front", "cover-back"]
            if len(capa_list) == 2
            else ["cover-front", "cover-front-inside", "cover-back-inside", "cover-back"]
        )
        for idx, role in enumerate(roles):
            if idx < len(capa_list):
                cover_entries.append(_spec(role=role, src=capa_list[idx]))

    # Montagem clássica: cover-front, cover-front-inside, miolo..., cover-back-inside, cover-back
    ordered_covers = {e["role"]: e for e in cover_entries}
    # Capa sempre tem 4 páginas: só 1ª e 4ª no arquivo → 2ª e 3ª em branco.
    if "cover-front" in ordered_covers and "cover-back" in ordered_covers:
        for role in ("cover-front-inside", "cover-back-inside"):
            ordered_covers.setdefault(role, _spec(role=role, src={}, blank=True))
    if "cover-front" in ordered_covers:
        specs.append(ordered_covers["cover-front"])
    if "cover-front-inside" in ordered_covers:
        specs.append(ordered_covers["cover-front-inside"])
    for src in miolo_list:
        specs.append(_spec(role="page", src=src))
    if len(miolo_list) % 2 == 1:
        specs.append({"role": "page", "blank": True})
    if "cover-back-inside" in ordered_covers:
        specs.append(ordered_covers["cover-back-inside"])
    if "cover-back" in ordered_covers:
        specs.append(ordered_covers["cover-back"])

    # Anexa mm de capa para o recorte spread
    for spec in specs:
        if spec.get("spreadSide"):
            spec["lombadaMm"] = capa_mm["lombadaMm"]
            if spec["spreadSide"] == "left":
                spec["orelhaMm"] = capa_mm["orelhaEsquerdaMm"]
            else:
                spec["orelhaMm"] = capa_mm["orelhaDireitaMm"]
    return specs


def render_lab_book_from_specs(
    *,
    os_folder: str,
    pasta_render: str,
    specs: list[dict[str, Any]],
    scale: float,
    mode: str,
    progress_callback: Optional[Any] = None,
    should_abort: Optional[Any] = None,
    progressive: bool = True,
) -> dict[str, Any]:
    """Rasteriza mestras (se preciso) e grava page_N.png a partir dos specs."""
    from services.analise_lab_render_engine_facade import (
        crop_image_to_png,
        ensure_master,
        master_path,
    )
    from services.prova_web_render_service import (
        ProvaWebRenderCancelled,
        _write_manifest_json,
    )

    def _check_abort() -> None:
        if should_abort and should_abort():
            raise ProvaWebRenderCancelled("Render cancelado.")

    cache_dir = ensure_web_render_dir(os_folder, pasta_render)
    total = max(1, len(specs))
    pages: list[dict[str, Any]] = []
    rev_stamp = int(time.time())
    last_publish = 0.0

    for index, spec in enumerate(specs):
        _check_abort()
        number = index + 1
        if spec.get("blank"):
            # Página em branco: PNG 1x1 transparente não — usa placeholder branco mínimo
            from PIL import Image

            dest = os.path.join(cache_dir, f"page_{number}.png")
            Image.new("RGB", (8, 8), (255, 255, 255)).save(dest)
            # Mesmo formato da página anterior (face da capa ou miolo), para não sair minúscula.
            prev = pages[-1] if pages else {}
            pages.append(
                {
                    "page": number,
                    "file": f"page_{number}.png",
                    "width": prev.get("width", 8),
                    "height": prev.get("height", 8),
                    "widthPt": prev.get("widthPt", 1.0),
                    "heightPt": prev.get("heightPt", 1.0),
                    "role": spec.get("role") or "page",
                    "blank": True,
                    "rev": rev_stamp,
                }
            )
        else:
            master_meta = ensure_master(
                cache_dir=cache_dir,
                abs_pdf=str(spec["absPath"]),
                rel_path=str(spec["path"]),
                source_page=int(spec["sourcePage"]),
                scale=float(scale),
            )
            dest = os.path.join(cache_dir, f"page_{number}.png")
            dims = crop_image_to_png(
                master_png=master_path(cache_dir, master_meta),
                dest_png=dest,
                width_pt=float(master_meta["widthPt"]),
                height_pt=float(master_meta["heightPt"]),
                crop_mm=spec.get("crop") or identity_crop_sides(),
                spread_side=spec.get("spreadSide"),
                lombada_mm=float(spec.get("lombadaMm") or 0),
                orelha_mm=float(spec.get("orelhaMm") or 0),
            )
            crop = normalize_crop_sides(spec.get("crop")) or identity_crop_sides()
            pages.append(
                {
                    "page": number,
                    "file": f"page_{number}.png",
                    "width": dims["width"],
                    "height": dims["height"],
                    "widthPt": dims["widthPt"],
                    "heightPt": dims["heightPt"],
                    "role": spec.get("role") or "page",
                    "blank": False,
                    "rev": rev_stamp,
                    "crop": {
                        "top": float(crop["top"]),
                        "right": float(crop["right"]),
                        "bottom": float(crop["bottom"]),
                        "left": float(crop["left"]),
                    },
                    "masterWidthPt": float(master_meta["widthPt"]),
                    "masterHeightPt": float(master_meta["heightPt"]),
                    "masterKey": master_meta.get("key"),
                    "sourcePath": normalize_rel_path(str(spec["path"])),
                    "sourcePage": int(spec["sourcePage"]),
                    "sourceSequence": spec.get("sourceSequence"),
                    "componente": spec.get("componente"),
                }
            )
        if progress_callback:
            try:
                progress_callback(number, total)
            except Exception:
                pass
        if progressive and (number == 1 or number % 5 == 0 or time.time() - last_publish > 1.0):
            partial = {
                "mode": mode,
                "pageCount": len(pages),
                "expectedPageCount": total,
                "pages": list(pages),
                "partial": True,
                "cacheKey": f"lab-{rev_stamp}",
                "renderScale": float(scale),
            }
            _write_manifest_json(
                os.path.join(cache_dir, "manifest.json"),
                partial,
                required=False,
            )
            last_publish = time.time()

    manifest = {
        "mode": mode,
        "pageCount": len(pages),
        "expectedPageCount": len(pages),
        "pages": pages,
        "partial": False,
        "cacheKey": f"lab-{rev_stamp}",
        "renderScale": float(scale),
    }
    _write_manifest_json(os.path.join(cache_dir, "manifest.json"), manifest)
    if progress_callback:
        try:
            progress_callback(total, total)
        except Exception:
            pass
    return manifest


def enrich_lab_manifest_after_full_render(
    *,
    session: dict[str, Any],
    os_folder: str,
    pasta_render: str,
    page_map: Optional[dict[str, Any]] = None,
    should_abort: Optional[Any] = None,
) -> Optional[dict[str, Any]]:
    """
    Após o raster completo: grava mestras e anexa crop/master dims no manifesto.
    """
    from services.analise_lab_render_engine_facade import get_master_meta
    from services.prova_web_render_service import _write_manifest_json, render_scale

    manifest = load_ready_lab_manifest(os_folder, pasta_render)
    if not manifest or not isinstance(manifest.get("pages"), list):
        return None
    modo = (session.get("modo") or MODE_UNICO).strip()
    crop_json = (
        session.get("cropJson") if isinstance(session.get("cropJson"), dict) else None
    )
    page_map = page_map or load_page_map(os_folder, pasta_render)
    enriched = enrich_manifest_pages(
        list(manifest["pages"]), page_map, modo=modo, crop_json=crop_json
    )
    stored = manifest.get("renderScale")
    try:
        scale = float(stored) if stored is not None else 0.0
    except (TypeError, ValueError):
        scale = 0.0
    if scale <= 0:
        scale = render_scale(len(enriched) or None)
    try:
        ensure_lab_masters_for_pages(
            os_folder=os_folder,
            pasta_render=pasta_render,
            pages=enriched,
            scale=scale,
            should_abort=should_abort,
        )
    except Exception:
        logger.warning(
            "Análise Lab: falha ao materializar mestras após full render",
            exc_info=True,
        )
    cache_dir = ensure_web_render_dir(os_folder, pasta_render)
    rev_stamp = int(time.time())
    out_pages: list[dict[str, Any]] = []
    for page in enriched:
        if page.get("blank") or not page.get("sourcePath") or not page.get("sourcePage"):
            out_pages.append(page)
            continue
        crop = resolve_page_crop(
            crop_json,
            path=str(page["sourcePath"]),
            source_page=int(page["sourcePage"]),
            componente=str(page.get("componente") or COMP_UNICO),
            sequence_page=page.get("sourceSequence"),
        )
        master = get_master_meta(
            cache_dir, str(page["sourcePath"]), int(page["sourcePage"])
        )
        extra: dict[str, Any] = {
            "rev": int(page.get("rev") or rev_stamp),
            "crop": {
                "top": float(crop.get("top") or 0),
                "right": float(crop.get("right") or 0),
                "bottom": float(crop.get("bottom") or 0),
                "left": float(crop.get("left") or 0),
            },
            "sourcePath": normalize_rel_path(str(page["sourcePath"])),
            "sourcePage": int(page["sourcePage"]),
        }
        if master:
            extra["masterWidthPt"] = float(master["widthPt"])
            extra["masterHeightPt"] = float(master["heightPt"])
            extra["masterKey"] = master.get("key")
        out_pages.append({**page, **extra})
    manifest = dict(manifest)
    manifest["pages"] = out_pages
    manifest["renderScale"] = float(scale)
    _write_manifest_json(os.path.join(cache_dir, "manifest.json"), manifest)
    return manifest


def render_identity_crop_json(
    crop_json: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Insets zerados para o render; preserva layout/lombada/orelhas da capa."""
    zero = identity_crop_sides()
    capa_raw = crop_json.get("capa") if isinstance(crop_json, dict) else None
    capa: dict[str, Any]
    if isinstance(capa_raw, dict):
        capa = dict(capa_raw)
        capa["crop"] = zero
    else:
        capa = {
            "layout": "pages",
            "lombadaMm": 0.0,
            "orelhaEsquerdaMm": 0.0,
            "orelhaDireitaMm": 0.0,
            "crop": zero,
            "sheets": [],
        }
    return {"unico": zero, "miolo": zero, "capa": capa}


def _is_multi_file(fontes: list[Fonte]) -> bool:
    by_comp: dict[str, int] = {}
    for fonte in fontes:
        by_comp[fonte["componente"]] = by_comp.get(fonte["componente"], 0) + 1
    return any(count > 1 for count in by_comp.values())


def _has_lab_overrides(crop_json: Optional[dict[str, Any]]) -> bool:
    lab = _lab_section(crop_json)
    if lab.get("all") is not None:
        return True
    if lab.get("files"):
        return True
    if lab.get("pages"):
        return True
    if lab.get("mioloCentral"):
        return True
    return False


def _append_cropped_page(
    out_doc: Any, src_doc: Any, page_index: int, crop_mm: dict[str, Any]
) -> None:
    page = src_doc.load_page(page_index)
    _apply_mm_crop(page, crop_mm)
    clip = page.cropbox
    width = float(clip.width)
    height = float(clip.height)
    if width < 8 or height < 8:
        raise ValueError("Crop excessivo: área útil insuficiente.")
    new_page = out_doc.new_page(width=width, height=height)
    new_page.show_pdf_page(new_page.rect, src_doc, page_index, clip=clip)


def _fontes_for_component(fontes: list[Fonte], componente: str) -> list[Fonte]:
    return [f for f in fontes if f["componente"] == componente]


def build_source_page_map(
    fontes: list[Fonte],
    os_folder: str,
) -> dict[str, Any]:
    """Inventário página-fonte → índice concatenado, sem rasterizar."""
    import fitz

    by_comp: dict[str, list[dict[str, Any]]] = {
        COMP_CAPA: [],
        COMP_MIOLO: [],
        COMP_UNICO: [],
    }
    warnings: list[str] = []
    for componente in (COMP_CAPA, COMP_MIOLO, COMP_UNICO):
        merged_index = 0
        for fonte in _fontes_for_component(fontes, componente):
            full = resolve_os_relative_pdf(os_folder, fonte["path"])
            with fitz.open(full) as doc:
                for index in range(len(doc)):
                    by_comp[componente].append(
                        {
                            "mergedIndex": merged_index,
                            "path": fonte["path"],
                            "sourcePage": index + 1,
                            "componente": componente,
                        }
                    )
                    merged_index += 1
        if componente == COMP_CAPA and merged_index > 4:
            warnings.append(
                f"Capa concatenada tem {merged_index} páginas; "
                "a montagem usa no máximo 4."
            )
    return {"byComponent": by_comp, "warnings": warnings}


def concatenate_component_pdfs(
    fontes: list[Fonte],
    os_folder: str,
    crop_json: Optional[dict[str, Any]],
    dest_dir: str,
) -> tuple[dict[str, str], dict[str, Any]]:
    """Gera PDFs mesclados por componente. Retorna (paths_abs, page_map)."""
    import fitz

    os.makedirs(dest_dir, exist_ok=True)
    page_map = build_source_page_map(fontes, os_folder)
    abs_paths: dict[str, str] = {}
    names = {
        COMP_CAPA: "capa.pdf",
        COMP_MIOLO: "miolo.pdf",
        COMP_UNICO: "unico.pdf",
    }
    for componente, filename in names.items():
        slot = _fontes_for_component(fontes, componente)
        if not slot:
            continue
        out = fitz.open()
        try:
            merged_index = 0
            for fonte in slot:
                full = resolve_os_relative_pdf(os_folder, fonte["path"])
                with fitz.open(full) as src:
                    for index in range(len(src)):
                        crop = resolve_page_crop(
                            crop_json,
                            path=fonte["path"],
                            source_page=index + 1,
                            componente=componente,
                            sequence_page=merged_index + 1,
                        )
                        _append_cropped_page(out, src, index, crop)
                        merged_index += 1
            dest = os.path.join(dest_dir, filename)
            out.save(dest)
            abs_paths[componente] = dest
        finally:
            out.close()
    return abs_paths, page_map


def prepare_lab_render(
    session: dict[str, Any],
    os_folder: str,
) -> dict[str, Any]:
    """
    Resolve caminhos e crop_json para ensure_prova_web_pages.

    Sessão legado (1 arquivo/slot, sem overrides lab): usa os PDFs originais.
    Caso contrário concatena em AnaliseLab/_lab_sources/.
    """
    modo = (session.get("modo") or MODE_UNICO).strip()
    fontes = fontes_from_session(session)
    validate_fontes_for_modo(fontes, modo)
    crop_json = session.get("cropJson") if isinstance(session.get("cropJson"), dict) else None
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    page_map = build_source_page_map(fontes, os_folder)

    use_concat = _is_multi_file(fontes) or _has_lab_overrides(crop_json)
    if not use_concat:
        if modo == MODE_CAPA_MIOLO:
            capa = resolve_os_relative_pdf(os_folder, derive_legacy_paths(fontes, modo)[1] or "")
            miolo = resolve_os_relative_pdf(os_folder, derive_legacy_paths(fontes, modo)[2] or "")
            sources = [capa, miolo]
        else:
            unico = resolve_os_relative_pdf(os_folder, derive_legacy_paths(fontes, modo)[0] or "")
            sources = [unico]
        return {
            "mode": modo,
            "source_paths": sources,
            "crop_json": crop_json,
            "page_map": page_map,
            "concatenated": False,
        }

    cache_dir = ensure_web_render_dir(os_folder, pasta)
    dest_dir = os.path.join(cache_dir, _LAB_SOURCES_DIR)
    abs_paths, page_map = concatenate_component_pdfs(
        fontes, os_folder, crop_json, dest_dir
    )
    if modo == MODE_CAPA_MIOLO:
        sources = [abs_paths[COMP_CAPA], abs_paths[COMP_MIOLO]]
    else:
        sources = [abs_paths[COMP_UNICO]]
    return {
        "mode": modo,
        "source_paths": sources,
        "crop_json": render_identity_crop_json(crop_json),
        "page_map": page_map,
        "concatenated": True,
    }


def write_page_map(os_folder: str, pasta_render: str, page_map: dict[str, Any]) -> None:
    cache_dir = ensure_web_render_dir(os_folder, pasta_render)
    path = os.path.join(cache_dir, _PAGE_MAP_NAME)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(page_map, fh, ensure_ascii=False)


def load_page_map(os_folder: str, pasta_render: str) -> Optional[dict[str, Any]]:
    try:
        cache_dir = resolve_web_render_dir(os_folder, pasta_render)
    except (FileNotFoundError, ValueError, OSError):
        return None
    path = os.path.join(cache_dir, _PAGE_MAP_NAME)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def load_ready_lab_manifest(
    os_folder: str, pasta_render: str
) -> Optional[dict[str, Any]]:
    """Lê manifest.json do Lab sem checar cacheKey (paths concatenados diferem)."""
    try:
        cache_dir = resolve_web_render_dir(os_folder, pasta_render)
    except (FileNotFoundError, ValueError, OSError):
        return None
    path = os.path.join(cache_dir, "manifest.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _capa_is_spread(crop_json: Optional[dict[str, Any]]) -> bool:
    capa = crop_json.get("capa") if isinstance(crop_json, dict) else None
    if not isinstance(capa, dict):
        return False
    return (capa.get("layout") or "") == "spread"


def enrich_manifest_pages(
    pages: list[dict[str, Any]],
    page_map: Optional[dict[str, Any]],
    *,
    modo: str,
    crop_json: Optional[dict[str, Any]] = None,
) -> list[dict[str, Any]]:
    """Anexa sourcePath/sourcePage/componente às páginas montadas."""
    if not page_map:
        return pages
    by_comp = page_map.get("byComponent") if isinstance(page_map, dict) else None
    if not isinstance(by_comp, dict):
        return pages

    capa_list = list(by_comp.get(COMP_CAPA) or [])
    miolo_list = list(by_comp.get(COMP_MIOLO) or [])
    unico_list = list(by_comp.get(COMP_UNICO) or [])
    spread = _capa_is_spread(crop_json)

    if spread:
        role_to_capa = {
            "cover-back": 0,
            "cover-front": 0,
            "cover-front-inside": 1,
            "cover-back-inside": 1,
        }
    else:
        role_to_capa = {
            "cover-front": 0,
            "cover-front-inside": 1,
            "cover-back-inside": 2,
            "cover-back": 1 if len(capa_list) == 2 else 3,
        }

    miolo_i = 0
    unico_i = 0
    enriched: list[dict[str, Any]] = []
    for page in pages:
        extra: dict[str, Any] = {}
        if page.get("blank"):
            enriched.append(page)
            continue
        role = page.get("role") or ""
        src = None
        if (modo or "").strip() != MODE_CAPA_MIOLO:
            if unico_i < len(unico_list):
                src = unico_list[unico_i]
                unico_i += 1
        elif role == "page":
            if miolo_i < len(miolo_list):
                src = miolo_list[miolo_i]
                miolo_i += 1
        elif role in role_to_capa:
            idx = role_to_capa[role]
            if 0 <= idx < len(capa_list):
                src = capa_list[idx]
        if src and not (page.get("sourcePath") and page.get("sourcePage") and page.get("componente")):
            extra = {
                "sourcePath": src.get("path"),
                "sourcePage": src.get("sourcePage"),
                "sourceSequence": int(src.get("mergedIndex") or 0) + 1,
                "componente": src.get("componente"),
            }
        enriched.append({**page, **extra})
    return enriched
