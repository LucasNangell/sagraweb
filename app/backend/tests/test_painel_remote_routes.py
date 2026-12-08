"""Config remota dos painéis OS — schema, gate 918713 e push WS."""
from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from painel_remote_schema import (
    CREATE_TAB_PAINEL_CONFIG,
    CREATE_TAB_PAINEL_INSTANCIA,
    CREATE_TAB_PAINEL_PRESET,
)
from routers import painel_remote_routes
from services import painel_presence
from security.painel_config_admin import is_painel_config_admin_ponto
from security.session_auth import SESSION_COOKIE_NAME, SessionData, create_session_token


@pytest.fixture(autouse=True)
def _clear_presence():
    painel_presence.clear()
    yield
    painel_presence.clear()


class _NoWsManager:
    @staticmethod
    def get_painel_instances():
        return []


def _client():
    app = FastAPI()
    app.include_router(painel_remote_routes.router)
    return TestClient(app, client=("127.0.0.1", 50000))


def _cookies(ponto: int = 918713) -> dict[str, str]:
    token = create_session_token(
        SessionData(ponto=ponto, nome="Teste", ip="127.0.0.1", iat=int(time.time()))
    )
    return {SESSION_COOKIE_NAME: token}


def test_schema_sql_creates_painel_remote_tables():
    assert "CREATE TABLE IF NOT EXISTS tabPainelInstancia" in CREATE_TAB_PAINEL_INSTANCIA
    assert "PRIMARY KEY (ClientId)" in CREATE_TAB_PAINEL_INSTANCIA
    assert "Descricao VARCHAR(255)" in CREATE_TAB_PAINEL_INSTANCIA
    assert "CREATE TABLE IF NOT EXISTS tabPainelConfig" in CREATE_TAB_PAINEL_CONFIG
    assert "Payload JSON NOT NULL" in CREATE_TAB_PAINEL_CONFIG
    assert "CREATE TABLE IF NOT EXISTS tabPainelPreset" in CREATE_TAB_PAINEL_PRESET
    assert "UNIQUE KEY uq_painel_preset_nome" in CREATE_TAB_PAINEL_PRESET


def test_admin_ponto_gate():
    assert is_painel_config_admin_ponto(918713) is True
    assert is_painel_config_admin_ponto("918713") is True
    assert is_painel_config_admin_ponto("918.713") is True
    assert is_painel_config_admin_ponto(123) is False
    assert is_painel_config_admin_ponto(None) is False


def test_hello_upserts_instance(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        return []

    monkeypatch.setattr(painel_remote_routes.svc.db, "execute_query", fake_exec)
    monkeypatch.setattr(painel_remote_routes.svc, "_lookup_ip_descricao", lambda ip: "TV SEFOC")
    response = _client().post(
        "/api/painel/hello",
        json={"clientId": "client-abc-1234", "route": "setor-moderno", "sector": "SEFOC"},
    )
    assert response.status_code == 200
    assert response.json()["clientId"] == "client-abc-1234"
    assert calls
    assert calls[0][1][0] == "client-abc-1234"
    assert "SEFOC" in calls[0][1]


def test_hello_rejects_short_client_id():
    response = _client().post(
        "/api/painel/hello",
        json={"clientId": "abc", "route": "setor", "sector": "SEFOC"},
    )
    assert response.status_code == 400


def test_get_config_empty(monkeypatch):
    monkeypatch.setattr(painel_remote_routes.svc.db, "execute_query", lambda *a, **k: [])
    response = _client().get("/api/painel/config", params={"clientId": "client-abc-1234"})
    assert response.status_code == 200
    assert response.json()["payload"] is None


def test_get_config_returns_payload(monkeypatch):
    monkeypatch.setattr(
        painel_remote_routes.svc.db,
        "execute_query",
        lambda sql, params=None: [
            {"Payload": '{"sector":"SEFOC"}', "UpdatedAt": None, "UpdatedBy": "918713"}
        ],
    )
    response = _client().get("/api/painel/config", params={"clientId": "client-abc-1234"})
    assert response.status_code == 200
    assert response.json()["payload"] == {"sector": "SEFOC"}


def test_instances_forbidden_for_other_ponto():
    response = _client().get("/api/admin/painel/instances", cookies=_cookies(111111))
    assert response.status_code == 403


def test_instances_lists_live_hello_connections(monkeypatch):
    class FakeManager:
        @staticmethod
        def get_painel_instances():
            return [
                {
                    "clientId": "client-abc-1234",
                    "route": "tablet",
                    "sector": "SEIMP",
                    "ip": "10.1.1.9",
                }
            ]

    monkeypatch.setattr(
        "routers.realtime.manager",
        FakeManager(),
        raising=False,
    )
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "fetch_instances_map",
        lambda ids: {
            "client-abc-1234": {
                "clientId": "client-abc-1234",
                "nome": "TV SEIMP",
                "setor": "SEIMP",
                "descricao": "Corredor",
                "ip": "10.1.1.9",
                "route": "tablet",
                "lastSeen": "2026-04-01 10:00:00",
            }
        },
    )
    response = _client().get("/api/admin/painel/instances", cookies=_cookies())
    assert response.status_code == 200
    rows = response.json()["instances"]
    assert len(rows) == 1
    assert rows[0]["nome"] == "TV SEIMP"
    assert rows[0]["setor"] == "SEIMP"
    assert rows[0]["online"] is True


@pytest.mark.parametrize("method,suffix", [("PUT", ""), ("POST", "/atualizar")])
def test_save_config_broadcasts_target_client(monkeypatch, method, suffix):
    pushed = []

    monkeypatch.setattr(
        painel_remote_routes.svc,
        "upsert_config",
        lambda cid, payload, actor: {
            "payload": payload,
            "updatedAt": "2026-04-01 10:00:00",
            "updatedBy": actor,
        },
    )
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "push_config_update",
        lambda cid, payload=None, sector=None: pushed.append(
            {"clientId": cid, "payload": payload, "sector": sector}
        ),
    )
    response = _client().request(
        method,
        "/api/admin/painel/config/client-abc-1234" + suffix,
        cookies=_cookies(),
        json={"payload": {"sector": "SEFOC", "columnCount": 1, "columns": []}},
    )
    assert response.status_code == 200
    assert pushed[0]["clientId"] == "client-abc-1234"
    assert pushed[0]["payload"]["sector"] == "SEFOC"


def test_push_config_update_emits_target_client_id(monkeypatch):
    sent = []
    monkeypatch.setattr(
        "routers.realtime.schedule_broadcast",
        lambda message: sent.append(message),
    )
    from services.painel_remote_config_service import push_config_update

    push_config_update(
        "client-abc-1234",
        payload={"sector": "SEFOC"},
        sector="SEFOC",
    )
    assert sent[0]["type"] == "painel_config_update"
    assert sent[0]["target_client_id"] == "client-abc-1234"
    assert sent[0]["payload"]["sector"] == "SEFOC"


@pytest.mark.parametrize("method,suffix", [("PUT", ""), ("POST", "/atualizar")])
def test_save_instance_sector_pushes_update(monkeypatch, method, suffix):
    pushed = []
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "update_instance_profile",
        lambda *a, **k: {
            "clientId": "client-abc-1234",
            "nome": "TV SEPAC",
            "setor": "SEPAC",
            "descricao": "Corredor",
        },
    )
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "merge_config_sector",
        lambda *a, **k: {"payload": {"sector": "SEPAC"}},
    )
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "push_config_update",
        lambda cid, payload=None, sector=None: pushed.append(
            {"clientId": cid, "payload": payload, "sector": sector}
        ),
    )
    response = _client().request(
        method,
        "/api/admin/painel/instances/client-abc-1234" + suffix,
        cookies=_cookies(),
        json={"nome": "TV SEPAC", "setor": "SEPAC", "descricao": "Corredor"},
    )
    assert response.status_code == 200
    assert pushed[0]["clientId"] == "client-abc-1234"
    assert pushed[0]["payload"]["sector"] == "SEPAC"
    assert pushed[0]["sector"] == "SEPAC"


def test_put_config_forbidden_for_other_ponto():
    response = _client().put(
        "/api/admin/painel/config/client-abc-1234",
        cookies=_cookies(222222),
        json={"payload": {"sector": "SEFOC"}},
    )
    assert response.status_code == 403


@pytest.mark.parametrize("kind,body", [
    ("config", {"payload": {"sector": "SEFOC"}}),
    ("instances", {"nome": "TV", "setor": "SEFOC"}),
])
@pytest.mark.parametrize("ponto", [None, 222222])
def test_post_update_requires_authorized_session(kind, body, ponto, monkeypatch):
    def reject_write(*args, **kwargs):
        pytest.fail("Sessão não autorizada não pode gravar")

    monkeypatch.setattr(painel_remote_routes.svc, "upsert_config", reject_write)
    monkeypatch.setattr(painel_remote_routes.svc, "update_instance_profile", reject_write)
    response = _client().post(
        f"/api/admin/painel/{kind}/client-abc-1234/atualizar",
        cookies=_cookies(ponto) if ponto is not None else {},
        json=body,
    )
    assert response.status_code == 403


@pytest.mark.parametrize("kind", ["config", "instances"])
def test_post_update_rejects_form_content(kind):
    response = _client().post(
        f"/api/admin/painel/{kind}/client-abc-1234/atualizar",
        cookies=_cookies(),
        content="sector=SEFOC",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 422


@pytest.mark.parametrize("kind,body", [
    ("config", {"payload": {"sector": "SEFOC"}}),
    ("instances", {"nome": "TV"}),
])
def test_post_update_keeps_api_middleware_and_admin_guard(kind, body, monkeypatch):
    from security.api_auth import APIAccessMiddleware

    app = FastAPI()
    app.include_router(painel_remote_routes.router)
    app.add_middleware(APIAccessMiddleware)
    monkeypatch.setattr(
        "security.user_permissions.resolve_effective_permissions",
        lambda *args, **kwargs: {"sb_dashboard_setor": True},
    )
    monkeypatch.setattr(
        "services.user_registered_ips_service.user_ip_is_registered",
        lambda ponto, ip: ponto in (918713, 222222) and ip == "127.0.0.1",
    )
    monkeypatch.setattr(
        painel_remote_routes.svc, "upsert_config",
        lambda cid, payload, actor: {"payload": payload, "updatedBy": actor},
    )
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *args, **kwargs: None)
    monkeypatch.setattr(painel_remote_routes.svc, "update_instance_profile", lambda cid, **kwargs: {"clientId": cid})
    monkeypatch.setattr(painel_remote_routes.svc, "push_config_update", lambda *args, **kwargs: None)
    client = TestClient(app, client=("127.0.0.1", 50000))
    path = f"/api/admin/painel/{kind}/client-abc-1234/atualizar"

    assert client.post(path, json=body).status_code == 403
    assert client.post(path, json=body, cookies=_cookies(222222)).status_code == 403
    response = client.post(path, json=body, cookies=_cookies())
    assert response.status_code == 200
    if kind == "config":
        assert response.json()["updatedBy"] == "918713"


def test_admin_painel_path_is_not_master_only():
    from security.api_auth import _is_admin_api

    assert _is_admin_api("/api/admin/secret") is True
    assert _is_admin_api("/api/admin/painel/instances") is False
    assert _is_admin_api("/api/admin/painel/config/abc") is False
    assert _is_admin_api("/api/admin/painel/presets") is False


def test_presets_forbidden_for_other_ponto():
    response = _client().get("/api/admin/painel/presets", cookies=_cookies(111111))
    assert response.status_code == 403


def test_preset_crud(monkeypatch):
    store = []

    def fake_list():
        return list(store)

    def fake_create(nome, payload, actor):
        row = {
            "id": len(store) + 1,
            "nome": nome,
            "payload": payload,
            "updatedAt": "2026-04-01 10:00:00",
            "updatedBy": actor,
        }
        store.append(row)
        return row

    def fake_delete(pid):
        before = len(store)
        store[:] = [row for row in store if row["id"] != pid]
        return len(store) < before or True

    monkeypatch.setattr(painel_remote_routes.svc, "list_presets", fake_list)
    monkeypatch.setattr(painel_remote_routes.svc, "create_preset", fake_create)
    monkeypatch.setattr(painel_remote_routes.svc, "delete_preset", fake_delete)

    client = _client()
    created = client.post(
        "/api/admin/painel/presets",
        cookies=_cookies(),
        json={
            "nome": "TV SEFOC vermelho",
            "payload": {"models": {"high": "v79-red"}, "entryAnimation": "fx-iris"},
        },
    )
    assert created.status_code == 200
    assert created.json()["preset"]["nome"] == "TV SEFOC vermelho"
    listed = client.get("/api/admin/painel/presets", cookies=_cookies())
    assert listed.status_code == 200
    assert len(listed.json()["presets"]) == 1
    deleted = client.delete("/api/admin/painel/presets/1", cookies=_cookies())
    assert deleted.status_code == 200


def test_hello_http_heartbeat_lists_panel_without_websocket(monkeypatch):
    """Painel pela internet (sem WS) aparece pela presença do hello HTTP."""
    upserts = []
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "upsert_instance",
        lambda cid, **kw: upserts.append((cid, kw)),
    )
    monkeypatch.setattr("routers.realtime.manager", _NoWsManager(), raising=False)
    monkeypatch.setattr(painel_remote_routes.svc, "fetch_instances_map", lambda ids: {})
    client = _client()
    body = {"clientId": "client-web-1234", "route": "setor-moderno", "sector": "SEFOC"}
    assert client.post("/api/painel/hello", json=body).status_code == 200
    # Heartbeat repetido sem mudança não grava de novo no MySQL.
    assert client.post("/api/painel/hello", json=body).status_code == 200
    assert len(upserts) == 1

    response = client.get("/api/admin/painel/instances", cookies=_cookies())
    rows = response.json()["instances"]
    assert [row["clientId"] for row in rows] == ["client-web-1234"]
    assert rows[0]["online"] is True
    assert rows[0]["via"] == "http"
    assert rows[0]["route"] == "setor-moderno"
    assert rows[0]["setor"] == "SEFOC"


def test_two_panels_same_computer_listed_separately(monkeypatch):
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr("routers.realtime.manager", _NoWsManager(), raising=False)
    monkeypatch.setattr(painel_remote_routes.svc, "fetch_instances_map", lambda ids: {})
    client = _client()
    client.post(
        "/api/painel/hello",
        json={"clientId": "client-pc1-1234", "route": "setor-moderno", "sector": "SEFOC", "slot": 1},
    )
    client.post(
        "/api/painel/hello",
        json={"clientId": "client-pc1-1234-p2", "route": "tablet", "sector": "SEIMP", "slot": 2},
    )
    rows = client.get("/api/admin/painel/instances", cookies=_cookies()).json()["instances"]
    assert [(row["clientId"], row["slot"]) for row in rows] == [
        ("client-pc1-1234", 1),
        ("client-pc1-1234-p2", 2),
    ]
    assert {row["ip"] for row in rows} == {"127.0.0.1"}


def test_bye_removes_panel_from_list(monkeypatch):
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr("routers.realtime.manager", _NoWsManager(), raising=False)
    monkeypatch.setattr(painel_remote_routes.svc, "fetch_instances_map", lambda ids: {})
    client = _client()
    client.post("/api/painel/hello", json={"clientId": "client-bye-1234", "route": "setor"})
    assert client.post("/api/painel/bye", json={"clientId": "client-bye-1234"}).status_code == 200
    rows = client.get("/api/admin/painel/instances", cookies=_cookies()).json()["instances"]
    assert rows == []


def test_ws_and_http_presence_merge_into_one_row(monkeypatch):
    class WsManager:
        @staticmethod
        def get_painel_instances():
            return [
                {"clientId": "client-mix-1234", "route": "setor", "sector": "SEFOC", "ip": "10.12.0.10", "slot": 1}
            ]

    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr("routers.realtime.manager", WsManager(), raising=False)
    monkeypatch.setattr(painel_remote_routes.svc, "fetch_instances_map", lambda ids: {})
    client = _client()
    client.post("/api/painel/hello", json={"clientId": "client-mix-1234", "route": "setor"})
    rows = client.get("/api/admin/painel/instances", cookies=_cookies()).json()["instances"]
    assert len(rows) == 1
    assert rows[0]["via"] == "ws"
    # IP do hello HTTP (resolvido pelo proxy) prevalece sobre o do socket.
    assert rows[0]["ip"] == "127.0.0.1"


def test_presence_expires_after_ttl():
    painel_presence.record("client-old-1234", route="setor", now=1000.0)
    assert painel_presence.list_recent(now=1000.0 + painel_presence.PRESENCE_TTL_SECONDS - 1)
    assert painel_presence.list_recent(now=1000.0 + painel_presence.PRESENCE_TTL_SECONDS + 1) == []


def test_presence_persists_on_change_or_interval():
    assert painel_presence.record("client-per-1234", route="setor", now=0.0) is True
    assert painel_presence.record("client-per-1234", route="setor", now=30.0) is False
    assert painel_presence.record("client-per-1234", route="tablet", now=60.0) is True
    assert painel_presence.record("client-per-1234", route="tablet", now=90.0) is False
    assert (
        painel_presence.record(
            "client-per-1234",
            route="tablet",
            now=60.0 + painel_presence.PERSIST_INTERVAL_SECONDS,
        )
        is True
    )


def test_ws_disconnect_drops_http_presence():
    from routers.realtime import ConnectionManager

    mgr = ConnectionManager()
    ws = object()
    mgr.active_connections.append({"ws": ws, "painel_client_id": "client-ws-1234"})
    painel_presence.record("client-ws-1234", route="setor")
    mgr.disconnect(ws)  # type: ignore[arg-type]
    assert painel_presence.list_recent() == []


def test_panel_self_config_saves_device_config(monkeypatch):
    saved = []
    pushed = []
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "upsert_config",
        lambda cid, payload, actor: saved.append((cid, payload, actor))
        or {"payload": payload, "updatedAt": None, "updatedBy": actor},
    )
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "push_config_update",
        lambda cid, payload=None, sector=None: pushed.append(cid),
    )
    painel_remote_routes._self_config_hits.clear()
    payload = {
        "sector": "SEFOC",
        "columns": [],
        "cardLaunch": {"enabled": True, "identityMode": "ponto"},
    }
    response = _client().post(
        "/api/painel/config",
        json={"clientId": "client-dev-1234", "payload": payload},
    )
    assert response.status_code == 200
    assert saved[0][0] == "client-dev-1234"
    assert saved[0][1]["cardLaunch"] == {"enabled": True, "identityMode": "ponto"}
    assert saved[0][2].startswith("painel@")
    assert pushed == ["client-dev-1234"]


def test_panel_self_config_rejects_bad_payload_and_rate_limits(monkeypatch):
    monkeypatch.setattr(
        painel_remote_routes.svc,
        "upsert_config",
        lambda cid, payload, actor: {"payload": payload, "updatedAt": None, "updatedBy": actor},
    )
    monkeypatch.setattr(painel_remote_routes.svc, "upsert_instance", lambda *a, **k: None)
    monkeypatch.setattr(painel_remote_routes.svc, "push_config_update", lambda *a, **k: None)
    painel_remote_routes._self_config_hits.clear()
    client = _client()
    assert client.post("/api/painel/config", json={"clientId": "abc", "payload": {"sector": "X"}}).status_code == 400
    assert client.post("/api/painel/config", json={"clientId": "client-rl-1234", "payload": []}).status_code == 400
    assert client.post("/api/painel/config", json={"clientId": "client-rl-1234", "payload": {"sector": ""}}).status_code == 400
    big = {"sector": "SEFOC", "x": "a" * (painel_remote_routes._SELF_CONFIG_MAX_BYTES + 1)}
    assert client.post("/api/painel/config", json={"clientId": "client-rl-1234", "payload": big}).status_code == 413
    codes = [
        client.post(
            "/api/painel/config",
            json={"clientId": "client-rl-1234", "payload": {"sector": "SEFOC"}},
        ).status_code
        for _ in range(painel_remote_routes._SELF_CONFIG_PER_MINUTE + 1)
    ]
    assert codes[-1] == 429
    assert codes[:-1] == [200] * painel_remote_routes._SELF_CONFIG_PER_MINUTE
