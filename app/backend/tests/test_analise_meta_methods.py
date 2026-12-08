from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from routers import analise_routes
from security.api_auth import APIAccessMiddleware


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(analise_routes.router, prefix="/api")
    app.add_middleware(APIAccessMiddleware)
    monkeypatch.setattr(
        "security.user_permissions.resolve_effective_permissions",
        lambda *args, **kwargs: {"sb_analise": True},
    )
    return TestClient(app, client=("127.0.0.1", 50000))


@pytest.mark.parametrize("method", ["PATCH", "POST"])
def test_meta_methods_require_session(client, monkeypatch, method):
    def forbidden_query(*args, **kwargs):
        raise AssertionError("An unauthenticated request reached the database")

    monkeypatch.setattr(analise_routes.db, "execute_query", forbidden_query)
    response = client.request(method, "/api/analise/2026/1818/meta", json={"versao": "v1"})
    assert response.status_code == 403


@pytest.mark.parametrize("method", ["PATCH", "POST"])
def test_meta_methods_deny_missing_permissions(client, monkeypatch, session_cookies, method):
    monkeypatch.setattr(
        "security.user_permissions.resolve_effective_permissions",
        lambda *args, **kwargs: None,
    )
    response = client.request(
        method,
        "/api/analise/2026/1818/meta",
        json={"versao": "v1"},
        cookies=session_cookies,
    )
    assert response.status_code == 403


@pytest.mark.parametrize("method", ["PATCH", "POST"])
def test_meta_methods_share_persistence_and_validation(client, monkeypatch, session_cookies, method):
    writes = []
    monkeypatch.setattr(analise_routes.db, "execute_query", lambda *args, **kwargs: [{"ID": 1}])
    monkeypatch.setattr(
        analise_routes,
        "_persist_analise_meta",
        lambda os_id, ano, **values: writes.append((os_id, ano, values)),
    )
    response = client.request(
        method,
        "/api/analise/2026/1818/meta",
        json={"versao": "v1", "componente": "Capa"},
        cookies=session_cookies,
    )
    assert response.status_code == 200
    assert response.json() == {"status": "success"}
    assert writes == [(1818, 2026, {"versao": "v1", "componente": "Capa"})]
