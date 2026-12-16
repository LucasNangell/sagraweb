"""Projeção de páginas recortadas a partir de mestras existentes."""
from __future__ import annotations

from services import analise_lab_sources_service as sources
from services.analise_lab_render_engine_facade import crop_rect_px, spread_face_rect_px


def project_pages(pages: list[dict], settings: dict) -> list[dict]:
    projected = []
    spread = sources._capa_is_spread(settings)
    cover = settings.get("capa") or {}
    sheets = cover.get("sheets") or sources._DEFAULT_SPREAD_SHEETS
    for page in pages:
        if page.get("blank"):
            # Herda o formato já projetado da página anterior (face da capa aberta, não a folha inteira).
            prev = projected[-1] if projected else {}
            projected.append({**page, **{k: prev[k] for k in ("width", "height", "widthPt", "heightPt") if k in prev}})
            continue
        width = float(page.get("masterWidthPt") or 0)
        height = float(page.get("masterHeightPt") or 0)
        path = page.get("sourcePath")
        number = int(page.get("sourcePage") or 0)
        if not path or number < 1 or width <= 0 or height <= 0 or not page.get("masterKey"):
            raise ValueError("A montagem precisa ser preparada antes do crop visual.")
        component = page.get("componente") or sources.COMP_UNICO
        crop = sources.resolve_page_crop(
            settings, path=path, source_page=number, componente=component,
            sequence_page=page.get("sourceSequence"),
        )
        grid = 100000
        options = {}
        if component == sources.COMP_CAPA and spread:
            role = page.get("role")
            sides = {page["spreadSide"]} if page.get("spreadSide") else {
                side
                for sheet in sheets if int(sheet.get("pageIndex") or 0) + 1 == number
                for side in ("left", "right") if sheet.get(f"{side}Role") == role
            }
            if len(sides) != 1:
                raise ValueError("Não foi possível localizar a face da capa nesta montagem.")
            side = next(iter(sides))
            options = {
                "side": side,
                "lombada_mm": float(cover.get("lombadaMm") or 0),
                "orelha_mm": float(cover.get("orelhaEsquerdaMm" if side == "left" else "orelhaDireitaMm") or 0),
            }
        try:
            geometry = spread_face_rect_px if options else crop_rect_px
            left, top, right, bottom = geometry(grid, grid, width, height, crop_mm=crop, **options)
        except ValueError as exc:
            raise ValueError(f"Página {page['page']}: {exc}") from exc
        ratios = [left / grid, top / grid, (right - left) / grid, (bottom - top) / grid]
        projected.append({
            **page, "crop": crop, "visualCrop": ratios,
            "widthPt": round(width * ratios[2], 2), "heightPt": round(height * ratios[3], 2),
        })
    return projected


def select_prepared_sources(rows: list[dict], label: str, fontes: list[dict]):
    """Vincula cada PDF ao evento que o preparou, sem depender da pasta de rede."""
    revision = label.strip().lower().split(" ", 1)[0].removeprefix("v")
    if not revision.isdigit():
        return None
    pending = {sources.normalize_rel_path(f["path"]) for f in fontes}
    files, events = [], []
    seen = set()
    ready = [r for r in rows if r["Estado"] == "ready" and r["Catalogo"]]
    for row in sorted(ready, key=lambda r: int(r["Catalogo"]["revision"]), reverse=True):
        catalog = row["Catalogo"]
        number = int(catalog["revision"])
        if number > int(revision) or number in seen:
            continue
        seen.add(number)
        selected = []
        for file in catalog["files"]:
            path = sources.normalize_rel_path(file.get("sourcePath") or file["path"])
            if path in pending:
                pending.remove(path)
                selected.append(file)
        if not events and (number != int(revision) or not selected):
            return None
        if selected:
            files.extend(selected)
            events.append(row["Evento"])
        if not pending:
            return {"files": files}, events
    return None


def assemble_prepared_catalog(catalog: dict, session: dict) -> list[dict]:
    originals = {
        sources.normalize_rel_path(file.get("sourcePath") or file["path"]): file
        for file in catalog["files"]
    }
    by_component: dict[str, list[dict]] = {}
    for font in sources.fontes_from_session(session):
        path, component = font["path"], font["componente"]
        file = originals.get(sources.normalize_rel_path(path))
        if not file:
            raise ValueError("A montagem selecionou uma fonte que não está preparada.")
        entries = by_component.setdefault(component, [])
        for page in file["pages"]:
            entries.append({"path": path, "sourcePage": page["page"], "componente": component, "mergedIndex": len(entries)})
    specs = sources.build_lab_book_page_specs(session, None, page_map={"byComponent": by_component})
    pages = []
    for number, spec in enumerate(specs, 1):
        if spec.get("blank"):
            previous = pages[-1]
            pages.append({"page": number, "role": spec["role"], "blank": True,
                          "width": previous["width"], "height": previous["height"],
                          "widthPt": previous["widthPt"], "heightPt": previous["heightPt"], "file": ""})
            continue
        file = originals[sources.normalize_rel_path(spec["path"])]
        page = file["pages"][spec["sourcePage"] - 1]
        pages.append({
            **page, "page": number, "role": spec["role"],
            "sourcePath": spec["path"], "sourcePage": spec["sourcePage"],
            "sourceSequence": spec["sourceSequence"], "componente": spec["componente"],
            "masterWidthPt": page["widthPt"], "masterHeightPt": page["heightPt"],
            "width": round(page["widthPt"]), "height": round(page["heightPt"]),
            "masterKey": file["key"], "preparedKey": file["key"], "spreadSide": spec["spreadSide"],
            "file": f"{page['page']}.png",
        })
    return project_pages(pages, session["cropJson"])
