"""Conta de serviço do Letreiro: login sem senha em qualquer IP interno, escopo restrito."""

import time

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from routers import auth_routes, ip_admin_routes
from routers.api import AccessControlMiddleware
from security.api_auth import APIAccessMiddleware
from security.letreiro_service import (
    AUTH_MODE_LETREIRO,
    is_letreiro_api_route,
    letreiro_service_pontos,
)

from security.session_auth import SESSION_COOKIE_NAME, SessionData, create_session_token

SERVICE_PONTO = 654321
OTHER_PONTO = 50001
CLIENT_IP = "10.40.13.20"
LETREIRO_UA = {"User-Agent": "SAGRA-Letreiro/2.0"}


@pytest.fixture
def letreiro(monkeypatch, session_secret):
    users = {
        SERVICE_PONTO: {"Nome": "usr_sefoc", "AuthAtivo": 1, "PasswordHash": ""},
        OTHER_PONTO: {"Nome": "Pessoa", "AuthAtivo": 1, "PasswordHash": ""},
    }

    def query(sql, params=()):
        if "FROM user_registered_ips" in sql:
            return []
        if "FROM user_permissions" in sql:
            return []
        if "FROM tabUsuarios" in sql:
            user = users.get(params[0])
            if user is None or ("AND AuthAtivo = 1" in sql and not user["AuthAtivo"]):
                return []
            return [user]
        if "UPDATE tabUsuarios SET UltimoAcesso" in sql:
            return None
        raise AssertionError(sql)

    monkeypatch.delenv("SAGRA_LETREIRO_SERVICE_PONTOS", raising=False)
    monkeypatch.setattr(auth_routes.db, "execute_query", query)
    monkeypatch.setattr(auth_routes, "fetch_user_setor", lambda _ponto: None)
    monkeypatch.setattr(auth_routes, "fetch_user_fornecedor", lambda _ponto: False)
    monkeypatch.setattr(ip_admin_routes, "get_client_permissions", lambda _ip: None)
    monkeypatch.setenv("SAGRA_SPA_ACCESS_CONTROL", "1")

    app = FastAPI()
    app.add_middleware(AccessControlMiddleware)
    app.add_middleware(APIAccessMiddleware)
    app.include_router(auth_routes.router)

    @app.get("/api/os/search")
    def os_search(request: Request):
        return {"painel": request.state.sagra_permissions["sb_dashboard_setor"]}

    @app.get("/api/os/2026/123/details")
    def os_details():
        return {"ok": True}

    @app.get("/api/protected")
    def protected():
        return {"ok": True}

    @app.post("/api/os/search")
    def os_search_post():
        return {"ok": True}

    @app.post("/api/letreiro/heartbeat")
    def heartbeat():
        return {"ok": True}

    @app.get("/api/letreiro/instances")
    def admin_instances():
        return {"ok": True}

    @app.get("/api/letreiro/config")
    def widget_config(request: Request):
        device = getattr(request.state, "letreiro_device", None)
        return {"device": device.host_name if device else None}

    def make_client(ip=CLIENT_IP):
        return TestClient(
            app, client=(ip, 50000), base_url="https://intranet.example", follow_redirects=False,
        )

    with make_client() as client:
        yield client, users, make_client


def test_letreiro_loga_com_conta_de_servico_em_ip_sem_vinculo(letreiro):
    client, _, _ = letreiro

    res = client.post("/api/auth/session", json={"ponto": SERVICE_PONTO, "nome": "usr_sefoc"}, headers=LETREIRO_UA)
    assert res.status_code == 200, res.text
    assert res.json()["user"]["auth_mode"] == AUTH_MODE_LETREIRO

    res = client.get("/api/os/search", headers=LETREIRO_UA)
    assert res.status_code == 200, res.text
    assert res.json() == {"painel": True}
    assert client.get("/api/os/2026/123/details", headers=LETREIRO_UA).status_code == 200


def test_sessao_do_letreiro_nao_acessa_outras_rotas(letreiro):
    client, _, _ = letreiro
    assert client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA).status_code == 200

    assert client.get("/api/protected", headers=LETREIRO_UA).status_code == 403
    assert client.post("/api/os/search", headers=LETREIRO_UA).status_code == 403


def test_widget_preserva_heartbeat_e_rejeita_administracao(letreiro):
    client, _, _ = letreiro
    assert client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA).status_code == 200
    assert client.post("/api/letreiro/heartbeat").status_code == 200
    assert client.get("/api/letreiro/instances").status_code == 403


def test_administracao_exige_sessao_da_conta_humana_do_administrador(letreiro, monkeypatch):
    client, _, _ = letreiro
    admin_ponto = 918713
    monkeypatch.setattr(
        "services.user_registered_ips_service.user_ip_is_registered", lambda *_: True,
    )
    monkeypatch.setattr(
        "security.user_permissions.resolve_effective_permissions",
        lambda *_: {"sb_dashboard_setor": True},
    )
    for ponto, expected in ((OTHER_PONTO, 403), (admin_ponto, 200)):
        token = create_session_token(SessionData(ponto, "Pessoa", CLIENT_IP, int(time.time())))
        client.cookies.set(SESSION_COOKIE_NAME, token)
        response = client.get("/api/letreiro/instances")
        assert response.status_code == expected, response.text


def test_sessao_do_letreiro_perde_leitura_quando_conta_e_desativada(letreiro):
    client, users, _ = letreiro
    assert client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA).status_code == 200
    users[SERVICE_PONTO]["AuthAtivo"] = 0
    assert client.get("/api/os/search").status_code == 403


def test_conta_de_servico_fora_do_letreiro_continua_exigindo_senha(letreiro):
    client, _, _ = letreiro
    res = client.post("/api/auth/session", json={"ponto": SERVICE_PONTO})
    assert res.status_code == 401
    assert "Senha obrigatória" in res.json()["detail"]


def test_outro_ponto_pelo_letreiro_continua_exigindo_senha(letreiro):
    client, _, _ = letreiro
    res = client.post("/api/auth/session", json={"ponto": OTHER_PONTO}, headers=LETREIRO_UA)
    assert res.status_code == 401


def test_conta_de_servico_desativada_nao_loga(letreiro):
    client, users, _ = letreiro
    users[SERVICE_PONTO]["AuthAtivo"] = 0
    res = client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA)
    assert res.status_code == 401


def test_sessao_do_letreiro_vale_so_no_ip_de_origem(letreiro):
    client, _, make_client = letreiro
    assert client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA).status_code == 200
    cookies = dict(client.cookies)

    with make_client("10.40.13.21") as other:
        other.cookies.update(cookies)
        res = other.get("/api/os/search", headers=LETREIRO_UA)
    assert res.status_code == 403


def test_pontos_de_servico_configuraveis(monkeypatch):
    monkeypatch.setenv("SAGRA_LETREIRO_SERVICE_PONTOS", "111, 222;abc")
    assert letreiro_service_pontos() == frozenset({111, 222})
    monkeypatch.setenv("SAGRA_LETREIRO_SERVICE_PONTOS", "")
    assert letreiro_service_pontos() == frozenset()
    monkeypatch.delenv("SAGRA_LETREIRO_SERVICE_PONTOS")
    assert letreiro_service_pontos() == frozenset({SERVICE_PONTO})


@pytest.mark.parametrize(
    ("path", "method", "expected"),
    [
        ("/api/os/search", "GET", True),
        ("/api/pcp/queue", "GET", True),
        ("/api/aux/setores", "GET", True),
        ("/api/email/inbox-os", "GET", True),
        ("/api/os/2026/1/details", "GET", True),
        ("/api/os/2026/1/path", "GET", True),
        ("/api/letreiro/instances", "GET", False),
        ("/api/os/search", "POST", False),
        ("/api/os/2026/1/andamentos", "GET", False),
        ("/api/os/searchx", "GET", False),
        ("/api/users", "GET", False),
        ("/api/email/inbox", "GET", False),
    ],
)
def test_escopo_de_rotas_do_letreiro(path, method, expected):
    assert is_letreiro_api_route(path, method) is expected


def test_cabecalho_de_usuario_windows_nao_concede_administracao(letreiro):
    client, _, _ = letreiro
    assert client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA).status_code == 200
    spoof = {**LETREIRO_UA, "X-Letreiro-Windows-User": r"REDECAMARA\P_918713"}
    assert client.get("/api/letreiro/instances", headers=spoof).status_code == 403
    assert client.get("/api/letreiro/config", headers=LETREIRO_UA).status_code == 200


def test_rotas_do_widget_exigem_sessao_ou_token(letreiro):
    client, _, _ = letreiro
    assert client.get("/api/letreiro/config").status_code == 403
    assert client.post("/api/letreiro/heartbeat").status_code == 403


def test_login_legado_pode_ser_desligado(letreiro, monkeypatch):
    client, _, _ = letreiro
    monkeypatch.setenv("SAGRA_LETREIRO_LEGACY_LOGIN", "0")
    res = client.post("/api/auth/session", json={"ponto": SERVICE_PONTO}, headers=LETREIRO_UA)
    assert res.status_code == 401


def test_administradores_configuraveis(monkeypatch):
    from security.letreiro_service import is_letreiro_admin_ponto

    monkeypatch.delenv("SAGRA_LETREIRO_ADMIN_PONTOS", raising=False)
    assert is_letreiro_admin_ponto(918713)
    assert not is_letreiro_admin_ponto(SERVICE_PONTO)
    monkeypatch.setenv("SAGRA_LETREIRO_ADMIN_PONTOS", "p_1234; 5678")
    assert is_letreiro_admin_ponto(1234) and is_letreiro_admin_ponto(5678)
    assert not is_letreiro_admin_ponto(918713)


@pytest.fixture
def devices(monkeypatch):
    from security import letreiro_devices
    from security.letreiro_devices import LetreiroDevice, hash_token

    letreiro_devices.clear_cache()
    store = {
        hash_token("a" * 64): LetreiroDevice(1, "PC-OK", r"DOM\ana", "aprovado"),
        hash_token("p" * 64): LetreiroDevice(2, "PC-NOVO", r"DOM\bob", "pendente"),
        hash_token("r" * 64): LetreiroDevice(3, "PC-VELHO", r"DOM\eva", "revogado"),
    }

    def query(sql, params=()):
        if "FROM tabLetreiroDispositivo" in sql:
            device = store.get(params[0])
            if device is None:
                return []
            return [{"Id": device.id, "HostName": device.host_name, "WindowsUser": device.windows_user,
                     "Status": device.status}]
        if "UPDATE tabLetreiroDispositivo" in sql:
            return None
        raise AssertionError(sql)

    import database

    monkeypatch.setattr(database.db, "execute_query", query)
    yield
    letreiro_devices.clear_cache()


def test_token_aprovado_le_fila_e_config_sem_login(letreiro, devices):
    _, _, make_client = letreiro
    client = make_client()
    headers = {"X-Letreiro-Device-Token": "a" * 64}
    assert client.get("/api/os/search", headers=headers).json() == {"painel": True}
    assert client.get("/api/letreiro/config", headers=headers).json() == {"device": "PC-OK"}
    assert client.get("/api/letreiro/instances", headers=headers).status_code == 403
    assert client.get("/api/protected", headers=headers).status_code == 403
    assert client.post("/api/os/search", headers=headers).status_code == 403


def test_token_pendente_revogado_ou_desconhecido_e_recusado(letreiro, devices):
    _, _, make_client = letreiro
    client = make_client()
    pending = client.get("/api/os/search", headers={"X-Letreiro-Device-Token": "p" * 64})
    assert pending.status_code == 401
    assert pending.json()["code"] == "letreiro_dispositivo_pendente"
    for token in ("r" * 64, "x" * 64, "curto"):
        res = client.get("/api/os/search", headers={"X-Letreiro-Device-Token": token})
        assert res.status_code == 401
        assert res.json()["code"] == "letreiro_dispositivo_invalido"


def test_token_nao_vale_fora_da_rede_interna(letreiro, devices):
    _, _, make_client = letreiro
    client = make_client("8.8.8.8")
    res = client.get("/api/os/search", headers={"X-Letreiro-Device-Token": "a" * 64})
    assert res.status_code == 403
