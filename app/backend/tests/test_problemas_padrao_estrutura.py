"""Conversão do HTML legado de tabProblemasPadrao em campos estruturados."""
from __future__ import annotations

from services.analise_lab_providencias_service import parse_providencias_from_html
from services.problemas_padrao_estrutura import (
    TIPO_CLIENTE,
    TIPO_GRAFICA,
    TIPO_IMPRIMIR,
    categoria_por_titulo,
    parse_problema_html,
    render_problema_html,
)

STYLE = "<style>.alert-sefoc { color: red; } .tips-title { x: y; }</style>"


def _doc(corpo: str) -> str:
    return f'{STYLE}<div class="document-container"><h2 class="section-title">T</h2>{corpo}</div>'


SANGRIA = _doc(
    '<p class="description">Ausência de sangria:</p><p class="description">Páginas ##:</p>'
    '<div class="providencias-bar">Providências</div><ul class="action-list">'
    '<li class="action-item">Encaminhar novo arquivo .pdf incluindo sangria de 5mm</li>'
    '<li class="action-item">Largura (considerando o formato final desejado):</li>'
    '<li class="action-item">5mm + ##mm (lombada) + 5mm = ##mm</li>'
    '<li class="action-item">; ou</li>'
    '<li class="action-item">Corrigir o arquivo criando margem interna branca de 10mm; ou</li>'
    '<li class="action-item">Autorizar o ajuste do arquivo pela Gráfica, com margens brancas</li></ul>'
    '<div class="tips-title">Dicas</div><p class="description">A sangria evita filete branco.</p>'
)


def test_sub_passos_e_separador_ou_viram_opcoes():
    d = parse_problema_html(SANGRIA, "T")
    provs = d["providencias"]
    assert [p["tipo"] for p in provs] == [TIPO_CLIENTE, TIPO_CLIENTE, TIPO_GRAFICA]
    assert provs[0]["texto"].count("\n") == 2  # 3 passos da mesma opção
    assert "{{medida_mm}}" in provs[0]["texto"] and "{{medida_mm_2}}" in provs[0]["texto"]
    assert provs[1]["texto"].endswith("10mm")  # "; ou" removido
    assert "{{paginas}}" in d["descricao"]
    assert "Dicas" in d["observacoes"] and "filete" in d["observacoes"]
    assert d["placeholders"] == ["paginas", "medida_mm", "medida_mm_2"]


def test_linhas_sem_ou_sao_passos_cumulativos():
    d = parse_problema_html(
        _doc(
            '<div class="providencias-bar">Providências</div><ul class="action-list">'
            '<li class="action-item">Converter textos em curva.</li>'
            '<li class="action-item">Preservar vetores como VETOR.</li></ul>'
        )
    )
    assert len(d["providencias"]) == 1
    assert d["providencias"][0]["texto"] == "Converter textos em curva.\nPreservar vetores como VETOR."


def test_autorizar_sempre_abre_nova_opcao_e_classifica():
    d = parse_problema_html(
        _doc(
            '<div class="providencias-bar">Providências</div><ul class="action-list">'
            '<li class="action-item">Encaminhar novo arquivo com numeração</li>'
            '<li class="action-item">Autorizar a impressão desconsiderando o problema</li></ul>'
        )
    )
    assert [p["tipo"] for p in d["providencias"]] == [TIPO_CLIENTE, TIPO_IMPRIMIR]


def test_notas_sefoc_saem_do_conteudo_do_cliente():
    d = parse_problema_html(
        _doc(
            '<p class="description">Espaço de cor incorreto.</p>'
            '<p class="description obs">Observação (para Sefoc): usar o Acrobat.</p>'
            '<div class="alert-sefoc">Alerta SEFOC: Zoom de 150%</div>'
            '<div class="alert-sefoc">Alerta SEFOC: </div>'
            '<div class="providencias-bar">Providências</div><ul class="action-list">'
            '<li class="action-item">Encaminhar</li></ul>'
            '<p class="description obs">Observação:</p><p class="description">Conferir o pdf.</p>'
        )
    )
    assert d["nota_interna"] == "usar o Acrobat.\nZoom de 150%"
    assert "Sefoc" not in d["descricao"] and "SEFOC" not in d["descricao"]
    assert "Observação:" in d["observacoes"]  # observação ao cliente é preservada
    assert "alerta SEFOC vazio" in d["avisos"]
    assert any("incompleta" in a for a in d["avisos"])


def test_tabela_e_documento_completo():
    html = (
        "<!DOCTYPE html><html><head><title>X</title>" + STYLE + "</head><body>"
        '<div class="document-container"><h2 class="section-title">Outro título</h2>'
        '<p class="description">Excede limites.</p>'
        "<table><tr><th>Equip.</th></tr><tr><td>KOMORI</td></tr></table>"
        "</div></body></html>"
    )
    d = parse_problema_html(html, "Formato Final fora dos limites")
    assert "<table>" in d["descricao"] and "KOMORI" in d["descricao"]
    assert "X" not in d["descricao"]  # <title> ignorado
    assert "sem providências" in d["avisos"]
    assert any("título do HTML difere" in a for a in d["avisos"])


def test_categoria_por_titulo():
    assert categoria_por_titulo("Cores - Arquivo em RGB") == "Cores"
    assert categoria_por_titulo("Mancha gráfica muito próxima da lombada") == "Margens"
    assert categoria_por_titulo("Arte da lombada posicionada de forma inadequada") == "Lombada"
    assert categoria_por_titulo("Elementos gráficos - Calço inadequado de ciano em objetos pretos") == "Cores"
    assert categoria_por_titulo("Sequência de capas incorreta") == "Paginação e montagem"
    assert categoria_por_titulo("Algo novo") is None


def test_projecao_e_compativel_com_seed_do_lab_e_sem_nota():
    d = parse_problema_html(SANGRIA, "T")
    html = render_problema_html("Sangria ausente", d["descricao"], d["providencias"], d["observacoes"])
    assert 'class="section-title">Sangria ausente</h2>' in html
    assert "Zoom" not in html
    # O seed atual do Lab (parser por .action-item) continua lendo 3 providências.
    seed = parse_providencias_from_html(html)
    assert len(seed) == 3
    assert seed[0].startswith("Encaminhar novo arquivo .pdf incluindo sangria de 5mm\nLargura")
    assert seed[0].endswith("; ou") and not seed[2].endswith("; ou")
    # Reprocessar a projeção dá o mesmo resultado (idempotente).
    d2 = parse_problema_html(html, "Sangria ausente")
    assert [p["texto"] for p in d2["providencias"]] == [p["texto"] for p in d["providencias"]]
    assert d2["descricao"] == d["descricao"]
