"""Garantias da publicação sem queda (ponte 8051 + Nginx + dreno da instância antiga).

Cobre o que torna a troca segura:
- só um processo roda os agendadores (lock MySQL), e quem drena solta o lock;
- o dreno espera as requisições HTTP em andamento e a fila de gravação no Access;
- as rotas de deploy só respondem em loopback direto (nunca pelo Nginx);
- quem abriu o sistema antes da troca ainda recebe os chunks antigos do frontend.
"""

from __future__ import annotations

import asyncio
import threading
import time

import httpx
import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from services import deploy_drain, scheduler_leader


# --------------------------------------------------------------------------- lock MySQL falso


class _FakeLockServer:
    """Simula GET_LOCK/IS_USED_LOCK/RELEASE_LOCK do MySQL entre "conexões"."""

    def __init__(self):
        self.holder = None
        self.next_id = 1
        self.fail = False


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._row = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        server = self.conn.server
        if server.fail or self.conn.closed:
            raise RuntimeError("mysql fora")
        if sql.startswith("SELECT GET_LOCK"):
            if server.holder in (None, self.conn.id):
                server.holder = self.conn.id
                self._row = (1,)
            else:
                self._row = (0,)
        elif sql.startswith("SELECT IS_USED_LOCK"):
            self._row = (1 if server.holder == self.conn.id else 0,)
        elif sql.startswith("SELECT RELEASE_LOCK"):
            if server.holder == self.conn.id:
                server.holder = None
            self._row = (1,)

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row]


class _FakeConn:
    def __init__(self, server):
        self.server = server
        self.id = server.next_id
        server.next_id += 1
        self.closed = False

    def cursor(self):
        return _FakeCursor(self)

    def close(self):
        self.closed = True
        if self.server.holder == self.id:
            self.server.holder = None  # MySQL solta o lock quando a conexão cai


@pytest.fixture
def lock_server(monkeypatch):
    server = _FakeLockServer()

    def _connect():
        if server.fail:
            raise RuntimeError("sem conexão")
        return _FakeConn(server)

    monkeypatch.setattr(scheduler_leader, "_connect", _connect)
    monkeypatch.delenv("SAGRA_SCHEDULER_LEADER_DISABLED", raising=False)
    scheduler_leader.reset_scheduler_leader_for_tests()
    yield server
    scheduler_leader.reset_scheduler_leader_for_tests()


def test_primeiro_processo_vira_lider(lock_server):
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    assert scheduler_leader.is_scheduler_leader()
    assert lock_server.holder is not None


def test_segundo_processo_nao_lidera_enquanto_outro_segura(lock_server):
    outro = _FakeConn(lock_server)
    lock_server.holder = outro.id  # instância antiga segurando o lock
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    assert not scheduler_leader.is_scheduler_leader()
    # instância antiga drena -> solta -> a ponte assume na próxima rodada
    outro.close()
    scheduler_leader._attempt()
    assert scheduler_leader.is_scheduler_leader()


def test_dreno_solta_lock_e_nao_volta_a_concorrer(lock_server):
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    assert scheduler_leader.is_scheduler_leader()
    scheduler_leader.release_scheduler_leadership()
    assert lock_server.holder is None
    assert not scheduler_leader.is_scheduler_leader()
    scheduler_leader._attempt()
    assert not scheduler_leader.is_scheduler_leader()
    assert lock_server.holder is None


def test_lock_perdido_e_detectado(lock_server):
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    lock_server.holder = 999  # conexão reciclada / lock tomado
    scheduler_leader._attempt()
    assert not scheduler_leader.is_scheduler_leader()


def test_falha_do_lock_vira_lider_tolerante_depois_do_prazo(lock_server, monkeypatch):
    monkeypatch.setattr(scheduler_leader, "_FAIL_OPEN_AFTER_SECONDS", 0.0)
    lock_server.fail = True
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    assert scheduler_leader.is_scheduler_leader()  # comportamento antigo: roda os ciclos
    assert scheduler_leader.scheduler_leader_snapshot()["fail_open"]
    lock_server.fail = False
    scheduler_leader._attempt()
    snap = scheduler_leader.scheduler_leader_snapshot()
    assert snap["lock_held"] and not snap["fail_open"]


def test_falha_nao_vira_tolerante_se_outro_segurava_o_lock(lock_server, monkeypatch):
    monkeypatch.setattr(scheduler_leader, "_FAIL_OPEN_AFTER_SECONDS", 60.0)
    outro = _FakeConn(lock_server)
    lock_server.holder = outro.id
    scheduler_leader._state["started"] = True
    scheduler_leader._attempt()
    lock_server.fail = True
    scheduler_leader._state["errors_since"] = time.monotonic() - 61
    scheduler_leader._attempt()
    assert not scheduler_leader.is_scheduler_leader()


def test_eleicao_desligada_por_env_sempre_lider(monkeypatch):
    scheduler_leader.reset_scheduler_leader_for_tests()
    monkeypatch.setenv("SAGRA_SCHEDULER_LEADER_DISABLED", "1")
    scheduler_leader.start_scheduler_leader_election()
    assert scheduler_leader.is_scheduler_leader()
    scheduler_leader.reset_scheduler_leader_for_tests()


@pytest.mark.parametrize(
    "module_name",
    [
        "services.os_materialized_reconcile_scheduler",
        "services.email_auto_receive_scheduler",
        "services.email_auto_send_scheduler",
    ],
)
def test_agendadores_consultam_lider(module_name, monkeypatch):
    import importlib

    mod = importlib.import_module(module_name)
    monkeypatch.setattr(scheduler_leader, "is_scheduler_leader", lambda: False)
    assert mod._is_leader() is False
    monkeypatch.setattr(scheduler_leader, "is_scheduler_leader", lambda: True)
    assert mod._is_leader() is True


def test_agendador_de_email_nao_envia_sem_lideranca(monkeypatch):
    from services import email_auto_send_scheduler as mod

    chamadas = []
    monkeypatch.setattr(mod, "_is_leader", lambda: False)
    monkeypatch.setattr(mod, "get_auto_send_settings", lambda: {"enabled_os": True})
    monkeypatch.setattr(mod, "run_auto_send_mysql_monitor_cycle", lambda: chamadas.append(1))
    monkeypatch.setattr(mod, "_interval_sec", lambda: 0.01)

    async def _run():
        task = asyncio.create_task(mod._auto_send_monitor_loop())
        await asyncio.sleep(0.08)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(_run())
    assert chamadas == []


# --------------------------------------------------------------------------- fila MDB


def test_fila_mdb_drena_antes_de_liberar(monkeypatch):
    from routers import mdb_writer

    liberar = threading.Event()
    feitos = []

    def _lento():
        liberar.wait(5)
        feitos.append(1)

    mdb_writer._ensure_mdb_sync_worker()
    mdb_writer._MDB_SYNC_QUEUE.put(("teste_lento", _lento, {}))
    mdb_writer._MDB_SYNC_QUEUE.put(("teste_rapido", lambda: feitos.append(2), {}))
    assert mdb_writer.mdb_sync_pending() >= 2
    assert mdb_writer.wait_mdb_sync_drained(0.3) is False  # ainda gravando
    liberar.set()
    assert mdb_writer.wait_mdb_sync_drained(5) is True
    assert feitos == [1, 2]
    assert mdb_writer.mdb_sync_pending() == 0


def test_overflow_conta_como_pendente(monkeypatch):
    from routers import mdb_writer

    monkeypatch.setattr(mdb_writer, "_MDB_OVERFLOW_ACTIVE", 1)
    assert mdb_writer.mdb_sync_pending() >= 1
    assert mdb_writer.wait_mdb_sync_drained(0.1) is False


# --------------------------------------------------------------------------- middleware + rotas


def _slow_app(gate: asyncio.Event | None = None):
    async def slow(request):
        if gate is not None:
            await gate.wait()
        return PlainTextResponse("ok")

    async def fast(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/slow", slow), Route("/fast", fast)])
    app.add_middleware(deploy_drain.DeployDrainMiddleware)
    return app


@pytest.fixture
def drain_state(monkeypatch):
    deploy_drain.reset_deploy_drain_for_tests()
    released = []
    monkeypatch.setattr(
        scheduler_leader, "release_scheduler_leadership", lambda: released.append(1)
    )
    yield released
    deploy_drain.reset_deploy_drain_for_tests()


def _client(app, client_host="127.0.0.1"):
    transport = httpx.ASGITransport(app=app, client=(client_host, 50000))
    return httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8050")


def test_rotas_de_deploy_so_em_loopback_direto(drain_state):
    async def _run():
        app = _slow_app()
        async with _client(app) as c:
            r = await c.get("/health/deploy")
            assert r.status_code == 200
            body = r.json()
            assert body["draining"] is False and body["inflight"] == 0
            r = await c.get("/health/deploy", headers={"X-Forwarded-For": "10.1.2.3"})
            assert r.status_code == 404
            r = await c.post("/health/deploy/drain", headers={"X-Real-IP": "10.1.2.3"})
            assert r.status_code == 404
            assert deploy_drain.is_draining() is False
            r = await c.get("/health/deploy/drain")
            assert r.status_code == 405
        async with _client(app, client_host="10.120.2.11") as c:
            assert (await c.get("/health/deploy")).status_code == 404
            assert (await c.post("/health/deploy/drain")).status_code == 404

    asyncio.run(_run())


def test_dreno_espera_requisicao_em_andamento(drain_state):
    async def _run():
        gate = asyncio.Event()
        app = _slow_app(gate)
        async with _client(app) as c:
            pendente = asyncio.create_task(c.get("/slow"))
            for _ in range(50):
                if deploy_drain.inflight_requests() == 1:
                    break
                await asyncio.sleep(0.01)
            assert deploy_drain.inflight_requests() == 1

            dreno = asyncio.create_task(c.post("/health/deploy/drain?timeout=5&inflight_timeout=5"))
            await asyncio.sleep(0.4)
            assert not dreno.done()  # ainda esperando a requisição lenta
            assert deploy_drain.is_draining()
            gate.set()
            resp_lenta = await pendente
            assert resp_lenta.status_code == 200  # usuário não perdeu a resposta
            r = await dreno
            body = r.json()
            assert body["ok"] is True
            assert body["inflight"] == 0
            assert body["mdb_pending"] == 0
            assert drain_state == [1]  # agendadores liberados

    asyncio.run(_run())


def test_dreno_respeita_prazo_de_requisicao_presa(drain_state):
    async def _run():
        gate = asyncio.Event()
        app = _slow_app(gate)
        async with _client(app) as c:
            pendente = asyncio.create_task(c.get("/slow"))
            await asyncio.sleep(0.05)
            r = await c.post("/health/deploy/drain?timeout=1&inflight_timeout=0.3")
            body = r.json()
            assert body["ok"] is False and body["inflight_ok"] is False
            gate.set()
            await pendente

    asyncio.run(_run())


def test_api_tem_dreno_como_middleware_mais_externo():
    from routers.api import app

    assert app.user_middleware[0].cls is deploy_drain.DeployDrainMiddleware


def test_api_real_nao_expoe_deploy_para_fora():
    from fastapi.testclient import TestClient

    from routers.api import app

    client = TestClient(app)  # host "testclient" = não loopback
    assert client.get("/health/deploy").status_code == 404
    assert client.post("/health/deploy/drain").status_code == 404
    assert deploy_drain.is_draining() is False


# --------------------------------------------------------------------------- assets antigos


def _spa(tmp_path, with_archive=True):
    from static_files import SpaStaticFiles

    front = tmp_path / "frontend"
    (front / "assets").mkdir(parents=True)
    (front / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
    (front / "assets" / "novo-abc123.js").write_text("novo", encoding="utf-8")
    kwargs = {"directory": str(front), "html": True}
    if with_archive:
        arch = tmp_path / "shared" / "frontend_assets_archive"
        (arch / "assets").mkdir(parents=True)
        (arch / "assets" / "antigo-def456.js").write_text("antigo", encoding="utf-8")
        kwargs["archive_directory"] = str(arch)
    app = Starlette()
    app.mount("/", SpaStaticFiles(**kwargs))
    return app


def test_chunk_da_release_anterior_continua_servido(tmp_path):
    from fastapi.testclient import TestClient

    client = TestClient(_spa(tmp_path))
    r = client.get("/assets/antigo-def456.js")
    assert r.status_code == 200 and r.text == "antigo"
    assert "immutable" in r.headers.get("cache-control", "")
    r = client.get("/sagra/assets/antigo-def456.js")
    assert r.status_code == 200
    assert client.get("/assets/novo-abc123.js").text == "novo"
    assert client.get("/assets/nao-existe.js").status_code == 404
    r = client.get("/gerencia/os/123")
    assert r.status_code == 200 and 'id="root"' in r.text
    # arquivo morto só serve assets/
    assert client.get("/antigo-def456.js").status_code == 404


def test_sem_arquivo_morto_continua_igual(tmp_path):
    from fastapi.testclient import TestClient

    client = TestClient(_spa(tmp_path, with_archive=False))
    assert client.get("/assets/antigo-def456.js").status_code == 404
    assert client.get("/assets/novo-abc123.js").status_code == 200


def test_resolve_arquivo_morto_a_partir_da_release(tmp_path, monkeypatch):
    from static_files import resolve_assets_archive_dir

    monkeypatch.delenv("SAGRA_ASSETS_ARCHIVE_DIR", raising=False)
    release = tmp_path / "releases" / "staging_1"
    release.mkdir(parents=True)
    assert resolve_assets_archive_dir(release) is None
    arch = tmp_path / "shared" / "frontend_assets_archive"
    arch.mkdir(parents=True)
    assert resolve_assets_archive_dir(release) == arch
    monkeypatch.setenv("SAGRA_ASSETS_ARCHIVE_DIR", str(tmp_path / "nao-existe"))
    assert resolve_assets_archive_dir(release) is None


# --------------------------------------------------------------------------- ponte


def test_ponte_nunca_roda_agendadores(lock_server, monkeypatch):
    monkeypatch.setenv("SAGRA_SCHEDULERS_DISABLED", "1")
    scheduler_leader.start_scheduler_leader_election()
    assert not scheduler_leader.is_scheduler_leader()
    assert lock_server.holder is None  # nem chega a disputar o lock
    scheduler_leader._state["fail_open"] = True
    assert not scheduler_leader.is_scheduler_leader()


def test_health_mostra_rotulo_da_ponte(monkeypatch):
    from fastapi.testclient import TestClient

    from routers import api as api_module

    monkeypatch.setattr(api_module, "read_release_info", lambda: {"release": "r1"}, raising=False)

    class _DB:
        def execute_query(self, *a, **k):
            return [{"ok": 1}]

    import database

    monkeypatch.setattr(database, "db", _DB())
    client = TestClient(api_module.app)
    monkeypatch.delenv("SAGRA_INSTANCE_LABEL", raising=False)
    assert "instance" not in client.get("/health").json()
    monkeypatch.setenv("SAGRA_INSTANCE_LABEL", "bridge-20261130")
    assert client.get("/health").json()["instance"] == "bridge-20261130"
