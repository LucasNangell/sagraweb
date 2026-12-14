"""Bloqueio por SP na Papelaria: reaproveita tab_os_edit_lock (origem «papelaria»)."""
from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import os_edit_lock_service as lock_svc
from services.os_edit_lock_service import (
    TTL_SECONDS,
    OsEditLockedError,
    acquire_lock,
    assert_holder_or_acquire,
    assert_not_locked_by_other,
    get_lock_status,
)

NOW = datetime(2026, 12, 14, 10, 0, 0)
DESDE = datetime(2026, 12, 14, 9, 30, 0)


def _row(ponto=111, nome="Ana", heartbeat=None, origem="papelaria", nro=6000, ano=2026):
    return {
        "nro_protocolo": nro,
        "ano_protocolo": ano,
        "ponto": ponto,
        "nome": nome,
        "origem": origem,
        "token": "token-aaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
        "acquired_at": DESDE,
        "heartbeat_at": heartbeat if heartbeat is not None else NOW - timedelta(seconds=5),
    }


def _query_by_sp(rows_by_sp):
    """execute_query fake: (nro, ano) -> linhas."""
    return lambda _sql, params: rows_by_sp.get(tuple(params), [])


# --- serviço ---------------------------------------------------------------


def test_livre_nao_bloqueia(monkeypatch):
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp({}))
    assert_not_locked_by_other([(2026, 6000)], 222, now=NOW)


def test_trava_de_outro_usuario_bloqueia_com_quem_e_desde(monkeypatch):
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp({(6000, 2026): [_row()]}))
    with pytest.raises(OsEditLockedError) as exc:
        assert_not_locked_by_other([(2026, 6000)], 222, now=NOW)
    detail = exc.value.to_detail()
    assert detail["code"] == "os_edit_locked"
    assert detail["holder_nome"] == "Ana"
    assert detail["holder_ponto"] == 111
    assert detail["origem"] == "papelaria"
    assert detail["acquired_at"] == "2026-12-14T09:30:00"
    assert "Papelaria" in detail["message"]


def test_trava_propria_nao_bloqueia(monkeypatch):
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp({(6000, 2026): [_row()]}))
    assert_not_locked_by_other([(2026, 6000)], 111, now=NOW)


def test_trava_expirada_libera(monkeypatch):
    velho = NOW - timedelta(seconds=TTL_SECONDS + 1)
    monkeypatch.setattr(
        lock_svc.db, "execute_query", _query_by_sp({(6000, 2026): [_row(heartbeat=velho)]})
    )
    assert_not_locked_by_other([(2026, 6000)], 222, now=NOW)
    status = get_lock_status(6000, 2026, 222, now=NOW)
    assert status["locked"] is False and status["expired"] is True


def test_status_traz_desde(monkeypatch):
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp({(6000, 2026): [_row()]}))
    status = get_lock_status(6000, 2026, 222, now=NOW)
    assert status["locked"] is True
    assert status["is_self"] is False
    assert status["holder_nome"] == "Ana"
    assert status["acquired_at"] == "2026-12-14T09:30:00"


def test_acquire_aceita_origem_papelaria(monkeypatch):
    cursor = MagicMock()
    cursor.fetchone.return_value = None
    monkeypatch.setattr(lock_svc.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    out = acquire_lock(6000, 2026, 111, "Ana", "papelaria", "token-papelaria-aaaaaaaaaaaaaaaaaaaa", now=NOW)
    assert out["origem"] == "papelaria"


def test_trava_papelaria_impede_andamento_de_outro(monkeypatch):
    """As rotas de andamento (enforce_interactive_lock) já respeitam a trava da Papelaria."""
    cursor = MagicMock()
    cursor.fetchone.return_value = _row()
    monkeypatch.setattr(lock_svc.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    with pytest.raises(OsEditLockedError) as exc:
        assert_holder_or_acquire(6000, 2026, 222, "Bruno", "andamento", now=NOW)
    assert exc.value.holder_nome == "Ana"


def test_mesmo_usuario_retoma_trava_com_o_token_da_papelaria(monkeypatch):
    """O keep-alive da tela readquire com o próprio token: cura a troca de token do editor de andamento."""
    cursor = MagicMock()
    outro_token = dict(_row(), token="token-editor-andamento-zzzzzzzzzzzzzz")
    cursor.fetchone.return_value = outro_token
    monkeypatch.setattr(lock_svc.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    out = acquire_lock(6000, 2026, 111, "Ana", "papelaria", "token-papelaria-aaaaaaaaaaaaaaaaaaaa", now=NOW)
    assert out["token"] == "token-papelaria-aaaaaaaaaaaaaaaaaaaa"
    assert out["held"] is True


# --- rotas -----------------------------------------------------------------


@pytest.fixture
def client():
    from routers import papelaria_imposicao_routes, papelaria_routes

    app = FastAPI()
    app.include_router(papelaria_routes.router, prefix="/api")
    app.include_router(papelaria_imposicao_routes.router, prefix="/api")
    app.dependency_overrides[papelaria_routes._require_papelaria_access] = lambda: type(
        "S", (), {"ponto": "222", "nome": "Bruno"}
    )()
    return TestClient(app)


def _lock_de_ana(monkeypatch, *sps):
    agora = datetime.now()
    rows = {(nro, ano): [_row(nro=nro, ano=ano, heartbeat=agora)] for ano, nro in sps}
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp(rows))


def _job_payload():
    return {"ano": 2026, "nro": 6000, "modelo_id": 1, "dados": {}}


def test_criar_prova_recusa_409_quando_outro_usa(client, monkeypatch):
    _lock_de_ana(monkeypatch, (2026, 6000))
    with patch("services.papelaria_jobs_service.create_job") as create:
        res = client.post("/api/papelaria/jobs", json=_job_payload())
    assert res.status_code == 409
    assert res.json()["detail"]["holder_nome"] == "Ana"
    create.assert_not_called()


def test_criar_prova_segue_quando_livre(client, monkeypatch):
    monkeypatch.setattr(lock_svc.db, "execute_query", _query_by_sp({}))
    with patch("services.papelaria_jobs_service.create_job", return_value={"id": 7}):
        res = client.post("/api/papelaria/jobs", json=_job_payload())
    assert res.status_code == 200
    assert res.json() == {"id": 7}


def test_aprovar_prova_e_email_recusa_409(client, monkeypatch):
    _lock_de_ana(monkeypatch, (2026, 6000))
    with patch(
        "services.papelaria_jobs_service.get_job",
        return_value={"ano_protocolo": 2026, "nro_protocolo": 6000},
    ), patch("services.papelaria_jobs_service.approve_job_prova") as approve:
        res = client.post("/api/papelaria/jobs/9/aprovar-prova")
    assert res.status_code == 409
    approve.assert_not_called()


def test_imposicao_recusa_se_sp_juntada_esta_em_uso(client, monkeypatch):
    _lock_de_ana(monkeypatch, (2026, 6101))
    with patch("services.papelaria_jobs_service.create_imposicao_job") as create:
        res = client.post(
            "/api/papelaria/os/2026/6000/imposicao",
            json={"ano": 2026, "nro": 6000, "juntada_os": [{"ano": 2026, "nro": 6101}]},
        )
    assert res.status_code == 409
    create.assert_not_called()


def test_replicar_e_refazer_imposicao_recusam_409(client, monkeypatch):
    _lock_de_ana(monkeypatch, (2026, 6000))
    res = client.post("/api/papelaria/os/2026/6000/repeticao", json={"propria": True})
    assert res.status_code == 409
    res = client.post("/api/papelaria/os/2026/6000/imposicao/refazer")
    assert res.status_code == 409
