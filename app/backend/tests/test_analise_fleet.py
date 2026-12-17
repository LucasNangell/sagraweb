import os
from pathlib import Path

import fitz
import pytest
from fastapi import HTTPException

from services import analise_lab_fleet as fleet, analise_lab_queue as queue
from services.analise_lab_preprocess import classify_movement, list_original_pdfs
from routers import analise_worker_routes as routes


def test_receipt_and_partition():
    assert classify_movement({"SetorLink": "SEFOC", "SituacaoLink": "Recebido"}).kind == "prepare"
    for length in (1, 32, 33, 101, 500, 501, 1600):
        assert [i for start, end in fleet.ranges(length) for i in range(start, end+1)] == list(range(1, length+1))


def test_incomplete_batch():
    packet = routes.Packet(name="pc", version="1.0.0", cpu=0, ram=0, action="finish")
    with pytest.raises(HTTPException):
        routes.result(packet, {"Inicio": 1, "Fim": 3})


def test_real_render_and_tamper(tmp_path, monkeypatch):
    agent = _agent(monkeypatch)
    original, config = inputs(tmp_path)
    pdf = original / "a.pdf"
    task = {"path": "Original/a.pdf", "signature": agent._signature(pdf), "Inicio": 0}
    meta = agent.render(task, config, tmp_path/"cache")
    assert len(meta["pages"]) == 33
    hashes = agent.render(dict(task, Inicio=1, Fim=1, digest=meta["digest"], token="test"),
                          config, tmp_path/"cache")
    row = dict(Maquina="pc", Reserva="test", Inicio=1, Fim=1, Resultado=hashes)
    (tmp_path/"incoming/pc/test/masters/1.png").write_bytes(b"invalid")
    with pytest.raises(ValueError):
        fleet.publish(tmp_path, 2026, 1, row, "abc", meta["pages"])
    assert not (tmp_path/"2026/1/masters/abc/1.png").exists()


def _agent(monkeypatch):
    root = Path(__file__).resolve().parents[3] / "worker"
    for folder in ("analise_worker", "papelaria_worker"):
        monkeypatch.syspath_prepend(str(root/folder))
    import agent
    return agent


def inputs(root):
    original = root/"Original"
    original.mkdir()
    with fitz.open() as doc:
        for i in range(33):
            doc.new_page(width=150, height=200).insert_text((20, 30), str(i))
        doc.save(original/"a.pdf")
    return original, {"name": "pc", "source": str(root), "incoming": str(root/"incoming")}


@pytest.mark.skipif(os.getenv("LAB_TEMP_MYSQL") != "1", reason="Exige MariaDB local e tabelas temporárias")
def test_two_workers_mysql(tmp_path, monkeypatch):
    import pymysql
    from types import SimpleNamespace
    from analise_lab_worker import _coordinate

    agent = _agent(monkeypatch)
    monkeypatch.setenv("SAGRA_LAB_DISTRIBUTED", "1")
    monkeypatch.setenv("SAGRA_LAB_SOURCE_ROOT", str(tmp_path))
    original, config = inputs(tmp_path)
    inventory = list_original_pdfs(original)
    stable = {}
    with pymysql.connect(host="127.0.0.1", user="root", database="sagrafulldb",
                         cursorclass=pymysql.cursors.DictCursor, autocommit=True) as conn:
        with conn.cursor() as c:
            class Temporary:
                def execute(self, sql):
                    sql = sql.strip()
                    if sql.startswith("CREATE TABLE"):
                        return c.execute(sql.replace("CREATE TABLE", "CREATE TEMPORARY TABLE"))
                    assert sql.startswith("INSERT IGNORE INTO tabLabControle")
                    return c.execute(sql)

            queue.ensure_queue_schema(Temporary())
            fleet.migrate(Temporary())
            fleet.migrate(Temporary())
            def tx(ops):
                conn.begin()
                try:
                    values = [op(c) for op in ops]
                    conn.commit()
                    return values
                except Exception:
                    conn.rollback()
                    raise
            monkeypatch.setattr(routes.db, "execute_transaction", tx)
            from contextlib import nullcontext
            monkeypatch.setattr(routes.db, "cursor", lambda: nullcontext(c))
            def coordinate():
                _coordinate(c, tmp_path, 2026, 5, stable, 0, original, 1, inventory, "test-1", None)
            def admin(action, name):
                return routes.manage(routes.Command(action=action, name=name), SimpleNamespace(ponto=1))
            keys = {name: admin("register", name)["key"] for name in ("pc","other")}
            def call(name, action, task=None, **kwargs):
                packet = routes.Packet(name=name, action=action, version="1.0.0", cpu=10, ram=20,
                    job=task["Id"] if task else 0, token=task["token"] if task else "", **kwargs)
                return routes.exchange(packet, keys[name])
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
            from security.api_auth import APIAccessMiddleware
            app = FastAPI()
            app.include_router(routes.router, prefix="/api")
            app.add_middleware(APIAccessMiddleware)
            client = TestClient(app)
            body = dict(name="pc", action="heartbeat", version="1.0.0", cpu=1, ram=10)
            url = "/api/analise-worker/exchange"
            assert client.post(url, json=body, headers={"X-Lab-Key": keys["other"]}).status_code == 401
            assert client.post(url, json=body, headers={"X-Lab-Key": keys["pc"]}).status_code == 200
            config_auto = dict(config, name="SEFOC-01")
            (tmp_path / "incoming").mkdir()
            agent.request_enrollment(config_auto, keys["pc"])
            request = tmp_path / "incoming/SEFOC-01/enroll.sha256"
            assert keys["pc"] not in request.read_text()
            fleet.enroll_workers(c, tmp_path)
            assert not request.exists()
            auto_body = dict(body, name="SEFOC-01")
            assert client.post(url, json=auto_body, headers={"X-Lab-Key": keys["pc"]}).status_code == 200
            admin("revoke", "SEFOC-01")
            agent.request_enrollment(config_auto, keys["other"])
            fleet.enroll_workers(c, tmp_path)
            for key in keys.values():
                assert client.post(url, json=auto_body, headers={"X-Lab-Key": key}).status_code == 401
            coordinate()
            stable[("since", (2026, 5, 1))] -= 5
            coordinate()
            admin("pauseAll", "pc")
            assert not call("pc","claim")["task"]
            admin("resumeAll", "pc")
            probe = call("pc","claim")["task"]
            assert not call("other","claim")["task"]
            with pytest.raises(HTTPException):
                call("other","renew",probe)
            call("pc","finish",probe, **agent.render(probe,config,tmp_path/"cache"))
            coordinate()
            a = call("pc","claim")["task"]
            b = call("other","claim")["task"]
            assert a["Fim"] < b["Inicio"]
            c.execute("UPDATE tabLabLote SET Prazo=NOW() WHERE Id=%s", (b["Id"],))
            with pytest.raises(HTTPException):
                call("other","renew",b)
            recovered = call("other","claim")["task"]
            assert recovered["token"] != b["token"]
            for name, task in (("pc",a),("other",recovered)):
                call(name,"finish",task,**agent.render(task,dict(config,name=name),tmp_path/name))
                if name == "pc":
                    coordinate()
                    partial = queue.read_catalog(2026,5,cursor=c)[0]
                    assert fleet.progress(routes.db, 2026, 5, {1})["done"] == 25
                    assert partial["Estado"] == "pending"
                    assert len(partial["Catalogo"]["files"][0]["pages"]) == 25
            coordinate()
            rows = queue.read_catalog(2026,5,cursor=c)
            assert rows[0]["Estado"] == "ready"
            assert fleet.progress(routes.db, 2026, 5, {1})["ready"]
            assert len(list((tmp_path/"2026/5").rglob("*.png"))) == 99
            fleet.request_revision(c, 2026, 5, 1, regenerate=True)
            coordinate()
            stable[("since", (2026, 5, 1))] -= 5
            coordinate()
            replacement = call("pc", "claim")["task"]
            fleet.retire(c, 2026, 5, "new", 1, True)
            with pytest.raises(HTTPException):
                call("pc", "renew", replacement)
            admin("revoke","pc")
            with pytest.raises(HTTPException):
                call("pc","heartbeat")
