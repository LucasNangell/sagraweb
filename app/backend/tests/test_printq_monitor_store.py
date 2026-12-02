import datetime as dt
import json
from copy import deepcopy

import pytest

from services import printq_monitor_store as store


class Cursor:
    def __init__(self, previous=None, last_success=None):
        self.previous = previous or []
        self.last_success = last_success
        self.saved = []
        self.statement = ""

    def execute(self, statement, params=None):
        self.statement = statement
        if "INSERT INTO printq_monitor_jobs" in statement:
            self.saved.append(params)

    def fetchone(self):
        return {"last_success": self.last_success}

    def fetchall(self):
        return self.previous


def ticket(status="Ready"):
    return {"name": "2026_OS 01234-Teste", "template": "SM74", "created_at": "2026-12-01T12:00:00-03:00", "status": status,
            "paths": [{"status": "Ready", "print": "true", "printed_at": None}], "source_started_at": None}


def test_observed_transition_and_xml_completion(monkeypatch):
    now = dt.datetime(2026, 12, 1, 16, 0)
    item = ticket("Printing")
    previous = [{"job_key": store._key(item), "status": "Ready", "in_queue": 1, "started_at": None, "finished_at": None, "time_source": None}]
    cursor = Cursor(previous, now - dt.timedelta(seconds=2))
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    store.update_snapshot({"tickets": [item]}, now=now)
    recorded = json.loads(cursor.saved[0][-1])
    assert recorded["started_at"] == "2026-12-01T16:00:00+00:00"
    assert recorded["time_source"] == "observado"

    item["source_started_at"] = "2026-12-01T13:00:03-03:00"
    item["paths"][0].update(status="Printed", printed_at="2026-12-01T13:05:03-03:00")
    cursor = Cursor(previous, now)
    store.update_snapshot({"tickets": [item]}, now=now + dt.timedelta(minutes=5))
    recorded = json.loads(cursor.saved[0][-1])
    assert recorded["started_at"] == "2026-12-01T16:00:03+00:00"
    assert recorded["finished_at"] == "2026-12-01T16:05:03+00:00"
    assert recorded["time_source"] == "xml"


def test_outage_does_not_fabricate_start(monkeypatch):
    now = dt.datetime(2026, 12, 1, 16, 0)
    item = ticket("Printing")
    cursor = Cursor([{"job_key": store._key(item), "status": "Ready", "in_queue": 1}], now - dt.timedelta(minutes=10))
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    store.update_snapshot({"tickets": [item]}, now=now)
    assert json.loads(cursor.saved[0][-1])["started_at"] is None


def test_duplicate_job_identity_rejects_snapshot(monkeypatch):
    item = ticket()
    monkeypatch.setattr(store.db, "execute_transaction", lambda _: pytest.fail("snapshot ambíguo não deve ser gravado"))
    with pytest.raises(ValueError, match="duplicada"):
        store.update_snapshot({"tickets": [item, deepcopy(item)]})


def test_long_status_is_preserved_in_json_and_fits_index_column(monkeypatch):
    item = ticket("Status longo " * 20)
    original = item["status"]
    cursor = Cursor()
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    store.update_snapshot({"tickets": [item]})
    assert cursor.saved[0][3] == original[:100]
    assert json.loads(cursor.saved[0][-1])["status"] == original


def test_stale_monitor_is_unavailable(monkeypatch):
    now = dt.datetime(2026, 12, 1, 16, 0)
    monkeypatch.setattr(store.db, "execute_query", lambda *_: [{"last_success": now - dt.timedelta(seconds=16), "last_error": None}])
    result = store.database_snapshot(now=now)
    assert result["meta"]["error"]
    assert result["tickets"] == []


def test_finished_source_recovers_job_after_it_leaves_queue(monkeypatch):
    now = dt.datetime(2026, 12, 1, 16, 0)
    item = ticket("Printed")
    item["source_started_at"] = "2026-12-01T12:00:00-03:00"
    item["paths"][0].update(status="Printed", printed_at="2026-12-01T12:05:00-03:00")
    cursor = Cursor()
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    store.update_snapshot({"tickets": []}, now=now, printed_snapshot={"tickets": [item]})
    values = cursor.saved[0]
    recorded = json.loads(values[-1])
    assert values[2] is False
    assert recorded["started_at"] == "2026-12-01T15:00:00+00:00"
    assert recorded["finished_at"] == "2026-12-01T15:05:00+00:00"


def test_partial_print_is_not_reported_as_complete(monkeypatch):
    item = ticket("Part Printed")
    item["source_started_at"] = "2026-12-01T12:00:00-03:00"
    item["paths"].append({"status": "Printed", "print": "true", "printed_at": "2026-12-01T12:05:00-03:00"})
    cursor = Cursor()
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    store.update_snapshot({"tickets": []}, printed_snapshot={"tickets": [item]})
    assert json.loads(cursor.saved[0][-1])["finished_at"] is None
