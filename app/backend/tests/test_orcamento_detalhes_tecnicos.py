from services import orcamento_os_service as service
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import orcamento_routes
from routers.orcamento_routes import CalcularOrcamentoRequest
from security.session_auth import require_session


def test_orcamento_usa_especificacao_reconciliada_e_acabamentos_por_variacao(monkeypatch):
    monkeypatch.setattr(service, "_os_details", lambda ano, os_id: {
        "NroProtocolo": os_id, "AnoProtocolo": ano,
        "FormatoLink": "A4", "Pags": 10,
        "DescAcabamento": "Capa: Laminação frente e verso\nMiolo: Grampo",
    })
    spec = {
        "componentes": [
            {"nome": "Capa", "tipo": "CAPA", "lotes": [{
                "paginas": 4, "papel_link": "Papel capa", "impressao": "4/0",
                "acabamentos": [{"catalog_id": 11, "label": "Laminação", "variacao_label": "Frente e verso"}],
            }]},
            {"nome": "Miolo", "tipo": "MIOLO", "lotes": [{
                "paginas": 24, "papel_link": "Papel miolo", "impressao": "1/1",
                "acabamentos": [{"catalog_id": 22, "label": "Grampo"}, {"catalog_id": 33, "label": "Vinco"}],
            }]},
        ],
        "acabamentosGerais": [],
    }
    resolve = []
    monkeypatch.setattr(service, "resolve_especificacao", lambda os_id, ano, **kwargs: resolve.append((os_id, ano)) or {"techspec": spec})
    catalog = {"insumos": [
        {"codigo": "p1", "categoria": "papel", "especificacao": "Papel capa"},
        {"codigo": "p2", "categoria": "papel", "especificacao": "Papel miolo"},
    ], "formatos": []}

    payload = service.map_os_to_payload(2026, 123, catalog)
    assert resolve == [(123, 2026)]
    capa, miolo = payload["componentes"]
    assert (capa["nome"], capa["paginas"], capa["papel_codigo"], capa["impressao"]) == ("Capa", 4, "p1", "4/0")
    assert capa["laminacao"] and capa["laminacao_fv"] and not capa["grampo"]
    assert (miolo["nome"], miolo["paginas"], miolo["papel_codigo"], miolo["impressao"]) == ("Miolo", 24, "p2", "1/1")
    assert miolo["grampo"] and not miolo["laminacao"]
    assert any(item["catalog_id"] == 33 for item in miolo["acabamentos"])
    validated = CalcularOrcamentoRequest.model_validate(payload).model_dump()
    assert any(item["catalog_id"] == 33 for item in validated["componentes"][1]["acabamentos"])

    rascunho = {"componentes": [{"nome": "Encarte", "lotes": [{"paginas": 6, "acabamentos": []}]}]}
    changed = service.map_os_to_payload(2026, 123, catalog, techspec=rascunho, dados={"Titulo": "Alterado"})
    assert resolve == [(123, 2026)]
    assert changed["os"]["titulo"] == "Alterado"
    assert [c["nome"] for c in changed["componentes"]] == ["Encarte"]


def test_variacao_sem_papel_nao_herda_papel_de_outro_componente():
    comp = service._componente_from_lote(
        nome="Miolo", tipo="MIOLO",
        lote={"paginas": 0, "papel_link": "", "papel_desc": ""},
        fallback={"PapelLink": "Papel capa", "Pags": 20},
        acab=service._parse_acabamento(""),
        insumos=[{"codigo": "p1", "categoria": "papel", "especificacao": "Papel capa"}],
    )
    assert comp["papel_codigo"] is None
    assert comp["paginas"] == 0


@pytest.mark.parametrize("permissao, status", [(False, 403), (True, 200)])
def test_rota_de_rascunho_exige_permissao_e_recebe_especificacao(monkeypatch, permissao, status):
    app = FastAPI()
    app.include_router(orcamento_routes.router)
    app.dependency_overrides[require_session] = lambda: object()

    @app.middleware("http")
    async def permissoes(request, call_next):
        request.state.sagra_permissions = {"ctx_orcamento": permissao}
        return await call_next(request)

    chamadas = []
    monkeypatch.setattr(service, "orcamento_da_os", lambda ano, os_id, **kwargs: chamadas.append((ano, os_id, kwargs)) or {"ok": True})
    response = TestClient(app).post("/orcamento/os/2026/123/rascunho", json={
        "techspec": {"version": 1, "componentes": [{"nome": "Capa", "lotes": [{"paginas": 4}]}]},
        "dados": {"Titulo": "Rascunho", "Tiragem": 5},
    })
    assert response.status_code == status
    if permissao:
        assert chamadas[0][0:2] == (2026, 123)
        assert chamadas[0][2]["techspec"]["componentes"][0]["nome"] == "Capa"
        assert chamadas[0][2]["dados"]["Titulo"] == "Rascunho"
    else:
        assert chamadas == []
