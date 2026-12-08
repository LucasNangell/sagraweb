"""Regressão da navegação, autenticação e ACL efetiva na rede interna."""

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from routers import auth_routes, email_routes, ip_admin_routes, os_routes, user_routes
from routers.api import AccessControlMiddleware
from security.api_auth import APIAccessMiddleware
from security.password_auth import hash_password
from security.session_auth import SESSION_COOKIE_NAME


PONTO = 50001
CLIENT_IP = "10.1.2.33"
PASSWORD = " senha de teste "


@pytest.fixture
def intranet(monkeypatch, session_secret):
    user = {"Ponto": PONTO, "Nome": "Pessoa de teste", "AuthAtivo": 1, "PasswordHash": hash_password(PASSWORD)}
    registered = set()
    acl = {"sb_gerencia": True}
    writes = []

    def query(sql, params=()):
        if "FROM user_registered_ips" in sql:
            return [{"ip": ip} for ponto, ip in registered if ponto == params[0]]
        if "FROM user_permissions" in sql:
            return [acl] if params == (PONTO,) else []
        if "FROM tabUsuarios" in sql:
            if params != (PONTO,) or ("AND AuthAtivo = 1" in sql and not user["AuthAtivo"]):
                return []
            return [user]
        if "UPDATE tabUsuarios SET UltimoAcesso" in sql:
            writes.append(params)
            return None
        raise AssertionError(sql)

    monkeypatch.setattr(auth_routes.db, "execute_query", query)
    monkeypatch.setattr(auth_routes, "fetch_user_setor", lambda _ponto: None)
    monkeypatch.setattr(auth_routes, "fetch_user_fornecedor", lambda _ponto: False)
    monkeypatch.setattr(ip_admin_routes, "get_client_permissions", lambda _ip: None)
    monkeypatch.setenv("SAGRA_SPA_ACCESS_CONTROL", "1")

    app = FastAPI()
    app.add_middleware(AccessControlMiddleware)
    app.add_middleware(APIAccessMiddleware)
    app.include_router(auth_routes.router)
    app.include_router(user_routes.router)
    app.include_router(ip_admin_routes.router)
    app.include_router(email_routes.router, prefix="/api")
    app.include_router(os_routes.router, prefix="/api")

    @app.get("/sagra/gerencia")
    def gerencia():
        return {"page": "gerencia"}

    @app.get("/api/protected")
    def protected(request: Request):
        return {"pode_gerencia": request.state.sagra_permissions["sb_gerencia"]}

    with TestClient(
        app, client=(CLIENT_IP, 50000), base_url="https://intranet.example", follow_redirects=False,
    ) as client:
        yield client, user, registered, acl, writes


def test_ip_sem_vinculo_exibe_login_e_aceita_senha(intranet):
    client, _, _, _, writes = intranet

    res = client.get("/sagra/gerencia")
    assert res.status_code == 302
    assert res.headers["location"] == "/sagra/login?redirect=%2Fgerencia"
    assert client.get(f"/api/auth/user-name/{PONTO}").json()["requires_password"] is True
    assert client.post("/api/auth/session", json={"ponto": PONTO}).status_code == 401
    assert client.post("/api/auth/session", json={"ponto": PONTO, "password": "errada"}).status_code == 401
    assert not writes

    res = client.post("/api/auth/session", json={"ponto": PONTO, "password": PASSWORD, "nome": "Outro nome"})
    assert res.status_code == 200
    assert res.json()["user"]["auth_mode"] == "local_password"
    assert res.json()["user"]["nome"] == "Pessoa de teste"
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/sagra/gerencia").status_code == 200
    assert client.get("/api/protected").json() == {"pode_gerencia": True}


def test_ip_vinculado_entra_sem_senha_e_revoga_ao_remover_vinculo(intranet):
    client, _, registered, _, _ = intranet
    registered.add((PONTO, CLIENT_IP))
    assert client.get(f"/api/auth/user-name/{PONTO}").json()["requires_password"] is False
    res = client.post("/api/auth/session", json={"ponto": PONTO})
    assert res.status_code == 200
    assert res.json()["user"]["auth_mode"] == "local"
    assert client.get("/sagra/gerencia").status_code == 200

    registered.clear()
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/protected").json()["code"] == "session_invalid"
    assert client.get("/sagra/gerencia").status_code == 302


def test_vinculo_de_outro_usuario_nao_dispensa_senha_no_login_legado(intranet):
    client, _, registered, _, _ = intranet
    registered.add((PONTO + 1, CLIENT_IP))
    res = client.post("/api/users/identify", json={"ponto": str(PONTO), "nome": "Outro nome"})
    assert res.status_code == 401
    assert SESSION_COOKIE_NAME not in res.cookies
    res = client.post("/api/users/identify", json={"ponto": str(PONTO), "nome": "Outro nome", "password": PASSWORD})
    assert res.status_code == 200
    assert client.get("/api/auth/me").json()["nome"] == "Pessoa de teste"


def test_acl_do_usuario_prevalece_e_conta_inativa_perde_acesso(intranet, monkeypatch):
    client, user, registered, acl, _ = intranet
    registered.add((PONTO, CLIENT_IP))
    monkeypatch.setattr(ip_admin_routes, "get_client_permissions", lambda ip: {"ip": ip, "sb_inicio": True})
    assert client.post("/api/auth/session", json={"ponto": PONTO}).status_code == 200
    perms = client.get("/api/permissions").json()
    assert perms["sb_gerencia"] is True
    assert perms["sb_inicio"] is False

    acl["sb_gerencia"] = False
    assert client.get("/api/protected").status_code == 403
    assert client.get("/sagra/gerencia").status_code == 403

    user["AuthAtivo"] = 0
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/session", json={"ponto": PONTO}).status_code == 401


def test_rotas_de_email_e_gravacao_de_os_exigem_as_flags_do_usuario(intranet, monkeypatch):
    client, _, _, acl, _ = intranet
    monkeypatch.setattr(email_routes, "fetch_exchange_emails", lambda _ponto: [])
    assert client.post("/api/auth/session", json={"ponto": PONTO, "password": PASSWORD}).status_code == 200

    assert client.get("/api/email/inbox").status_code == 403
    assert client.post("/api/os/save", json={}).status_code == 403
    assert client.get("/api/users").status_code == 403

    acl["sb_email"] = True
    acl["ctx_nova_os"] = True
    assert client.get("/api/email/inbox").status_code == 200
    res = client.post("/api/os/save", json={"EntregPrazoLink": "Urgente"})
    assert res.status_code == 400
    assert "Data Entrega" in res.json()["detail"]


def test_terminal_vinculado_e_reconhecido_atras_do_proxy(intranet):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

    client, _, registered, _, _ = intranet
    registered.add((PONTO, CLIENT_IP))
    proxied_app = ProxyHeadersMiddleware(client.app, trusted_hosts="127.0.0.1")
    with TestClient(
        proxied_app, client=("127.0.0.1", 50000), base_url="https://intranet.example",
        headers={"X-Forwarded-For": CLIENT_IP},
    ) as proxied:
        res = proxied.post("/api/auth/session", json={"ponto": PONTO})
        assert res.status_code == 200
        assert res.json()["user"]["ip"] == CLIENT_IP
