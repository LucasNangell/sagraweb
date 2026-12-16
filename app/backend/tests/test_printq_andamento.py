import datetime as dt
import json
from copy import deepcopy
from unittest.mock import Mock

import pytest

from services import printq_andamento_service as service
from services import printq_monitor_store as store

NOW = dt.datetime(2026, 12, 7, 13, 0, tzinfo=dt.timezone.utc)  # 10h Brasília


def history_row(seq=1, situacao="Em Execução", setor="Gravação", obs="Gravando chapas 0/2", ultimo=1):
    return {"CodStatus": f"012342026-{seq:02d}", "SituacaoLink": situacao,
            "SetorLink": setor, "Observaçao": obs, "Ponto": "881.100",
            "Data": dt.datetime(2026, 12, 7, 9, seq), "UltimoStatus": ultimo,
            "operacional": 1}


def ticket(name="2026_OS 01234-Teste", statuses=("Printed", "Printing"), status="Printing"):
    return {"name": name, "template": "SM74", "created_at": "2026-12-07T09:00:00-03:00",
            "status": status, "paths": [{"name": f"chapa-{i}", "status": value}
                                         for i, value in enumerate(statuses)]}


class Cursor:
    def __init__(self, history=None, exists=True):
        self.history = history or []
        self.exists = exists
        self.calls = []
        self.sql = ""

    def execute(self, sql, params=None):
        self.sql = sql
        self.calls.append((sql, params))

    def fetchone(self):
        return {"NroProtocolo": 1234} if self.exists else None

    def fetchall(self):
        return deepcopy(self.history)


@pytest.fixture
def dependencies(monkeypatch):
    added, insert, next_code, reorder = [Mock() for _ in range(4)]
    next_code.return_value = "012342026-03"
    reorder.side_effect = lambda _cursor, _nro, _ano, ordered: dict(zip(ordered, sorted(ordered)))
    monkeypatch.setattr(service, "log_andamento_added", added)
    monkeypatch.setattr(service, "insert_andamento_as_ultimo", insert)
    monkeypatch.setattr(service, "next_cod_status_for_os", next_code)
    monkeypatch.setattr(service, "apply_andamento_reorder", reorder)
    return added, insert, next_code, reorder


@pytest.mark.parametrize("utc_hour, minute, expected", [
    (7, 59, None), (8, 0, "881100"), (16, 59, "881100"),
    (17, 0, "882184"), (2, 59, "882184"), (3, 0, None),
])
def test_shift_boundaries_in_brasilia(utc_hour, minute, expected):
    now = NOW.replace(hour=utc_hour, minute=minute)
    assert service.ponto_for_time(now) == expected
    assert service.ponto_for_time(now.replace(tzinfo=None)) == expected


def test_new_execution_created_once_with_fixed_text_and_shift_point(dependencies):
    cursor = Cursor()
    item = ticket()
    changes = service.sync_andamentos_cursor(cursor, [("job", item, True)], NOW)
    assert changes[0]["action"] == "history_added"
    dependencies[1].assert_called_once_with(cursor, cod_status="012342026-03", nro=1234, ano=2026,
        situacao="Em Execução", setor="Gravação", obs="Gravando chapas", ponto="881.100")
    assert item[service.TRACKING_KEY] == [[1234, 2026]]


@pytest.mark.parametrize("obs", ["Gravando chapas 1/2", "Observação manual"])
def test_existing_execution_is_preserved_even_after_partial_exit(dependencies, obs):
    partial = history_row(1, "Saída Parcial p/", "SEIMP", ultimo=0)
    cursor = Cursor([partial, history_row(2, obs=obs)])
    item = ticket()
    assert service.sync_andamentos_cursor(cursor, [("job", item, True)], NOW.replace(hour=17)) == []
    assert not any(sql.strip().startswith(("UPDATE", "INSERT")) for sql, _ in cursor.calls)
    for dependency in dependencies:
        dependency.assert_not_called()
    assert item[service.TRACKING_KEY] == [[1234, 2026]]


def test_multiple_files_and_plate_progress_register_only_once_across_shifts(dependencies):
    cursor = Cursor()
    item = ticket(statuses=("Printing", "Ready"))
    entries = [("miolo", item, True), ("capa", ticket("2026_SP 1234-Capa"), True)]
    assert len(service.sync_andamentos_cursor(cursor, entries, NOW)) == 1
    cursor.calls.clear()
    item["paths"][0]["status"] = "Printed"
    item["paths"][1]["status"] = "Printing"
    assert service.sync_andamentos_cursor(cursor, entries, NOW.replace(hour=17)) == []
    assert cursor.calls == []
    dependencies[0].assert_called_once()
    dependencies[1].assert_called_once()


def test_preexisting_archive_and_ready_only_jobs_do_not_create_history(dependencies):
    cursor = Cursor()
    entries = [("archive", ticket(status="Printed"), False),
               ("ready", ticket(status="Ready", statuses=("Ready",)), True)]
    assert service.sync_andamentos_cursor(cursor, entries, NOW) == []
    assert cursor.calls == []


def test_no_writes_from_midnight_to_five(dependencies):
    cursor = Cursor([history_row()])
    assert service.sync_andamentos_cursor(cursor, [("job", ticket(), True)], NOW.replace(hour=5)) == []
    assert cursor.calls == []


def test_nonexistent_os_does_not_create_or_track_history(dependencies):
    cursor = Cursor(exists=False)
    item = ticket()
    assert service.sync_andamentos_cursor(cursor, [("job", item, True)], NOW) == []
    assert service.TRACKING_KEY not in item
    dependencies[1].assert_not_called()


def test_tracking_survives_xml_reload_and_restart():
    item = ticket()
    service.restore_tracking(item, {"data_json": json.dumps({service.TRACKING_KEY: [[1234, 2026]]})})
    assert item[service.TRACKING_KEY] == [[1234, 2026]]


def test_new_execution_is_inserted_before_partial_exit(dependencies):
    received = history_row(1, "Recebido", "Gravação", ultimo=0)
    partial = history_row(2, "Saída Parcial p/", "SEIMP", ultimo=1)
    cursor = Cursor([received, partial])
    change = service._ensure_history(cursor, 1234, 2026, "881100", NOW)
    dependencies[1].assert_not_called()  # Não insere como último.
    dependencies[3].assert_called_once_with(cursor, 1234, 2026,
        [received["CodStatus"], "012342026-03", partial["CodStatus"]])
    assert change["action"] == "history_reordered"
    assert set(change["cods"]) == {"012342026-02", "012342026-03"}


def test_sub_os_mirror_execution_is_not_reused(dependencies):
    mirror = history_row()
    mirror["operacional"] = 0
    service._ensure_history(Cursor([mirror]), 1234, 2026, "881100", NOW)
    dependencies[1].assert_called_once()


def test_does_not_split_os_number_or_ignore_year():
    assert (1234, 2026) in service.filename_os_candidates("2026_SP 01234")
    assert (1234, 2026) not in service.filename_os_candidates("2026_OS 11234")
    assert (1234, 2026) not in service.filename_os_candidates("2025_OS 01234")
    assert service.filename_os_candidates("2026_OS 01234-v2-210x297") == {(1234, 2026)}


def test_store_registers_history_in_the_same_transaction_and_returns_changes(monkeypatch):
    class StoreCursor(Cursor):
        def fetchone(self):
            return {"last_success": None}

    cursor = StoreCursor()
    change = {"nro": 1234, "ano": 2026, "cods": ["012342026-01"], "action": "history_added"}
    sync = Mock(return_value=[change])
    monkeypatch.setattr(service, "sync_andamentos_cursor", sync)
    monkeypatch.setattr(store.db, "execute_transaction", lambda ops: [fn(cursor) for fn in ops])
    item = ticket()
    assert store.update_snapshot({"tickets": [item]}, now=NOW.replace(tzinfo=None), sync_history=True) == [change]
    sync.assert_called_once()
    assert sync.call_args.args[0] is cursor


def test_completed_unchanged_archive_does_not_query_os_again(dependencies):
    item = ticket(status="Printed", statuses=("Printed", "Printed"))
    item[service.TRACKING_KEY] = [[1234, 2026]]
    item["sagra_gravacao_progress"] = {"1234/2026": [2, 2]}
    cursor = Cursor()
    assert service.sync_andamentos_cursor(cursor, [("job", item, False)], NOW) == []
    assert cursor.calls == []


def test_ambiguous_plain_filename_is_not_attributed_to_unrelated_protocols():
    cursor = Cursor()
    cursor.fetchall = Mock(return_value=[{"NroProtocolo": 1234, "AnoProtocolo": 2026},
                                        {"NroProtocolo": 2, "AnoProtocolo": 2026}])
    assert service._filename_refs(cursor, "Capa-1234-2026-v2") == set()
    cursor.fetchall.return_value = [{"NroProtocolo": 1234, "AnoProtocolo": 2026}]
    assert service._filename_refs(cursor, "Capa-1234-2026-v2") == {(1234, 2026)}


def test_publish_notifies_api_by_post_and_preserves_current_partial_sector(monkeypatch):
    post, dispatch, sync, refresh = [Mock() for _ in range(4)]
    refresh.return_value = {"setor": "SEIMP", "situacao": "Saída Parcial p/"}
    dispatch.side_effect = lambda _name, callback, **_kwargs: callback()
    monkeypatch.setattr("requests.post", post)
    monkeypatch.setattr("routers.mdb_writer.dispatch_mdb_sync", dispatch)
    monkeypatch.setattr("routers.mdb_writer.sync_andamento_from_mysql_to_mdb", sync)
    monkeypatch.setattr("services.os_andamento_post_change_service.after_andamento_changed", refresh)
    monkeypatch.setattr("security.notify_auth.notify_request_headers", lambda: {"X-Sagra-Notify-Secret": "test-only"})
    monkeypatch.setattr("config_manager.config_manager.get_api_internal_base", lambda: "http://localhost:8001/api")
    service.publish_changes([{"nro": 1234, "ano": 2026, "cods": ["012342026-01"], "action": "history_added"}])
    sync.assert_called_once_with("012342026-01", 1234, 2026, operation="update")
    refresh.assert_called_once_with(1234, 2026, "history_added", source="printq_monitor", notify=False)
    assert post.call_args.args == ("http://localhost:8001/api/realtime/notify",)
    assert post.call_args.kwargs["json"]["setor"] == "SEIMP"
    assert post.call_args.kwargs["headers"] == {"X-Sagra-Notify-Secret": "test-only"}


def test_legacy_progress_after_restart_does_not_update_history_at_five(dependencies):
    previous = ticket()
    previous[service.TRACKING_KEY] = [[1234, 2026]]
    previous["sagra_gravacao_progress"] = {"1234/2026": [1, 2]}
    completed = ticket(status="Printed", statuses=("Printed", "Printed"))
    service.restore_tracking(completed, {"data_json": json.dumps(previous)})
    cursor = Cursor([history_row(obs="Gravando chapas 1/2")])
    assert service.sync_andamentos_cursor(cursor, [("job", completed, False)], NOW.replace(hour=3)) == []
    assert cursor.calls == []
    changes = service.sync_andamentos_cursor(cursor, [("job", completed, False)], NOW.replace(hour=8))
    assert changes == []
    assert cursor.calls == []
