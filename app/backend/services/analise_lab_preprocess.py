"""Preparação independente dos originais para o catálogo de visualização."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from services.analise_lab_archive import _within, os_path

_REVISION = re.compile(r"\banalisar(?:\s+(?:novos?\s+)?arquivos?)?\s+v\s*(\d+)\b")
_PDF_LIMIT = 1024 ** 3
_PAGE_LIMIT = 1600
_PIXEL_LIMIT = 20_000_000
_SCALE = 1.25


@dataclass(frozen=True)
class LabEvent:
    kind: str
    version: int | None = None


def _normalize(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def classify_movement(row: dict) -> LabEvent | None:
    situation = _normalize(row.get("SituacaoLink"))
    sector = _normalize(row.get("SetorLink"))
    note = _normalize(row.get("Observaçao"))
    if situation == "recebido" and (
        sector in {"expedicao", "correspondencia", "sedir"} or sector.startswith("sedir ")
    ):
        return LabEvent("cleanup")
    if sector != "sefoc":
        return None
    revision = _REVISION.search(note)
    if situation == "recebido" and (not note or "analisar" in note or "arquivo" in note):
        return LabEvent("prepare", int(revision[1]) if revision else None)
    if situation == "saida p/" or (situation == "em execucao" and (
        revision or re.search(r"\banalisar\s+(?:novos?\s+)?arquivos?\b", note)
    )):
        return LabEvent("prepare", int(revision[1]) if revision else None)
    return None


def _signature(path: Path) -> tuple[int, int]:
    info = path.stat()
    return info.st_size, info.st_mtime_ns


def list_original_pdfs(folder: Path) -> dict[str, tuple[int, int]]:
    files = {}
    for directory, children, names in os.walk(folder):
        current = Path(directory)
        for child in children:
            _within(current, child)
        for name in names:
            if name.lower().endswith(".pdf"):
                path = _within(current, name)
                files[path.relative_to(folder).as_posix()] = _signature(path)
                if len(files) > 120:
                    raise ValueError("Quantidade de PDFs acima do limite de preparação.")
    return dict(sorted(files.items()))


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()  # file_digest só existe no Python 3.11; produção roda 3.10
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_pdf_end(path: Path, size: int) -> None:
    # Avoid opening a truncated copy in MuPDF. On Windows the failed open
    # can retain a temporary file handle until its exception is released.
    with path.open("rb") as stream:
        stream.seek(max(0, size - 64 * 1024))
        tail = stream.read(64 * 1024)
    if b"%%EOF" not in tail:
        raise OSError("Aguardando o fim da cópia do PDF original.")


def _install(target: Path, writer: Callable[[Path], None]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as temp:
        staging = Path(temp.name)
    try:
        writer(staging)
        os.replace(staging, target)
    finally:
        staging.unlink(missing_ok=True)


def _write_json(target: Path, value: dict) -> None:
    _install(target, lambda path: path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8"))


def _snapshot(source: Path, staging: Path, digest: str):
    from contextlib import contextmanager

    @contextmanager
    def snapshot():
        staging.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=staging) as folder:
            copied = Path(folder) / "source.pdf"
            shutil.copyfile(source, copied)
            if _file_hash(copied) != digest:
                raise OSError("O original mudou durante a cópia.")
            yield copied
    return snapshot()


def inspection_page_meta(page, number: int) -> dict:
    from services.prova_web_crop_service import suggested_crop_from_page

    suggestion, source = suggested_crop_from_page(page)
    turns = page.rotation // 90
    width, height = page.mediabox.width, page.mediabox.height
    if turns % 2:
        width, height = height, width
    sides = ["top", "right", "bottom", "left"]
    trim = {side: suggestion[sides[i - turns]] for i, side in enumerate(sides)} if source == "trimbox" else None
    return {"page": number, "widthPt": width, "heightPt": height, "trim": trim}


def inspection_pdf_meta(path: str) -> list[dict]:
    import fitz

    with fitz.open(path) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not 0 < pdf.page_count <= _PAGE_LIMIT:
            raise ValueError("PDF incompatível com a inspeção.")
        return [inspection_page_meta(page, i) for i, page in enumerate(pdf, 1)]


def prepare_catalog(
    root: Path, ano: int, os_id: int, original: Path, inventory: dict[str, tuple[int, int]],
    *, checkpoint: Callable[[], None] = lambda: None,
) -> dict:
    import fitz
    from PIL import Image

    if not inventory:
        raise ValueError("O original ainda não tem PDFs.")
    rendered = 0
    files = []
    for relative, signature in inventory.items():
        checkpoint()
        path = _within(original, *relative.split("/"))
        if signature[0] > _PDF_LIMIT or _signature(path) != signature:
            raise ValueError("O PDF excede o limite ou mudou durante a preparação.")
        _require_pdf_end(path, signature[0])
        digest = _file_hash(path)
        profile = f"{fitz.VersionBind}-{_SCALE}-3"
        key = hashlib.sha256(f"{digest}:{profile}".encode()).hexdigest()
        index = os_path(root, ano, os_id, "masters", key, "index.json")
        if index.is_file():
            pages = json.loads(index.read_text(encoding="utf-8"))["pages"]
        else:
            pages = []
        missing = not pages or any(
            not os_path(root, ano, os_id, "masters", key, f"{page['page']}.png").is_file()
            for page in pages
        )
        from contextlib import ExitStack

        with ExitStack() as contexts:
            pdf = None
            if missing:
                copy = contexts.enter_context(_snapshot(path, os_path(root, ano, os_id, "staging"), digest))
                pdf = contexts.enter_context(fitz.open(copy))
            if pdf is not None:
                if not pdf.is_pdf or pdf.needs_pass or not 0 < pdf.page_count <= _PAGE_LIMIT:
                    raise ValueError("PDF incompatível com a preparação da Análise Lab.")
                pages = [inspection_page_meta(page, i) for i, page in enumerate(pdf, 1)]
            for page_info in pages:
                checkpoint()
                number = page_info["page"]
                master = os_path(root, ano, os_id, "masters", key, f"{number}.png")
                preview = os_path(root, ano, os_id, "previews", key, f"{number}.png")
                thumb = os_path(root, ano, os_id, "thumbnails", key, f"{number}.png")
                if not master.is_file():
                    if page_info["widthPt"] * page_info["heightPt"] * _SCALE ** 2 > _PIXEL_LIMIT:
                        raise ValueError("Página excede o limite de resolução da Análise Lab.")
                    if pdf is None:
                        raise OSError("A mestra desapareceu durante a verificação.")
                    source_page = pdf[number - 1]
                    source_page.set_cropbox(source_page.mediabox)
                    pixels = source_page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), alpha=False)
                    _install(master, lambda target: pixels.save(str(target)))
                    rendered += 1
                for derivative, size in ((preview, 900), (thumb, 220)):
                    if not derivative.is_file():
                        with Image.open(master) as image:
                            image.thumbnail((size, size), Image.Resampling.LANCZOS)
                            _install(derivative, lambda target: image.save(target))
        if _signature(path) != signature or _file_hash(path) != digest:
            raise OSError("O original mudou durante a preparação.")
        if not index.is_file():
            _write_json(index, {"pages": pages})
        files.append({"path": relative, "sourcePath": f"{original.name}/{relative}", "key": key,
                      "pages": pages, "size": signature[0]})
    if list_original_pdfs(original) != inventory:
        raise OSError("O conjunto de originais mudou durante a preparação.")
    return {"files": files, "rendered": rendered}
