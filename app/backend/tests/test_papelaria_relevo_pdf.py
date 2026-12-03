from pathlib import Path

import fitz
import pikepdf

from services.papelaria_relevo_pdf_service import arte_sem_guias


def _pixel(doc, x: int, y: int):
    return doc[0].get_pixmap(colorspace=fitz.csCMYK).pixel(x, y)


def test_remove_guias_de_relevo_sem_apagar_arte_que_cruza_a_guia(tmp_path):
    origem = tmp_path / "BaseSefoc.pdf"
    with pikepdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(100, 100))
        page.Contents = pdf.make_stream(
            b"q 0 0 0 .8 k 20 30 40 25 re f "
            b".3804 .9882 .7294 .0196 K 2 w 10 40 m 90 40 l S Q "
            b".38 .99 .73 .02 K .38 .99 .73 .02 k 80 65 10 15 re B "
            b"/DeviceCMYK CS .38 .99 .73 .02 SCN 10 15 m 90 15 l S "
            b"0 0 0 1 K 10 8 m 90 8 l S"
        )
        page.TrimBox = [5, 5, 95, 95]
        pdf.save(origem)
    antes = origem.read_bytes()

    destino = arte_sem_guias(str(origem))

    assert destino != str(origem)
    assert origem.read_bytes() == antes
    with fitz.open(origem) as original, fitz.open(destino) as impresso:
        assert _pixel(original, 70, 60)[1] > 100
        assert _pixel(impresso, 70, 60) == (0, 0, 0, 0)
        assert _pixel(original, 70, 85)[1] > 100
        assert _pixel(impresso, 70, 85) == (0, 0, 0, 0)
        assert _pixel(impresso, 30, 60) == (0, 0, 0, 204)
        assert _pixel(impresso, 85, 25) == _pixel(original, 85, 25)
        assert _pixel(impresso, 70, 92) == _pixel(original, 70, 92)
        assert impresso[0].trimbox == original[0].trimbox


def test_contorno_do_texto_e_formulario_com_tinta_herdada(tmp_path):
    origem = tmp_path / "BaseSefoc.pdf"
    with pikepdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(120, 120))
        fonte = pdf.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)
        )
        form = pdf.make_stream(b"3 w 5 10 m 45 10 l S")
        form.Type = pikepdf.Name.XObject
        form.Subtype = pikepdf.Name.Form
        form.BBox = [0, 0, 50, 25]
        form.Resources = pikepdf.Dictionary()
        page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=fonte), XObject=pikepdf.Dictionary(Fm=form))
        page.Contents = pdf.make_stream(
            b".38 .99 .73 .02 K BT /F1 16 Tf 1 Tr 8 85 Td (CLICHE) Tj "
            b"0 Tr 0 0 0 1 k ( FIXO) Tj ET "
            b"q 1 0 0 1 5 35 cm /Fm Do Q "
            b"q 0 0 0 1 K 1 0 0 1 55 35 cm /Fm Do Q"
        )
        pdf.save(origem)

    destino = Path(arte_sem_guias(str(origem)))

    with fitz.open(origem) as original, fitz.open(destino) as impresso:
        assert _pixel(original, 25, 75)[1] > 100
        assert _pixel(impresso, 25, 75) == (0, 0, 0, 0)
        assert _pixel(impresso, 77, 75) == (0, 0, 0, 255)
        assert "FIXO" in impresso[0].get_text()
        pix = impresso[0].get_pixmap(colorspace=fitz.csCMYK)
        assert [max(pix.samples[i::4]) for i in range(3)] == [0, 0, 0]


def test_sem_guia_reutiliza_o_pdf(tmp_path):
    origem = tmp_path / "BaseSefoc.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.draw_rect((15, 15, 50, 45), color=(0.38, 0.99, 0.73, 0.02), fill=(0, 0, 0, 0.5))
        pdf.save(origem)
    assert arte_sem_guias(str(origem)) == str(origem)
    assert list(tmp_path.iterdir()) == [origem]
