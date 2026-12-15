"""Fachada da API sobre ``app/services/analise_lab_render_engine.py``."""
from __future__ import annotations

import sys
from pathlib import Path

_SERVICES_DIR = Path(__file__).resolve().parents[2] / "services"
_services_s = str(_SERVICES_DIR)
if _services_s not in sys.path:
    sys.path.insert(0, _services_s)

from analise_lab_render_engine import (  # noqa: E402,F401
    LabRenderBusyError,
    LabRenderCancelled,
    _load_index as load_master_index,
    assert_analise_lab_writable,
    cancel_lab_job,
    capabilities,
    crop_image_to_png,
    crop_rect_px,
    ensure_master,
    ensure_masters_batch,
    execute_lab_render_plan,
    get_lab_job,
    get_master_meta,
    job_progress_dict,
    master_key,
    master_path,
    masters_dir,
    mm_to_pt,
    normalize_crop,
    pt_to_mm,
    spread_face_rect_px,
    start_lab_render_job,
)
