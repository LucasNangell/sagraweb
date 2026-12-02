"""Leitor dos memos do Access (PapelDescricao / CoresDescricao / DescAcabamento) → TechSpec."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.os_legacy_parse import (
    DEFAULT_CATALOGS,
    normalize_crlf,
    papel_key,
    parse_cores_value,
    parse_desc_acabamento,
    parse_papel_value,
    split_labeled_lines,
    techspec_from_legacy,
)

CORPUS = Path(__file__).parent / "fixtures" / "legado_detalhes_corpus.json"


def _corpus():
    return json.loads(CORPUS.read_text(encoding="utf-8"))["registros"]


class TestNormalizacao:
    def test_crlf_e_bordas(self):
        assert normalize_crlf("a\nb\r\nc\rd  \n\n") == "a\r\nb\r\nc\r\nd"
        assert normalize_crlf(None) == ""

    def test_papel_key_unifica_abreviacoes(self):
        assert papel_key("CF 250g") == papel_key("Couché Fosco 250gr")
        assert papel_key("AP90g") == papel_key("ap 90gr")
        assert papel_key("Couché Br 115gr") == papel_key("Couché Brilho 115 g")


class TestRotulos:
    @pytest.mark.parametrize(
        "linha,label,valor",
        [
            ("Capa: CF 250g", "Capa", "CF 250g"),
            ("Capa CF 250g", "Capa", "CF 250g"),
            ("Capa - CF 250g", "Capa", "CF 250g"),
            ("Miolo em PB", "Miolo", "PB"),
            ("Capas: Policromia", "Capa", "Policromia"),
            ("1ª e 4ª capas em Policromia", "Capa", "Policromia"),
            ("1a. e 4a. Capas em Policromia", "Capa", "Policromia"),
            ("Policromia (capa)", "Capa", "Policromia"),
            ("- Encarte: AP 75g", "Encarte", "AP 75g"),
        ],
    )
    def test_variantes_do_access(self, linha, label, valor):
        labeled, rest = split_labeled_lines(linha)
        assert rest == []
        assert labeled[0].label == label
        assert labeled[0].value == valor

    @pytest.mark.parametrize(
        "linha",
        ["Capa dura com douração", "Capa Frontal Policromia", "Capa e Contracapa: Papel pardo", "Imprimir em A4>"],
    )
    def test_linhas_que_nao_sao_componente(self, linha):
        labeled, rest = split_labeled_lines(linha)
        assert labeled == []
        assert rest == [linha]

    def test_nome_livre_conhecido(self):
        labeled, rest = split_labeled_lines("Guardas: CF 170g\r\nObs livre", known_labels=["Guardas"])
        assert [(l.label, l.value) for l in labeled] == [("Guardas", "CF 170g")]
        assert rest == ["Obs livre"]


class TestValores:
    def test_papel_catalogo_e_livre(self):
        assert parse_papel_value("CF 250g", DEFAULT_CATALOGS)["papel_link"] == "Couché Fosco 250gr"
        livre = parse_papel_value("Papel adesivo", DEFAULT_CATALOGS)
        assert livre == {"papel_link": "", "papel_desc": "Papel adesivo"}
        assert parse_papel_value("Diversos", DEFAULT_CATALOGS) == {"papel_link": "", "papel_desc": ""}

    @pytest.mark.parametrize(
        "texto,link,imp,fv",
        [
            ("Policromia 4/0", "Policromia", "4/0", False),
            ("Policromia/0", "Policromia", "4/0", False),
            ("P/B", "Preto", "", None),
            ("PB F/V", "Preto", "", True),
            ("4x4", "Policromia", "4/4", True),
            ("Pantone", "Pantone", "", None),
        ],
    )
    def test_cores(self, texto, link, imp, fv):
        out = parse_cores_value(texto, DEFAULT_CATALOGS)
        assert out["cores_link"] == link
        assert out["impressao"] == imp
        assert out["frente_verso"] is fv

    def test_cores_livre_fica_na_descricao(self):
        out = parse_cores_value("PB Frente + 1 página Cor", DEFAULT_CATALOGS)
        assert out["cores_link"] == ""
        assert out["cores_desc"] == "PB Frente + 1 página Cor"

    def test_diversas_nunca_vira_cor_de_lote(self):
        assert parse_cores_value("Diversas", DEFAULT_CATALOGS)["cores_link"] == ""


class TestAcabamentos:
    def test_lista_com_prefixo_de_componente(self):
        p = parse_desc_acabamento("- Refile\r\n- Capa: Laminação Brilho\r\n- Miolo: Grampo")
        assert p.gerais_raw == "- Refile"
        assert p.por_componente == {"Capa": ["Laminação Brilho"], "Miolo": ["Grampo"]}

    def test_blocos_antigos_da_web(self):
        p = parse_desc_acabamento("Capa:\n  Laminação Brilho\nMiolo:\n  Grampo canoa")
        assert p.por_componente == {"Capa": ["Laminação Brilho"], "Miolo": ["Grampo canoa"]}
        assert p.gerais_raw == ""

    def test_texto_livre_do_access_fica_geral(self):
        p = parse_desc_acabamento("- Laminação brilho na Capa\r\n- Lombada 33mm")
        assert p.por_componente == {}
        assert p.gerais_raw == "- Laminação brilho na Capa\r\n- Lombada 33mm"


class TestTechSpecFromLegacy:
    def test_capa_e_miolo(self):
        r = techspec_from_legacy(
            {
                "PapelLink": "Diversos",
                "PapelDescricao": "Capa CF 250g\r\nMiolo - AP 90g\r\nUsar aparas",
                "Cores": "Diversas",
                "CoresDescricao": "1ª e 4ª capas em Policromia\r\nMiolo em PB F/V",
                "DescAcabamento": "- Refile\r\n- Capa: Laminação Brilho",
                "Pags": 104,
                "FrenteVerso": True,
                "MaquinaLink": "PM52/Komori",
            }
        )
        comps = r.techspec["componentes"]
        assert [c["nome"] for c in comps] == ["Capa", "Miolo"]
        capa, miolo = comps
        assert capa["lotes"][0]["papel_link"] == "Couché Fosco 250gr"
        assert capa["lotes"][0]["cores_link"] == "Policromia"
        assert capa["lotes"][0]["frente_verso"] is False  # F/V da OS não vai para a capa
        assert capa["lotes"][0]["maquina_link"] == "PM52"
        assert miolo["lotes"][0]["papel_link"] == "ap 90gr"
        assert miolo["lotes"][0]["cores_link"] == "Preto"
        assert miolo["lotes"][0]["frente_verso"] is True
        assert miolo["lotes"][0]["maquina_link"] == "Komori"
        assert capa["acabamentos"] == [{"label": "Laminação Brilho"}]
        assert r.techspec["acabamentosGerais"] == [{"label": "- Refile"}]
        assert r.obs_papel == ["Usar aparas"]

    def test_os_simples_vira_componente_generico(self):
        r = techspec_from_legacy({"PapelLink": "ap 240gr", "Cores": "Preto", "Pags": 2})
        (comp,) = r.techspec["componentes"]
        assert comp["nome"] == "Arquivo"
        assert comp["lotes"][0]["papel_link"] == "ap 240gr"
        assert comp["lotes"][0]["cores_link"] == "Preto"
        assert comp["lotes"][0]["paginas"] == 2

    def test_nunca_injeta_diversos_nos_lotes(self):
        for reg in _corpus():
            spec = techspec_from_legacy(reg).techspec
            for comp in spec["componentes"]:
                for lote in comp["lotes"]:
                    for campo in ("papel_link", "cores_link", "papel_desc", "cores_desc"):
                        assert lote[campo].strip().lower() not in ("diversos", "diversas"), (reg, lote)

    def test_corpus_inteiro_sem_excecao(self):
        regs = _corpus()
        assert len(regs) > 1000
        for reg in regs:
            techspec_from_legacy(reg)
