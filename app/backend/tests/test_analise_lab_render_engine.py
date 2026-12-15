"""Testes do motor compartilhado Análise Lab (mestra + recorte)."""
from __future__ import annotations

import sys
from pathlib import Path

import fitz
import pytest

_SERVICES = Path(__file__).resolve().parents[2] / "services"
sys.path.insert(0, str(_SERVICES))

import analise_lab_render_engine as eng  # noqa: E402


def test_crop_rect_px_matches_mm_insets() -> None:
    # Página 200×100 pt rasterizada em 200×100 px (escala 1)
    box = eng.crop_rect_px(
        200,
        100,
        200.0,
        100.0,
        {"top": eng.pt_to_mm(10), "right": eng.pt_to_mm(20), "bottom": eng.pt_to_mm(5), "left": eng.pt_to_mm(15)},
    )
    left, top, right, bottom = box
    assert left == 15
    assert top == 10
    assert right == 180
    assert bottom == 95


def test_spread_face_rect_left_half() -> None:
    box = eng.spread_face_rect_px(
        400,
        200,
        400.0,
        200.0,
        side="left",
        crop_mm={"top": 0, "right": 0, "bottom": 0, "left": 0},
        lombada_mm=0,
        orelha_mm=0,
    )
    left, top, right, bottom = box
    assert left == 0
    assert top == 0
    assert right == 200
    assert bottom == 200


def test_ensure_master_and_crop(tmp_path: Path) -> None:
    pdf = tmp_path / "doc.pdf"
    doc = fitz.open()
    doc.new_page(width=200, height=300)
    doc.save(str(pdf))
    doc.close()

    # assert_analise_lab_writable exige sufixo WEB/AnaliseLab
    web = tmp_path / "Sefoc" / "AdminDocs" / "WEB" / "AnaliseLab"
    web.mkdir(parents=True)

    meta = eng.ensure_master(
        cache_dir=str(web),
        abs_pdf=str(pdf),
        rel_path="doc.pdf",
        source_page=1,
        scale=1.0,
    )
    master = eng.master_path(str(web), meta)
    assert Path(master).is_file()
    assert meta["widthPt"] == 200.0

    dest = web / "page_1.png"
    dims = eng.crop_image_to_png(
        master_png=master,
        dest_png=str(dest),
        width_pt=float(meta["widthPt"]),
        height_pt=float(meta["heightPt"]),
        crop_mm={"top": eng.pt_to_mm(10), "right": 0, "bottom": 0, "left": eng.pt_to_mm(10)},
    )
    assert dest.is_file()
    assert dims["width"] < meta["width"]
    assert dims["height"] < meta["height"]


def test_capabilities() -> None:
    caps = eng.capabilities()
    assert caps["analise_lab"] is True


def test_execute_plan_stages_locally_then_syncs(tmp_path: Path) -> None:
    """Processa em temp local e só depois copia page/manifest para AnaliseLab."""
    pdf = tmp_path / "doc.pdf"
    doc = fitz.open()
    doc.new_page(width=200, height=300)
    doc.new_page(width=200, height=300)
    doc.save(str(pdf))
    doc.close()

    remote = tmp_path / "Sefoc" / "AdminDocs" / "WEB" / "AnaliseLab"
    remote.mkdir(parents=True)

    plan = {
        "token": "stage-test",
        "kind": "pdf-raster",
        "mode": "unico",
        "scale": 1.0,
        "cacheDir": str(remote),
        "localStaging": True,
        "pages": [
            {
                "number": 1,
                "path": "doc.pdf",
                "absPath": str(pdf),
                "sourcePage": 1,
                "crop": {"top": 0, "right": 0, "bottom": 0, "left": 0},
                "role": "page",
            },
            {
                "number": 2,
                "path": "doc.pdf",
                "absPath": str(pdf),
                "sourcePage": 2,
                "crop": {"top": 0, "right": 0, "bottom": 0, "left": 0},
                "role": "page",
            },
        ],
    }
    result = eng.execute_lab_render_plan(plan)
    assert result["ok"] is True
    assert result.get("staged") is True
    assert (remote / "page_1.png").is_file()
    assert (remote / "page_2.png").is_file()
    assert (remote / "manifest.json").is_file()
    assert (remote / "masters").is_dir()


def test_partial_crop_copies_only_required_master(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pdf = tmp_path / "doc.pdf"
    doc = fitz.open()
    for _ in range(4):
        doc.new_page(width=200, height=300)
    doc.save(str(pdf))
    doc.close()
    remote = tmp_path / "Sefoc" / "AdminDocs" / "WEB" / "AnaliseLab"
    remote.mkdir(parents=True)
    pages = [dict(number=i, path="doc.pdf", absPath=str(pdf), sourcePage=i, role="page", crop={}) for i in range(1, 5)]
    plan = dict(token="selective-test", mode="unico", scale=1.0, cacheDir=str(remote), pages=pages)
    eng.execute_lab_render_plan(plan)
    before = [(remote / f"page_{i}.png").read_bytes() for i in range(1, 5)]
    copied = []
    original = eng._copy_file
    def record(src, dst):
        copied.append((Path(src), Path(dst)))
        original(src, dst)
    monkeypatch.setattr(eng, "_copy_file", record)
    target = {**pages[1], "crop": {"top": 5, "bottom": 0, "left": 0, "right": 0}}
    result = eng.execute_lab_render_plan({**plan, "partial": True, "pages": [target]})
    assert result["pagesDone"] == [2]
    assert len([src for src, _ in copied if src.parent.name == "masters" and src.suffix == ".png"]) == 1
    assert not any(src.suffix == ".pdf" for src, _ in copied)
    assert not any(dst.parent == remote / "masters" and dst.suffix == ".png" for _, dst in copied)
    assert [(remote / f"page_{i}.png").read_bytes() == before[i - 1] for i in range(1, 5)] == [True, False, True, True]
