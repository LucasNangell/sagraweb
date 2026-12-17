"""Preto/cinza só em K nos PDFs de imposição e nas marcas com número da OS."""
import pytest

fitz = pytest.importorskip("fitz")

from services.papelaria_imposicao_pdf_service import gerar_pdf_imposicao  # noqa: E402
from services.papelaria_jdf_service import (  # noqa: E402
    MARCAS_OP_PLACEHOLDER,
    MM_TO_PT,
    prepare_marcas_pdf_with_ops,
)

PRETO_RICO = (0.749, 0.6784, 0.6549, 0.902)

def _operadores_de_cor(pdf_path) -> list[tuple[str, list[float]]]:
    """Operadores de cor das páginas e dos Form XObjects (recursivo), lidos com pikepdf."""
    import pikepdf

    achados: list[tuple[str, list[float]]] = []
    vistos: set = set()

    def ler(obj, recursos):
        for ins in pikepdf.parse_content_stream(obj):
            op = str(ins.operator)
            if op in ("g", "G", "rg", "RG", "k", "K"):
                achados.append((op, [float(o) for o in ins.operands]))
        for xo in (recursos.get("/XObject") or {}).values() if recursos is not None else []:
            if xo.get("/Subtype") == "/Form" and xo.objgen not in vistos:
                vistos.add(xo.objgen)
                ler(xo, xo.get("/Resources", recursos))

    with pikepdf.open(pdf_path) as pdf:
        for pagina in pdf.pages:
            ler(pagina.obj, pagina.obj.get("/Resources"))
    return achados


def _neutras_fora_de_k(pdf_path) -> list[tuple[str, list[float]]]:
    ruins = []
    for op, v in _operadores_de_cor(pdf_path):
        if op in ("g", "G"):
            ruins.append((op, v))
        elif op in ("rg", "RG") and max(v) - min(v) <= 0.03:
            ruins.append((op, v))
        elif op in ("k", "K") and any(v[:3]) and max(v[:3]) - min(v[:3]) <= 0.1:
            ruins.append((op, v))
    return ruins


def test_imposicao_converte_preto_rico_e_cinza_da_arte_para_k(tmp_path):
    arte, saida = tmp_path / "arte.pdf", tmp_path / "saida.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=75, height=45)
        page.insert_text((5, 20), "Texto", fontsize=12, color=PRETO_RICO)
        page.insert_text((5, 35), "Cinza", fontsize=12, color=(0.4, 0.4, 0.4))
        page.draw_rect(fitz.Rect(40, 5, 70, 15), color=None, fill=(0.9, 0.1, 0.1, 0.0))
        pdf.save(arte)
    assert _neutras_fora_de_k(arte)  # a arte de entrada realmente tem o problema
    config = {
        "folha_mm": {"largura": 100 / MM_TO_PT * 3, "altura": 100 / MM_TO_PT * 2},
        "pagina": {"origem": "borda"},
        "grid": {"colunas": 1, "linhas": 1},
        "espacamento_mm": {"horizontal": 0, "vertical": 0},
        "centralizar_na_folha": True,
        "work_style": "Simplex",
    }
    gerar_pdf_imposicao(config=config, base_pdf_path=str(arte), output_path=str(saida))
    assert not _neutras_fora_de_k(saida)
    ops = _operadores_de_cor(saida)
    assert ("k", [0, 0, 0, 1]) in ops and ("k", [0, 0, 0, 0.6]) in ops
    assert any(op == "k" and v[0] == 0.9 for op, v in ops)  # cromática preservada


def test_marcas_com_op_escrevem_numero_em_k(tmp_path):
    src, dest = tmp_path / "marcas.pdf", tmp_path / "marcas-op.pdf"
    with fitz.open() as pdf:
        page = pdf.new_page(width=800, height=600)
        page.insert_text((100, 300), f"[{MARCAS_OP_PLACEHOLDER}]", fontsize=16, color=(0, 0, 0))
        pdf.save(src)
    prepare_marcas_pdf_with_ops(source_pdf_path=str(src), output_pdf_path=str(dest), nros=[6220])
    assert not _neutras_fora_de_k(dest)
    assert ("k", [0, 0, 0, 1]) in _operadores_de_cor(dest)


def test_operador_cor_neutros_em_k_e_cromaticas_preservadas():
    from services.papelaria_pdf_cores import operador_cor

    assert operador_cor((0.0,)) == "0 0 0 1 k"
    assert operador_cor((0.0, 0.0, 0.0)) == "0 0 0 1 k"
    assert operador_cor((0.14, 0.12, 0.13)) == "0 0 0 0.87 k"
    assert operador_cor(PRETO_RICO, traco=True) == "0 0 0 1 K"
    assert operador_cor((0.9, 0.1, 0.1)) == "0.9 0.1 0.1 rg"
    assert operador_cor((1, 0.835, 0.29, 0.451)) == "1 0.835 0.29 0.451 k"
