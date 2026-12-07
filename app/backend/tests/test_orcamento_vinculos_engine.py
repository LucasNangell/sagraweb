"""Cálculo do orçamento com vínculos de matéria-prima (papel e acabamento → insumo)."""
from __future__ import annotations

import copy

import pytest

from services import orcamento_admin_service as admin_svc
from services.orcamento_engine import calcular, resolver_papel
from services.orcamento_os_service import _componente_from_lote
from tests.test_orcamento_engine import BOPP, E1, P1, P26_DIGITAL, _catalog

BOPP_FOSCO = {
    "codigo": "b1",
    "categoria": "bopp",
    "especificacao": "Bobina BOPP fosco 650mm",
    "preco_unitario": 1700.0,
    "ativo": True,
}
E2 = {
    "codigo": "e2",
    "categoria": "espiral",
    "especificacao": "Espiral de 09 mm",
    "preco_unitario": 0.18,
    "ativo": True,
}
VERNIZ = {
    "codigo": "v1",
    "categoria": "verniz",
    "especificacao": "Verniz UV",
    "preco_unitario": 0.05,
    "ativo": True,
}

LAMINACAO = {"catalog_id": 5, "label": "Laminação"}
ESPIRAL = {"catalog_id": 7, "label": "Espiral"}


def _vinc(vid, catalog_id, insumo, regra, *, variacao_id=None, fator=1.0, tecnologia="qualquer"):
    return {
        "id": vid,
        "catalog_id": catalog_id,
        "variacao_id": variacao_id,
        "insumo_codigo": insumo["codigo"],
        "regra": regra,
        "fator": fator,
        "tecnologia": tecnologia,
        "ativo": True,
    }


def _cat(vinculos_acab=None, vinculos_papel=None, ativo=True):
    cat = _catalog([BOPP_FOSCO, E2, VERNIZ])
    cat["vinculos"] = {
        "ativo": ativo,
        "papel": vinculos_papel or {},
        "acabamento": vinculos_acab or [],
    }
    return cat


def _comp(**over):
    base = {
        "nome": "Folder",
        "tipo": "UNICO",
        "menor_mm": 210,
        "maior_mm": 297,
        "paginas": 4,
        "cor": True,
        "frente_verso": True,
        "papel_codigo": "p26",
        "laminacao": True,
        "acabamentos": [dict(LAMINACAO)],
    }
    base.update(over)
    return base


def _payload(*comps, tiragem=1000, tecnologia="auto"):
    return {"tiragem": tiragem, "tecnologia": tecnologia, "componentes": list(comps)}


def _row(result, tec="offset", idx=0):
    return result[tec]["componentes"][idx]


# ------------------------------------------------------------------ continuidade


@pytest.mark.parametrize("ativo", [True, False])
def test_sem_vinculos_o_resultado_e_identico_ao_antigo(ativo):
    payload = _payload(
        _comp(),
        _comp(nome="Miolo", tipo="MIOLO", paginas=32, cor=False, laminacao=False,
              espiral=True, acabamentos=[dict(ESPIRAL)], papel_codigo="p1"),
    )
    antigo = calcular(copy.deepcopy(payload), _catalog([BOPP_FOSCO, E2, VERNIZ]))
    novo = calcular(copy.deepcopy(payload), _cat(ativo=ativo))
    for tec in ("digital", "offset"):
        assert novo[tec]["total"] == antigo[tec]["total"]
        assert novo[tec]["material_detalhe"] == antigo[tec]["material_detalhe"]
    assert novo["alertas"] == antigo["alertas"]


def test_vinculo_desligado_ignora_vinculos_cadastrados():
    vinc = [_vinc(1, 5, BOPP_FOSCO, "laminacao_bopp")]
    antigo = calcular(_payload(_comp()), _catalog([BOPP_FOSCO, E2, VERNIZ]))
    desligado = calcular(_payload(_comp()), _cat(vinc, ativo=False))
    assert desligado["offset"]["total"] == antigo["offset"]["total"]


# ------------------------------------------------------------------ papel


def test_resolver_papel_prioriza_vinculo():
    insumos = [P26_DIGITAL, P1, BOPP]
    item, origem = resolver_papel("CF 300", insumos, {"cf 300": {"insumo_codigo": "p1"}})
    assert (item["codigo"], origem) == ("p1", "vinculo")
    item, origem = resolver_papel("  Cf   300 ", insumos, {"cf 300": {"insumo_codigo": "p1"}})
    assert origem == "vinculo"
    item, origem = resolver_papel("CF 300", insumos, {})
    assert (item["codigo"], origem) == ("p26", "aproximado")
    # Vínculo apontando para insumo que não é papel (ou inativo) cai na aproximação.
    item, origem = resolver_papel("CF 300", insumos, {"cf 300": {"insumo_codigo": "b0"}})
    assert (item["codigo"], origem) == ("p26", "aproximado")
    assert resolver_papel("Papel Marciano", insumos, {}) == (None, None)
    assert resolver_papel("", insumos, {}) == (None, None)


def test_mapeamento_da_os_usa_vinculo_de_papel():
    comp = _componente_from_lote(
        nome="Capa",
        tipo="CAPA",
        lote={"papel_link": "Couchê Fosco 300g", "formato": "A4", "paginas": 4},
        fallback={},
        acab={k: False for k in ("laminacao", "laminacao_fv", "espiral", "grampo", "cola", "capa_pvc")},
        insumos=[P26_DIGITAL, P1],
        vinculos_papel={"couche fosco 300g": {"insumo_codigo": "p1"}},
    )
    assert comp["papel_codigo"] == "p1"
    assert comp["papel_origem"] == "vinculo"
    assert comp["papel_nome_os"] == "Couchê Fosco 300g"


def test_motor_resolve_papel_sem_codigo_so_pelo_vinculo():
    comp = _comp(papel_codigo=None, papel_nome_os="Papel da Casa", laminacao=False, acabamentos=[])
    sem = calcular(_payload(comp), _cat())
    assert "Papel não selecionado" in sem["alertas"]
    com = calcular(_payload(comp), _cat(vinculos_papel={"papel da casa": {"insumo_codigo": "p1"}}))
    row = _row(com)
    assert row["papel_codigo"] == "p1"
    assert row["papel_vinculo"]["origem"] == "vinculo"
    assert row["papel_vinculo"]["rotulo"] == "Papel da Casa"
    assert row["papel_vinculo"]["preco_unitario"] == pytest.approx(P1["preco_unitario"])
    assert "Papel não selecionado" not in com["alertas"]


def test_alerta_de_papel_aproximado_so_com_vinculos_ligados():
    comp = _comp(papel_origem="aproximado", papel_nome_os="CF 300", laminacao=False, acabamentos=[])
    ligado = calcular(_payload(comp), _cat())
    assert any("por aproximação" in a for a in ligado["alertas"])
    desligado = calcular(_payload(comp), _cat(ativo=False))
    assert not any("por aproximação" in a for a in desligado["alertas"])


# ------------------------------------------------------------------ acabamento


def test_laminacao_vinculada_substitui_a_antiga_sem_cobrar_em_dobro():
    antigo = _row(calcular(_payload(_comp()), _cat()))
    novo_result = calcular(_payload(_comp()), _cat([_vinc(1, 5, BOPP_FOSCO, "laminacao_bopp")]))
    novo = _row(novo_result)
    assert antigo["custo_laminacao"] > 0
    assert novo["custo_laminacao"] == 0
    assert novo["acabamentos_legado_substituidos"] == ["laminacao"]
    esperado = antigo["custo_laminacao"] * BOPP_FOSCO["preco_unitario"] / BOPP["preco_unitario"]
    assert novo["custo_vinculos"] == pytest.approx(esperado)
    assert novo["custo_acabamento"] == pytest.approx(esperado)
    [item] = novo["acabamentos_custeados"]
    assert item["insumo_codigo"] == "b1" and item["regra"] == "laminacao_bopp"
    nomes = [linha["nome"] for linha in novo_result["offset"]["material_detalhe"]]
    assert "Laminação" in nomes and "Laminação (BOPP)" not in nomes


def test_variacao_especifica_tem_prioridade_sobre_vinculo_geral():
    vinc = [
        _vinc(1, 5, BOPP, "laminacao_bopp"),
        _vinc(2, 5, BOPP_FOSCO, "laminacao_bopp", variacao_id=50),
    ]
    fosca = _row(calcular(_payload(_comp(acabamentos=[{**LAMINACAO, "variacao_id": 50, "variacao_label": "Fosca"}])), _cat(vinc)))
    assert [i["insumo_codigo"] for i in fosca["acabamentos_custeados"]] == ["b1"]
    assert fosca["acabamentos_custeados"][0]["acabamento"] == "Laminação Fosca"
    brilho = _row(calcular(_payload(_comp(acabamentos=[{**LAMINACAO, "variacao_id": 51}])), _cat(vinc)))
    assert [i["insumo_codigo"] for i in brilho["acabamentos_custeados"]] == ["b0"]


def test_vinculo_so_de_offset_nao_afeta_digital():
    result = calcular(_payload(_comp()), _cat([_vinc(1, 5, BOPP_FOSCO, "laminacao_bopp", tecnologia="offset")]))
    assert _row(result, "offset")["custo_laminacao"] == 0
    digital = _row(result, "digital")
    assert digital["custo_laminacao"] > 0
    assert digital["acabamentos_custeados"] == []


def test_espiral_geral_em_capa_e_miolo_e_cobrada_uma_vez():
    capa = _comp(nome="Capa", tipo="CAPA", laminacao=False, espiral=True, acabamentos=[dict(ESPIRAL)])
    miolo = _comp(nome="Miolo", tipo="MIOLO", paginas=40, laminacao=False, espiral=True,
                  acabamentos=[dict(ESPIRAL)], papel_codigo="p1")
    result = calcular(_payload(capa, miolo, tiragem=500), _cat([_vinc(9, 7, E2, "espiral")]))
    rows = result["offset"]["componentes"]
    assert [r["custo_espiral"] for r in rows] == [0, 0]
    assert rows[0]["custo_vinculos"] == pytest.approx(500 * E2["preco_unitario"])
    assert rows[1]["custo_vinculos"] == 0
    assert rows[1]["acabamentos_custeados"][0]["cobrado_em_outro_componente"] is True
    # Digital tem seu próprio controle: também cobra uma vez.
    assert result["digital"]["componentes"][0]["custo_vinculos"] == pytest.approx(500 * E2["preco_unitario"])


def test_regra_por_componente_cobra_em_cada_um():
    verniz = {"catalog_id": 8, "label": "Verniz"}
    capa = _comp(nome="Capa", tipo="CAPA", laminacao=False, acabamentos=[verniz])
    miolo = _comp(nome="Miolo", tipo="MIOLO", paginas=40, laminacao=False, acabamentos=[verniz], papel_codigo="p1")
    result = calcular(_payload(capa, miolo), _cat([_vinc(3, 8, VERNIZ, "por_a4", fator=2)]))
    rows = result["offset"]["componentes"]
    for row in rows:
        assert row["custo_vinculos"] == pytest.approx(row["a4_equivalentes"] * 0.05 * 2)


@pytest.mark.parametrize(
    "regra, esperado",
    [
        ("por_exemplar", lambda r: 1000 * 0.05),
        ("por_folha_matriz", lambda r: r["folhas_matriz"] * 0.05),
        ("fixo_por_os", lambda r: 0.05),
    ],
)
def test_regras_genericas(regra, esperado):
    comp = _comp(laminacao=False, acabamentos=[{"catalog_id": 8, "label": "Verniz"}])
    row = _row(calcular(_payload(comp), _cat([_vinc(3, 8, VERNIZ, regra)])))
    assert row["custo_vinculos"] == pytest.approx(esperado(row))


def test_insumo_indisponivel_mantem_regra_antiga_e_avisa():
    sumido = {**BOPP_FOSCO, "codigo": "b9"}
    antigo = _row(calcular(_payload(_comp()), _cat()))
    result = calcular(_payload(_comp()), _cat([_vinc(1, 5, sumido, "laminacao_bopp")]))
    row = _row(result)
    assert row["custo_laminacao"] == pytest.approx(antigo["custo_laminacao"])
    assert row["custo_vinculos"] == 0
    assert any("b9" in a for a in result["alertas"])


def test_item_sem_catalog_id_segue_regra_antiga():
    comp = _comp(acabamentos=[{"label": "Laminação"}])
    row = _row(calcular(_payload(comp), _cat([_vinc(1, 5, BOPP_FOSCO, "laminacao_bopp")])))
    assert row["custo_laminacao"] > 0 and row["custo_vinculos"] == 0


def test_material_bate_com_total_com_vinculos():
    vinc = [_vinc(1, 5, BOPP_FOSCO, "laminacao_bopp"), _vinc(9, 7, E2, "espiral")]
    comp = _comp(espiral=True, acabamentos=[dict(LAMINACAO), dict(ESPIRAL)])
    for tec in ("digital", "offset"):
        cons = calcular(_payload(comp), _cat(vinc))[tec]
        soma = sum(x["valor"] for x in cons["material_detalhe"])
        assert soma == pytest.approx(cons["custo_material"], abs=0.02)


# ------------------------------------------------------------------ catálogo


def _patch_catalogo(monkeypatch, usar: str):
    monkeypatch.setattr(
        admin_svc,
        "list_parametros",
        lambda: [{"chave": "usar_vinculos_materia_prima", "valor": usar, "tipo": "bool"}],
    )
    monkeypatch.setattr(admin_svc, "list_insumos", lambda **_k: [])
    monkeypatch.setattr(admin_svc, "list_formatos", lambda **_k: [])
    monkeypatch.setattr(admin_svc, "list_faixas", lambda **_k: [])

    class NoDb:
        def execute_query(self, *_a, **_k):
            return []

    monkeypatch.setattr(admin_svc, "db", NoDb())


def test_load_catalog_respeita_o_interruptor(monkeypatch):
    from services import orcamento_vinculos_service as vinc_svc

    chamadas = []
    monkeypatch.setattr(
        vinc_svc, "load_vinculos", lambda: chamadas.append(1) or {"papel": {"x": {}}, "acabamento": []}
    )
    _patch_catalogo(monkeypatch, "0")
    assert admin_svc.load_catalog()["vinculos"] == {"ativo": False, "papel": {}, "acabamento": []}
    assert chamadas == []
    _patch_catalogo(monkeypatch, "1")
    assert admin_svc.load_catalog()["vinculos"]["ativo"] is True
    assert chamadas == [1]


def test_load_catalog_sobrevive_a_falha_dos_vinculos(monkeypatch):
    from services import orcamento_vinculos_service as vinc_svc

    def boom():
        raise RuntimeError("x")

    monkeypatch.setattr(vinc_svc, "load_vinculos", boom)
    _patch_catalogo(monkeypatch, "1")
    assert admin_svc.load_catalog()["vinculos"]["ativo"] is False
