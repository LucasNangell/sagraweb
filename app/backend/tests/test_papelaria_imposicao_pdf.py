import fitz
import pytest
from PIL import ImageCms

from services.papelaria_imposicao_pdf_service import gerar_pdf_imposicao
from services.papelaria_jdf_service import MM_TO_PT


def _mm(pt: float) -> float:
    return pt / MM_TO_PT


def _config():
    return {
        "folha_mm": {"largura": _mm(240), "altura": _mm(170)},
        "pagina": {"origem": "borda"},
        "grid": {"colunas": 2, "linhas": 1},
        "espacamento_mm": {"horizontal": _mm(10), "vertical": 0},
        "centralizar_na_folha": True,
        "work_style": "Simplex",
    }


def _pixel(page, x, y):
    return page.get_pixmap().pixel(x, y)


@pytest.mark.parametrize("marcas_duplex", [False, True])
def test_frente_verso_grade_e_marcas_vetoriais(tmp_path, marcas_duplex):
    config = _config()
    arte, marcas, saida = (tmp_path / name for name in ("arte.pdf", "marcas.pdf", "saida.pdf"))
    with fitz.open() as pdf:
        for cor in ((1, 0, 0, 0), (0, 1, 0, 0)):
            page = pdf.new_page(width=75, height=45)
            page.draw_rect(page.rect, color=None, fill=cor)
        pdf.save(arte)
    with fitz.open() as pdf:
        page = pdf.new_page(width=240, height=170)
        page.insert_text((12, 20), "MARCA FRENTE")
        if marcas_duplex:
            page = pdf.new_page(width=240, height=170)
            page.insert_text((12, 20), "MARCA VERSO")
        pdf.save(marcas)
    config.update(work_style="Duplex", marcas_corte=True, marcas_pdf_path=str(marcas))
    config["grid"]["ocupadas_verso"] = [{"col": 1, "row": 0, "pagina": 2}]

    gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))

    with fitz.open(saida) as pdf:
        assert len(pdf) == 2
        assert pdf[0].rect == pdf[1].rect == fitz.Rect(0, 0, 240, 170)
        xobjects = {xref for xref, *_ in pdf[0].get_xobjects()}
        assert len(xobjects) == 5
        assert not pdf[0].get_images()
        assert any(b"1 0 0 0 k" in pdf.xref_stream(xref) for xref in xobjects)
        assert _pixel(pdf[0], 50, 70)[0] < 30
        assert _pixel(pdf[0], 155, 70)[0] < 30
        assert _pixel(pdf[1], 50, 70) == (255, 255, 255)
        assert _pixel(pdf[1], 155, 70)[1] < 30
        assert pdf[0].get_text().strip() == "MARCA FRENTE"
        assert pdf[1].get_text().strip() == ("MARCA VERSO" if marcas_duplex else "MARCA FRENTE")


def test_posicao_absoluta_com_rotacao_e_cropbox(tmp_path):
    arte, saida = tmp_path / "arte.pdf", tmp_path / "saida.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=120, height=160)
        page.draw_rect(fitz.Rect(20, 30, 45, 45), color=None, fill=(1, 0, 0))
        page.set_cropbox(fitz.Rect(10, 20, 110, 140))
        page.set_rotation(90)
        pdf.save(arte)
    config = _config()
    config["grid"]["ocupadas"] = [
        {"col": 0, "row": 0, "pagina": 1, "x_mm": _mm(25), "y_mm": _mm(20), "rotacao": 90},
    ]

    gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))

    with fitz.open(saida) as pdf:
        assert _pixel(pdf[0], 40, 45) == (255, 0, 0)
        assert _pixel(pdf[0], 55, 50) == (255, 0, 0)
        assert _pixel(pdf[0], 30, 45) == (255, 255, 255)
        assert _pixel(pdf[0], 65, 45) == (255, 255, 255)
        assert _pixel(pdf[0], 40, 60) == (255, 255, 255)


def test_trimbox_com_sangria_sem_redimensionar(tmp_path):
    arte, saida = tmp_path / "arte.pdf", tmp_path / "saida.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=120, height=100)
        page.draw_rect(fitz.Rect(16, 16, 104, 84), color=None, fill=(0, 0, 1))
        page.set_trimbox(fitz.Rect(20, 20, 100, 80))
        pdf.save(arte)
    config = _config()
    config["pagina"] = {"origem": "fixixa", "largura_mm": _mm(80), "altura_mm": _mm(60)}
    config["sangria_mm"] = _mm(3)
    config["grid"]["ocupadas"] = [
        {"col": 0, "row": 0, "pagina": 1, "x_mm": _mm(40), "y_mm": _mm(40)},
    ]

    gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))

    with fitz.open(saida) as pdf:
        assert _pixel(pdf[0], 38, 95) == (0, 0, 255)
        assert _pixel(pdf[0], 36, 95) == (255, 255, 255)
        assert _pixel(pdf[0], 80, 68) == (0, 0, 255)
        assert _pixel(pdf[0], 80, 66) == (255, 255, 255)


def test_imposicao_tira_a_moldura_branca_da_arte_e_preserva_marcas(tmp_path):
    arte, marcas, saida = (tmp_path / name for name in ("arte.pdf", "marcas.pdf", "saida.pdf"))
    with fitz.open() as pdf:
        pagina = pdf.new_page(width=75, height=45)
        pagina.draw_rect((20, 5, 45, 20), color=None, fill=(1, 0, 0))
        pagina.draw_rect(pagina.rect, color=(0, 0, 0, 1), fill=(0, 0, 0, 0), width=1)
        pagina.draw_line((10, 0.5), (60, 0.5), color=(0, 0, 1), width=1)
        pagina.draw_rect((18, 24, 40, 35), color=None, fill=(0, 0, 0, 1))
        pdf.save(arte)
    with fitz.open() as pdf:
        pagina = pdf.new_page(width=240, height=170)
        pagina.draw_rect(pagina.rect, color=(0, 1, 0), width=1)
        pdf.save(marcas)
    config = _config()
    config.update(marcas_corte=True, marcas_pdf_path=str(marcas))
    prova = arte.read_bytes()

    gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))

    assert arte.read_bytes() == prova
    with fitz.open(saida) as pdf:
        pagina = pdf[0]
        assert _pixel(pagina, 60, 107) == (255, 255, 255)
        assert _pixel(pagina, 145, 107) == (255, 255, 255)
        assert _pixel(pagina, 68, 72) == (255, 255, 255)
        assert max(_pixel(pagina, 60, 92)) < 80
        desenhos = pagina.get_drawings()
        assert any(d["type"] == "s" and d["rect"] == pagina.rect for d in desenhos)
        assert sum(d["type"] == "s" and d["rect"].width == 50 for d in desenhos) == 2


def test_pdf_incompleto_nao_e_gravado(tmp_path):
    arte, saida = tmp_path / "arte.pdf", tmp_path / "saida.pdf"
    with fitz.open() as pdf:
        pdf.new_page(width=75, height=45)
        pdf.save(arte)
    config = _config()
    config["grid"]["ocupadas"] = [{"col": 0, "row": 0, "pagina": 2}]

    with pytest.raises(ValueError, match="página 2"):
        gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))
    assert not saida.exists()


def test_preserva_output_intent_e_grupo_de_transparencia(tmp_path):
    arte, saida = tmp_path / "arte.pdf", tmp_path / "saida.pdf"
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    with fitz.open() as pdf:
        page = pdf.new_page(width=75, height=45)
        page.draw_rect(page.rect, color=None, fill=(0, 1, 0), fill_opacity=0.6)
        pdf.xref_set_key(page.xref, "Group", "<< /S /Transparency /I true /CS /DeviceRGB >>")
        perfil = pdf.get_new_xref()
        pdf.update_object(perfil, "<< /N 3 >>")
        pdf.update_stream(perfil, icc)
        pdf.xref_set_key(
            pdf.pdf_catalog(), "OutputIntents",
            f"[<< /Type /OutputIntent /S /GTS_PDFX /OutputConditionIdentifier (sRGB) "
            f"/DestOutputProfile {perfil} 0 R >>]",
        )
        pdf.save(arte)

    gerar_pdf_imposicao(config=_config(), base_pdf_path=str(arte), output_path=str(saida))

    with fitz.open(saida) as pdf:
        assert pdf.xref_get_key(pdf.pdf_catalog(), "OutputIntents")[0] == "array"
        assert icc in (
            pdf.xref_stream(xref) for xref in range(1, pdf.xref_length()) if pdf.xref_is_stream(xref)
        )
        forms = {xref for xref, *_ in pdf[0].get_xobjects()}
        assert any("/Transparency" in pdf.xref_get_key(xref, "Group")[1] for xref in forms)
