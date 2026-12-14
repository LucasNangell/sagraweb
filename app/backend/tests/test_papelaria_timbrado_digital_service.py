"""Crop de cabeçalho/rodapé a partir do PDF do Timbrado (Prova PDF)."""
from __future__ import annotations

from pathlib import Path

import fitz
import pytest


def test_regioes_digitais_do_config_e_default():
    from services.papelaria_timbrado_digital_service import regioes_digitais_efetivas

    page_w, page_h = 595.28, 841.89
    custom = regioes_digitais_efetivas(
        {
            "regioes_digitais": {
                "cabecalho": {"bbox": [0, 0.02, 1, 0.12], "unidade": "norm"},
                "rodape": {"bbox": [10, 280, 200, 297], "unidade": "mm"},
            }
        },
        page_width=page_w,
        page_height=page_h,
    )
    assert custom["cabecalho"][1] == pytest.approx(0.02 * page_h)
    assert custom["rodape"][2] > custom["rodape"][0]

    defaults = regioes_digitais_efetivas({}, page_width=page_w, page_height=page_h)
    assert defaults["cabecalho"][3] > defaults["cabecalho"][1]
    assert defaults["rodape"][1] > 700


def test_exportar_imagens_timbrado_modelo_20(tmp_path: Path):
    from services.papelaria_timbrado_digital_service import (
        exportar_imagens_timbrado_digital,
    )

    pdf_dir = Path("Modelos/papelaria/prova_pdf/20")
    if not (pdf_dir / "modelo.pdf").is_file():
        pytest.skip("modelo Timbrado prova_pdf/20 ausente")

    dados = {
        "nome_deputado": "Fulano de Tal",
        "partido": "PL",
        "uf": "DF",
        "gabinete": "716",
        "anexo": "IV",
        "email": "dep.fulano@camara.leg.br",
        "genero": "Deputado",
        "artigo": "do",
    }
    paths = exportar_imagens_timbrado_digital(20, dados, tmp_path, dpi=150)
    cab = Path(paths["cabecalho"])
    rod = Path(paths["rodape"])
    assert cab.is_file() and cab.stat().st_size > 100
    assert rod.is_file() and rod.stat().st_size > 100

    # PNG válido
    with fitz.open(cab) as _:
        pass
    pix = fitz.Pixmap(str(cab))
    assert pix.width > 100 and pix.height > 20


def test_imagens_levam_so_os_textos_sem_brasao_e_linha(tmp_path: Path, monkeypatch):
    """O DOCX já tem brasão e linha: o PNG leva só o texto, justo e no tamanho real."""
    from services import papelaria_prova_pdf_service as pdf_svc
    from services.papelaria_timbrado_digital_service import (
        exportar_imagens_timbrado_digital,
    )

    doc = fitz.open()
    page = doc.new_page(width=595.28, height=841.89)
    page.draw_rect(fitz.Rect(30, 20, 90, 100), color=(0, 0.5, 0), fill=(0, 0.5, 0))  # «brasão»
    page.insert_text((120, 60), "C\u00c2MARA DOS DEPUTADOS", fontsize=12)
    page.draw_line((40, 800), (555, 800))  # linha do rodapé
    page.insert_text((150, 820), "Anexo IV - Gabinete 917", fontsize=9)
    modelo = tmp_path / "modelo.pdf"
    doc.save(str(modelo))
    doc.close()

    monkeypatch.setattr(pdf_svc, "tem_modelo_pdf", lambda _mid: True)
    monkeypatch.setattr(pdf_svc, "carregar_config", lambda _mid: {"campos": []})
    monkeypatch.setattr(pdf_svc, "caminho_pdf", lambda _mid: modelo)
    monkeypatch.setattr(pdf_svc, "renderizar", lambda *a, **k: modelo.read_bytes())

    paths = exportar_imagens_timbrado_digital(1, {}, tmp_path / "out", dpi=150)
    for face in ("cabecalho", "rodape"):
        pix = fitz.Pixmap(paths[face])
        assert pix.alpha  # fundo transparente
        largura_pt = pix.width * 72 / pix.xres
        # Só o texto: bem mais estreito que a faixa de 595 pt e no tamanho do PDF.
        assert 80 < largura_pt < 200, (face, largura_pt)
        assert pix.xres == 150
        # Sem o verde do «brasão» nem pixels escuros da linha fora do texto.
        assert _pixels_verdes(pix) == 0
        # Nada cortado (o «Â» passa da caixa do texto): bordas transparentes.
        assert _bordas_transparentes(pix), face


def _pixels_verdes(pix) -> int:
    amostras = pix.samples
    n = pix.n
    return sum(
        1
        for i in range(0, len(amostras), n)
        if amostras[i + 3] > 0 and amostras[i + 1] > 100 and amostras[i] < 50 and amostras[i + 2] < 50
    )


def _bordas_transparentes(pix) -> bool:
    a = pix.samples[3::pix.n]
    w, h = pix.width, pix.height
    linhas = [a[y * w:(y + 1) * w] for y in (0, h - 1)]
    colunas = [bytes(a[y * w + x] for y in range(h)) for x in (0, w - 1)]
    return all(max(seq) == 0 for seq in linhas + colunas)


def test_area_do_texto_tem_folga_para_acento_de_maiuscula():
    """StoneSans: o «Â» passa do topo da caixa do span; a área ganha meio corpo."""
    from services.papelaria_timbrado_digital_service import _caixa_dos_textos

    class Pagina:
        def get_text(self, _modo, clip=None):
            span = {"text": "CÂMARA", "bbox": (117, 47, 265, 58), "size": 12.0}
            return {"blocks": [{"lines": [{"spans": [span]}]}]}

    area = _caixa_dos_textos(Pagina(), fitz.Rect(0, 18, 595, 105))
    assert area.y0 == pytest.approx(41.0)
    assert area.y1 == pytest.approx(64.0)
    assert area.x0 == pytest.approx(116.0)
