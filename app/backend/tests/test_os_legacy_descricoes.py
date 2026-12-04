"""PapelDescricao / CoresDescricao por componente no padrão do Access (os_legacy_descricoes).\r\n\r\nOs textos "atuais" são de OS reais das MDBs de produção.\r\n"""
from __future__ import annotations

import copy
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services.os_legacy_descricoes import build_legacy_descricoes
from services.os_legacy_parse import (
    LegacyCatalogs,
    split_component_values,
    techspec_from_legacy,
)

CAT = LegacyCatalogs.build(
    [
        "Diversos", "ap 75gr AA", "ap 75gr", "ap 90gr", "ap 120gr", "Opaline 120gr",
        "Couché Fosco 115gr B", "Couché Fosco 170gr", "Couché Fosco 250gr", "Couché Fosco 300gr",
    ],
    ["Diversas", "Policromia", "Preto", "Pantone", "Duas Cores"],
)


def lote(papel="", cores="", imp="", paginas=4, papel_desc="", cores_desc=""):
    return {
        "papel_link": papel, "papel_desc": papel_desc, "cores_link": cores,
        "cores_desc": cores_desc, "impressao": imp, "paginas": paginas, "acabamentos": [],
    }


def comp(nome, tipo, *lotes):
    return {"nome": nome, "tipo": tipo, "lotes": list(lotes), "acabamentos": []}


def spec(*comps):
    return {"componentes": list(comps), "acabamentosGerais": []}


def gerar(novo, *, antes=None, atual=None):
    return build_legacy_descricoes(novo, antes=antes, atual=atual, catalogs=CAT)


def do_access(det):
    """Componentes como a Web mostra uma OS do Access."""
    return techspec_from_legacy(det, catalogs=CAT).techspec


# ---------------------------------------------------------------------------
# OS nova
# ---------------------------------------------------------------------------

def test_os_nova_uma_linha_por_componente_e_variacoes_com_mais():
    r = gerar(spec(
        comp("Capa", "CAPA", lote("Couché Fosco 250gr", "Policromia", "4/0")),
        comp("Miolo", "MIOLO", lote("ap 75gr AA", "Preto", "1/1", 180),
             lote("Couché Fosco 115gr B", "Policromia", "4/4", 16)),
        comp("Encarte", "ENCARTE", lote("Opaline 120gr", "Pantone", "2/0", 2)),
    ))
    assert r == {
        "PapelLink": "Diversos",
        "PapelDescricao": "Capa: Couché Fosco 250gr\r\nMiolo: ap 75gr AA + Couché Fosco 115gr B\r\nEncarte: Opaline 120gr",
        "Cores": "Diversas",
        "CoresDescricao": "Capa: Policromia\r\nMiolo: Preto + Policromia\r\nEncarte: Pantone",
    }


def test_papel_e_cor_unicos_sem_descricao():
    r = gerar(spec(
        comp("Capa", "CAPA", lote("ap 90gr", "Preto", "1/1")),
        comp("Miolo", "MIOLO", lote("ap 90gr", "Preto", "1/1", 40)),
    ))
    # Descrição None = nada a acrescentar: fica o que veio da tela (vazio numa OS nova).
    assert (r["PapelLink"], r["PapelDescricao"], r["Cores"], r["CoresDescricao"]) == ("ap 90gr", None, "Preto", None)


def test_impressao_e_so_da_web_nunca_vai_ao_access():
    """Mesma cor com impressões diferentes = uma cor só no Access (sem "4/0", "4/4")."""
    r = gerar(spec(
        comp("Capa", "CAPA", lote("Couché Fosco 250gr", "Policromia", "4/0")),
        comp("Miolo", "MIOLO", lote("Couché Fosco 115gr B", "Policromia", "4/4")),
    ))
    assert (r["Cores"], r["CoresDescricao"]) == ("Policromia", None)


def test_mudar_so_a_impressao_nao_mexe_nas_cores():
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g",
             "Cores": "Diversas", "CoresDescricao": "Capa: Policromia/0\r\nMiolo: PB"}
    aberta = spec(comp("Capa", "CAPA", lote("Couché Fosco 250gr", "Policromia", "4/0")),
                  comp("Miolo", "MIOLO", lote("ap 90gr", "Preto", "1/1")))
    nova = copy.deepcopy(aberta)
    nova["componentes"][0]["lotes"][0]["impressao"] = "4/4"
    nova["componentes"][1]["lotes"][0]["impressao"] = "1/0"
    r = gerar(nova, antes=aberta, atual=atual)
    assert (r["Cores"], r["CoresDescricao"]) == ("Diversas", "Capa: Policromia/0\r\nMiolo: PB")


def test_cor_do_catalogo_com_mais_no_nome_e_uma_cor_so():
    cat = LegacyCatalogs.build(["ap 90gr", "Couché Fosco 250gr"], ["Policromia", "Preto", "Pantone", "PB + Pantone"])
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g",
             "Cores": "Diversas", "CoresDescricao": "Capa: Policromia frente\r\nMiolo: PB + Pantone 1/1"}
    lido = techspec_from_legacy(atual, catalogs=cat).techspec
    miolo = [c for c in lido["componentes"] if c["tipo"] == "MIOLO"][0]
    assert [l["cores_link"] for l in miolo["lotes"]] == ["PB + Pantone"]
    aberta = spec(comp("Capa", "CAPA", lote("Couché Fosco 250gr", "Policromia", "4/0")),
                  comp("Miolo", "MIOLO", lote("ap 90gr", "Preto", "1/1")))
    nova = copy.deepcopy(aberta)
    nova["componentes"][1]["lotes"][0].update(cores_link="PB + Pantone", impressao="1/1")
    r = build_legacy_descricoes(nova, antes=aberta, atual={**atual, "CoresDescricao": "Capa: Policromia frente\r\nMiolo: PB"}, catalogs=cat)
    assert r["CoresDescricao"] == "Capa: Policromia frente\r\nMiolo: PB + Pantone"


def test_componentes_na_ordem_capa_miolo_encarte():
    r = gerar(spec(
        comp("Encarte", "ENCARTE", lote("Opaline 120gr")),
        comp("Miolo", "MIOLO", lote("ap 90gr")),
        comp("Capa", "CAPA", lote("Couché Fosco 250gr")),
    ))
    assert r["PapelDescricao"] == "Capa: Couché Fosco 250gr\r\nMiolo: ap 90gr\r\nEncarte: Opaline 120gr"


def test_papel_unico_que_nao_cabe_em_papel_link():
    r = gerar(spec(comp("Miolo", "MIOLO", lote(papel_desc="Supremo Duo Design 300g especial"))))
    assert r["PapelLink"] == "Diversos"
    assert r["PapelDescricao"] == "Miolo: Supremo Duo Design 300g especial"


# ---------------------------------------------------------------------------
# OS existente: salvar sem mudar papel/cores não altera nada
# ---------------------------------------------------------------------------

ATUAIS = [
    {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g \r\nMiolo: Ap 75g",
     "Cores": "Policromia", "CoresDescricao": "Capa: Policromia\r\nMiolo: PB"},
    {"PapelLink": "Diversos", "PapelDescricao": "Capa Supremo 300g\r\nMiolo: AP 120g + 1 folha CF 170g",
     "Cores": "Diversas", "CoresDescricao": "Capa Policromia 4/0\r\nMiolo PB Frente + 1 página Cor"},
    {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g\r\nImprimir em A4>",
     "Cores": "Diversas", "CoresDescricao": "1ª e 4ª capa: Policromina\r\nMiolo: PB"},
    {"PapelLink": "ap 75gr", "PapelDescricao": "Imprimir em A4>", "Cores": "Preto", "CoresDescricao": None},
]


@pytest.mark.parametrize("atual", ATUAIS)
def test_salvar_sem_mudar_mantem_os_campos_exatamente(atual):
    componentes = do_access(atual)
    r = gerar(copy.deepcopy(componentes), antes=componentes, atual=atual)
    assert r == {k: atual[k] for k in r}


def test_sem_antes_usa_o_proprio_texto_gravado():
    atual = ATUAIS[2]
    assert gerar(do_access(atual), atual=atual) == {k: atual[k] for k in ("PapelLink", "PapelDescricao", "Cores", "CoresDescricao")}


# ---------------------------------------------------------------------------
# OS existente: só a linha do componente alterado muda
# ---------------------------------------------------------------------------

def _miolo(spec_):
    return next(c for c in spec_["componentes"] if c.get("tipo") == "MIOLO")


def test_troca_papel_do_miolo_reescreve_so_a_linha_dele():
    atual = ATUAIS[2]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    for l in _miolo(novo)["lotes"]:
        l.update(papel_link="Opaline 120gr", papel_desc="")
    r = gerar(novo, antes=antes, atual=atual)
    assert r["PapelLink"] == "Diversos"
    assert r["PapelDescricao"] == "Capa: CF 250g\r\nMiolo: Opaline 120gr\r\nImprimir em A4>"
    assert (r["Cores"], r["CoresDescricao"]) == (atual["Cores"], atual["CoresDescricao"])


def test_nova_variacao_mantem_a_grafia_do_access():
    atual = ATUAIS[0]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    _miolo(novo)["lotes"].append(lote("Opaline 120gr", "Pantone", "2/0"))
    r = gerar(novo, antes=antes, atual=atual)
    # "CF 250g " (com o espaço final), "Ap 75g" e "PB" ficam como o usuário do Access escreveu.
    assert r["PapelDescricao"] == "Capa: CF 250g \r\nMiolo: Ap 75g + Opaline 120gr"
    assert r["Cores"] == "Diversas"
    assert r["CoresDescricao"] == "Capa: Policromia\r\nMiolo: PB + Pantone"


def test_variacao_que_a_web_nao_detalha_continua_no_texto():
    atual = ATUAIS[1]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    _miolo(novo)["lotes"].append(lote("Opaline 120gr", "Pantone", "2/0"))
    r = gerar(novo, antes=antes, atual=atual)
    assert r["PapelDescricao"] == "Capa Supremo 300g\r\nMiolo: AP 120g + 1 folha CF 170g + Opaline 120gr"
    assert r["CoresDescricao"] == "Capa Policromia 4/0\r\nMiolo PB Frente + 1 página Cor + Pantone"


def test_rotulo_e_anotacao_do_access_ficam_quando_outro_componente_muda():
    atual = ATUAIS[2]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    for l in _miolo(novo)["lotes"]:
        l.update(cores_link="Pantone", cores_desc="", impressao="2/0")
    r = gerar(novo, antes=antes, atual=atual)
    assert r["CoresDescricao"] == "1ª e 4ª capa: Policromina\r\nMiolo: Pantone"


def test_componente_removido_sai_do_texto():
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g\r\nEncarte: Opaline 120gr",
             "Cores": "Policromia", "CoresDescricao": ""}
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    novo["componentes"] = [c for c in novo["componentes"] if c.get("tipo") != "ENCARTE"]
    r = gerar(novo, antes=antes, atual=atual)
    assert r["PapelDescricao"] == "Capa: CF 250g\r\nMiolo: AP 90g"


def test_componente_novo_entra_na_posicao_dele():
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g\r\nImprimir em A4>",
             "Cores": "Policromia", "CoresDescricao": ""}
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    novo["componentes"].append(comp("Encarte", "ENCARTE", lote("Opaline 120gr", "Policromia")))
    r = gerar(novo, antes=antes, atual=atual)
    assert r["PapelDescricao"] == "Capa: CF 250g\r\nMiolo: AP 90g\r\nEncarte: Opaline 120gr\r\nImprimir em A4>"


def test_papel_volta_a_ser_unico_tira_as_linhas_e_mantem_anotacoes():
    atual = ATUAIS[2]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    for c in novo["componentes"]:
        for l in c["lotes"]:
            l.update(papel_link="ap 90gr", papel_desc="")
    r = gerar(novo, antes=antes, atual=atual)
    assert (r["PapelLink"], r["PapelDescricao"]) == ("ap 90gr", "Imprimir em A4>")


def test_cor_so_em_texto_livre_mantem_diversas():
    """Capa com a cor só em anotação: a Web não sabe a cor dela; não pode afirmar cor única."""
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 75g",
             "Cores": "Diversas", "CoresDescricao": "1º, 3º e 4º capas em Policromia\r\nMiolo: 9 págs em Policromia, restante em PB."}
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    for l in _miolo(novo)["lotes"]:
        l.update(cores_link="Pantone", cores_desc="", impressao="2/0")
    r = gerar(novo, antes=antes, atual=atual)
    assert r["Cores"] == "Diversas"
    assert r["CoresDescricao"] == "1º, 3º e 4º capas em Policromia\r\nMiolo: Pantone"


def test_papel_so_no_texto_salvar_sem_mudar_mantem_diversos():
    """Papel que só existe no texto do Access (componentes sem papel): nada some ao salvar."""
    atual = {"PapelLink": "Diversos", "PapelDescricao": None, "Cores": "Policromia", "CoresDescricao": None}
    aberta = spec(comp("Arquivo", None, lote(cores="Policromia", imp="4/0")))
    r = gerar(copy.deepcopy(aberta), antes=aberta, atual=atual)
    assert r == atual


def test_cores_so_no_texto_salvar_sem_mudar_mantem_diversas():
    atual = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g \r\nMiolo: Ap 90g",
             "Cores": "Diversas", "CoresDescricao": "Capa e 2 pgs do miolo Policromia,\r\nrestante PB"}
    aberta = spec(comp("Capa", "CAPA", lote(papel="Couché Fosco 250gr")), comp("Miolo", "MIOLO", lote(papel="ap 90gr")))
    r = gerar(copy.deepcopy(aberta), antes=aberta, atual=atual)
    assert r == atual


def test_resultado_e_estavel_ao_salvar_de_novo():
    atual = ATUAIS[0]
    antes = do_access(atual)
    novo = copy.deepcopy(antes)
    _miolo(novo)["lotes"].append(lote("Opaline 120gr", "Pantone", "2/0"))
    r1 = gerar(novo, antes=antes, atual=atual)
    gravado = {**atual, **r1}
    assert gerar(copy.deepcopy(novo), antes=novo, atual=gravado) == {k: gravado[k] for k in r1}


def test_texto_gerado_relido_volta_aos_mesmos_componentes():
    novo = spec(
        comp("Capa", "CAPA", lote("Couché Fosco 250gr", "Policromia", "4/0")),
        comp("Miolo", "MIOLO", lote("ap 75gr AA", "Preto", "1/1"), lote("Couché Fosco 115gr B", "Policromia", "4/4")),
    )
    r = gerar(novo)
    relido = techspec_from_legacy(r, catalogs=CAT).techspec
    miolo = _miolo(relido)
    # A impressão não vai ao Access: relido, volta papel e cor de cada variação.
    assert [(l["papel_link"], l["cores_link"]) for l in miolo["lotes"]] == [
        ("ap 75gr AA", "Preto"), ("Couché Fosco 115gr B", "Policromia"),
    ]


def test_sem_componentes_nao_mexe():
    assert set(gerar(spec()).values()) == {None}


# ---------------------------------------------------------------------------
# Leitura das variações
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("texto,esperado", [
    ("AP 120g + 1 folha CF 170g", ["AP 120g", "1 folha CF 170g"]),
    ("PB+ 1 cor especial F/V", ["PB", "1 cor especial F/V"]),
    ("CF 250g; AP 90g", ["CF 250g", "AP 90g"]),
    ("Policromia 4+4", ["Policromia 4+4"]),
    ("", []),
])
def test_split_component_values(texto, esperado):
    assert split_component_values(texto) == esperado


# ---------------------------------------------------------------------------
# Gravação (os_routes)
# ---------------------------------------------------------------------------

def _payload(**kw):
    base = dict(PapelLink="Couché Fosco 250gr", PapelDescricao=None, Cores="Policromia", CoresDescricao=None)
    base.update(kw)
    base.setdefault("TechSpecOriginal", None)
    techspec = SimpleNamespace(componentes=[1])
    return SimpleNamespace(TechSpec=techspec, **base)


def test_rota_os_nova_gera_a_partir_da_tela():
    from routers import os_routes

    data = _payload()
    ret = {"PapelLink": "Diversos", "PapelDescricao": "Capa: X\r\nMiolo: Y", "Cores": None, "CoresDescricao": None}
    with patch("services.os_legacy_descricoes.build_legacy_descricoes", return_value=ret) as build,          patch("services.os_legacy_parse.load_legacy_catalogs", return_value=CAT):
        os_routes._apply_legacy_descricoes(data, None, None, None)
    assert (data.PapelLink, data.PapelDescricao, data.Cores) == ("Diversos", "Capa: X\r\nMiolo: Y", "Policromia")
    assert build.call_args.kwargs["antes"] is None
    assert build.call_args.kwargs["atual"]["PapelLink"] == "Couché Fosco 250gr"


def test_rota_edicao_compara_com_a_especificacao_de_abertura():
    """Payload real: o editor manda como abriu a OS; só o Miolo mudou."""
    from routers import os_routes

    atual = {"PapelLink": "Diversos", "PapelDescricao": "1ª e 4ª capa: CF 250g\r\nMiolo: AP 75g\r\nImprimir em A4>",
             "Cores": "Policromia", "CoresDescricao": None, "FrenteVerso": True}
    aberta = spec(
        comp("Capa", "CAPA", lote(papel="Couché Fosco 250gr", cores="Policromia", imp="4/0")),
        comp("Miolo", "MIOLO", lote(papel="ap 75gr", cores="Policromia", imp="4/4")),
    )
    nova = copy.deepcopy(aberta)
    nova["componentes"][1]["lotes"][0]["papel_link"] = "ap 90gr"
    data = os_routes.SaveOSRequest.model_validate({
        "PapelLink": "Diversos", "PapelDescricao": None, "Cores": "Policromia", "CoresDescricao": None,
        "TechSpec": nova, "TechSpecOriginal": aberta,
    })
    with patch("services.os_legacy_parse.load_legacy_catalogs", return_value=CAT):
        os_routes._apply_legacy_descricoes(data, atual, 10, 2026)
    assert data.PapelLink == "Diversos"
    assert data.PapelDescricao == "1ª e 4ª capa: CF 250g\r\nMiolo: ap 90gr\r\nImprimir em A4>"
    assert (data.Cores, data.CoresDescricao) == ("Policromia", None)


def test_rota_edicao_sem_especificacao_de_abertura_nao_mexe():
    """Cliente antigo (sem TechSpecOriginal): mantém o comportamento anterior."""
    from routers import os_routes

    data = _payload()
    with patch("services.os_legacy_descricoes.build_legacy_descricoes") as build:
        os_routes._apply_legacy_descricoes(data, {"PapelLink": "Diversos"}, 10, 2026)
    build.assert_not_called()
    assert (data.PapelLink, data.PapelDescricao) == ("Couché Fosco 250gr", None)


def test_rota_falha_nao_bloqueia_o_save():
    from routers import os_routes

    data = _payload()
    with patch("services.os_legacy_descricoes.build_legacy_descricoes", side_effect=RuntimeError("x")), \
         patch("services.os_legacy_parse.load_legacy_catalogs", return_value=CAT):
        os_routes._apply_legacy_descricoes(data, None, None, None)
    assert (data.PapelLink, data.PapelDescricao) == ("Couché Fosco 250gr", None)


def test_flag_desligada_nao_aplica():
    from routers import os_routes

    data = _payload()
    with patch.object(os_routes, "_apply_legacy_descricoes") as aplicar, \
         patch("config_manager.config_manager.is_legacy_format_v2", return_value=False), \
         patch("config_manager.config_manager.is_legacy_descricoes", return_value=False), \
         patch("services.os_legacy_format.legacy_detalhes_updates", return_value={}):
        data.DescAcabamento = data.FrenteVerso = data.Observ = None
        os_routes._apply_legacy_detalhes(data, None)
    aplicar.assert_not_called()


def test_flag_ligada_aplica_e_v2_tem_prioridade():
    from routers import os_routes

    for v2, esperado in ((False, 1), (True, 0)):
        data = _payload()
        data.DescAcabamento = data.FrenteVerso = data.Observ = None
        with patch.object(os_routes, "_apply_legacy_descricoes") as aplicar, \
             patch("config_manager.config_manager.is_legacy_format_v2", return_value=v2), \
             patch("config_manager.config_manager.is_legacy_descricoes", return_value=True), \
             patch("services.os_legacy_format.legacy_detalhes_updates", return_value={}), \
             patch("services.os_legacy_parse.load_legacy_catalogs", return_value=CAT):
            os_routes._apply_legacy_detalhes(data, None, 10, 2026)
        assert aplicar.call_count == esperado
