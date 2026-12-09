"""Rotas e schema do letreiro remoto."""
from datetime import datetime, timedelta

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from letreiro_schema import (
    CREATE_TAB_LETREIRO_CONFIG,
    CREATE_TAB_LETREIRO_DISPOSITIVO,
    CREATE_TAB_LETREIRO_GRUPO,
    CREATE_TAB_LETREIRO_GRUPO_MEMBRO,
    CREATE_TAB_LETREIRO_INSTANCIA,
    HOST_USER_PRIMARY_KEY,
    hostname_only_unique_names,
    needs_host_user_primary,
)
from routers import letreiro_routes
from security.session_auth import SessionData

# Nos testes das rotas o middleware não roda: este cabeçalho de teste simula a sessão
# que o middleware já teria validado (ponto do usuário autenticado).
ADMIN = {"X-Test-Ponto": "918713"}
OTHER = {"X-Test-Ponto": "50001"}


def _client():
    app = FastAPI()

    @app.middleware("http")
    async def fake_session(request: Request, call_next):
        ponto = request.headers.get("X-Test-Ponto")
        if ponto:
            request.state.sagra_session = SessionData(int(ponto), "Teste", "10.0.0.1", 0, "local")
        return await call_next(request)

    app.include_router(letreiro_routes.router)
    return TestClient(app)


def test_schema_sql_creates_letreiro_tables():
    assert "CREATE TABLE IF NOT EXISTS tabLetreiroInstancia" in CREATE_TAB_LETREIRO_INSTANCIA
    assert "PRIMARY KEY (HostName, WindowsUser)" in CREATE_TAB_LETREIRO_INSTANCIA
    assert "Nome VARCHAR(128) NOT NULL DEFAULT ''" in CREATE_TAB_LETREIRO_INSTANCIA
    assert "Setor VARCHAR(128) NOT NULL DEFAULT ''" in CREATE_TAB_LETREIRO_INSTANCIA
    assert "CREATE TABLE IF NOT EXISTS tabLetreiroConfig" in CREATE_TAB_LETREIRO_CONFIG
    assert "Payload JSON NOT NULL" in CREATE_TAB_LETREIRO_CONFIG
    assert "CREATE TABLE IF NOT EXISTS tabLetreiroDispositivo" in CREATE_TAB_LETREIRO_DISPOSITIVO
    assert "UNIQUE KEY uk_letreiro_dispositivo_token (TokenHash)" in CREATE_TAB_LETREIRO_DISPOSITIVO
    assert "CREATE TABLE IF NOT EXISTS tabLetreiroGrupo" in CREATE_TAB_LETREIRO_GRUPO
    assert "UNIQUE KEY uk_letreiro_grupo_nome" in CREATE_TAB_LETREIRO_GRUPO
    assert "CREATE TABLE IF NOT EXISTS tabLetreiroGrupoMembro" in CREATE_TAB_LETREIRO_GRUPO_MEMBRO
    assert "PRIMARY KEY (GrupoId, HostName, WindowsUser)" in CREATE_TAB_LETREIRO_GRUPO_MEMBRO
    assert "ON DELETE CASCADE" in CREATE_TAB_LETREIRO_GRUPO_MEMBRO
    assert "ON UPDATE CURRENT_TIMESTAMP" not in CREATE_TAB_LETREIRO_INSTANCIA


def test_host_user_primary_needed_when_host_only():
    assert HOST_USER_PRIMARY_KEY == ("HostName", "WindowsUser")
    assert needs_host_user_primary([("PRIMARY", ("HostName",), 0)]) is True
    assert needs_host_user_primary([("PRIMARY", HOST_USER_PRIMARY_KEY, 0)]) is False
    assert needs_host_user_primary([]) is True
    assert hostname_only_unique_names(
        [
            ("PRIMARY", HOST_USER_PRIMARY_KEY, 0),
            ("uk_host", ("HostName",), 0),
            ("idx_letreiro_instancia_seen", ("LastSeen",), 1),
        ]
    ) == ["uk_host"]


def test_heartbeat_upserts_instance(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC1", "windowsUser": r"REDECAMARA\fulano", "version": "2.4.0", "ponto": "123"},
    )
    assert response.status_code == 200
    inserts = [c for c in calls if "INSERT INTO tabLetreiroInstancia" in c[0]]
    assert inserts
    assert inserts[0][1] == ("PC1", r"REDECAMARA\fulano", "2.4.0", "123")


def test_list_painel_presets(monkeypatch):
    monkeypatch.setattr(
        letreiro_routes,
        "_list_painel_presets",
        lambda: [{"id": 3, "nome": "TV SEFOC", "payload": {"cardStyle": {"entryAnimation": "fx-mercury"}}}],
    )
    response = _client().get("/api/letreiro/painel-presets")
    assert response.status_code == 200
    assert response.json()["presets"][0]["nome"] == "TV SEFOC"


def test_get_config_returns_payload(monkeypatch):
    monkeypatch.setattr(
        letreiro_routes.db,
        "execute_query",
        lambda sql, params=None: [{
            "Payload": '{"ponto":"9","apiBaseUrl":"https://evil","password":"x","board":{"sector":"SEFOC"}}',
            "UpdatedAt": None,
            "UpdatedBy": "p_918713",
        }],
    )
    response = _client().get("/api/letreiro/config", params={"host": "PC1", "user": "fulano"})
    assert response.status_code == 200
    # Conexão e credenciais salvas por versões antigas nunca chegam ao widget.
    assert response.json()["payload"] == {"board": {"sector": "SEFOC"}}


def test_get_config_empty(monkeypatch):
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda *a, **k: [])
    response = _client().get("/api/letreiro/config", params={"host": "PC1", "user": "fulano"})
    assert response.status_code == 200
    assert response.json()["payload"] is None


def test_instances_forbidden_for_non_admin():
    response = _client().get(
        "/api/letreiro/instances",
        headers=OTHER,
    )
    assert response.status_code == 403


def test_instances_lists_online(monkeypatch):
    monkeypatch.setattr(
        letreiro_routes.db,
        "execute_query",
        lambda *a, **k: [
            {
                "HostName": "PC1",
                "WindowsUser": "fulano",
                "Version": "2.4.0",
                "Ponto": "10",
                "LastSeen": datetime.now(),
                "ConfigHost": "PC1",
            },
            {
                "HostName": "PC2",
                "WindowsUser": "beltrano",
                "Version": "2.3.3",
                "Ponto": "",
                "LastSeen": datetime.now() - timedelta(minutes=10),
                "ConfigHost": None,
            },
        ],
    )
    response = _client().get(
        "/api/letreiro/instances",
        headers=ADMIN,
    )
    assert response.status_code == 200
    items = response.json()["instances"]
    assert items[0]["online"] is True
    assert items[0]["hasConfig"] is True
    assert items[1]["online"] is False
    assert items[1]["hasConfig"] is False


def test_instances_lists_two_users_on_same_host(monkeypatch):
    monkeypatch.setattr(
        letreiro_routes.db,
        "execute_query",
        lambda *a, **k: [
            {
                "HostName": "PC-SALA",
                "WindowsUser": r"REDECAMARA\ana",
                "Nome": "Ana Souza",
                "Setor": "SEFOC",
                "Version": "2.18.0",
                "Ponto": "654321",
                "LastSeen": datetime.now(),
                "ConfigHost": "PC-SALA",
            },
            {
                "HostName": "PC-SALA",
                "WindowsUser": r"REDECAMARA\bruno",
                "Nome": "Bruno Alves",
                "Setor": "Papelaria",
                "Version": "2.18.0",
                "Ponto": "654321",
                "LastSeen": datetime.now(),
                "ConfigHost": None,
            },
        ],
    )
    response = _client().get(
        "/api/letreiro/instances",
        headers=ADMIN,
    )
    assert response.status_code == 200
    items = response.json()["instances"]
    assert len(items) == 2
    assert items[0]["hostName"] == "PC-SALA"
    assert items[1]["hostName"] == "PC-SALA"
    assert items[0]["windowsUser"] == r"REDECAMARA\ana"
    assert items[1]["windowsUser"] == r"REDECAMARA\bruno"
    assert items[0]["nome"] == "Ana Souza"
    assert items[1]["nome"] == "Bruno Alves"


def test_instances_online_is_per_user_not_host(monkeypatch):
    now = datetime.now()
    monkeypatch.setattr(
        letreiro_routes.db,
        "execute_query",
        lambda *a, **k: [
            {
                "HostName": "PC-SALA",
                "WindowsUser": r"REDECAMARA\ana",
                "Nome": "Ana Souza",
                "Setor": "SEFOC",
                "Version": "2.25.0",
                "Ponto": "654321",
                "LastSeen": now,
                "ConfigHost": "PC-SALA",
            },
            {
                "HostName": "PC-SALA",
                "WindowsUser": r"REDECAMARA\bruno",
                "Nome": "Bruno Alves",
                "Setor": "Papelaria",
                "Version": "2.25.0",
                "Ponto": "654321",
                "LastSeen": now - timedelta(minutes=10),
                "ConfigHost": "PC-SALA",
            },
        ],
    )
    response = _client().get(
        "/api/letreiro/instances",
        headers=ADMIN,
    )
    assert response.status_code == 200
    items = {row["windowsUser"]: row["online"] for row in response.json()["instances"]}
    assert items[r"REDECAMARA\ana"] is True
    assert items[r"REDECAMARA\bruno"] is False


def test_heartbeat_updates_only_matching_user(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "FROM tabLetreiroInstancia" in sql and "SELECT" in sql and "INSERT" not in sql:
            return [
                {"HostName": "PC-SALA", "WindowsUser": "ana"},
                {"HostName": "PC-SALA", "WindowsUser": "bruno"},
            ]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC-SALA", "windowsUser": r"REDECAMARA\ana", "version": "2.25.1", "ponto": "654321"},
    )
    assert response.status_code == 200
    updates = [c for c in calls if c[0].strip().startswith("UPDATE tabLetreiroInstancia")]
    inserts = [c for c in calls if "INSERT INTO tabLetreiroInstancia" in c[0]]
    assert updates
    assert not inserts
    assert updates[0][1][2] == "PC-SALA"
    assert updates[0][1][3] == "ana"


def test_heartbeat_inserts_sibling_user_on_same_host(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "FROM tabLetreiroInstancia" in sql and "SELECT" in sql and "INSERT" not in sql:
            return [{"HostName": "PC-SALA", "WindowsUser": "ana"}]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC-SALA", "windowsUser": r"REDECAMARA\bruno", "version": "2.25.1", "ponto": "654321"},
    )
    assert response.status_code == 200
    updates = [c for c in calls if c[0].strip().startswith("UPDATE tabLetreiroInstancia")]
    inserts = [c for c in calls if "INSERT INTO tabLetreiroInstancia" in c[0]]
    assert not updates
    assert inserts
    assert inserts[0][1][1] == r"REDECAMARA\bruno"


def test_heartbeat_keeps_same_host_different_users(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    client = _client()
    first = client.post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC-SALA", "windowsUser": r"REDECAMARA\ana", "version": "2.18.0", "ponto": "654321"},
    )
    second = client.post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC-SALA", "windowsUser": r"REDECAMARA\bruno", "version": "2.18.0", "ponto": "654321"},
    )
    assert first.status_code == 200
    assert second.status_code == 200
    inserts = [c for c in calls if "INSERT INTO tabLetreiroInstancia" in c[0]]
    users = [c[1][1] for c in inserts]
    assert users == [r"REDECAMARA\ana", r"REDECAMARA\bruno"]
    assert all(c[1][0] == "PC-SALA" for c in inserts)


def test_put_config_rejected_without_admin(monkeypatch):
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda *a, **k: [])
    response = _client().put(
        "/api/letreiro/config",
        json={
            "windowsUser": "outro",
            "hostName": "PC1",
            "targetUser": "fulano",
            "payload": {"ponto": "1"},
        },
    )
    assert response.status_code == 403


def test_put_config_apply_to_all(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "FROM tabLetreiroInstancia" in sql and "INSERT" not in sql:
            return [
                {"HostName": "PC1", "WindowsUser": "a"},
                {"HostName": "PC2", "WindowsUser": "b"},
            ]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().put(
        "/api/letreiro/config",
        headers=ADMIN,
        json={"windowsUser": "P_918713", "applyToAll": True, "payload": {"ponto": "7"}},
    )
    assert response.status_code == 200
    assert response.json()["updated"] == 2
    inserts = [c for c in calls if c[1] and len(c[1]) == 4]
    assert len(inserts) == 2
    assert inserts[0][1][0] == "PC1"
    assert inserts[1][1][0] == "PC2"


def test_put_config_one_user_does_not_touch_others(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    payload = {
        "board": {
            "sector": "Papelaria",
            "showOs": True,
            "showSp": False,
            "columns": [{"id": "col_0", "title": "Em Execução", "statuses": ["Em Execução"]}],
        },
        "window": {"width": 900, "opacity": 0.8, "speedPxPerSec": 60},
    }
    response = _client().put(
        "/api/letreiro/config",
        headers=ADMIN,
        json={
            "windowsUser": "P_918713",
            "applyToAll": False,
            "hostName": "PC-ALVO",
            "targetUser": "usr_sefoc",
            "payload": payload,
        },
    )
    assert response.status_code == 200
    assert response.json()["updated"] == 1
    assert not any("FROM tabLetreiroInstancia" in (c[0] or "") for c in calls)
    inserts = [c for c in calls if c[1] and len(c[1]) == 4]
    assert len(inserts) == 1
    assert inserts[0][1][0] == "PC-ALVO"
    assert inserts[0][1][1] == "usr_sefoc"
    stored = inserts[0][1][2]
    assert "Papelaria" in stored
    assert "col_0" in stored
    assert "900" in stored


def test_put_instance_profile_forbidden():
    response = _client().put(
        "/api/letreiro/instances",
        json={"windowsUser": "outro", "hostName": "PC1", "targetUser": "fulano", "nome": "Ana", "setor": "SEFOC"},
    )
    assert response.status_code == 403


def test_put_instance_profile_updates_nome_setor(monkeypatch):
    calls = []

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "SELECT HostName FROM tabLetreiroInstancia" in sql:
            return [{"HostName": "PC1"}]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().put(
        "/api/letreiro/instances",
        headers=ADMIN,
        json={
            "windowsUser": "P_918713",
            "hostName": "PC1",
            "targetUser": r"REDECAMARA\fulano",
            "nome": "Ana Silva",
            "setor": "SEFOC",
        },
    )
    assert response.status_code == 200
    updates = [c for c in calls if c[0].strip().startswith("UPDATE")]
    assert updates
    assert updates[0][1] == ("Ana Silva", "SEFOC", "PC1", r"REDECAMARA\fulano")


def test_groups_forbidden_for_non_admin():
    response = _client().get(
        "/api/letreiro/groups",
        headers=OTHER,
    )
    assert response.status_code == 403


def test_create_and_list_groups(monkeypatch):
    calls = []
    members_store: dict[int, list[tuple[str, str]]] = {}

    def fake_tx(ops):
        class Cursor:
            lastrowid = 0

            def execute(self, sql, params=None):
                calls.append((sql, params))
                if "INSERT INTO tabLetreiroGrupo" in sql and "Membro" not in sql:
                    self.lastrowid = 7
                if "DELETE FROM tabLetreiroGrupoMembro" in sql:
                    members_store[int(params[0])] = []
                if "INSERT INTO tabLetreiroGrupoMembro" in sql:
                    gid, host, user = params
                    members_store.setdefault(int(gid), []).append((host, user))

            @property
            def rowcount(self):
                return 1

        return [ops[0](Cursor())]

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "FROM tabLetreiroGrupoMembro" in sql:
            gid = int(params[0]) if params else 0
            return [
                {"HostName": host, "WindowsUser": user}
                for host, user in members_store.get(gid, [])
            ]
        if "FROM tabLetreiroGrupo" in sql and "INSERT" not in sql and "UPDATE" not in sql:
            return [{
                "Id": 7,
                "Nome": "SEFOC",
                "CreatedBy": "P_918713",
                "UpdatedBy": "P_918713",
                "CreatedAt": None,
                "UpdatedAt": None,
            }]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_transaction", fake_tx)
    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)

    create = _client().post(
        "/api/letreiro/groups",
        headers=ADMIN,
        json={
            "windowsUser": "P_918713",
            "name": "SEFOC",
            "members": [
                {"hostName": "PC1", "windowsUser": "ana"},
                {"hostName": "PC2", "windowsUser": "bruno"},
                {"hostName": "PC1", "windowsUser": "ANA"},
            ],
        },
    )
    assert create.status_code == 200
    assert create.json()["id"] == 7
    assert members_store[7] == [("PC1", "ana"), ("PC2", "bruno")]

    listed = _client().get(
        "/api/letreiro/groups",
        headers=ADMIN,
    )
    assert listed.status_code == 200
    groups = listed.json()["groups"]
    assert len(groups) == 1
    assert groups[0]["name"] == "SEFOC"
    assert len(groups[0]["members"]) == 2


def test_member_can_belong_to_multiple_groups(monkeypatch):
    members_store = {
        1: [("PC1", "ana"), ("PC2", "bruno")],
        2: [("PC1", "ana"), ("PC3", "carlos")],
    }

    def fake_exec(sql, params=None):
        if "FROM tabLetreiroGrupoMembro" in sql:
            return [
                {"HostName": host, "WindowsUser": user}
                for host, user in members_store.get(int(params[0]), [])
            ]
        if "FROM tabLetreiroGrupo" in sql and "WHERE Id" not in sql:
            return [
                {"Id": 1, "Nome": "A", "CreatedBy": "", "UpdatedBy": "", "CreatedAt": None, "UpdatedAt": None},
                {"Id": 2, "Nome": "B", "CreatedBy": "", "UpdatedBy": "", "CreatedAt": None, "UpdatedAt": None},
            ]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)
    response = _client().get(
        "/api/letreiro/groups",
        headers=ADMIN,
    )
    assert response.status_code == 200
    groups = {row["name"]: row["members"] for row in response.json()["groups"]}
    assert {"hostName": "PC1", "windowsUser": "ana"} in groups["A"]
    assert {"hostName": "PC1", "windowsUser": "ana"} in groups["B"]


def test_update_and_delete_group(monkeypatch):
    calls = []
    members_store: dict[int, list[tuple[str, str]]] = {5: [("PC1", "ana")]}

    def fake_tx(ops):
        class Cursor:
            def execute(self, sql, params=None):
                calls.append((sql, params))
                if "DELETE FROM tabLetreiroGrupoMembro" in sql:
                    members_store[int(params[0])] = []
                if "INSERT INTO tabLetreiroGrupoMembro" in sql:
                    gid, host, user = params
                    members_store.setdefault(int(gid), []).append((host, user))

        return [ops[0](Cursor())]

    def fake_exec(sql, params=None):
        calls.append((sql, params))
        if "FROM tabLetreiroGrupoMembro" in sql:
            return [
                {"HostName": host, "WindowsUser": user}
                for host, user in members_store.get(int(params[0]), [])
            ]
        if "FROM tabLetreiroGrupo" in sql and "WHERE Id" in sql:
            return [{
                "Id": 5,
                "Nome": "Antigo",
                "CreatedBy": "",
                "UpdatedBy": "",
                "CreatedAt": None,
                "UpdatedAt": None,
            }]
        return []

    monkeypatch.setattr(letreiro_routes.db, "execute_transaction", fake_tx)
    monkeypatch.setattr(letreiro_routes.db, "execute_query", fake_exec)

    updated = _client().put(
        "/api/letreiro/groups/5",
        headers=ADMIN,
        json={
            "windowsUser": "P_918713",
            "name": "Novo",
            "members": [{"hostName": "PC9", "windowsUser": "zoe"}],
        },
    )
    assert updated.status_code == 200
    assert members_store[5] == [("PC9", "zoe")]
    assert any("UPDATE tabLetreiroGrupo" in c[0] and c[1][0] == "Novo" for c in calls)

    deleted = _client().delete(
        "/api/letreiro/groups/5",
        headers=ADMIN,
        params={"windowsUser": "P_918713"},
    )
    assert deleted.status_code == 200
    assert any("DELETE FROM tabLetreiroGrupo WHERE Id" in c[0] for c in calls)


def test_group_members_deduplicate_computer_and_username_independently():
    members = [
        letreiro_routes.StationMember(hostName="PC1", windowsUser=""),
        letreiro_routes.StationMember(hostName="pc1", windowsUser=""),
        letreiro_routes.StationMember(hostName="", windowsUser=r"DOM\ANA"),
        letreiro_routes.StationMember(hostName="", windowsUser="ana"),
    ]
    assert letreiro_routes._normalize_members(members) == [("PC1", ""), ("", r"DOM\ANA")]


def test_user_profile_follows_username_between_computers(monkeypatch):
    rows = [
        {"HostName": "PC2", "WindowsUser": "ana", "LastSeen": datetime.now()},
        {"HostName": "PC1", "WindowsUser": r"DOM\ANA", "Nome": "Ana", "Setor": "SEFOC", "LastSeen": datetime.now()},
        {"HostName": "PC1", "WindowsUser": "bruno", "Nome": "Bruno", "LastSeen": datetime.now()},
    ]
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda *args: rows)
    items = letreiro_routes.list_instances(_actor="p_918713")["instances"]
    assert [(item["nome"], item["setor"]) for item in items] == [("Ana", "SEFOC"), ("Ana", "SEFOC"), ("Bruno", "")]


def test_save_user_profile_updates_all_computers_in_one_transaction(monkeypatch):
    rows = [
        {"HostName": "PC1", "WindowsUser": r"DOM\ana"},
        {"HostName": "PC2", "WindowsUser": "ANA"},
        {"HostName": "PC1", "WindowsUser": "bruno"},
    ]
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda *args: rows)
    updates = []

    class Cursor:
        def execute(self, sql, params):
            updates.append(params)

    monkeypatch.setattr(letreiro_routes.db, "execute_transaction", lambda operations: [op(Cursor()) for op in operations])
    body = letreiro_routes.InstanceProfilePut(windowsUser="", hostName="PC1", targetUser=r"DOM\ana", nome="Ana", setor="SEFOC", byUser=True)
    assert letreiro_routes.put_instance_profile(body, _actor="p_918713") == {"status": "ok"}
    assert updates == [("Ana", "SEFOC", "PC1", r"DOM\ana"), ("Ana", "SEFOC", "PC2", "ANA")]


def test_list_sounds_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(letreiro_routes.letreiro_sounds_service, "SOUNDS_DIR", tmp_path)
    response = _client().get("/api/letreiro/sounds")
    assert response.status_code == 200
    assert response.json() == {"sounds": []}


def test_upload_sound_requires_admin(tmp_path, monkeypatch):
    import base64

    monkeypatch.setattr(letreiro_routes.letreiro_sounds_service, "SOUNDS_DIR", tmp_path)
    payload = b"ID3" + b"\x00" * 64
    response = _client().post(
        "/api/letreiro/sounds",
        headers=OTHER,
        json={"filename": "beep.mp3", "contentBase64": base64.b64encode(payload).decode("ascii")},
    )
    assert response.status_code == 403


def test_upload_get_delete_sound(tmp_path, monkeypatch):
    import base64

    monkeypatch.setattr(letreiro_routes.letreiro_sounds_service, "SOUNDS_DIR", tmp_path)
    payload = b"ID3" + b"\x00" * 200
    response = _client().post(
        "/api/letreiro/sounds",
        headers=ADMIN,
        json={"filename": "alerta.mp3", "contentBase64": base64.b64encode(payload).decode("ascii")},
    )
    assert response.status_code == 200
    sound = response.json()["sound"]
    sound_id = sound["id"]
    assert sound["name"] == "alerta"
    assert sound["size"] == len(payload)

    listed = _client().get("/api/letreiro/sounds")
    assert listed.status_code == 200
    assert listed.json()["sounds"][0]["id"] == sound_id

    downloaded = _client().get(f"/api/letreiro/sounds/{sound_id}")
    assert downloaded.status_code == 200
    assert downloaded.content == payload
    assert "audio/mpeg" in downloaded.headers.get("content-type", "")

    deleted = _client().delete(
        f"/api/letreiro/sounds/{sound_id}",
        headers=ADMIN,
    )
    assert deleted.status_code == 200
    assert _client().get(f"/api/letreiro/sounds/{sound_id}").status_code == 404


def test_upload_rejects_non_mp3(tmp_path, monkeypatch):
    import base64

    monkeypatch.setattr(letreiro_routes.letreiro_sounds_service, "SOUNDS_DIR", tmp_path)
    response = _client().post(
        "/api/letreiro/sounds",
        headers=ADMIN,
        json={
            "filename": "nota.txt",
            "contentBase64": base64.b64encode(b"hello world not audio").decode("ascii"),
        },
    )
    assert response.status_code == 400


def test_command_and_screenshot_routes_no_longer_exist():
    client = _client()
    assert client.get("/api/letreiro/commands", headers=ADMIN).status_code == 404
    assert client.post("/api/letreiro/jobs/run", headers=ADMIN, json={}).status_code == 404
    assert client.post("/api/letreiro/commands/1/run", headers=ADMIN, json={}).status_code == 404
    assert client.get("/api/letreiro/screenshot-capability", headers=ADMIN).status_code == 404
    assert client.post("/api/letreiro/jobs/1/result", json={}).status_code == 404
    assert client.get("/api/letreiro/settings", headers=ADMIN).status_code == 404


def test_pending_job_never_returns_work(monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("a fila removida não deve consultar o banco")

    monkeypatch.setattr(letreiro_routes.db, "execute_query", boom)
    response = _client().get("/api/letreiro/jobs/pending", params={"host": "PC1", "user": "ana"})
    assert response.status_code == 200
    assert response.json() == {"job": None, "pollIntervalSec": letreiro_routes.LEGACY_JOB_POLL_SEC}


def test_sanitize_remote_config_keeps_only_filters_and_appearance():
    clean = letreiro_routes.sanitize_remote_config({
        "ApiBaseUrl": "https://evil.example/api",
        "sslVerify": False,
        "ponto": "918713",
        "password": "segredo",
        "pollIntervalSec": 999,
        "updateSourceDirectory": r"\evil\share",
        "window": {"x": 10, "width": 900, "notificationSound": "beep", "unknown": 1},
        "board": {
            "sector": "SEFOC",
            "columns": [{"id": "c1", "statuses": ["Em Execução"], "items": [{"os": 1}], "script": "x"}],
            "extra": True,
        },
    })
    assert clean == {
        "pollIntervalSec": 120,
        "window": {"width": 900, "notificationSound": "beep"},
        "board": {"sector": "SEFOC", "columns": [{"id": "c1", "statuses": ["Em Execução"]}]},
    }


def test_put_config_strips_connection_fields(monkeypatch):
    calls = []
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda sql, params=None: calls.append((sql, params)) or [])
    response = _client().post(
        "/api/letreiro/config/update",
        headers=ADMIN,
        json={
            "hostName": "PC1",
            "targetUser": "ana",
            "payload": {"apiBaseUrl": "https://evil", "ponto": "1", "board": {"sector": "Papelaria"}},
        },
    )
    assert response.status_code == 200
    stored = [c for c in calls if c[1] and len(c[1]) == 4][0][1][2]
    assert "evil" not in stored and "ponto" not in stored
    assert "Papelaria" in stored
    assert [c for c in calls if c[1] and len(c[1]) == 4][0][1][3] == "p_918713"


def test_admin_routes_reject_letreiro_service_session(monkeypatch):
    app = FastAPI()

    @app.middleware("http")
    async def service_session(request: Request, call_next):
        request.state.sagra_session = SessionData(918713, "Letreiro", "10.0.0.1", 0, "letreiro")
        return await call_next(request)

    app.include_router(letreiro_routes.router)
    assert TestClient(app).get("/api/letreiro/instances").status_code == 403


def test_widget_identity_comes_from_device_token(monkeypatch):
    from security.letreiro_devices import LetreiroDevice

    calls = []
    monkeypatch.setattr(letreiro_routes.db, "execute_query", lambda sql, params=None: calls.append((sql, params)) or [])
    app = FastAPI()

    @app.middleware("http")
    async def device_session(request: Request, call_next):
        request.state.letreiro_device = LetreiroDevice(7, "PC-REAL", r"DOM\ana", "aprovado")
        return await call_next(request)

    app.include_router(letreiro_routes.router)
    client = TestClient(app)
    assert client.post(
        "/api/letreiro/heartbeat",
        json={"hostName": "PC-OUTRO", "windowsUser": "bob", "version": "3.0.0"},
    ).status_code == 200
    assert client.get("/api/letreiro/config", params={"host": "PC-OUTRO", "user": "bob"}).status_code == 200
    inserts = [c for c in calls if "INSERT INTO tabLetreiroInstancia" in c[0]]
    assert inserts[0][1][:2] == ("PC-REAL", r"DOM\ana")
    config_reads = [c for c in calls if "FROM tabLetreiroConfig" in c[0]]
    assert config_reads[0][1] == ("PC-REAL", r"DOM\ana")


def test_device_admin_routes_require_admin(monkeypatch):
    from security import letreiro_devices

    decided = []
    monkeypatch.setattr(letreiro_devices, "list_devices", lambda: [{"id": 1, "status": "pendente"}])
    monkeypatch.setattr(
        letreiro_devices,
        "set_device_status",
        lambda ids, status, actor: decided.append((ids, status, actor)) or len(ids),
    )
    client = _client()
    assert client.get("/api/letreiro/dispositivos", headers=OTHER).status_code == 403
    assert client.post("/api/letreiro/dispositivos/aprovar", headers=OTHER, json={"ids": [1]}).status_code == 403
    listed = client.get("/api/letreiro/dispositivos", headers=ADMIN)
    assert listed.status_code == 200
    assert listed.json()["devices"] == [{"id": 1, "status": "pendente"}]
    assert client.post("/api/letreiro/dispositivos/aprovar", headers=ADMIN, json={"ids": [1, 2]}).json()["updated"] == 2
    assert client.post("/api/letreiro/dispositivos/revogar", headers=ADMIN, json={"ids": [3]}).json()["updated"] == 1
    assert decided == [([1, 2], "aprovado", "p_918713"), ([3], "revogado", "p_918713")]


def test_device_registration_requires_internal_letreiro_client(monkeypatch):
    from security import letreiro_devices

    registered = []

    def fake_register(host, user, version, ip):
        registered.append((host, user, version, ip))
        return letreiro_devices.LetreiroDevice(5, host, user, "pendente"), "t" * 64

    monkeypatch.setattr(letreiro_devices, "register_device", fake_register)
    app = FastAPI()
    app.include_router(letreiro_routes.router)
    body = {"hostName": "PC1", "windowsUser": r"DOM\ana", "version": "3.0.0"}
    internal = TestClient(app, client=("10.40.1.2", 5000))
    assert internal.post("/api/letreiro/dispositivos/registro", json=body).status_code == 403
    ok = internal.post(
        "/api/letreiro/dispositivos/registro", json=body, headers={"User-Agent": "SAGRA-Letreiro/3.0"},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json() == {"id": 5, "token": "t" * 64, "status": "pendente"}
    external = TestClient(app, client=("8.8.8.8", 5000))
    assert external.post(
        "/api/letreiro/dispositivos/registro", json=body, headers={"User-Agent": "SAGRA-Letreiro/3.0"},
    ).status_code == 403
    assert registered == [("PC1", r"DOM\ana", "3.0.0", "10.40.1.2")]
