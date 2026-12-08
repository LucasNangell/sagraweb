"""Compatibilidade POST para atualizações, sem alterar os contratos PATCH."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from routers import analise_lab_routes, credenciais_depol_routes, estoque_routes, gravacao_pendente_routes
from security.api_auth import APIAccessMiddleware


CASES = [
    (analise_lab_routes, "/os/{ano}/{os_id}/analise-lab/crop", "/os/2026/1/analise-lab/crop", "_require_analise"),
    (analise_lab_routes, "/os/{ano}/{os_id}/analise-lab/marcas/{mark_id}", "/os/2026/1/analise-lab/marcas/2", "_require_analise"),
    (analise_lab_routes, "/os/{ano}/{os_id}/analise-lab/itens/{item_id}", "/os/2026/1/analise-lab/itens/2", "_require_analise"),
    (estoque_routes, "/estoque/skus/{sku_id}", "/estoque/skus/2", "_require_gerente"),
    (gravacao_pendente_routes, "/gravacao-pendente/controle/{gravacao_externa_id}/pagamento-nf", "/gravacao-pendente/controle/2/pagamento-nf", "_require_pendente_permission"),
    (gravacao_pendente_routes, "/gravacao-pendente/controle/{gravacao_pendente_id}", "/gravacao-pendente/controle/2", "_require_pendente_permission"),
    (gravacao_pendente_routes, "/gravacao-pendente/{ano}/{id}/observacao", "/gravacao-pendente/2026/1/observacao", "_require_observacao_edit_permission"),
    (credenciais_depol_routes, "/credenciais-depol/pedidos/{pedido_id}", "/credenciais-depol/pedidos/2", "_require_access"),
]


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    for module in (analise_lab_routes, credenciais_depol_routes, estoque_routes, gravacao_pendente_routes):
        app.include_router(module.router, prefix="/api")
    app.add_middleware(APIAccessMiddleware)
    monkeypatch.setattr(
        "security.user_permissions.resolve_effective_permissions",
        lambda *args, **kwargs: {"sb_analise": True},
    )
    return TestClient(app, client=("127.0.0.1", 50000))


@pytest.mark.parametrize("module,template,path,guard", CASES)
def test_post_and_patch_share_handler_and_response_model(module, template, path, guard):
    routes = module.router.routes
    patch = next(r for r in routes if r.path == template and "PATCH" in r.methods)
    post = next(r for r in routes if r.path == template + "/atualizar" and "POST" in r.methods)
    assert post.endpoint is patch.endpoint
    assert post.response_model == patch.response_model


@pytest.mark.parametrize("module,template,path,guard", CASES)
def test_post_requires_session(client, module, template, path, guard):
    response = client.post("/api" + path + "/atualizar", json={})
    assert response.status_code == 403
    assert response.json().get("code") == "session_invalid"


@pytest.mark.parametrize("module,template,path,guard", CASES)
@pytest.mark.parametrize("method", ["PATCH", "POST"])
def test_methods_preserve_module_permission(client, monkeypatch, session_cookies, module, template, path, guard, method):
    def deny(_request):
        raise HTTPException(status_code=403, detail="permissão negada no módulo")

    monkeypatch.setattr(module, guard, deny)
    target = path if method == "PATCH" else path + "/atualizar"
    response = client.request(method, "/api" + target, json={}, cookies=session_cookies)
    assert response.status_code == 403
    assert response.json()["detail"] == "permissão negada no módulo"


@pytest.mark.parametrize("module,template,path,guard", CASES)
@pytest.mark.parametrize("content_type,body", [
    ("text/plain", '{}'),
    ("application/x-www-form-urlencoded", "observacao=teste"),
    ("multipart/form-data; boundary=test", '--test\r\nContent-Disposition: form-data; name="observacao"\r\n\r\nteste\r\n--test--\r\n'),
])
def test_post_rejects_form_content(client, session_cookies, module, template, path, guard, content_type, body):
    response = client.post(
        "/api" + path + "/atualizar",
        content=body,
        headers={"content-type": content_type},
        cookies=session_cookies,
    )
    assert response.status_code == 422


@pytest.mark.parametrize("suffix", ["replicar", "reordenar"])
def test_analise_lab_existing_item_routes_remain_reachable(client, monkeypatch, session_cookies, suffix):
    def deny(_request):
        raise HTTPException(status_code=403, detail="rota existente")

    monkeypatch.setattr(analise_lab_routes, "_require_analise", deny)
    # Invalid fields produce 422 from the intended handler's schema; a route lookup
    # also confirms that the POST alias does not intercept the static path.
    from starlette.routing import Match

    matches = [
        route for route in client.app.routes
        if route.matches({"type": "http", "path": f"/api/os/2026/1/analise-lab/itens/{suffix}", "method": "POST", "root_path": ""})[0] == Match.FULL
    ]
    assert matches
    assert matches[0].path.endswith("/itens/" + suffix)
