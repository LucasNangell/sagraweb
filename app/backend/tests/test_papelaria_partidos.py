"""Logos de partidos: catálogo, resolução da sigla e logo na prova (campo extra)."""
from __future__ import annotations

import json

import pytest

fitz = pytest.importorskip("fitz")


def _png(caminho, w: int, h: int) -> str:
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, w, h), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    pix.save(str(caminho))
    return caminho.name


@pytest.fixture
def catalogo(tmp_path, monkeypatch):
    from services import papelaria_partidos_service as svc

    monkeypatch.setattr(svc, "PASTA_LOGOS", tmp_path)
    (tmp_path / "UNIAO").mkdir()
    (tmp_path / "PT").mkdir()
    partidos = [
        {
            "chave": "UNIAO",
            "sigla": "UNIÃO",
            "nome": "União Brasil",
            "aliases": ["UNIÃO BRASIL"],
            "ativo": True,
            "logos": [
                {"id": "aaaa01", "arquivo": _png(tmp_path / "UNIAO" / "01_atual.png", 40, 20), "rotulo": "Atual", "padrao": True},
                {"id": "aaaa02", "arquivo": _png(tmp_path / "UNIAO" / "02_antiga.png", 20, 20), "rotulo": "Antiga", "padrao": False},
            ],
        },
        {
            "chave": "PT",
            "sigla": "PT",
            "nome": "Partido dos Trabalhadores",
            "aliases": [],
            "ativo": True,
            "logos": [
                {"id": "bbbb01", "arquivo": _png(tmp_path / "PT" / "01_atual.png", 30, 30), "rotulo": "Atual", "padrao": True},
            ],
        },
        {"chave": "PCO", "sigla": "PCO", "nome": "", "aliases": [], "ativo": False, "logos": []},
    ]
    monkeypatch.setattr(svc, "listar", lambda: [dict(p) for p in partidos])
    monkeypatch.setattr(svc, "por_chave", lambda: {p["chave"]: dict(p) for p in partidos})
    return partidos


def test_normalizar_sigla():
    from services.papelaria_partidos_service import normalizar_sigla

    assert normalizar_sigla("UNIÃO/DF") == "UNIAO"
    assert normalizar_sigla(" PCdoB ") == "PCDOB"
    assert normalizar_sigla("Missão") == "MISSAO"
    assert normalizar_sigla("") == ""


def test_rotulo_do_arquivo():
    from services.papelaria_partidos_service import _rotulo_do_arquivo

    assert _rotulo_do_arquivo("01_atual_2021.png") == "Atual 2021"
    assert _rotulo_do_arquivo("04_republica_2006_2019.png") == "Republica 2006 2019"


def test_resolver_por_sigla_alias_e_nome(catalogo):
    from services import papelaria_partidos_service as svc

    assert svc.resolver("UNIÃO/SP")["chave"] == "UNIAO"
    assert svc.resolver("união brasil")["chave"] == "UNIAO"
    assert svc.resolver("Partido dos Trabalhadores")["chave"] == "PT"
    assert svc.resolver("PCO") is None  # inativo
    assert svc.resolver("XYZ") is None
    assert svc.resolver("") is None


def test_logo_escolhida_cai_na_padrao(catalogo):
    from services import papelaria_partidos_service as svc

    uniao = svc.resolver("UNIAO")
    assert svc.logo_escolhida(uniao, "aaaa02")["id"] == "aaaa02"
    assert svc.logo_escolhida(uniao, None)["id"] == "aaaa01"
    assert svc.logo_escolhida(uniao, "bbbb01")["id"] == "aaaa01"  # logo de outro partido


def test_salvar_lista_rejeita_alias_de_outro_partido(monkeypatch):
    from services import papelaria_partidos_service as svc

    monkeypatch.setattr(svc, "ensure_tabela", lambda: None)
    with pytest.raises(svc.PartidosError):
        svc.salvar_lista(
            [
                {"sigla": "PODE", "aliases": ["PODEMOS"]},
                {"sigla": "PODEMOS"},
            ]
        )
    with pytest.raises(svc.PartidosError):
        svc.salvar_lista([{"sigla": ""}])


def test_salvar_lista_grava_em_transacao(monkeypatch):
    from services import papelaria_partidos_service as svc

    ops_gravadas: list = []
    monkeypatch.setattr(svc, "ensure_tabela", lambda: None)
    monkeypatch.setattr(svc.db, "execute_transaction", lambda ops: ops_gravadas.extend(ops))
    monkeypatch.setattr(svc, "listar", lambda: [])
    svc.salvar_lista([{"sigla": "UNIÃO", "nome": "União Brasil", "aliases": "UNIÃO BRASIL; UB"}])
    inserts = [p for q, p in ops_gravadas if q and "INSERT INTO tabPapelariaPartidos " in q]
    assert inserts[0]["c"] == "UNIAO"
    assert json.loads(inserts[0]["a"]) == ["UNIÃO BRASIL", "UB"]
    remocao = next(p for q, p in ops_gravadas if "NOT IN" in q)
    assert remocao == {"k0": "UNIAO"}


def test_importar_logos_dos_assets_uma_vez(tmp_path, monkeypatch):
    from services import papelaria_partidos_service as svc

    assets = tmp_path / "assets"
    (assets / "28_UNIAO").mkdir(parents=True)
    _png(assets / "28_UNIAO" / "01_atual.png", 10, 10)
    _png(assets / "28_UNIAO" / "02_uniao_progressista.png", 10, 10)
    (assets / "README_LOGOS.txt").write_text("x", encoding="utf-8")
    destino = tmp_path / "partidos"
    monkeypatch.setattr(svc, "ASSETS_LOGOS", assets)
    monkeypatch.setattr(svc, "PASTA_LOGOS", destino)
    consultas: list = []

    def _query(q, params=None):
        consultas.append((q, params))
        return [] if q.strip().startswith("SELECT") else None

    monkeypatch.setattr(svc.db, "execute_query", _query)
    r = svc.importar_logos_dos_assets()
    assert r == {"partidos": 1, "logos": 2}
    partido = next(p for q, p in consultas if "INSERT INTO tabPapelariaPartidos " in q)
    assert partido["c"] == "UNIAO" and partido["s"] == "UNIÃO"
    logos = [p for q, p in consultas if "INSERT INTO tabPapelariaPartidosLogos" in q]
    assert [l["r"] for l in logos] == ["Atual", "Uniao progressista"]
    assert [l["p"] for l in logos] == [1, 0]
    assert (destino / "UNIAO" / "01_atual.png").is_file()
    # Segunda execução: nada a importar (partido excluído não volta).
    consultas.clear()
    assert svc.importar_logos_dos_assets() == {"partidos": 0, "logos": 0}
    assert not consultas


# ---------------------------------------------------------------------------
# Campo extra «partido»
# ---------------------------------------------------------------------------


def _extra_partido(**kw):
    base = {"id": "extra_p", "tipo": "partido", "ancora_chave": "7:1:ANCORA", "direcao": "abaixo"}
    base.update(kw)
    return base


def test_normalizar_extra_partido():
    from services.papelaria_campos_extras_service import CamposExtrasError, normalizar_campos_extras

    out = normalizar_campos_extras([_extra_partido(logo_id="aaaa02", logo_altura_pt=56.7, align_h="centro")])
    assert out[0]["tipo"] == "partido"
    assert out[0]["logo_id"] == "aaaa02"
    assert out[0]["logo_altura_pt"] == 56.7
    assert normalizar_campos_extras([_extra_partido()])[0]["logo_id"] is None
    with pytest.raises(CamposExtrasError):
        normalizar_campos_extras([_extra_partido(), _extra_partido(id="extra_q")])
    with pytest.raises(CamposExtrasError):
        normalizar_campos_extras([_extra_partido(logo_altura_pt=1000)])
    with pytest.raises(CamposExtrasError):
        normalizar_campos_extras([_extra_partido(logo_id="../x")])


def _pdf_e_regioes():
    doc = fitz.open()
    page = doc.new_page(width=300, height=400)
    page.insert_text((50, 80), "ANCORA", fontsize=12)
    pdf = doc.tobytes()
    doc.close()
    regioes = [
        {
            "chave": "7:1:ANCORA",
            "modelo_id": 7,
            "pagina": 1,
            "pagina_saida": 0,
            "marcador": "ANCORA",
            "area": [50 / 300, 60 / 400, 150 / 300, 90 / 400],
            "texto": "ANCORA",
        }
    ]
    return pdf, regioes


def test_aplicar_logo_partido_tamanho_e_proporcao(catalogo):
    from services.papelaria_campos_extras_service import aplicar_campos_extras, normalizar_campos_extras

    pdf, regioes = _pdf_e_regioes()
    extras = normalizar_campos_extras([_extra_partido(logo_altura_pt=40)])
    avisos: list[str] = []
    out = aplicar_campos_extras(pdf, extras, regioes, modelo_id=7, avisos=avisos, partido="UNIÃO/DF")
    reg = next(r for r in regioes if r.get("tipo") == "partido_extra")
    assert reg["partido_chave"] == "UNIAO"
    assert reg["logo_id"] == "aaaa01"
    assert reg["extra_id"] == "extra_p"
    with fitz.open(stream=out, filetype="pdf") as d:
        imagens = d[0].get_image_info()
    assert len(imagens) == 1
    caixa = fitz.Rect(imagens[0]["bbox"])
    assert caixa.height == pytest.approx(40, abs=0.5)
    assert caixa.width == pytest.approx(80, abs=0.5)  # logo 2:1
    assert caixa.y0 > 90  # abaixo da âncora
    assert not avisos


def test_aplicar_logo_partido_troca_de_partido_usa_padrao(catalogo):
    from services.papelaria_campos_extras_service import aplicar_campos_extras, normalizar_campos_extras

    pdf, regioes = _pdf_e_regioes()
    extras = normalizar_campos_extras([_extra_partido(logo_id="aaaa02")])
    avisos: list[str] = []
    aplicar_campos_extras(pdf, extras, regioes, modelo_id=7, avisos=avisos, partido="PT")
    reg = next(r for r in regioes if r.get("tipo") == "partido_extra")
    assert reg["logo_id"] == "bbbb01"
    assert any("logo padrão" in a for a in avisos)


def test_aplicar_logo_partido_sem_partido_avisa(catalogo):
    from services.papelaria_campos_extras_service import aplicar_campos_extras, normalizar_campos_extras

    pdf, regioes = _pdf_e_regioes()
    extras = normalizar_campos_extras([_extra_partido()])
    for valor, trecho in (("", "informe o partido"), ("XYZ", "não está cadastrado")):
        avisos: list[str] = []
        regs = [dict(r) for r in regioes]
        out = aplicar_campos_extras(pdf, extras, regs, modelo_id=7, avisos=avisos, partido=valor)
        assert not any(r.get("tipo") == "partido_extra" for r in regs)
        assert any(trecho in a for a in avisos)
        with fitz.open(stream=out, filetype="pdf") as d:
            assert not d[0].get_image_info()


def test_aplicar_campos_extras_le_partido_dos_dados(catalogo):
    from services import papelaria_prova_pdf_service as pdf_svc

    pdf, regioes = _pdf_e_regioes()
    dados = {
        "partido": "PT",
        "__campos_extras": json.dumps([_extra_partido()]),
    }
    pdf_svc._aplicar_campos_extras(pdf, dados, regioes, modelo_id=7, avisos=[])
    assert next(r for r in regioes if r.get("tipo") == "partido_extra")["partido_chave"] == "PT"


def test_permissao_da_aba_redes_cobre_partidos():
    from configuracoes_permissions import configuration_api_tabs

    assert configuration_api_tabs("/api/papelaria/admin/partidos", "POST") == ("redes_sociais",)
    assert configuration_api_tabs("/api/papelaria/admin/partidos", "GET") == ("redes_sociais", "papelaria")
