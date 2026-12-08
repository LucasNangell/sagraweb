from __future__ import annotations

import asyncio
from contextlib import contextmanager

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from configuracoes_permissions import (
    CONFIG_PERMISSION_KEYS, CONFIG_TABS, PAGE_PERMISSION,
    configuration_api_tabs, has_configuration_access,
)
from routers import ip_admin_routes as ip_routes
from routers.admin_system_routes import require_admin_config_access
from routers.user_admin_routes import UserPermissionsUpdate
from security.api_auth import APIAccessMiddleware
from security.spa_access import has_screen_access_for_spa_path
from security.user_permissions import _row_to_permissions, upsert_user_permissions


class FakeCursor:
    def __init__(self, row):
        self.row = row
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.row


def _patch_cursor(monkeypatch, cursor):
    @contextmanager
    def fake_cursor():
        yield cursor
    monkeypatch.setattr(ip_routes.db, "cursor", fake_cursor)


@pytest.mark.parametrize("tab", CONFIG_TABS)
def test_page_and_tab_must_both_be_granted(tab):
    assert not has_configuration_access({"sb_admin_ips": True, "sb_configuracoes": True}, tab)
    assert not has_configuration_access({PAGE_PERMISSION: True}, tab)
    assert not has_configuration_access({f"cfg_{tab}": True}, tab)
    assert has_configuration_access({PAGE_PERMISSION: True, f"cfg_{tab}": True}, tab)


def test_spa_permission_is_independent():
    assert not has_screen_access_for_spa_path("/admin/configuracoes", {"sb_admin_ips": True})
    assert has_screen_access_for_spa_path("/admin/configuracoes", {PAGE_PERMISSION: True})


def test_schema_migrations_default_all_configuration_flags_to_denied():
    from ip_permissions_schema import _EXTRA_COLUMNS
    from user_auth_schema import _USER_PERMISSIONS_EXTRA_COLUMNS
    for columns in (_EXTRA_COLUMNS, _USER_PERMISSIONS_EXTRA_COLUMNS):
        ddl = dict(columns)
        for key in CONFIG_PERMISSION_KEYS:
            assert "NOT NULL DEFAULT 0" in ddl[key]


@pytest.mark.parametrize("existing", [None, {"id": 7}])
def test_terminal_saves_every_configuration_flag(monkeypatch, existing):
    cursor = FakeCursor(existing)
    _patch_cursor(monkeypatch, cursor)
    payload = ip_routes.IPPermission(ip="10.9.8.7", **dict.fromkeys(CONFIG_PERMISSION_KEYS, True))
    asyncio.run(ip_routes.add_ip(payload))
    sql, params = next((s, p) for s, p in cursor.executed if s.startswith(("INSERT INTO ip_permissions", "UPDATE ip_permissions")))
    assert sql.count("%s") == len(params)
    for key in CONFIG_PERMISSION_KEYS:
        assert key in sql
    assert all(params[-16:]) if existing is None else all(params[-17:-1])


def test_configuration_flags_round_trip_and_default_denied(monkeypatch):
    for key in CONFIG_PERMISSION_KEYS:
        assert getattr(ip_routes.IPPermission(ip="10.0.0.1"), key) is False
        assert key in UserPermissionsUpdate.model_fields
    raw = {key: index % 2 for index, key in enumerate(CONFIG_PERMISSION_KEYS)}
    perms = _row_to_permissions(raw, 123)
    response = ip_routes._to_permissions_response(perms).model_dump()
    assert {key: response[key] for key in raw} == {key: bool(value) for key, value in raw.items()}
    calls = []
    monkeypatch.setattr("security.user_permissions.db.execute_query", lambda sql, params: calls.append((sql, params)))
    upsert_user_permissions(123, raw)
    sql, params = calls[0]
    assert sql.count("%s") == len(params)
    assert all(key in sql for key in CONFIG_PERMISSION_KEYS)


@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("grant", ["none", "legacy", "page", "tab", "other_tab", "both"])
def test_api_requires_page_and_matching_tab(monkeypatch, session_cookies, method, grant):
    perms = {"sb_inicio": True}
    if grant == "legacy":
        perms.update(sb_admin_ips=True, sb_configuracoes=True, sb_gerencia=True)
    if grant in ("page", "both", "other_tab"):
        perms[PAGE_PERMISSION] = True
    if grant in ("tab", "both"):
        perms["cfg_gerencia"] = True
    if grant == "other_tab":
        perms["cfg_papelaria"] = True
    monkeypatch.setattr("security.api_auth.is_master_client", lambda request: False)
    monkeypatch.setattr("routers.admin_system_routes.is_master_client", lambda request: False)
    monkeypatch.setattr("security.user_permissions.resolve_effective_permissions", lambda *args, **kwargs: perms)
    monkeypatch.setattr("config_manager.config_manager.is_development", lambda: True)
    app = FastAPI()
    app.add_middleware(APIAccessMiddleware)

    @app.api_route("/api/admin/system/gerencia-settings", methods=["GET", "PUT"])
    @app.api_route("/sagra/api/admin/system/gerencia-settings", methods=["GET", "PUT"])
    def config(_session=Depends(require_admin_config_access)):
        return {"ok": True}

    @app.get("/api/admin/secret")
    def admin():
        return {"ok": True}

    with TestClient(app, cookies=session_cookies, client=("127.0.0.1", 50000)) as client:
        for prefix in ("", "/sagra"):
            response = client.request(method, f"{prefix}/api/admin/system/gerencia-settings")
            assert response.status_code == (200 if grant == "both" else 403)
        assert client.get("/api/admin/secret").status_code == 403


def test_shared_reads_do_not_allow_changing_other_tabs():
    assert configuration_api_tabs("/api/papelaria/admin/variaveis", "GET") == ("variaveis", "papelaria")
    assert configuration_api_tabs("/api/papelaria/admin/variaveis", "PUT") == ("variaveis",)
    assert configuration_api_tabs("/api/papelaria/admin/redes", "PUT") == ("redes_sociais",)
    assert configuration_api_tabs("/api/admin/users/123/permissions", "PUT") == ()


def test_all_system_configuration_routes_have_tab_mapping():
    from routers.admin_system_routes import router
    for route in router.routes:
        for method in route.methods:
            assert configuration_api_tabs(route.path, method), (route.path, method)
