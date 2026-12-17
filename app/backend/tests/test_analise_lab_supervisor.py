import asyncio
from types import SimpleNamespace
import pytest

from services import analise_lab_fleet as fleet, analise_lab_supervisor as supervisor


def test_default_distributed_only_on_windows_production(monkeypatch):
    monkeypatch.delenv("SAGRA_LAB_DISTRIBUTED", raising=False)
    monkeypatch.setattr(fleet.os, "name", "nt")
    from config_manager import config_manager
    monkeypatch.setattr(config_manager, "is_development", lambda: False)
    assert fleet.enabled()
    monkeypatch.setenv("SAGRA_LAB_DISTRIBUTED", "0")
    assert not fleet.enabled()


def test_bridge_never_starts_coordinator(monkeypatch):
    monkeypatch.setattr(supervisor.os, "name", "nt")
    monkeypatch.setattr(supervisor.config_manager, "is_development", lambda: False)
    monkeypatch.setattr(supervisor, "enabled", lambda: True)
    monkeypatch.setenv("SAGRA_SCHEDULERS_DISABLED", "1")
    assert not supervisor.should_run()


@pytest.mark.asyncio
async def test_supervisor_stops_child_on_shutdown(monkeypatch):
    calls = []
    child = SimpleNamespace(pid=123, poll=lambda: None, terminate=lambda: calls.append("terminate"),
                            wait=lambda timeout=None: calls.append("wait"))
    monkeypatch.setattr(supervisor.subprocess, "CREATE_NO_WINDOW", 0, raising=False)
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *args, **kwargs: child)
    supervisor._task = asyncio.create_task(supervisor.supervise())
    await asyncio.sleep(0)
    await supervisor.stop()
    assert calls == ["terminate", "wait"]
    assert supervisor._process is None
