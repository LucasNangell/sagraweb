"""
Motor compartilhado do Análise Lab (API + Folder Opener).

- Mestras: PNG da página-fonte no MediaBox (sem crop), em AnaliseLab/masters/
- Crop: recorte PIL das mestras → page_N.png (sem reabrir o PDF quando a mestra existe)
- Jobs locais: sessão em memória com progresso, no estilo do pdf_compare_engine
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

ProgressCb = Callable[[int, int, str], None]
CancelCb = Callable[[], bool]

_PT_PER_MM = 72.0 / 25.4
_MIN_REMAINING_PT = 5.0 * _PT_PER_MM
_MASTERS_DIR = "masters"
_INDEX_NAME = "index.json"
_ALLOWED_SUFFIX = re.compile(r"(?i)([/\\]WEB[/\\]AnaliseLab)([/\\]masters)?[/\\]?$")


def mm_to_pt(mm: float) -> float:
    return float(mm) * _PT_PER_MM


def pt_to_mm(pt: float) -> float:
    return round(float(pt) / _PT_PER_MM, 2)


def normalize_crop(raw: Optional[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {"top": 0.0, "right": 0.0, "bottom": 0.0, "left": 0.0, "source": "manual"}
    try:
        return {
            "top": max(0.0, float(raw.get("top") or 0)),
            "right": max(0.0, float(raw.get("right") or 0)),
            "bottom": max(0.0, float(raw.get("bottom") or 0)),
            "left": max(0.0, float(raw.get("left") or 0)),
            "source": str(raw.get("source") or "manual"),
        }
    except (TypeError, ValueError):
        return {"top": 0.0, "right": 0.0, "bottom": 0.0, "left": 0.0, "source": "manual"}


def master_key(rel_path: str, source_page: int) -> str:
    path = (rel_path or "").strip().replace("\\", "/")
    return f"{path}#{int(source_page)}"


def assert_analise_lab_writable(path: str) -> str:
    """Aceita apenas pastas AnaliseLab (ou masters) já existentes sob WEB."""
    full = os.path.normpath(path)
    if not os.path.isdir(full):
        raise ValueError("Pasta AnaliseLab inexistente.")
    normalized = full.replace("\\", "/")
    if not _ALLOWED_SUFFIX.search(normalized):
        raise ValueError("Caminho fora de WEB/AnaliseLab.")
    return full


def masters_dir(cache_dir: str) -> str:
    path = os.path.join(cache_dir, _MASTERS_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def _load_index(cache_dir: str) -> dict[str, Any]:
    path = os.path.join(masters_dir(cache_dir), _INDEX_NAME)
    if not os.path.isfile(path):
        return {"entries": {}}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {"entries": {}}
    if not isinstance(data, dict):
        return {"entries": {}}
    entries = data.get("entries")
    if not isinstance(entries, dict):
        data["entries"] = {}
    return data


def _save_index(cache_dir: str, index: dict[str, Any]) -> None:
    path = os.path.join(masters_dir(cache_dir), _INDEX_NAME)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(index, fh, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def _file_sig(abs_pdf: str) -> tuple[float, int]:
    st = os.stat(abs_pdf)
    return (float(st.st_mtime), int(st.st_size))


def _master_filename(key: str, scale: float, mtime: float, size: int) -> str:
    digest = hashlib.sha1(
        f"{key}|{scale:.4f}|{mtime:.3f}|{size}".encode("utf-8")
    ).hexdigest()[:20]
    return f"{digest}.png"


def crop_rect_px(
    width_px: int,
    height_px: int,
    width_pt: float,
    height_pt: float,
    crop_mm: dict[str, Any],
) -> tuple[int, int, int, int]:
    """
    Retângulo PIL (left, top, right, bottom) equivalente a set_cropbox no MediaBox.
    Coordenadas de imagem: topo = y0 da imagem (invertido vs PDF y).
    """
    crop = normalize_crop(crop_mm)
    left_pt = mm_to_pt(crop["left"])
    right_pt = mm_to_pt(crop["right"])
    top_pt = mm_to_pt(crop["top"])
    bottom_pt = mm_to_pt(crop["bottom"])
    remain_w = float(width_pt) - left_pt - right_pt
    remain_h = float(height_pt) - top_pt - bottom_pt
    if remain_w < _MIN_REMAINING_PT or remain_h < _MIN_REMAINING_PT:
        raise ValueError("Crop excessivo: área útil insuficiente.")
    sx = float(width_px) / max(1e-9, float(width_pt))
    sy = float(height_px) / max(1e-9, float(height_pt))
    left = int(round(left_pt * sx))
    right = int(round(float(width_px) - right_pt * sx))
    top = int(round(top_pt * sy))
    bottom = int(round(float(height_px) - bottom_pt * sy))
    left = max(0, min(left, width_px - 1))
    top = max(0, min(top, height_px - 1))
    right = max(left + 1, min(right, width_px))
    bottom = max(top + 1, min(bottom, height_px))
    return left, top, right, bottom


def spread_face_rect_px(
    width_px: int,
    height_px: int,
    width_pt: float,
    height_pt: float,
    *,
    side: str,
    crop_mm: dict[str, Any],
    lombada_mm: float = 0.0,
    orelha_mm: float = 0.0,
) -> tuple[int, int, int, int]:
    """Meia-página da capa aberta, espelhando _outer_crop_half_clip em pixels."""
    crop = normalize_crop(crop_mm)
    mid_pt = float(width_pt) / 2.0
    lombada_half_pt = max(0.0, mm_to_pt(lombada_mm) / 2.0)
    orelha_pt = max(0.0, mm_to_pt(orelha_mm))
    top_pt = mm_to_pt(crop["top"])
    bottom_pt = mm_to_pt(crop["bottom"])
    left_pt = mm_to_pt(crop["left"])
    right_pt = mm_to_pt(crop["right"])
    if side == "left":
        x0 = left_pt + orelha_pt
        x1 = mid_pt - lombada_half_pt
    else:
        x0 = mid_pt + lombada_half_pt
        x1 = float(width_pt) - right_pt - orelha_pt
    y0 = bottom_pt
    y1 = float(height_pt) - top_pt
    if x1 - x0 < _MIN_REMAINING_PT or y1 - y0 < _MIN_REMAINING_PT:
        raise ValueError("Crop/lombada/orelhas excessivos na capa aberta.")
    sx = float(width_px) / max(1e-9, float(width_pt))
    sy = float(height_px) / max(1e-9, float(height_pt))
    # PDF y0 = bottom; imagem y0 = top
    left = int(round(x0 * sx))
    right = int(round(x1 * sx))
    top = int(round((float(height_pt) - y1) * sy))
    bottom = int(round((float(height_pt) - y0) * sy))
    left = max(0, min(left, width_px - 1))
    top = max(0, min(top, height_px - 1))
    right = max(left + 1, min(right, width_px))
    bottom = max(top + 1, min(bottom, height_px))
    return left, top, right, bottom


def _rasterize_master_page(
    *,
    doc: Any,
    source_page: int,
    abs_pdf: str,
    rel_path: str,
    scale: float,
    cache_dir: str,
) -> dict[str, Any]:
    """Rasteriza uma página do doc já aberto e grava a mestra."""
    import fitz

    key = master_key(rel_path, source_page)
    mtime, size = _file_sig(abs_pdf)
    file_name = _master_filename(key, float(scale), mtime, size)
    dest = os.path.join(masters_dir(cache_dir), file_name)
    tmp = f"{dest}.{os.getpid()}.{threading.get_ident()}.tmp.png"
    idx = int(source_page) - 1
    if idx < 0 or idx >= len(doc):
        raise ValueError(f"Página de origem inválida: {source_page}")
    page = doc.load_page(idx)
    try:
        page.set_cropbox(page.mediabox)
    except Exception:
        pass
    matrix = fitz.Matrix(float(scale), float(scale))
    pix = page.get_pixmap(matrix=matrix, alpha=False)
    pix.save(tmp)
    meta = {
        "file": file_name,
        "width": pix.width,
        "height": pix.height,
        "widthPt": round(float(page.mediabox.width), 2),
        "heightPt": round(float(page.mediabox.height), 2),
        "scale": float(scale),
        "mtime": mtime,
        "size": size,
        "path": (rel_path or "").strip().replace("\\", "/"),
        "sourcePage": int(source_page),
        "key": key,
    }
    os.replace(tmp, dest)
    return meta


def ensure_master(
    *,
    cache_dir: str,
    abs_pdf: str,
    rel_path: str,
    source_page: int,
    scale: float,
    index: Optional[dict[str, Any]] = None,
    save_index: bool = True,
) -> dict[str, Any]:
    """Garante mestra no MediaBox; devolve metadados (file, dims)."""
    import fitz

    key = master_key(rel_path, source_page)
    mtime, size = _file_sig(abs_pdf)
    owned_index = index is None
    index = _load_index(cache_dir) if owned_index else index
    assert index is not None
    entries = index.setdefault("entries", {})
    existing = entries.get(key) if isinstance(entries.get(key), dict) else None
    if existing:
        try:
            same = (
                abs(float(existing.get("mtime") or 0) - mtime) < 0.01
                and int(existing.get("size") or 0) == size
                and abs(float(existing.get("scale") or 0) - float(scale)) < 1e-6
            )
        except (TypeError, ValueError):
            same = False
        file_name = str(existing.get("file") or "")
        file_path = os.path.join(masters_dir(cache_dir), file_name) if file_name else ""
        if same and file_path and os.path.isfile(file_path):
            return dict(existing)

    with fitz.open(abs_pdf) as doc:
        meta = _rasterize_master_page(
            doc=doc,
            source_page=source_page,
            abs_pdf=abs_pdf,
            rel_path=rel_path,
            scale=scale,
            cache_dir=cache_dir,
        )
    entries[key] = meta
    if save_index:
        _save_index(cache_dir, index)
    return dict(meta)


def ensure_masters_batch(
    *,
    cache_dir: str,
    abs_pdf: str,
    pages: list[tuple[str, int]],
    scale: float,
) -> dict[str, dict[str, Any]]:
    """
    Abre o PDF uma vez e materializa todas as mestras pedidas.
    pages: lista (rel_path, source_page). Retorna mapa master_key → meta.
    """
    import fitz

    index = _load_index(cache_dir)
    entries = index.setdefault("entries", {})
    mtime, size = _file_sig(abs_pdf)
    needed: list[tuple[str, int]] = []
    result: dict[str, dict[str, Any]] = {}
    for rel_path, source_page in pages:
        key = master_key(rel_path, source_page)
        existing = entries.get(key) if isinstance(entries.get(key), dict) else None
        if existing:
            try:
                same = (
                    abs(float(existing.get("mtime") or 0) - mtime) < 0.01
                    and int(existing.get("size") or 0) == size
                    and abs(float(existing.get("scale") or 0) - float(scale)) < 1e-6
                )
            except (TypeError, ValueError):
                same = False
            file_name = str(existing.get("file") or "")
            file_path = (
                os.path.join(masters_dir(cache_dir), file_name) if file_name else ""
            )
            if same and file_path and os.path.isfile(file_path):
                result[key] = dict(existing)
                continue
        needed.append((rel_path, int(source_page)))

    if needed:
        with fitz.open(abs_pdf) as doc:
            for rel_path, source_page in needed:
                meta = _rasterize_master_page(
                    doc=doc,
                    source_page=source_page,
                    abs_pdf=abs_pdf,
                    rel_path=rel_path,
                    scale=scale,
                    cache_dir=cache_dir,
                )
                entries[meta["key"]] = meta
                result[str(meta["key"])] = dict(meta)
        _save_index(cache_dir, index)
    return result


def master_path(cache_dir: str, meta: dict[str, Any]) -> str:
    return os.path.join(masters_dir(cache_dir), str(meta["file"]))


def get_master_meta(
    cache_dir: str, rel_path: str, source_page: int, *, index: dict[str, Any] | None = None
) -> Optional[dict[str, Any]]:
    if index is None:
        index = _load_index(cache_dir)
    entries = index.get("entries") if isinstance(index, dict) else None
    if not isinstance(entries, dict):
        return None
    key = master_key(rel_path, source_page)
    raw = entries.get(key)
    if not isinstance(raw, dict):
        return None
    path = master_path(cache_dir, raw)
    if not os.path.isfile(path):
        return None
    return dict(raw)


def crop_image_to_png(
    *,
    master_png: str,
    dest_png: str,
    width_pt: float,
    height_pt: float,
    crop_mm: dict[str, Any],
    spread_side: Optional[str] = None,
    lombada_mm: float = 0.0,
    orelha_mm: float = 0.0,
) -> dict[str, Any]:
    """Recorta a mestra e grava dest_png (via tmp+replace)."""
    from PIL import Image

    with Image.open(master_png) as img:
        img = img.convert("RGB")
        w, h = img.size
        if spread_side in ("left", "right"):
            box = spread_face_rect_px(
                w,
                h,
                width_pt,
                height_pt,
                side=spread_side,
                crop_mm=crop_mm,
                lombada_mm=lombada_mm,
                orelha_mm=orelha_mm,
            )
        else:
            box = crop_rect_px(w, h, width_pt, height_pt, crop_mm)
        cropped = img.crop(box)
        tmp = f"{dest_png}.{os.getpid()}.{threading.get_ident()}.tmp.png"
        try:
            cropped.save(tmp, format="PNG", optimize=False)
            os.replace(tmp, dest_png)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        out_w, out_h = cropped.size
        sx = float(width_pt) / max(1, w)
        sy = float(height_pt) / max(1, h)
        return {
            "width": out_w,
            "height": out_h,
            "widthPt": round((box[2] - box[0]) * sx, 2),
            "heightPt": round((box[3] - box[1]) * sy, 2),
        }


def capabilities() -> dict[str, bool]:
    try:
        import fitz  # noqa: F401
        from PIL import Image  # noqa: F401

        return {"analise_lab": True, "fitz": True, "pillow": True}
    except Exception:
        return {"analise_lab": False, "fitz": False, "pillow": False}


# ---------------------------------------------------------------------------
# Jobs locais (Folder Opener)
# ---------------------------------------------------------------------------


class LabRenderBusyError(Exception):
    def __init__(self, message: str = "Já existe um render do laboratório em andamento."):
        super().__init__(message)


class LabRenderCancelled(Exception):
    pass


@dataclass
class LabRenderJob:
    session_id: str
    plan: dict[str, Any]
    done: int = 0
    total: int = 0
    message: str = ""
    finished: bool = False
    error: Optional[str] = None
    cancelled: bool = False
    result: Optional[dict[str, Any]] = None
    lock: threading.Lock = field(default_factory=threading.Lock)
    cancel_event: threading.Event = field(default_factory=threading.Event)


_jobs: dict[str, LabRenderJob] = {}
_jobs_lock = threading.Lock()


def get_lab_job(session_id: str) -> Optional[LabRenderJob]:
    with _jobs_lock:
        return _jobs.get(session_id)


def cancel_lab_job(session_id: str) -> bool:
    job = get_lab_job(session_id)
    if not job:
        return False
    job.cancel_event.set()
    with job.lock:
        job.cancelled = True
        job.message = "Cancelado."
    return True


def count_active_lab_jobs() -> int:
    with _jobs_lock:
        return sum(1 for j in _jobs.values() if not j.finished)


def _run_plan(job: LabRenderJob) -> None:
    """Executa plano local: image-crop ou pdf-raster via callback injetado no plan."""
    plan = job.plan
    kind = str(plan.get("kind") or "image-crop")
    pages = list(plan.get("pages") or [])
    total = max(1, len(pages) if pages else int(plan.get("total") or 1))

    def _abort() -> bool:
        return job.cancel_event.is_set()

    def _progress(done: int, message: str = "") -> None:
        with job.lock:
            job.done = max(0, int(done))
            job.total = total
            if message:
                job.message = message

    try:
        runner = plan.get("runner")
        if not callable(runner):
            raise RuntimeError("Plano local sem runner.")
        result = runner(progress=_progress, should_abort=_abort)
        if _abort():
            raise LabRenderCancelled()
        with job.lock:
            job.result = result if isinstance(result, dict) else {"ok": True}
            job.finished = True
            job.done = total
            job.message = "Concluído."
    except LabRenderCancelled:
        with job.lock:
            job.finished = True
            job.cancelled = True
            job.message = "Cancelado."
    except Exception as exc:
        logger.exception("Análise Lab local falhou: %s", exc)
        with job.lock:
            job.finished = True
            job.error = str(exc) or "Falha no render local."
            job.message = job.error


def _is_unc_or_remote(path: str) -> bool:
    normalized = (path or "").replace("/", "\\")
    if normalized.startswith("\\\\"):
        return True
    # Drive mapped: ainda pode ser rede; staging local sempre vale se pedido.
    return False


def _stage_local_workdir(token: str) -> Path:
    root = Path(tempfile.gettempdir()) / "SagraWeb" / "AnaliseLab"
    root.mkdir(parents=True, exist_ok=True)
    work = root / (token or uuid.uuid4().hex)[:32]
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    (work / "out").mkdir(parents=True, exist_ok=True)
    (work / "pdfs").mkdir(parents=True, exist_ok=True)
    return work


def _copy_file(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
    shutil.copy2(src, dst)


def _sync_dir_files(src_dir: str, dst_dir: str, names: list[str]) -> None:
    os.makedirs(dst_dir, exist_ok=True)
    for name in names:
        src = os.path.join(src_dir, name)
        if os.path.isfile(src):
            _copy_file(src, os.path.join(dst_dir, name))


def execute_lab_render_plan(
    plan: dict[str, Any],
    *,
    progress: Optional[Callable[[int, str], None]] = None,
    should_abort: Optional[CancelCb] = None,
) -> dict[str, Any]:
    """
    Executa plano serializado (API → Folder Opener).

    Otimização: processa em disco local (%TEMP%) — copia PDFs uma vez,
    rasteriza/recorta localmente, e só no fim sincroniza PNGs/mestras/manifesto
    para a pasta AnaliseLab na rede.
    """
    remote_cache = assert_analise_lab_writable(str(plan.get("cacheDir") or ""))
    scale = float(plan.get("scale") or 3.0)
    mode = str(plan.get("mode") or "unico")
    pages_in = list(plan.get("pages") or [])
    total = max(1, len(pages_in))
    rev_stamp = int(time.time())
    keep_existing = bool(plan.get("partial"))
    use_staging = bool(plan.get("localStaging", True)) or _is_unc_or_remote(remote_cache)

    work: Optional[Path] = None
    local_cache = remote_cache
    pdf_local_map: dict[str, str] = {}

    try:
        if use_staging:
            if progress:
                progress(0, "Copiando PDFs para disco local…")
            work = _stage_local_workdir(str(plan.get("token") or uuid.uuid4().hex))
            local_cache = str(work / "out")
            pdfs_dir = work / "pdfs"

            # No recorte parcial, copie apenas as mestras necessárias.
            remote_masters = os.path.join(remote_cache, _MASTERS_DIR)
            local_masters = masters_dir(local_cache)
            if os.path.isdir(remote_masters):
                try:
                    if keep_existing:
                        index = _load_index(remote_cache)
                        wanted = {
                            master_key(str(s.get("path") or s.get("relPath") or ""), int(s.get("sourcePage") or 0))
                            for s in pages_in if not s.get("blank") and s.get("sourcePage")
                        }
                        names = {_INDEX_NAME}
                        for key in wanted:
                            meta = index["entries"].get(key)
                            if isinstance(meta, dict):
                                names.add(str(meta.get("file") or ""))
                    else:
                        names = set(os.listdir(remote_masters))
                    for name in names:
                        if not name or os.path.basename(name) != name:
                            continue
                        src = os.path.join(remote_masters, name)
                        if os.path.isfile(src):
                            _copy_file(src, os.path.join(local_masters, name))
                except OSError:
                    logger.debug("Falha ao espelhar mestras remotas", exc_info=True)

            unique_pdfs: dict[str, str] = {}
            for spec in pages_in:
                if spec.get("blank"):
                    continue
                abs_pdf = str(spec.get("absPath") or "")
                if abs_pdf and abs_pdf not in unique_pdfs:
                    unique_pdfs[abs_pdf] = abs_pdf
            for i, abs_pdf in enumerate(unique_pdfs):
                if should_abort and should_abort():
                    raise LabRenderCancelled()
                if not abs_pdf.lower().endswith(".pdf"):
                    raise ValueError("Apenas PDF de origem é aceito.")
                if not os.path.isfile(abs_pdf):
                    raise FileNotFoundError(f"PDF de origem não encontrado: {abs_pdf}")
                if keep_existing:
                    index = _load_index(local_cache)
                    mtime, size = _file_sig(abs_pdf)
                    relevant = [s for s in pages_in if s.get("absPath") == abs_pdf and not s.get("blank")]
                    def cached(spec: dict[str, Any]) -> bool:
                        key = master_key(str(spec.get("path") or spec.get("relPath") or ""), int(spec.get("sourcePage") or 0))
                        meta = index["entries"].get(key) or {}
                        try:
                            name = str(meta.get("file") or "")
                            return bool(name and os.path.basename(name) == name and os.path.isfile(os.path.join(local_masters, name)) and abs(float(meta.get("mtime") or 0) - mtime) < 0.01 and int(meta.get("size") or 0) == size and abs(float(meta.get("scale") or 0) - scale) < 1e-6)
                        except (AttributeError, TypeError, ValueError):
                            return False
                    if relevant and all(cached(spec) for spec in relevant):
                        continue
                local_name = f"src_{i}_{Path(abs_pdf).name}"
                local_pdf = str(pdfs_dir / local_name)
                _copy_file(abs_pdf, local_pdf)
                pdf_local_map[abs_pdf] = local_pdf
                if progress:
                    progress(0, f"PDF local {i + 1}/{len(unique_pdfs)}…")

        existing_pages: dict[int, dict[str, Any]] = {}
        if keep_existing:
            manifest_path = os.path.join(remote_cache, "manifest.json")
            if os.path.isfile(manifest_path):
                try:
                    with open(manifest_path, encoding="utf-8") as fh:
                        data = json.load(fh)
                    for p in list(data.get("pages") or []):
                        try:
                            existing_pages[int(p["page"])] = dict(p)
                        except (TypeError, ValueError, KeyError):
                            pass
                except (OSError, json.JSONDecodeError):
                    pass
            if not existing_pages:
                raise ValueError("Manifesto indisponível para regeneração parcial.")

        # Agrupa páginas por PDF para abrir cada arquivo uma vez.
        by_pdf: dict[str, list[tuple[str, int]]] = {}
        for spec in pages_in:
            if spec.get("blank"):
                continue
            abs_pdf = str(spec.get("absPath") or "")
            rel_path = str(spec.get("path") or spec.get("relPath") or "")
            source_page = int(spec.get("sourcePage") or 0)
            if not abs_pdf or source_page < 1:
                continue
            local_pdf = pdf_local_map.get(abs_pdf, abs_pdf)
            by_pdf.setdefault(local_pdf, [])
            item = (rel_path, source_page)
            if item not in by_pdf[local_pdf]:
                by_pdf[local_pdf].append(item)

        if progress:
            progress(0, "Rasterizando mestras localmente…")
        master_lookup: dict[str, dict[str, Any]] = {}
        for local_pdf, items in by_pdf.items():
            if should_abort and should_abort():
                raise LabRenderCancelled()
            # abs original para mtime/size estável: use o local já copiado
            batch = ensure_masters_batch(
                cache_dir=local_cache,
                abs_pdf=local_pdf,
                pages=items,
                scale=scale,
            )
            master_lookup.update(batch)

        out_pages: list[dict[str, Any]] = []
        for index, spec in enumerate(pages_in):
            if should_abort and should_abort():
                raise LabRenderCancelled()
            number = int(spec.get("number") or spec.get("page") or (index + 1))
            if progress:
                progress(index, f"Recortando página {number}…")
            if spec.get("blank"):
                from PIL import Image

                dest = os.path.join(local_cache, f"page_{number}.png")
                Image.new("RGB", (8, 8), (255, 255, 255)).save(dest)
                page_meta = {
                    "page": number,
                    "file": f"page_{number}.png",
                    "width": 8,
                    "height": 8,
                    "widthPt": 1.0,
                    "heightPt": 1.0,
                    "role": spec.get("role") or "page",
                    "blank": True,
                    "rev": rev_stamp,
                }
            else:
                abs_pdf = str(spec.get("absPath") or "")
                rel_path = str(spec.get("path") or spec.get("relPath") or "")
                source_page = int(spec.get("sourcePage") or 0)
                key = master_key(rel_path, source_page)
                master_meta = master_lookup.get(key)
                if not master_meta:
                    local_pdf = pdf_local_map.get(abs_pdf, abs_pdf)
                    master_meta = ensure_master(
                        cache_dir=local_cache,
                        abs_pdf=local_pdf,
                        rel_path=rel_path,
                        source_page=source_page,
                        scale=scale,
                    )
                    master_lookup[key] = master_meta
                dest = os.path.join(local_cache, f"page_{number}.png")
                crop = normalize_crop(
                    spec.get("crop") if isinstance(spec.get("crop"), dict) else None
                )
                dims = crop_image_to_png(
                    master_png=master_path(local_cache, master_meta),
                    dest_png=dest,
                    width_pt=float(master_meta["widthPt"]),
                    height_pt=float(master_meta["heightPt"]),
                    crop_mm=crop,
                    spread_side=spec.get("spreadSide"),
                    lombada_mm=float(spec.get("lombadaMm") or 0),
                    orelha_mm=float(spec.get("orelhaMm") or 0),
                )
                page_meta = {
                    "page": number,
                    "file": f"page_{number}.png",
                    "width": dims["width"],
                    "height": dims["height"],
                    "widthPt": dims["widthPt"],
                    "heightPt": dims["heightPt"],
                    "role": spec.get("role") or "page",
                    "blank": False,
                    "rev": rev_stamp,
                    "crop": crop,
                    "masterWidthPt": float(master_meta["widthPt"]),
                    "masterHeightPt": float(master_meta["heightPt"]),
                    "masterKey": master_meta.get("key"),
                    "sourcePath": rel_path.replace("\\", "/"),
                    "sourcePage": source_page,
                    "sourceSequence": spec.get("sourceSequence"),
                    "componente": spec.get("componente"),
                }
            existing_pages[number] = page_meta
            out_pages.append(page_meta)

        ordered = [existing_pages[k] for k in sorted(existing_pages)]
        manifest = {
            "mode": mode,
            "pageCount": len(ordered),
            "expectedPageCount": len(ordered),
            "pages": ordered,
            "partial": False,
            "cacheKey": f"lab-{rev_stamp}",
            "renderScale": float(scale),
            "token": plan.get("token"),
            "engine": "local-staged" if use_staging else "local",
        }
        local_manifest = os.path.join(local_cache, "manifest.json")
        tmp = f"{local_manifest}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(manifest, fh, ensure_ascii=False)
            os.replace(tmp, local_manifest)
        finally:
            if os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

        if use_staging and work is not None:
            if progress:
                progress(total, "Enviando páginas para a pasta da OS…")
            # Sincroniza só o que mudou: page_N.png geradas + masters + manifesto
            page_names = [f"page_{int(p['page'])}.png" for p in out_pages]
            _sync_dir_files(local_cache, remote_cache, page_names)
            local_m = masters_dir(local_cache)
            remote_m = masters_dir(remote_cache)
            if os.path.isdir(local_m):
                master_names = [
                    n
                    for n in os.listdir(local_m)
                    if os.path.isfile(os.path.join(local_m, n))
                    and (not keep_existing or not os.path.isfile(os.path.join(remote_m, n)) or n == _INDEX_NAME)
                ]
                _sync_dir_files(local_m, remote_m, master_names)
            _sync_dir_files(local_cache, remote_cache, ["manifest.json"])
        elif local_cache != remote_cache:
            # sem staging: manifesto já está no destino
            pass
        else:
            # local_cache == remote_cache: já gravou direto
            remote_manifest = os.path.join(remote_cache, "manifest.json")
            if local_manifest != remote_manifest and os.path.isfile(local_manifest):
                _copy_file(local_manifest, remote_manifest)

        if progress:
            progress(total, "Concluído.")
        return {
            "ok": True,
            "manifest": manifest,
            "pagesDone": [p["page"] for p in out_pages],
            "staged": bool(use_staging),
        }
    finally:
        if work is not None:
            try:
                shutil.rmtree(work, ignore_errors=True)
            except Exception:
                pass


def start_lab_render_job(
    plan: dict[str, Any],
    *,
    max_active_jobs: int = 1,
) -> LabRenderJob:
    if count_active_lab_jobs() >= max_active_jobs:
        raise LabRenderBusyError()

    def _runner(*, progress, should_abort):
        def _p(done: int, message: str = "") -> None:
            progress(done, message)

        return execute_lab_render_plan(
            plan, progress=_p, should_abort=should_abort
        )

    wired = dict(plan)
    wired["runner"] = _runner
    session_id = uuid.uuid4().hex
    job = LabRenderJob(
        session_id=session_id,
        plan=wired,
        total=max(1, int(plan.get("total") or len(plan.get("pages") or []) or 1)),
        message="Iniciando…",
    )
    with _jobs_lock:
        _jobs[session_id] = job
    thread = threading.Thread(
        target=_run_plan,
        args=(job,),
        name=f"analise-lab-local-{session_id[:8]}",
        daemon=True,
    )
    thread.start()
    return job


def job_progress_dict(job: LabRenderJob) -> dict[str, Any]:
    with job.lock:
        pct = 0
        if job.total > 0:
            pct = int(round(100.0 * job.done / job.total))
        return {
            "session_id": job.session_id,
            "done": job.done,
            "total": job.total,
            "pct": min(100, max(0, pct)),
            "message": job.message,
            "finished": job.finished,
            "error": job.error,
            "cancelled": job.cancelled,
            "result": job.result,
        }
