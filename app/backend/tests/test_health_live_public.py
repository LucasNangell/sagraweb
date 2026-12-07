"""/health/live é a sonda de vida do SAGRA-SystemWatchdog e do iniciar-api.

Precisa responder JSON sem sessão: se cair no controle de acesso da SPA (302 para
/login), o watchdog lê HTML, conta falha e reinicia a API em produção.
"""
from __future__ import annotations

import pytest
from starlette.requests import Request


def _request(path: str, accept: str = "*/*") -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "headers": [(b"accept", accept.encode()), (b"host", b"127.0.0.1:8050")],
        }
    )


@pytest.mark.parametrize("path", ["/health/live", "/sagra/health/live", "/health", "/sagra/health"])
def test_health_paths_isentos_do_controle_spa(path):
    from security.spa_access import is_exempt_path, is_spa_navigation_request

    assert is_exempt_path(path) is True
    assert is_spa_navigation_request(_request(path)) is False
    assert is_spa_navigation_request(_request(path, "text/html")) is False


def test_rota_da_spa_continua_protegida():
    from security.spa_access import is_exempt_path, is_spa_navigation_request

    assert is_exempt_path("/gerencia") is False
    assert is_spa_navigation_request(_request("/gerencia", "text/html")) is True


@pytest.fixture
def app_com_controle_spa(monkeypatch):
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    monkeypatch.setenv("SAGRA_SPA_ACCESS_CONTROL", "1")
    monkeypatch.setattr("security.spa_access.is_spa_access_control_enabled", lambda: True)
    monkeypatch.setattr("security.api_auth.is_master_client", lambda _request: False)
    monkeypatch.setattr("routers.api.is_master_client", lambda _request: False)

    from routers.api import AccessControlMiddleware

    app = FastAPI()
    app.add_middleware(AccessControlMiddleware)

    @app.get("/health/live")
    def health_live():
        return {"status": "ok"}

    @app.get("/gerencia")
    def gerencia():
        return HTMLResponse("<html>gerencia</html>")

    return app


def test_watchdog_recebe_json_sem_sessao(app_com_controle_spa):
    from fastapi.testclient import TestClient

    client = TestClient(app_com_controle_spa, follow_redirects=False)
    res = client.get("/health/live", headers={"Accept": "*/*"})
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_pagina_sem_sessao_ainda_vai_para_o_login(app_com_controle_spa, monkeypatch):
    from fastapi.testclient import TestClient

    # Sem sessão e sem terminal liberado: a página continua indo para o login.
    monkeypatch.setattr("security.spa_access.resolve_page_permissions", lambda *_a, **_k: None)
    client = TestClient(app_com_controle_spa, follow_redirects=False)
    res = client.get("/gerencia", headers={"Accept": "text/html"})
    # Continua protegida: 302 para /login (controle por sessão) ou 403 (controle por IP).
    assert res.status_code in (302, 403)
    if res.status_code == 302:
        assert "/login" in res.headers["location"]
