import io

import pikepdf
import pytest
from PIL import Image

from services.papelaria_pdf_preto_k import k_de_cmyk, k_de_rgb, normalizar_preto_k


def _pdf(conteudo: bytes, *, imagem: Image.Image | None = None, icc_n: int | None = None) -> bytes:
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(200, 200))
    pagina = pdf.pages[0]
    recursos = pikepdf.Dictionary()
    if imagem is not None:
        img = pdf.make_stream(imagem.tobytes())
        img.Type, img.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        img.Width, img.Height, img.BitsPerComponent = imagem.width, imagem.height, 8
        img.ColorSpace = pikepdf.Name.DeviceRGB if imagem.mode == "RGB" else pikepdf.Name.DeviceGray
        recursos.XObject = pikepdf.Dictionary(Im0=img)
    if icc_n:
        perfil = pdf.make_stream(b"x")
        perfil.N = icc_n
        recursos.ColorSpace = pikepdf.Dictionary(Cs0=pikepdf.Array([pikepdf.Name.ICCBased, perfil]))
    pagina.obj.Resources = recursos
    pagina.obj.Contents = pdf.make_stream(conteudo)
    saida = io.BytesIO()
    pdf.save(saida)
    return saida.getvalue()


def _ops(pdf_bytes: bytes) -> list[str]:
    with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
        return [
            " ".join(f"{float(o):g}" for o in i.operands) + " " + str(i.operator)
            for i in pikepdf.parse_content_stream(pdf.pages[0])
            if str(i.operator) not in ("cs", "CS", "Do", "q", "Q")
        ]


def test_preto_rico_cinza_e_rgb_viram_k():
    saida = normalizar_preto_k(_pdf(
        b"0.749 0.6784 0.6549 0.902 k 0.5 g 0 0 0 rg 0.2 0.2 0.2 RG 0.3 0.3 0.3 0.1 K"
    ))
    assert _ops(saida) == [
        "0 0 0 1 k", "0 0 0 0.5 k", "0 0 0 1 k", "0 0 0 0.8 K", "0 0 0 0.37 K",
    ]


def test_cores_cromaticas_e_k_puro_ficam_intactas():
    original = _pdf(b"1 0.835 0.29 0.451 k 0 0 0 1 k 0.38 0.99 0.73 0.02 K 0.77 0.07 0.18 rg")
    assert normalizar_preto_k(original) is original


def test_scn_com_icc_cinza_e_rgb_neutro():
    saida = normalizar_preto_k(_pdf(b"/Cs0 cs 0 sc /Cs0 CS 0.5 SC", icc_n=1))
    assert _ops(saida) == ["0 0 0 1 k", "0 0 0 0.5 K"]
    saida = normalizar_preto_k(_pdf(b"/Cs0 cs 0.2 0.2 0.2 scn 0.9 0.1 0.1 SCN", icc_n=3))
    assert _ops(saida) == ["0 0 0 0.8 k", "0.9 0.1 0.1 SCN"]


def test_estado_de_cor_respeita_q_Q():
    # Dentro de q/Q o cs muda; após Q volta o espaço anterior (RGB neutro).
    saida = normalizar_preto_k(_pdf(b"/Cs0 cs q /DeviceCMYK cs 0.1 0.9 0.9 0 sc Q 0.4 0.4 0.4 sc", icc_n=3))
    assert _ops(saida) == ["0.1 0.9 0.9 0 sc", "0 0 0 0.6 k"]


def test_imagem_rgb_neutra_vira_devicegray_e_colorida_fica():
    neutra = Image.new("RGB", (4, 4), (30, 30, 30))
    with pikepdf.open(io.BytesIO(normalizar_preto_k(_pdf(b"/Im0 Do", imagem=neutra)))) as pdf:
        im = pdf.pages[0].Resources.XObject.Im0
        assert str(im.ColorSpace) == "/DeviceGray"
        assert im.read_bytes() == bytes([30]) * 16
    colorida = Image.new("RGB", (4, 4), (200, 30, 30))
    original = _pdf(b"/Im0 Do", imagem=colorida)
    assert normalizar_preto_k(original) is original


def test_pdf_invalido_e_devolvido_sem_alterar():
    assert normalizar_preto_k(b"nao e pdf") == b"nao e pdf"


@pytest.mark.parametrize("valores,esperado", [
    ((0.749, 0.6784, 0.6549, 0.902), 1.0),
    ((0, 0, 0, 1), None),
    ((1, 0.835, 0.29, 0.451), None),
])
def test_k_de_cmyk(valores, esperado):
    assert k_de_cmyk(*valores) == esperado


def test_k_de_rgb():
    assert k_de_rgb(0, 0, 0) == 1
    assert k_de_rgb(0.9, 0.1, 0.1) is None
