"""Formatador legado: TechSpec da Web → campos de tabDetalhesServico no padrão do Access."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from os_calc_fields import compute_detalhes_calc_fields
from services.os_legacy_format import (
    build_legacy_detalhes,
    fit_legacy_link,
    legacy_detalhes_updates,
    normalize_line_endings,
)
from services.os_legacy_parse import DEFAULT_CATALOGS, normalize_crlf, techspec_from_legacy

CORPUS = Path(__file__).parent / "fixtures" / "legado_detalhes_corpus.json"
TECH = ("PapelLink", "PapelDescricao", "Cores", "CoresDescricao", "DescAcabamento")


def lote(**kw):
    base = dict(
        id="l", paginas=0, maquina_link="", papel_link="", cores_link="", papel_desc="",
        cores_desc="", impressao="", frente_verso=False, acabamentos=[],
    )
    base.update(kw)
    return base


def capa_miolo(capa_acab=None, gerais=None, miolo_papel="ap 90gr"):
    return {
        "componentes": [
            {
                "nome": "Capa", "tipo": "CAPA",
                "lotes": [lote(paginas=4, papel_link="Couché Fosco 250gr", cores_link="Policromia",
                               impressao="4/0", acabamentos=capa_acab or [])],
            },
            {
                "nome": "Miolo", "tipo": "MIOLO",
                "lotes": [lote(paginas=100, papel_link=miolo_papel, cores_link="Preto", impressao="1/1",
                               frente_verso=True)],
            },
        ],
        "acabamentosGerais": gerais or [],
    }


def _corpus():
    return json.loads(CORPUS.read_text(encoding="utf-8"))["registros"]


class TestOsNascidaNaWeb:
    def test_capa_e_miolo_no_padrao_do_access(self):
        spec = capa_miolo(
            capa_acab=[{"catalog_id": 5, "label": "Laminação", "variacao_id": 9, "variacao_label": "Laminação Brilho"}],
            gerais=[{"catalog_id": 1, "label": "Refile"}],
        )
        out = build_legacy_detalhes(spec)
        assert out == {
            "PapelLink": "Diversos",
            "PapelDescricao": "Capa: Couché Fosco 250gr\r\nMiolo: ap 90gr",
            "Cores": "Diversas",
            "CoresDescricao": "Capa: Policromia 4/0\r\nMiolo: Preto 1/1",
            "DescAcabamento": "- Capa: Laminação Brilho\r\n- Refile",
            "FrenteVerso": True,
        }

    def test_uniforme_nao_gera_descricao(self):
        spec = {
            "componentes": [{"nome": "Arquivo", "lotes": [
                lote(papel_link="Couché Fosco 250gr", cores_link="Policromia", impressao="4/4")]}],
            "acabamentosGerais": [{"catalog_id": 1, "label": "Refile"}],
        }
        out = build_legacy_detalhes(spec)
        assert out["PapelLink"] == "Couché Fosco 250gr"
        assert out["PapelDescricao"] == ""
        assert out["Cores"] == "Policromia"
        assert out["CoresDescricao"] == ""
        assert out["DescAcabamento"] == "- Refile"
        assert out["FrenteVerso"] is True

    def test_um_componente_sem_prefixo_nos_acabamentos(self):
        spec = {"componentes": [{"nome": "Miolo", "tipo": "MIOLO", "lotes": [lote(papel_link="ap 90gr")],
                                 "acabamentos": [{"catalog_id": 3, "label": "Grampo"}]}],
                "acabamentosGerais": []}
        assert build_legacy_detalhes(spec)["DescAcabamento"] == "- Grampo"

    def test_gerais_nao_se_repetem_por_componente(self):
        refile = {"catalog_id": 1, "label": "Refile"}
        spec = capa_miolo(capa_acab=[refile], gerais=[refile])
        assert build_legacy_detalhes(spec)["DescAcabamento"] == "- Refile"

    def test_texto_livre_geral_fica_literal(self):
        spec = capa_miolo(gerais=[{"label": "Dobra manual"}, {"catalog_id": 1, "label": "Refile"}])
        assert build_legacy_detalhes(spec)["DescAcabamento"] == "- Refile\r\nDobra manual"

    def test_papel_livre_longo_vira_diversos(self):
        nome = "Supremo Alta Alvura 250g fornecido"
        spec = {"componentes": [{"nome": "Arquivo", "lotes": [lote(papel_desc=nome)]}], "acabamentosGerais": []}
        out = build_legacy_detalhes(spec)
        assert out["PapelLink"] == "Diversos"
        assert out["PapelDescricao"] == nome

    def test_papel_livre_curto_vai_direto(self):
        spec = {"componentes": [{"nome": "Arquivo", "lotes": [lote(papel_desc="Papel adesivo")]}], "acabamentosGerais": []}
        assert build_legacy_detalhes(spec)["PapelLink"] == "Papel adesivo"

    def test_diversas_herdado_no_lote_e_ignorado(self):
        spec = capa_miolo()
        for comp in spec["componentes"]:
            comp["lotes"][0]["cores_link"] = "Diversas"
        out = build_legacy_detalhes(spec)
        assert out["CoresDescricao"] == "Capa: Policromia 4/0\r\nMiolo: Preto 1/1"

    def test_sem_informacao_preserva(self):
        spec = {"componentes": [{"nome": "Arquivo", "lotes": [lote()]}], "acabamentosGerais": []}
        out = build_legacy_detalhes(spec)
        assert out["PapelLink"] is None and out["Cores"] is None

    def test_limites_do_mdb(self):
        out = build_legacy_detalhes(capa_miolo(miolo_papel="Couché Fosco 250gr"))
        assert len(out["PapelLink"]) <= 20 and len(out["Cores"]) <= 16


class TestEstabilidadeComAccess:
    ATUAL = {
        "PapelLink": "Diversos",
        "PapelDescricao": "Capa CF 250g\r\nMiolo AP 90g\r\nUsar aparas",
        "Cores": "Diversas",
        "CoresDescricao": "Capa Policromia\r\nMiolo PB",
        "DescAcabamento": "- Refile\r\n- Laminação brilho na capa",
    }

    def test_salvar_sem_mudar_mantem_texto_do_access(self):
        spec = techspec_from_legacy(self.ATUAL).techspec
        out = build_legacy_detalhes(spec, entrada=dict(self.ATUAL), atual=dict(self.ATUAL))
        for campo in TECH:
            assert out[campo] == self.ATUAL[campo]

    def test_spec_da_web_equivalente_mantem_texto(self):
        spec = capa_miolo(gerais=[{"label": "- Refile\r\n- Laminação brilho na capa"}])
        out = build_legacy_detalhes(spec, entrada={}, atual=dict(self.ATUAL))
        assert out["PapelDescricao"] == self.ATUAL["PapelDescricao"]
        assert out["CoresDescricao"] == self.ATUAL["CoresDescricao"]
        assert out["DescAcabamento"] == self.ATUAL["DescAcabamento"]

    def test_mudou_so_o_miolo_reaproveita_linha_da_capa(self):
        spec = capa_miolo(miolo_papel="ap 120gr")
        out = build_legacy_detalhes(spec, entrada=dict(self.ATUAL), atual=dict(self.ATUAL))
        assert out["PapelDescricao"] == "Capa CF 250g\r\nMiolo: ap 120gr\r\nUsar aparas"

    def test_acabamento_corrompido_nao_duplica(self):
        # Caso real (OS 1882/2026): memo geral repetido dentro de cada bloco, com LF solto.
        entrada = {
            "DescAcabamento": "Capa:\n  Laminação Brilho na capa\r\nLombada de 33mm\r\nRefile\n  Laminação Brilho"
            "\nMiolo:\n  Laminação Brilho na capa\r\nLombada de 33mm\r\nRefile"
        }
        spec = capa_miolo(
            capa_acab=[{"catalog_id": 5, "label": "Laminação Brilho"}],
            gerais=[{"label": "- Laminação Brilho na capa\r\n- Lombada de 33mm\r\n- Refile"}],
        )
        out = build_legacy_detalhes(spec, entrada=entrada)
        assert out["DescAcabamento"] == (
            "- Capa: Laminação Brilho\r\n- Laminação Brilho na capa\r\n- Lombada de 33mm\r\n- Refile"
        )

    def test_descricao_do_acabamento_segue_o_nome(self):
        spec = capa_miolo(capa_acab=[
            {"catalog_id": 7, "label": "Orelhas", "obs": "30mm"},
            {"catalog_id": 5, "label": "Laminação", "variacao_id": 51, "variacao_label": "Fosca", "obs": "Frente"},
        ])
        out = build_legacy_detalhes(spec, entrada={})
        assert out["DescAcabamento"] == "- Capa: Orelhas 30mm\r\n- Capa: Laminação Fosca Frente"

    def test_descricao_antiga_entre_parenteses_nao_e_reescrita(self):
        # Texto gravado no formato antigo "Nome (obs)" é o mesmo item: o Access fica como está.
        spec = capa_miolo(capa_acab=[{"catalog_id": 3, "label": "Lombada", "obs": "12 mm"}])
        atual = {"DescAcabamento": "- Capa: Lombada (12 mm)"}
        out = build_legacy_detalhes(spec, entrada=dict(atual), atual=dict(atual))
        assert out["DescAcabamento"] == "- Capa: Lombada (12 mm)"

    def test_linha_livre_digitada_na_tela_e_preservada(self):
        spec = capa_miolo(gerais=[{"catalog_id": 1, "label": "Refile"}])
        out = build_legacy_detalhes(spec, entrada={"DescAcabamento": "- Refile\nEntregar em caixas"})
        assert out["DescAcabamento"] == "- Refile\r\nEntregar em caixas"


class TestCorpusAccess:
    def test_round_trip_nao_altera_o_access(self):
        """Abrir na Web e salvar sem mudar nada não reescreve nenhum campo do Access."""
        for reg in _corpus():
            spec = techspec_from_legacy(reg, catalogs=DEFAULT_CATALOGS).techspec
            out = build_legacy_detalhes(spec, entrada=dict(reg), atual=dict(reg), catalogs=DEFAULT_CATALOGS)
            for campo in TECH:
                if out[campo] is None:
                    continue
                esperado = normalize_crlf(reg.get(campo)) if "Desc" in campo else str(reg.get(campo) or "").strip()
                assert out[campo] == esperado, (campo, reg)

    def test_idempotente(self):
        for reg in _corpus():
            spec = techspec_from_legacy(reg).techspec
            out1 = build_legacy_detalhes(spec)
            reg2 = dict(reg)
            reg2.update({k: v for k, v in out1.items() if v is not None})
            out2 = build_legacy_detalhes(techspec_from_legacy(reg2).techspec)
            assert out1 == out2, reg

    def test_saida_sempre_crlf_e_dentro_dos_limites(self):
        for reg in _corpus():
            out = build_legacy_detalhes(techspec_from_legacy(reg).techspec)
            for campo in ("PapelDescricao", "CoresDescricao", "DescAcabamento"):
                v = out[campo] or ""
                assert "\n" not in v.replace("\r\n", ""), (campo, v)
            if out["PapelLink"]:
                assert len(out["PapelLink"]) <= 20
            if out["Cores"]:
                assert len(out["Cores"]) <= 16


class TestUpdatesESaveOs:
    def test_flag_desligada_so_normaliza_quebras(self):
        up = legacy_detalhes_updates(
            capa_miolo(), entrada={"DescAcabamento": "a\nb", "PapelLink": "x"}, atual=None, enabled=False
        )
        assert up == {"DescAcabamento": "a\r\nb"}

    def test_flag_ligada_gera_campos(self):
        up = legacy_detalhes_updates(capa_miolo(), entrada={}, atual=None, enabled=True)
        assert up["PapelLink"] == "Diversos"
        assert up["CoresDescricao"].startswith("Capa: Policromia")

    def test_sem_componentes_nao_mexe(self):
        assert legacy_detalhes_updates(None, entrada={"PapelLink": "x"}, atual=None, enabled=True) == {}

    def test_normalize_line_endings(self):
        assert normalize_line_endings("a\nb\r\nc\r") == "a\r\nb\r\nc\r\n"
        assert normalize_line_endings(None) is None

    def test_fit_legacy_link(self):
        assert fit_legacy_link("Policromia", max_len=16, diversos="Diversas") == ("Policromia", None)
        assert fit_legacy_link("Pantone verde e dourado", max_len=16, diversos="Diversas") == (
            "Diversas", "Pantone verde e dourado")


class TestCalcCor:
    def test_calc_cor_usa_cor_do_componente_e_nao_diversas(self):
        spec = capa_miolo()
        for comp in spec["componentes"]:
            comp["lotes"][0]["cores_link"] = "Diversas"
        out = compute_detalhes_calc_fields(techspec=spec, cores="Diversas")
        assert out["CalcCor1"] == "Policromia"
        assert out["CalcCor2"] == "Preto"
