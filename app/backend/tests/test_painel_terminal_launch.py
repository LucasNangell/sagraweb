"""Lançamento de andamento pelo terminal sem login (/painel/setor-moderno)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from routers import painel_terminal_routes as routes
from security.painel_access import allow_painel_anonymous_api
from services import face_identity_service as face_svc
from services import painel_terminal_service as svc
from tests.test_painel_terminal_service import NOW, FakeRepo, run

IP = "10.1.1.50"


def _terminal(*, tablet: bool = True, ip: str = IP) -> tuple[FakeRepo, str, int]:
    repo = FakeRepo()
    repo.add_ip_row(ip, tablet=tablet)
    result = run(repo, ip=ip)
    assert result.status == "ativa" and result.set_key
    return repo, result.set_key, int(result.key_id)


# ---------------------------------------------------------------------------
# Serviço
# ---------------------------------------------------------------------------

def test_pode_lancar_so_com_permissao_tablet_no_cadastro():
    repo = FakeRepo()
    repo.add_ip_row(IP, tablet=True)
    assert run(repo, ip=IP).pode_lancar is True
    assert run(repo, ip=IP).to_public()["podeLancar"] is True

    repo2 = FakeRepo()
    repo2.add_ip_row(IP, tablet=False)
    assert run(repo2, ip=IP).pode_lancar is False


def test_pode_lancar_segue_a_chave_quando_o_ip_migra():
    repo, key, _ = _terminal()
    moved = run(repo, ip="10.1.1.77", key=key, now=NOW + timedelta(minutes=5))
    assert moved.status == "ativa" and moved.ip_migrado
    assert moved.pode_lancar is True


def test_resolve_terminal_exige_chave_ip_e_tablet():
    repo, key, key_id = _terminal()
    ctx = svc.resolve_terminal_for_launch(key_secret=key, ip=IP, repo=repo, now=NOW)
    assert ctx.key_id == key_id and ctx.ip == IP

    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(key_secret=None, ip=IP, repo=repo, now=NOW)
    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(key_secret="outra-chave", ip=IP, repo=repo, now=NOW)
    # IP diferente: lançar não migra; precisa recarregar o painel (rota /chave).
    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(key_secret=key, ip="10.1.1.99", repo=repo, now=NOW)
    # Chave parada há muito tempo.
    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(
            key_secret=key, ip=IP, repo=repo, now=NOW + timedelta(days=svc.KEY_IDLE_DAYS + 1)
        )


def test_resolve_terminal_sem_tablet_ou_revogado_e_negado():
    repo, key, _ = _terminal(tablet=False)
    with pytest.raises(svc.TerminalAccessError) as exc:
        svc.resolve_terminal_for_launch(key_secret=key, ip=IP, repo=repo, now=NOW)
    assert exc.value.status_code == 403

    repo, key, key_id = _terminal()
    repo.keys[key_id]["Status"] = "revogada"
    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(key_secret=key, ip=IP, repo=repo, now=NOW)

    repo, key, key_id = _terminal()
    repo.ip_rows[repo.keys[key_id]["IpPermissionId"]]["ativo"] = 0
    with pytest.raises(svc.TerminalAccessError):
        svc.resolve_terminal_for_launch(key_secret=key, ip=IP, repo=repo, now=NOW)


def test_ip_dentro_da_faixa_do_cadastro_conta_como_mesmo_ip():
    assert svc.ip_matches_row("10.1.2.3", "10.1.%")
    assert svc.ip_matches_row("10.1.2.3", "10.1.2.*")
    assert not svc.ip_matches_row("10.11.2.3", "10.1.%")
    assert not svc.ip_matches_row("10.1.2.3", "10.1.2.30")


# ---------------------------------------------------------------------------
# Token de identificação
# ---------------------------------------------------------------------------

def _token(*, terminal_id: Any = None, os_id: int = 10) -> str:
    return face_svc.create_face_token(
        ponto=123456, nome="Operador", os_ano=2026, os_id=os_id,
        tablet_ponto=0, terminal_id=terminal_id,
    )


def test_token_do_terminal_nao_vale_no_tablet_e_vice_versa():
    with pytest.raises(HTTPException):
        face_svc.verify_face_token(_token(terminal_id=7), os_ano=2026, os_id=10, consume=False)
    with pytest.raises(HTTPException):
        face_svc.verify_face_token(_token(), os_ano=2026, os_id=10, consume=False, terminal_id=7)
    with pytest.raises(HTTPException):
        face_svc.verify_face_token(
            _token(terminal_id=8), os_ano=2026, os_id=10, consume=False, terminal_id=7
        )
    payload = face_svc.verify_face_token(
        _token(terminal_id=7), os_ano=2026, os_id=10, consume=False, terminal_id=7
    )
    assert payload["ponto"] == 123456


# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------

def test_middleware_libera_as_rotas_do_terminal_e_nada_alem():
    no_perms = lambda _ip: None  # noqa: E731
    allow = lambda path, method="POST": allow_painel_anonymous_api(  # noqa: E731
        path, method, client_ip="10.9.9.9", get_client_permissions=no_perms
    )
    assert allow("/api/painel-terminal/face/verify")
    assert allow("/sagra/api/painel-terminal/ponto/verify")
    assert allow("/api/painel-terminal/os/2026/123/andamento")
    assert not allow("/api/painel-terminal/os/2026/123/andamento", "GET")
    assert not allow("/api/painel-terminal/os/2026/123/andamento/x")
    assert not allow("/api/painel-terminal/os/abc/123/andamento")
    assert not allow("/api/tablet/face/verify")
    assert not allow("/api/tablet/face/enroll")


# ---------------------------------------------------------------------------
# Rotas
# ---------------------------------------------------------------------------

@pytest.fixture
def terminal_env(monkeypatch):
    repo, key, key_id = _terminal()
    monkeypatch.setattr(svc, "MySqlTerminalRepo", lambda: repo)
    monkeypatch.setattr(routes, "resolve_client_ip", lambda _r: IP)
    monkeypatch.setattr(routes, "_rate_hits", {})
    labels = {
        "situacao": {"em produção": "Em Produção", "entregue": "Entregue",
                     "cancelada": "Cancelada"},
        "setor": {"impressão": "Impressão", "expedição": "Expedição"},
    }
    monkeypatch.setattr(routes, "_allowed_labels", lambda kind: labels[kind])
    ultima = {"value": "Em Produção"}
    monkeypatch.setattr(
        "services.email_auto_receive_service.fetch_ultimo_andamento_situacao",
        lambda os_num, ano: ultima["value"],
    )
    calls: list[dict] = []

    def fake_add_os_history(ano, id, item, request):
        calls.append({
            "ano": ano, "id": id, "item": item,
            "session_ponto": request.state.sagra_session.ponto,
        })
        return {"status": "ok"}

    monkeypatch.setattr("routers.os_routes.add_os_history", fake_add_os_history)
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    client.cookies.set(svc.KEY_COOKIE_NAME, key)
    return {"client": client, "repo": repo, "key_id": key_id, "calls": calls, "ultima": ultima}


def _andamento(client: TestClient, token: str, **extra: Any):
    body = {"situacao": "em produção", "setor": "Impressão", "obs": "", "face_token": token}
    body.update(extra)
    return client.post("/api/painel-terminal/os/2026/10/andamento", json=body)


def test_lancamento_grava_com_o_operador_do_token(terminal_env):
    env = terminal_env
    response = _andamento(env["client"], _token(terminal_id=env["key_id"]))
    assert response.status_code == 200, response.text
    call = env["calls"][0]
    assert call["item"].usuario == "123456"
    assert call["item"].situacao == "Em Produção"  # rótulo canônico
    assert call["item"].face_token is None and not call["item"].from_tablet
    assert call["session_ponto"] == 123456
    assert "andamento_lancado" in env["repo"].event_types()


def test_token_so_vale_uma_vez(terminal_env):
    env = terminal_env
    token = _token(terminal_id=env["key_id"])
    assert _andamento(env["client"], token).status_code == 200
    assert _andamento(env["client"], token).status_code == 401
    assert len(env["calls"]) == 1


def test_lancamento_rejeita_token_de_outro_terminal_ou_do_tablet(terminal_env):
    env = terminal_env
    assert _andamento(env["client"], _token(terminal_id=env["key_id"] + 99)).status_code == 401
    assert _andamento(env["client"], _token()).status_code == 401
    assert _andamento(env["client"], _token(terminal_id=env["key_id"], os_id=11)).status_code == 401
    assert env["calls"] == []


def test_lancamento_sem_chave_e_negado(terminal_env):
    env = terminal_env
    env["client"].cookies.clear()
    assert _andamento(env["client"], _token(terminal_id=env["key_id"])).status_code == 403
    assert env["calls"] == []


def test_lancamento_aplica_regras_do_tablet(terminal_env):
    env = terminal_env
    token = lambda: _token(terminal_id=env["key_id"])  # noqa: E731
    # Situação só do desktop
    assert _andamento(env["client"], token(), situacao="Cancelada").status_code == 400
    assert _andamento(env["client"], token(), situacao="Gravação Pendente").status_code == 400
    # Situação/setor fora da lista
    assert _andamento(env["client"], token(), situacao="Inventada").status_code == 400
    assert _andamento(env["client"], token(), setor="Inventado").status_code == 400
    # OS congelada
    env["ultima"]["value"] = "Entregue"
    assert _andamento(env["client"], token()).status_code == 409
    assert env["calls"] == []


def test_entrega_registra_o_operador_como_entregador(terminal_env):
    env = terminal_env
    response = _andamento(
        env["client"], _token(terminal_id=env["key_id"]), situacao="Entregue",
        setor="Expedição",
        protocolo_entrega={"entregue_para": "Fulano", "entregue_por": "999999"},
    )
    assert response.status_code == 200, response.text
    assert env["calls"][0]["item"].protocolo_entrega.entregue_por == "123456"


def test_ponto_verify_emite_token_preso_ao_terminal(terminal_env, monkeypatch):
    env = terminal_env
    import database

    rows = {"value": [{"Ponto": 123456, "Nome": "Operador", "AuthAtivo": 1}]}
    monkeypatch.setattr(database.db, "execute_query", lambda *_a, **_k: rows["value"])
    response = env["client"].post(
        "/api/painel-terminal/ponto/verify", json={"ponto": 123456, "os_ano": 2026, "os_id": 10}
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    token = response.json()["face_token"]
    payload = face_svc.verify_face_token(
        token, os_ano=2026, os_id=10, consume=False, terminal_id=env["key_id"]
    )
    assert payload["ponto"] == 123456

    rows["value"] = []
    missing = env["client"].post(
        "/api/painel-terminal/ponto/verify", json={"ponto": 555, "os_ano": 2026, "os_id": 10}
    )
    assert missing.status_code == 404


def test_ponto_verify_tem_limite_por_terminal(terminal_env, monkeypatch):
    env = terminal_env
    import database

    monkeypatch.setattr(database.db, "execute_query", lambda *_a, **_k: [])
    codes = [
        env["client"].post(
            "/api/painel-terminal/ponto/verify", json={"ponto": 1000 + i, "os_ano": 2026, "os_id": 10}
        ).status_code
        for i in range(routes._RATE_LIMITS["ponto"] + 1)
    ]
    assert codes[-1] == 429 and set(codes[:-1]) == {404}


def test_rotas_de_identificacao_exigem_chave(terminal_env):
    env = terminal_env
    env["client"].cookies.clear()
    ponto = env["client"].post(
        "/api/painel-terminal/ponto/verify", json={"ponto": 1, "os_ano": 2026, "os_id": 10}
    )
    assert ponto.status_code == 403
    face = env["client"].post(
        "/api/painel-terminal/face/verify",
        data={"os_ano": "2026", "os_id": "10"},
        files={"file": ("f.jpg", b"123", "image/jpeg")},
    )
    assert face.status_code == 403


def test_resumo_da_os_devolve_so_os_campos_do_modal(terminal_env, monkeypatch):
    env = terminal_env
    from schemas.os import OsDetailsResponse

    monkeypatch.setattr(
        "routers.os_routes.get_os_details",
        lambda ano, id: OsDetailsResponse.model_validate({
            "Titulo": "Cartão", "Tiragem": 500, "NomeUsuario": "Fulano",
            "CotaAtualSaldo": 123.4, "CodUsuarioLink": "999", "Observ": "interna",
        }),
    )
    response = env["client"].post("/api/painel-terminal/os/2026/10/resumo")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["Titulo"] == "Cartão" and body["Tiragem"] == 500
    assert set(body) == set(routes.TERMINAL_RESUMO_FIELDS)
    assert "CotaAtualSaldo" not in body and "CodUsuarioLink" not in body and "Observ" not in body
    assert response.headers["cache-control"] == "no-store"

    env["client"].cookies.clear()
    assert env["client"].post("/api/painel-terminal/os/2026/10/resumo").status_code == 403


def test_middleware_libera_resumo_so_por_post():
    no_perms = lambda _ip: None  # noqa: E731
    assert allow_painel_anonymous_api(
        "/api/painel-terminal/os/2026/10/resumo", "POST", client_ip="10.9.9.9",
        get_client_permissions=no_perms,
    )
    assert not allow_painel_anonymous_api(
        "/api/painel-terminal/os/2026/10/resumo", "GET", client_ip="10.9.9.9",
        get_client_permissions=no_perms,
    )
