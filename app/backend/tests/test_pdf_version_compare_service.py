"""Testes do motor de comparação visual de PDFs."""
from __future__ import annotations

from math import ceil, floor
from pathlib import Path

import fitz
import pytest

from services import pdf_version_compare_service as svc


def _write_pdf(path: Path, *, text: str, color: tuple[float, float, float] = (0, 0, 0)) -> None:
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.insert_text((40, 100), text, fontsize=28, color=color)
    doc.save(path)
    doc.close()


@pytest.fixture()
def compare_tmp(tmp_path, monkeypatch):
    root = tmp_path / "Compare"
    root.mkdir()
    # compare_pdfs resolve compare_root no módulo do motor, não no reexport.
    import pdf_compare_engine as engine

    monkeypatch.setattr(engine, "compare_root", lambda: root)
    monkeypatch.setattr(svc, "compare_root", lambda: root)
    return root


def test_identical_pdfs_have_no_changes(compare_tmp, tmp_path):
    a = tmp_path / "a.pdf"
    _write_pdf(a, text="SAGRA")

    result = svc.compare_pdfs(
        str(a),
        str(a),
        previous_relative="a.pdf",
        current_relative="a.pdf",
        options=svc.PdfCompareOptions(dpi=150, threshold=16),
    )
    assert result.changed_pages == 0
    assert result.compared_pages == 1
    assert result.pages[0].status == "compared"
    assert result.pages[0].changed_percent <= 0.01
    assert Path(result.pages[0].image_diff).is_file()


def test_different_pdfs_detect_changes(compare_tmp, tmp_path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    _write_pdf(a, text="AAAA")
    _write_pdf(b, text="BBBB", color=(1, 0, 0))

    result = svc.compare_pdfs(
        str(a),
        str(b),
        options=svc.PdfCompareOptions(dpi=150, threshold=8),
    )
    assert result.changed_pages == 1
    assert result.pages[0].changed_percent > 0.01
    assert len(result.pages[0].boxes) >= 1


@pytest.mark.parametrize(("dpi", "reverse"), [(150, False), (300, True)])
def test_centered_comparison_highlights_only_bleed(compare_tmp, tmp_path, dpi, reverse):
    a = tmp_path / "trim.pdf"
    b = tmp_path / "bleed.pdf"
    bleed = 3 * 72 / 25.4
    for path, inset in ((a, 0), (b, bleed)):
        with fitz.open() as doc:
            page = doc.new_page(width=200 + 2 * inset, height=160 + 2 * inset)
            if inset:
                page.draw_rect(
                    (0, 0, page.rect.width, inset), color=None, fill=(0, 0, 0)
                )
            page.insert_text((40 + inset, 100 + inset), "SAGRA", fontsize=28)
            page.draw_rect(
                (40 + inset, 20 + inset, 160 + inset, 45 + inset),
                color=None,
                fill=(0, 0, 1),
            )
            doc.save(path)

    previous, current = (b, a) if reverse else (a, b)
    result = svc.compare_pdfs(
        str(previous), str(current), options=svc.PdfCompareOptions(dpi=dpi)
    )
    page = result.pages[0]
    bleed_px = bleed * dpi / 72
    assert result.changed_pages == 1
    assert page.width * floor(bleed_px) <= page.changed_pixels <= page.width * ceil(bleed_px)
    assert len(page.boxes) == 1
    assert page.boxes[0].y == 0
    assert page.boxes[0].h <= ceil(bleed_px) + 2


def test_only_previous_page(compare_tmp, tmp_path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    doc = fitz.open()
    doc.new_page(width=120, height=120)
    doc.new_page(width=120, height=120)
    doc.save(a)
    doc.close()
    doc = fitz.open()
    doc.new_page(width=120, height=120)
    doc.save(b)
    doc.close()

    result = svc.compare_pdfs(
        str(a),
        str(b),
        options=svc.PdfCompareOptions(dpi=150, threshold=16),
    )
    assert result.compared_pages == 2
    assert result.pages[1].status == "only-previous"
    assert result.pages[1].changed_percent == 100.0


def test_path_traversal_asset_rejected(compare_tmp):
    job = svc.SessionJob(
        session_id="abc",
        ano=2026,
        os_id=1,
        session_dir=compare_tmp / "abc",
    )
    job.session_dir.mkdir(parents=True)
    (job.session_dir / "page-001-diff.jpg").write_bytes(b"jpeg")
    with pytest.raises(ValueError):
        svc.resolve_asset_path(job, "../secret.jpg")
    path = svc.resolve_asset_path(job, "page-001-diff.jpg")
    assert path.name == "page-001-diff.jpg"


def test_preserves_real_page_sizes(compare_tmp, tmp_path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    doc = fitz.open()
    doc.new_page(width=200, height=100)
    doc.save(a)
    doc.close()
    doc = fitz.open()
    doc.new_page(width=120, height=180)
    doc.save(b)
    doc.close()

    result = svc.compare_pdfs(
        str(a),
        str(b),
        options=svc.PdfCompareOptions(dpi=150, threshold=16),
    )
    page = result.pages[0]
    # Em 150 DPI: px = mm_pt * (dpi/72); page size is in points.
    assert page.width_a > page.width_b
    assert page.height_a < page.height_b
    assert page.width == max(page.width_a, page.width_b)
    assert page.height == max(page.height_a, page.height_b)
    from PIL import Image

    with Image.open(page.image_a) as img_a:
        assert img_a.size == (page.width_a, page.height_a)
    with Image.open(page.image_b) as img_b:
        assert img_b.size == (page.width_b, page.height_b)


def test_report_pdf_builds(compare_tmp, tmp_path):
    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    _write_pdf(a, text="X")
    _write_pdf(b, text="Y")
    result = svc.compare_pdfs(
        str(a),
        str(b),
        options=svc.PdfCompareOptions(dpi=150, threshold=8),
    )
    dest = Path(result.session_dir) / "report.pdf"
    out = svc.build_report_pdf(result, dest, include_unchanged=True)
    assert out.is_file()
    assert out.stat().st_size > 100


def test_copies_inputs_into_session_dir(compare_tmp, tmp_path):
    """Simula PDFs em pastas distintas (ex.: UNC) e exige cópia local na sessão."""
    src_a = tmp_path / "share_a"
    src_b = tmp_path / "share_b"
    src_a.mkdir()
    src_b.mkdir()
    a = src_a / "prev.pdf"
    b = src_b / "curr.pdf"
    _write_pdf(a, text="PREV")
    _write_pdf(b, text="CURR", color=(1, 0, 0))

    result = svc.compare_pdfs(
        str(a),
        str(b),
        previous_relative="prev.pdf",
        current_relative="curr.pdf",
        options=svc.PdfCompareOptions(dpi=150, threshold=8),
    )
    session = Path(result.session_dir)
    assert (session / "input-a.pdf").is_file()
    assert (session / "input-b.pdf").is_file()
    assert (session / "input-a.pdf").stat().st_size == a.stat().st_size
    assert (session / "input-b.pdf").stat().st_size == b.stat().st_size
    assert result.previous_path == str(a)
    assert result.current_path == str(b)
    assert result.changed_pages == 1
    assert Path(result.pages[0].image_diff).is_file()


def test_start_compare_rejects_when_busy(compare_tmp, tmp_path, monkeypatch):
    import threading
    import time

    import pdf_compare_engine as engine

    a = tmp_path / "a.pdf"
    b = tmp_path / "b.pdf"
    _write_pdf(a, text="A")
    _write_pdf(b, text="B")

    release = threading.Event()
    original_compare = engine.compare_pdfs

    def slow_compare(*args, **kwargs):
        release.wait(timeout=5)
        return original_compare(*args, **kwargs)

    monkeypatch.setattr(engine, "compare_pdfs", slow_compare)
    monkeypatch.setattr(svc, "compare_pdfs", slow_compare)

    options = svc.PdfCompareOptions(dpi=150, threshold=16)
    job1 = svc.start_compare_job(
        ano=2026,
        os_id=1,
        previous_pdf=str(a),
        current_pdf=str(b),
        previous_relative="a.pdf",
        current_relative="b.pdf",
        options=options,
        max_active_jobs=1,
    )
    with pytest.raises(svc.CompareBusyError):
        svc.start_compare_job(
            ano=2026,
            os_id=2,
            previous_pdf=str(a),
            current_pdf=str(b),
            previous_relative="a.pdf",
            current_relative="b.pdf",
            options=options,
            max_active_jobs=1,
        )
    release.set()
    deadline = time.time() + 10
    while not job1.done and time.time() < deadline:
        time.sleep(0.05)
    assert job1.done
    assert svc.count_active_jobs() == 0
