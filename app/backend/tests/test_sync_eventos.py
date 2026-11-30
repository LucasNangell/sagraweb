"""Testes — POST /api/sync/eventos (clients Access / modSagraSync)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from security.api_auth import APIAccessMiddleware

TOKEN = "token-de-teste-sync-eventos-32chars"
G1 = "7edcddd2-0ec8-4bba-9804-6ffd20b4c8d0"
G2 = "3f796466-e881-4f2a-9314-776d1d4e8368"
G3 = "e58a6159-75a1-47ca-ba8d-ad93f9b4cb13"


class FakeDb:
    """Imita o INSERT ... ON DUPLICATE KEY UPDATE id = id: guid repetido afeta 0 linhas."""

    def __init__(self, falhar: bool = False):
        self.linhas: dict[str, tuple] = {}
        self.falhar = falhar

    @contextmanager
    def cursor(self):
        db = self

        class _Cur:
            def executemany(self, sql, params):
                if db.falhar:
                    raise RuntimeError("MySQL fora")
                assert "ON DUPLICATE KEY UPDATE" in sql
                novos = 0
                for p in params:
                    if p[0] not in db.linhas:
                        db.linhas[p[0]] = p
                        novos += 1
                return novos

        yield _Cur()


@pytest.fixture
def fake_db(monkeypatch):
    import database

    fake = FakeDb()
    monkeypatch.setattr(database, "db", fake)
    return fake


def _client(monkeypatch, token=TOKEN, ip="10.1.2.30", sagra_prefix=False):
    if token is None:
        monkeypatch.delenv("SAGRA_SYNC_CLIENTE_TOKEN", raising=False)
    else:
        monkeypatch.setenv("SAGRA_SYNC_CLIENTE_TOKEN", token)
    from routers import sync_eventos_routes

    app = FastAPI()
    if sagra_prefix:
        from routers.api import SagraApiPrefixMiddleware

        app.add_middleware(SagraApiPrefixMiddleware)
    app.add_middleware(APIAccessMiddleware)
    app.include_router(sync_eventos_routes.router, prefix="/api")
    return TestClient(app, client=(ip, 50000))


def _ev(guid=G1, **extra):
    ev = {
        "guid": guid, "banco": "OS_Atual", "tabela": "tabProtocolos", "operacao": "O",
        "chave": "123/2026", "rotina": "AdicionarEditarAndamento", "usuario": "p_918713",
        "maquina": "DC-425740", "alterado_em": "2026-11-30T14:05:01", "tentativas": 0,
    }
    ev.update(extra)
    return ev


def _lote(*eventos):
    return {
        "cliente": {"banco": "OS_Atual", "maquina": "DC-425740", "usuario": "p_918713",
                    "arquivo": "Sagra Cliente - OS Atual.mdb", "versao_sync": "1.0.0",
                    "enviado_em": "2026-11-30T14:05:03"},
        "eventos": list(eventos),
    }


H = {"X-Sagra-Cliente": TOKEN}


class TestAuth:
    def test_sem_token_401(self, monkeypatch, fake_db):
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev()))
        assert res.status_code == 401
        assert not fake_db.linhas

    def test_token_errado_401(self, monkeypatch, fake_db):
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev()), headers={"X-Sagra-Cliente": "x"})
        assert res.status_code == 401

    def test_token_nao_configurado_desliga(self, monkeypatch, fake_db):
        res = _client(monkeypatch, token=None).post("/api/sync/eventos", json=_lote(_ev()), headers=H)
        assert res.status_code == 401

    def test_ip_externo_401(self, monkeypatch, fake_db):
        res = _client(monkeypatch, ip="200.150.10.5").post("/api/sync/eventos", json=_lote(_ev()), headers=H)
        assert res.status_code == 401

    def test_independe_de_sync_andamentos_e_master_ip(self, monkeypatch, fake_db):
        with patch("config_manager.config_manager.is_sync_andamentos_enabled", return_value=False):
            res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev()), headers=H)
        assert res.status_code == 200

    def test_prefixo_sagra_api(self, monkeypatch, fake_db):
        res = _client(monkeypatch, sagra_prefix=True).post("/sagra/api/sync/eventos", json=_lote(_ev()), headers=H)
        assert res.status_code == 200

    def test_outras_rotas_sync_continuam_admin(self, monkeypatch, fake_db):
        from security.sync_eventos_auth import is_sync_eventos_path

        assert is_sync_eventos_path("/api/sync/eventos", "POST")
        assert not is_sync_eventos_path("/api/sync/eventos", "GET")
        assert not is_sync_eventos_path("/api/sync/start", "POST")


class TestGravacao:
    def test_grava_lote_com_usuario_e_maquina(self, monkeypatch, fake_db):
        exc = _ev(G2, tabela="tabAndamento", operacao="D", chave="001232026-02", rotina="RemoverAndamento")
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev(), exc), headers=H)
        assert res.status_code == 200
        assert res.json() == {"ok": True, "recebidos": 2, "gravados": 2, "duplicados": 0, "descartados": 0}
        guid, banco, tabela, op, chave, rotina, alterado, usuario, maquina, versao, ip = fake_db.linhas[G2]
        assert (banco, tabela, op, chave, rotina) == ("OS_Atual", "tabAndamento", "D", "001232026-02", "RemoverAndamento")
        assert (usuario, maquina, versao, ip) == ("p_918713", "DC-425740", "1.0.0", "10.1.2.30")
        assert alterado.isoformat() == "2026-11-30T14:05:01"

    def test_reenvio_do_mesmo_guid_nao_duplica(self, monkeypatch, fake_db):
        c = _client(monkeypatch)
        assert c.post("/api/sync/eventos", json=_lote(_ev()), headers=H).json()["gravados"] == 1
        res = c.post("/api/sync/eventos", json=_lote(_ev(), _ev(G3)), headers=H).json()
        assert (res["gravados"], res["duplicados"]) == (1, 1)
        assert len(fake_db.linhas) == 2

    def test_invalidos_descartados_e_lote_aceito(self, monkeypatch, fake_db):
        lote = _lote(
            _ev(),
            _ev("nao-e-guid"),
            _ev(G2, tabela="tabUsuarios"),
            _ev(G3, chave="123-2026"),
            "texto solto",
        )
        res = _client(monkeypatch).post("/api/sync/eventos", json=lote, headers=H)
        assert res.status_code == 200
        assert res.json()["gravados"] == 1 and res.json()["descartados"] == 4

    def test_usuario_e_maquina_do_bloco_cliente_quando_faltam(self, monkeypatch, fake_db):
        ev = _ev()
        del ev["usuario"], ev["maquina"]
        _client(monkeypatch).post("/api/sync/eventos", json=_lote(ev), headers=H)
        assert fake_db.linhas[G1][7:9] == ("p_918713", "DC-425740")

    def test_data_invalida_vira_nulo(self, monkeypatch, fake_db):
        _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev(alterado_em="ontem")), headers=H)
        assert fake_db.linhas[G1][6] is None

    def test_erro_do_banco_503_para_reenviar(self, monkeypatch, fake_db):
        fake_db.falhar = True
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev()), headers=H)
        assert res.status_code == 503

    def test_lote_grande_demais_422(self, monkeypatch, fake_db):
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(*[_ev()] * 501), headers=H)
        assert res.status_code == 422

    def test_banco_papelaria_atual_do_client_vira_papelaria(self, monkeypatch, fake_db):
        """O client da Papelaria saiu com SAGRA_BANCO = "Papelaria_Atual" (30/11/2026)."""
        res = _client(monkeypatch).post(
            "/api/sync/eventos", json=_lote(_ev(banco="Papelaria_Atual", chave="6324/2026")), headers=H
        )
        assert res.json()["gravados"] == 1 and res.json()["descartados"] == 0
        assert fake_db.linhas[G1][1] == "Papelaria"

    def test_normalizar_banco(self):
        from services.sync_eventos_service import normalizar_banco

        assert normalizar_banco("Papelaria_Atual") == "Papelaria"
        assert normalizar_banco("papelaria atual") == "Papelaria"
        assert normalizar_banco("Papelaria") == "Papelaria"
        assert normalizar_banco("os_atual") == "OS_Atual"
        assert normalizar_banco("OS-Atual") == "OS_Atual"
        assert normalizar_banco("OS_Antiga") == "OS_Antiga"  # continua inválido
        assert normalizar_banco("") == ""

    def test_banco_desconhecido_continua_descartado(self, monkeypatch, fake_db):
        res = _client(monkeypatch).post("/api/sync/eventos", json=_lote(_ev(banco="OS_Antiga")), headers=H)
        assert res.json()["descartados"] == 1

    def test_chaves(self):
        from services.sync_eventos_service import chave_valida

        assert chave_valida("tabProtocolos", "O", "1/2026")
        assert chave_valida("tabAndamento", "O", "123/2026")
        assert chave_valida("tabAndamento", "D", "001232026-02")
        assert not chave_valida("tabAndamento", "D", "123/2026")
        assert chave_valida("tabProtocolos", "D", "123/2026")
        assert not chave_valida("tabProtocolos", "O", "123/26")
