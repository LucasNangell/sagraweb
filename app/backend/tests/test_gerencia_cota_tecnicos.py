"""Lookups de acabamento, JSON de componentes e CalcPgs do Arquivo."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from os_calc_fields import (
    _lote_cota_pages,
    classificar_cor_cota,
    classify_cores_kind,
    compute_detalhes_calc_fields,
    is_deputado_os_quota_rule,
    printed_pages_for_cota,
)
from routers.auxiliar_routes import get_acabamentos
from routers.os_routes import (
    TechSpecAcabamentoPayload,
    TechSpecComponentePayload,
    TechSpecLotePayload,
    TechSpecPayload,
)
from schemas.auxiliar import AcabamentoCatalogRow
from services.os_componentes_service import sync_componentes_from_techspec


class _FakeResponse:
    def __init__(self) -> None:
        self.headers: dict[str, str] = {}


class TestAuxAcabamentos:
    @patch("services.system_catalog_service.ensure_system_catalog_schema")
    @patch("services.system_catalog_service.db")
    def test_lista_ativos_com_variacoes(self, mock_db, _schema):
        mock_db.execute_query.side_effect = [
            [{"ID": 1, "Rotulo": "Laminação", "Ordem": 10}, {"ID": 2, "Rotulo": "Grampo", "Ordem": 20}],
            [{"ID": 11, "Rotulo": "Fosca", "Ordem": 1}, {"ID": 12, "Rotulo": "Brilho", "Ordem": 2}],
            [],
        ]
        response = _FakeResponse()
        rows = get_acabamentos(response)  # type: ignore[arg-type]
        assert response.headers.get("Cache-Control") == "private, max-age=60"
        assert rows[0] == AcabamentoCatalogRow.model_validate(
            {
                "id": 1,
                "label": "Laminação",
                "variacoes": [
                    {"id": 11, "label": "Fosca"},
                    {"id": 12, "label": "Brilho"},
                ],
            }
        )
        assert rows[1].label == "Grampo"
        assert rows[1].variacoes == []


class TestSyncAcabamentosJson:
    def test_persiste_acabamentos_no_techspec_json(self):
        cursor = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
        cursor.fetchall.return_value = []
        cursor.fetchone.return_value = None
        cursor.lastrowid = 7
        techspec = TechSpecPayload(
            componentes=[
                TechSpecComponentePayload(
                    nome="Arquivo",
                    lotes=[
                        TechSpecLotePayload(
                            id="l1",
                            paginas=8,
                            maquina_link="Digital",
                            papel_link="Sulfite",
                            cores_link="P/B",
                        )
                    ],
                    acabamentos=[
                        TechSpecAcabamentoPayload(
                            catalog_id=1,
                            label="Laminação",
                            variacao_id=11,
                            variacao_label="Fosca",
                            obs="só na capa",
                        )
                    ],
                )
            ]
        )
        sync_componentes_from_techspec(
            cursor, nro=10, ano=2026, techspec=techspec, ponto="123"
        )
        insert_calls = [
            c
            for c in cursor.execute.call_args_list
            if "INSERT INTO tab_os_componentes" in str(c[0][0])
        ]
        assert insert_calls
        import json

        parsed = json.loads(insert_calls[0][0][1][6])
        assert parsed["acabamentos"][0]["label"] == "Laminação"
        assert parsed["acabamentos"][0]["variacao_label"] == "Fosca"
        assert parsed["acabamentos"][0]["obs"] == "só na capa"
        assert parsed["lotes"][0]["paginas"] == 8
        assert parsed["lotes"][0]["frente_verso"] is False
        assert parsed["lotes"][0]["acabamentos"] == []

    def test_persiste_acabamentos_gerais_no_json(self):
        cursor = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
        cursor.fetchall.return_value = []
        cursor.fetchone.return_value = None
        cursor.lastrowid = 8
        techspec = TechSpecPayload(
            acabamentosGerais=[TechSpecAcabamentoPayload(label="Verniz UV")],
            componentes=[
                TechSpecComponentePayload(
                    nome="Miolo",
                    tipo="MIOLO",
                    lotes=[TechSpecLotePayload(id="l1", paginas=16)],
                )
            ],
        )
        sync_componentes_from_techspec(
            cursor, nro=11, ano=2026, techspec=techspec, ponto="123"
        )
        insert_calls = [
            c
            for c in cursor.execute.call_args_list
            if "INSERT INTO tab_os_componentes" in str(c[0][0])
        ]
        import json

        parsed = json.loads(insert_calls[0][0][1][6])
        assert parsed["acabamentos_gerais"][0]["label"] == "Verniz UV"


class TestCalcFieldsGenerico:
    def test_generico_preenche_slot_miolo(self):
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1, "altura_mm": 210, "largura_mm": 297},
            techspec={
                "version": 1,
                "componentes": [
                    {
                        "nome": "Arquivo",
                        "lotes": [
                            {"paginas": 12, "cores_link": "4x4"},
                        ],
                    }
                ],
            },
        )
        # CalcPgs = páginas (o Access multiplica páginas × cores); fora da regra Deputado = 1 cor.
        assert fields["CalcPgs2"] == 12
        assert fields["CalcQtdCores2"] == 1
        assert fields["CalcCor2"] == "4x4"
        assert fields["CoeficienteA4"] == 1.0
        assert fields["CalcPgs1"] is None
        assert fields["CalcPgs3"] is None


class TestImpressaoNm:
    def test_classify_1_1_is_pb(self):
        assert classify_cores_kind("1/1") == "PB"
        assert classify_cores_kind("1/0") == "PB"
        assert classify_cores_kind("4/0") == "COLOR"
        assert classify_cores_kind("2/3") is None

    def test_printed_pages_halves_verso_zero(self):
        assert printed_pages_for_cota(4, impressao="4/0") == 2
        assert printed_pages_for_cota(4, impressao="4/4") == 4
        assert printed_pages_for_cota(4, cores_link="4x0") == 2
        assert printed_pages_for_cota(4, verso_em_branco=True) == 2

    def test_capa_4x0_counts_half_pages_in_techspec(self):
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1, "altura_mm": 210, "largura_mm": 297},
            techspec={
                "version": 1,
                "componentes": [
                    {
                        "nome": "Capa",
                        "tipo": "CAPA",
                        "lotes": [
                            {"paginas": 4, "cores_link": "4x4", "impressao": "4/0"},
                        ],
                    }
                ],
            },
            categoria="Deputado",
            nro=1990,
        )
        assert fields["CalcPgs1"] == 2
        assert fields["CalcQtdCores1"] == 4
        assert fields["CalcCor1"] == "4x4"

    def test_parse_cores_descricao_com_quebra_de_linha(self):
        fields = compute_detalhes_calc_fields(
            calculos={
                "coef_a4": 1,
                "altura_mm": 210,
                "largura_mm": 297,
                "capa_color": 4,
                "miolo_pb": 12,
            },
            cores_descricao="Capa: 4x4\nMiolo: 1x1",
        )
        assert fields["CalcCor1"] == "4x4"
        assert fields["CalcCor2"] == "1x1"


def _spec(*componentes):
    return {"version": 1, "componentes": list(componentes)}


def _comp(tipo, *lotes):
    return {"nome": tipo.title(), "tipo": tipo, "lotes": list(lotes)}


def _soma_access(fields):
    """Σ(CalcQtdCores × CalcPgs) como o CalcularCotaTiragem do Access."""
    soma = 0
    for i in (1, 2, 3):
        pgs, cores = fields.get(f"CalcPgs{i}"), fields.get(f"CalcQtdCores{i}")
        if pgs and cores:
            soma += pgs * cores
    return soma


class TestCalcFieldsComoAccess:
    def test_os_1990_deputado_capa_color_miolo_pb(self):
        # OS 1990/2026 em PROD: (2×4 + 322×1) / 1,3.
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1.3},
            techspec=_spec(
                _comp("CAPA", {"paginas": 4, "cores_link": "4x0"}),
                _comp("MIOLO", {"paginas": 322, "cores_link": "1x1"}),
            ),
            categoria="Deputado",
            nro=1990,
        )
        assert (fields["CalcPgs1"], fields["CalcQtdCores1"]) == (2, 4)
        assert (fields["CalcPgs2"], fields["CalcQtdCores2"]) == (322, 1)
        assert fields["CalcPgs3"] is None
        assert fields["CoeficienteA4"] == 1.3
        assert _soma_access(fields) == 330

    def test_policromia_fora_da_regra_deputado_conta_uma_cor(self):
        for categoria, nro in (("Órgão", 1990), ("Mesa", 1990), ("Comissão", 1990),
                               ("Deputado", 5000), ("Deputado", 6312)):
            fields = compute_detalhes_calc_fields(
                calculos={"coef_a4": 1},
                techspec=_spec(_comp("MIOLO", {"paginas": 10, "cores_link": "4x4"})),
                categoria=categoria,
                nro=nro,
            )
            assert (fields["CalcPgs2"], fields["CalcQtdCores2"]) == (10, 1), categoria

    def test_componente_misto_deputado_vira_layout_por_tipo(self):
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1},
            techspec=_spec(
                _comp("CAPA", {"paginas": 4, "cores_link": "4x4"}),
                _comp(
                    "MIOLO",
                    {"paginas": 8, "cores_link": "4x4"},
                    {"paginas": 20, "cores_link": "1x1"},
                ),
            ),
            categoria="deputado",
            nro=100,
        )
        assert (fields["CalcPgs1"], fields["CalcQtdCores1"], fields["CalcCor1"]) == (
            12, 4, "Policromia",
        )
        assert (fields["CalcPgs2"], fields["CalcQtdCores2"], fields["CalcCor2"]) == (20, 1, "P/B")
        assert fields["CalcPgs3"] is None
        assert _soma_access(fields) == 12 * 4 + 20

    def test_paginas_sem_tipo_seguem_cores_da_os(self):
        sem_tipo = _spec(_comp("MIOLO", {"paginas": 6}))
        padrao = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1}, techspec=sem_tipo, categoria="Deputado", nro=10,
        )
        assert (padrao["CalcPgs2"], padrao["CalcQtdCores2"]) == (6, 4)
        pb = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1}, techspec=sem_tipo, categoria="Deputado", nro=10,
            cores="1x1",
        )
        assert (pb["CalcPgs2"], pb["CalcQtdCores2"]) == (6, 1)
        fora = compute_detalhes_calc_fields(calculos={"coef_a4": 1}, techspec=sem_tipo)
        assert (fora["CalcPgs2"], fora["CalcQtdCores2"]) == (6, 1)

    def test_coef_arredonda_uma_casa_como_o_front(self):
        assert compute_detalhes_calc_fields(calculos={"coef_a4": 1.25})["CoeficienteA4"] == 1.3
        assert compute_detalhes_calc_fields(calculos={"coef_a4": "1,34"})["CoeficienteA4"] == 1.3
        # Sem coef informado: dimensões com sangria (A4 -> 62370 / (220 × 307) = 0,92).
        por_medida = compute_detalhes_calc_fields(calculos={"altura_mm": 297, "largura_mm": 210})
        assert por_medida["CoeficienteA4"] == 0.9
        assert compute_detalhes_calc_fields(calculos=None)["CoeficienteA4"] is None

    def test_linha_removida_na_web_e_zerada(self):
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1},
            techspec=_spec(_comp("MIOLO", {"paginas": 10, "cores_link": "1x1"})),
            anterior={"CalcPgs1": 4, "CalcQtdCores1": 4, "CalcPgs2": 8, "CalcQtdCores2": 1,
                      "CalcPgs3": None, "CalcQtdCores3": None},
        )
        assert (fields["CalcPgs1"], fields["CalcQtdCores1"]) == (0, 0)
        assert (fields["CalcPgs2"], fields["CalcQtdCores2"]) == (10, 1)
        assert fields["CalcPgs3"] is None and fields["CalcQtdCores3"] is None
        assert fields["CalcCor1"] is None  # texto não é apagado

    def test_sem_paginas_na_web_preserva_linhas_do_access(self):
        fields = compute_detalhes_calc_fields(
            calculos={"coef_a4": 1},
            anterior={"CalcPgs1": 4, "CalcQtdCores1": 4},
        )
        for i in (1, 2, 3):
            assert fields[f"CalcPgs{i}"] is None
            assert fields[f"CalcQtdCores{i}"] is None


CASOS_COTA = json.loads((
    Path(__file__).resolve().parents[3]
    / "apps/web/src/features/gerencia/__fixtures__/cota-cores-casos.json"
).read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS_COTA["classes"], ids=lambda c: str(c["texto"]))
def test_classificacao_cor_cota_compartilhada(caso):
    assert classificar_cor_cota(caso["texto"]) == caso["classe"]


@pytest.mark.parametrize("caso", CASOS_COTA["lotes"])
def test_lotes_cota_compartilhados(caso):
    assert _lote_cota_pages(
        caso["lote"], verso_em_branco=caso["verso_em_branco"],
    ) == caso["esperado"]


@pytest.mark.parametrize("caso", CASOS_COTA["cotas"], ids=lambda c: c["nome"])
@pytest.mark.parametrize("usar_modelo", [False, True], ids=["dict", "payload-save"])
def test_cota_igual_soma_access_compartilhada(caso, usar_modelo):
    techspec = _spec(*caso["componentes"])
    if usar_modelo:
        techspec = TechSpecPayload.model_validate(techspec)
    fields = compute_detalhes_calc_fields(
        calculos={"coef_a4": 1.3},
        techspec=techspec,
        categoria=caso["categoria"], nro=caso["nro"],
        cores=caso.get("cores"), cores_descricao=caso.get("cores_descricao"),
    )
    assert _soma_access(fields) == caso["soma_access"]
    assert fields["CoeficienteA4"] == 1.3
    if "rotulo" in caso:
        assert fields["CalcCor1"] == caso["rotulo"]
    for i in (1, 2, 3):
        assert len(fields[f"CalcCor{i}"] or "") <= 10
        assert fields[f"CalcQtdCores{i}"] in (None, 1, 4)


@pytest.mark.parametrize("categoria,nro,esperado", [
    (" DÉPUTADO ", 4999, True), ("Deputado", 0, False),
    ("Deputado", 5000, False), ("Deputado", None, False),
    ("Mesa", 100, False), ("Órgão", 100, False), (None, 100, False),
])
def test_limites_regra_categoria(categoria, nro, esperado):
    assert is_deputado_os_quota_rule(categoria, nro) is esperado


@pytest.mark.parametrize("cores,rotulo", [
    ("Pantone 485", "Cor"), ("Colorido", "Cor"), ("Policromia", "Policromia"),
])
def test_rotulo_misto_sem_techspec_nao_confunde_tinta_especial_com_policromia(cores, rotulo):
    fields = compute_detalhes_calc_fields(
        calculos={"miolo_color": 8, "miolo_pb": 6},
        cores=cores, categoria="Deputado", nro=100,
    )
    assert fields["CalcCor1"] == rotulo
    assert _soma_access(fields) == 38
