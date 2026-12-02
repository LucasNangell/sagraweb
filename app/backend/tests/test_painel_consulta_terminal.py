import json
import pytest
from fastapi import HTTPException
from starlette.requests import Request
from pydantic import BaseModel

from routers import painel_terminal_routes as routes
from services import painel_terminal_service as svc
from tests.test_painel_terminal_launch import IP, _terminal


def test_consulta_exige_chave_permissao_e_configuracao(monkeypatch):
    repo, key, _ = _terminal(tablet=False)
    monkeypatch.setattr(svc, "MySqlTerminalRepo", lambda: repo)
    monkeypatch.setattr(routes, "resolve_client_ip", lambda _: IP)
    monkeypatch.setattr(routes, "_rate_hits", {})
    monkeypatch.setattr("routers.ip_admin_routes.get_client_permissions", lambda _: {"sb_dashboard_setor": True})
    enabled = {"value": True}
    monkeypatch.setattr(routes.remote_svc, "fetch_config", lambda _: {"payload": {"terminalConsulta": {"enabled": enabled["value"]}}})

    class Detail(BaseModel):
        Titulo: str
        Observ: str

    monkeypatch.setattr("routers.os_routes.get_os_details", lambda ano, id: Detail(Titulo="Teste", Observ="Observação"))
    def request(secret=None):
        headers = [(b"cookie", f"{svc.KEY_COOKIE_NAME}={secret}".encode())] if secret else []
        return Request({"type": "http", "headers": headers})

    with pytest.raises(HTTPException) as denied:
        routes.terminal_os_consulta(2026, 10, request())
    assert denied.value.status_code == 403
    response = routes.terminal_os_consulta(2026, 10, request(key))
    assert response.status_code == 200
    assert json.loads(response.body) == {"Titulo": "Teste", "Observ": "Observação"}
    enabled["value"] = False
    with pytest.raises(HTTPException) as denied:
        routes.terminal_os_consulta(2026, 10, request(key))
    assert denied.value.status_code == 403
    enabled["value"] = True
    monkeypatch.setattr("routers.ip_admin_routes.get_client_permissions", lambda _: {})
    with pytest.raises(HTTPException) as denied:
        routes.terminal_os_consulta(2026, 10, request(key))
    assert denied.value.status_code == 403
