import os

import fitz
import pytest

from services.analise_lab_archive import Capacity, capacity_transition, os_path
from services.analise_lab_preprocess import LabEvent, classify_movement, list_original_pdfs, prepare_catalog


@pytest.mark.parametrize(
    ("situation", "sector", "note", "expected"),
    [
        ("Saída p/", " SEFOC ", "Analisar v3", LabEvent("prepare", 3)),
        ("Em Execução", "SEFOC", "Analisar arquivos v4", LabEvent("prepare", 4)),
        ("Em Execução", "SEFOC", "Analisar novos arquivos", LabEvent("prepare")),
        ("Recebido", "Expedição", "", LabEvent("cleanup")),
        ("Recebido", "Correspondencia", "", LabEvent("cleanup")),
        ("Recebido", "SEDIR IV", "", LabEvent("cleanup")),
        ("Saída p/", "Expedição", "", None),
        ("Em Execução", "SEFOC", "Prosseguir com a OS", None),
        ("Recebido", "SEFOC", "Expedição", None),
    ],
)
def test_movement_requires_operational_fields(situation, sector, note, expected):
    assert classify_movement({"SituacaoLink": situation, "SetorLink": sector, "Observaçao": note}) == expected


def test_capacity_warnings_escalate_and_require_two_normal_samples():
    assert capacity_transition(Capacity(100, 21), 5, 0, 0) == (0, 0, False)
    assert capacity_transition(Capacity(100, 20), 5, 0, 0) == (1, 0, True)
    assert capacity_transition(Capacity(100, 10), 5, 1, 0) == (2, 0, True)
    assert capacity_transition(Capacity(100, 4), 5, 2, 0) == (3, 0, True)
    assert capacity_transition(Capacity(100, 26), 5, 3, 0) == (3, 1, False)
    assert capacity_transition(Capacity(100, 26), 5, 3, 1) == (0, 0, True)


@pytest.mark.parametrize("name", ["..", r"..\outside", "C:outside", "unknown/file"])
def test_archive_rejects_files_outside_the_os(tmp_path, name):
    with pytest.raises(ValueError):
        os_path(tmp_path, 2026, 123, "masters", name)


def test_inspection_reads_trim_beyond_first_eight_pages(tmp_path):
    from services.analise_lab_preprocess import inspection_pdf_meta

    path = tmp_path / "Miolo.pdf"
    with fitz.open() as pdf:
        for _ in range(8):
            pdf.new_page()
        pdf.new_page(width=200, height=300).set_trimbox(fitz.Rect(10, 10, 190, 290))
        pdf.save(path)
    pages = inspection_pdf_meta(str(path))
    assert pages[0]["trim"] is None
    assert pages[8]["trim"]["left"] == pytest.approx(10 * 25.4 / 72, abs=0.01)


def test_trim_is_saved_in_master_orientation(tmp_path):
    original = tmp_path / "Original"
    original.mkdir()
    with fitz.open() as pdf:
        page = pdf.new_page(width=200, height=300)
        page.set_trimbox(fitz.Rect(10, 20, 170, 260))
        page.set_rotation(90)
        pdf.save(original / "Capa.pdf")
    catalog = prepare_catalog(tmp_path / "archive", 2026, 7, original, list_original_pdfs(original))
    page = catalog["files"][0]["pages"][0]
    assert page["widthPt"] == 300
    assert page["trim"] == pytest.approx({
        "top": 10 * 25.4 / 72, "right": 20 * 25.4 / 72,
        "bottom": 30 * 25.4 / 72, "left": 40 * 25.4 / 72,
    }, abs=0.01)


def test_pdf_masters_are_reused_by_content(tmp_path, monkeypatch):
    original = tmp_path / "original"
    original.mkdir()
    archive = tmp_path / "archive"
    path = original / "Capa.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=200, height=300)
        pdf.new_page(width=210, height=310)
        pdf.save(path)
    first = prepare_catalog(archive, 2026, 7, original, list_original_pdfs(original))
    assert first["rendered"] == 2
    key = first["files"][0]["key"]
    master = os_path(archive, 2026, 7, "masters", key, "1.png")
    assert master.is_file()
    before = master.stat().st_mtime_ns
    os.replace(path, original / "Outra capa.pdf")
    monkeypatch.setattr(fitz, "open", lambda *_args, **_kwargs: pytest.fail("Reabriu o PDF"))
    second = prepare_catalog(archive, 2026, 7, original, list_original_pdfs(original))
    assert second["rendered"] == 0
    assert key == second["files"][0]["key"]
    assert master.stat().st_mtime_ns == before


def test_incomplete_pdf_is_not_opened_or_published(tmp_path, monkeypatch):
    original = tmp_path / "original"
    original.mkdir()
    (original / "em-copia.pdf").write_bytes(b"%PDF-1.7\n")
    archive = tmp_path / "archive"
    monkeypatch.setattr(fitz, "open", lambda *_args, **_kwargs: pytest.fail("Abriu PDF incompleto"))

    with pytest.raises(OSError, match="fim da cópia"):
        prepare_catalog(archive, 2026, 7, original, list_original_pdfs(original))
    assert not archive.exists()


def test_visual_crop_projects_only_the_configured_page():
    from services.analise_lab_visual_crop import project_pages

    pages = [
        {"page": n, "sourcePath": "original.pdf", "sourcePage": n, "masterKey": f"p{n}",
         "masterWidthPt": 720, "masterHeightPt": 360}
        for n in (1, 2)
    ]
    settings = {"lab": {"pages": {"original.pdf#2": {"left": 25.4, "top": 12.7, "right": 0, "bottom": 0}}}}
    first, second = project_pages(pages, settings)
    assert first["visualCrop"] == [0, 0, 1, 1]
    assert second["visualCrop"] == [0.1, 0.1, 0.9, 0.9]
    assert (second["widthPt"], second["heightPt"]) == (648, 324)
    assert project_pages(pages, {})[1]["visualCrop"] == [0, 0, 1, 1]


def test_book_uses_latest_catalog_for_each_selected_source(monkeypatch):
    from services.analise_lab_visual_crop import select_prepared_sources, assemble_prepared_catalog

    session = {
        "modo": "capa_miolo",
        "fontes": [
            {"path": "Original/Capa.pdf", "componente": "Capa", "ordem": 0},
            {"path": "Original V2/Miolo.pdf", "componente": "Miolo", "ordem": 0},
        ],
        "cropJson": {"capa": {"layout": "spread"}},
    }
    rows = [
        {"Estado": "ready", "Evento": f"e{i}", "Catalogo": {
            "revision": i, "files": [{"key": f"k{i}", "path": source["path"],
                                      "pages": [{"page": 1, "widthPt": 720, "heightPt": 500}]}],
        }}
        for i, source in enumerate(session["fontes"], 1)
    ]
    catalog, events = select_prepared_sources(rows, "v2 (Original V2)", session["fontes"])
    assert events == ["e2", "e1"]
    pages = assemble_prepared_catalog(catalog, session)
    assert [p["preparedKey"] for p in pages if not p.get("blank")] == ["k1", "k2", "k1"]
    from types import SimpleNamespace
    from routers import analise_lab_routes as routes
    from services import analise_lab_queue as queue

    request = SimpleNamespace(state=SimpleNamespace(sagra_permissions={"sb_analise": True}))
    monkeypatch.setattr(queue, "read_catalog", lambda *args: rows)
    monkeypatch.setattr(queue, "read_ready_catalog", lambda ano, os_id, event:
                        next(row["Catalogo"] for row in rows if row["Evento"] == event))
    monkeypatch.setattr(routes.lab, "get_session", lambda *args: None)
    monkeypatch.setattr(routes.lab, "upsert_session", lambda *args, **kw:
                        {**session, "id": 1, "cropJson": kw["crop_json"]})
    monkeypatch.setattr(routes.lab_items, "import_classic_items", lambda *args: None)
    body = routes.AnaliseLabSave(versao_label="v2 (Original V2)", modo="capa_miolo",
                                 fontes=session["fontes"], crop_json=session["cropJson"], automatico=True)
    saved = routes.save_analise_lab(2026, 7, body, request)
    assert saved["needsClientRender"] is False
    assert routes._prepared_manifest(2026, 7, saved["session"])["pages"] == pages
    monkeypatch.setattr(routes.lab, "get_session", lambda *args: {"versaoLabel": "v3"})
    with pytest.raises(routes.HTTPException) as conflict:
        routes.save_analise_lab(2026, 7, body, request)
    assert conflict.value.status_code == 409
    assert select_prepared_sources(rows, "v1", session["fontes"]) is None
    rows[0]["Estado"] = "error"
    assert select_prepared_sources(rows, "v2", session["fontes"]) is None


def test_conclusion_only_reviews_files_sent_in_current_revision():
    from services.analise_lab_report_service import _review_current_files

    session = {"modo": "capa_miolo", "fontes": [
        {"path": "Original/Capa.pdf", "componente": "Capa", "ordem": 0},
        {"path": "Original V2/Miolo.pdf", "componente": "Miolo", "ordem": 0},
    ]}
    problem = {"componente": "Miolo"}
    review = _review_current_files(session, "v2 (Original V2)", [problem])
    assert review.model_dump() == {"pasta": "Original V2", "arquivos": [
        {"nome": "Miolo.pdf", "componente": "Miolo", "semProblemas": False},
    ]}
    problem["corrigidoSefoc"] = True
    assert _review_current_files(session, "v2 (Original V2)", [problem]).arquivos[0].semProblemas


def test_prepared_book_reuses_cover_faces_and_body_without_source_files():
    from services.analise_lab_visual_crop import assemble_prepared_catalog

    catalog = {"files": [
        {"path": "capa.pdf", "key": "cover", "pages": [
            {"page": 1, "widthPt": 720, "heightPt": 360},
            {"page": 2, "widthPt": 720, "heightPt": 360},
        ]},
        {"path": "miolo.pdf", "key": "body", "pages": [{"page": 1, "widthPt": 360, "heightPt": 360}]},
    ]}
    session = {
        "modo": "capa_miolo", "fontes": [
            {"path": "capa.pdf", "componente": "Capa", "ordem": 0},
            {"path": "miolo.pdf", "componente": "Miolo", "ordem": 0},
        ],
        "cropJson": {"capa": {"layout": "spread"}},
    }
    pages = assemble_prepared_catalog(catalog, session)
    assert pages[0]["role"] == "cover-front"
    assert pages[0]["visualCrop"] == [0.5, 0, 0.5, 1]
    assert pages[-1]["role"] == "cover-back"
    assert pages[-1]["visualCrop"] == [0, 0, 0.5, 1]
    assert any(page.get("blank") for page in pages)
    assert [page["sourcePage"] for page in pages if page.get("preparedKey") == "body"] == [1]


def test_removing_page_crop_preserves_inherited_and_neighbor_settings():
    from services.analise_lab_sources_service import remove_crop_scope, resolve_page_crop

    crop = {"top": 5, "right": 0, "bottom": 0, "left": 0}
    file_crop = {**crop, "top": 10}
    settings = {"lab": {"files": {"a.pdf": file_crop}, "pages": {"a.pdf#1": crop, "a.pdf#2": crop}}}
    updated = remove_crop_scope(settings, scope="page", path="a.pdf", source_page=1, componente=None)
    assert resolve_page_crop(updated, path="a.pdf", source_page=1, componente="Arq. Único")["top"] == 10
    assert resolve_page_crop(updated, path="a.pdf", source_page=2, componente="Arq. Único")["top"] == 5


def _cover_book(capa_pages: int, layout: str, miolo_pages: int = 2):
    from services.analise_lab_visual_crop import assemble_prepared_catalog

    width = 720 if layout == "spread" else 360
    catalog = {"files": [
        {"path": "capa.pdf", "key": "cover", "pages": [
            {"page": n, "widthPt": width, "heightPt": 360} for n in range(1, capa_pages + 1)
        ]},
        {"path": "miolo.pdf", "key": "body", "pages": [
            {"page": n, "widthPt": 360, "heightPt": 360} for n in range(1, miolo_pages + 1)
        ]},
    ]}
    session = {
        "modo": "capa_miolo", "fontes": [
            {"path": "capa.pdf", "componente": "Capa", "ordem": 0},
            {"path": "miolo.pdf", "componente": "Miolo", "ordem": 0},
        ],
        "cropJson": {"capa": {"layout": layout}},
    }
    return assemble_prepared_catalog(catalog, session)


@pytest.mark.parametrize(("capa_pages", "layout"), [(1, "spread"), (2, "pages")])
def test_cover_with_only_first_and_fourth_gets_blank_inside_pages(capa_pages, layout):
    pages = _cover_book(capa_pages, layout)
    assert [p["role"] for p in pages] == [
        "cover-front", "cover-front-inside", "page", "page", "cover-back-inside", "cover-back",
    ]
    assert [bool(p.get("blank")) for p in pages] == [False, True, False, False, True, False]
    # Blank no formato da face (não da folha aberta inteira).
    assert (pages[1]["widthPt"], pages[1]["heightPt"]) == (360, 360)
    assert pages[-1]["sourcePage"] == capa_pages


@pytest.mark.parametrize(("capa_pages", "layout"), [(2, "spread"), (4, "pages")])
def test_complete_cover_gets_no_blank_pages(capa_pages, layout):
    pages = _cover_book(capa_pages, layout)
    assert len(pages) == 6
    assert not any(p.get("blank") for p in pages)


def test_single_file_mode_has_no_cover_blanks():
    from services.analise_lab_sources_service import build_lab_book_page_specs

    by_comp = {"Arq. Único": [{"path": "a.pdf", "sourcePage": n, "componente": "Arq. Único", "mergedIndex": n - 1} for n in (1, 2)]}
    specs = build_lab_book_page_specs({"modo": "unico", "fontes": [{"path": "a.pdf", "componente": "Arq. Único", "ordem": 0}]}, None, page_map={"byComponent": by_comp})
    assert [s["role"] for s in specs] == ["cover-front", "cover-back"]
    assert not any(s["blank"] for s in specs)


def test_file_hash_nao_depende_do_python_311(tmp_path, monkeypatch):
    import hashlib
    from services import analise_lab_preprocess as prep
    monkeypatch.delattr(hashlib, "file_digest", raising=False)
    arquivo = tmp_path / "a.bin"
    arquivo.write_bytes(b"x" * (2 * 1024**2 + 5))
    assert prep._file_hash(arquivo) == hashlib.sha256(arquivo.read_bytes()).hexdigest()
