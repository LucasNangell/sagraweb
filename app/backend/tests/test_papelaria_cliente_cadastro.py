"""Cadastro do cliente na Papelaria: correções do operador por cliente da OS."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from services import papelaria_cliente_cadastro_service as cadastro_svc
from services import papelaria_variaveis_service as variaveis_svc

VARIAVEIS = {
    "email": {"chave": "email", "fonte": "deputado_email"},
    "gabinete": {"chave": "gabinete", "fonte": "gabinete_numero"},
    "nome_assessor": {"chave": "nome_assessor", "fonte": None},
    "numero_os": {"chave": "numero_os", "fonte": "os_numero"},
}


def test_chave_do_cliente_vem_do_nome_da_os():
    assert cadastro_svc.chave_cliente({"Titular": None, "NomeUsuario": " Paulinho  da Força "}) == "PAULINHO DA FORCA"
    assert cadastro_svc.chave_cliente({"Titular": "Ana Lima", "NomeUsuario": "X"}) == "ANA LIMA"
    assert cadastro_svc.chave_cliente({"Titular": "", "NomeUsuario": ""}) is None


def test_salvar_grava_so_campos_do_cliente_e_apaga_vazios(monkeypatch):
    monkeypatch.setattr(variaveis_svc, "mapa", lambda: VARIAVEIS)
    monkeypatch.setattr(cadastro_svc, "_tabela_ok", True)
    ops_gravadas = []
    with patch.object(cadastro_svc.db, "execute_transaction", side_effect=ops_gravadas.extend), patch.object(
        cadastro_svc, "carregar", return_value={"email": "a@b.br"}
    ):
        out = cadastro_svc.salvar(
            "ANA",
            {"email": " a@b.br ", "gabinete": "", "numero_os": "06000/2026", "__exclusoes": "x", "outro": "y"},
            "222",
        )
    assert out == {"email": "a@b.br"}
    sqls = [(sql.split()[0], params["k"]) for sql, params in ops_gravadas]
    assert sqls == [("INSERT", "email"), ("DELETE", "gabinete")]
    assert ops_gravadas[0][1]["v"] == "a@b.br"


def test_correcao_do_cadastro_vence_fontes_e_vai_no_contexto(monkeypatch):
    from services import papelaria_models_service as models_svc

    row = {
        "NomeUsuario": "ANA LIMA", "Titular": None, "SiglaOrgao": "PT/DF", "GabSalaUsuario": "210",
        "RamalUsuario": "", "Titulo": "", "TipoPublicacaoLink": "Cartão", "Cores": "", "CoresDescricao": "",
        "FrenteVerso": "", "Observ": "",
    }
    monkeypatch.setattr(models_svc.db, "execute_query", lambda *_a, **_k: [row])
    monkeypatch.setattr(models_svc, "list_modelos", lambda: [])
    monkeypatch.setattr(models_svc, "build_prefill_corel", lambda *_a, **_k: {"email": "dep.ana@camara.leg.br"})
    monkeypatch.setattr(models_svc, "_campos_produto_da_ultima_prova", lambda *_a: (None, {}))
    monkeypatch.setattr(models_svc, "_job_ultima_prova", lambda *_a, **_k: None)
    monkeypatch.setattr(models_svc, "match_modelos_para_os", lambda *_a: ([], [], None))
    monkeypatch.setattr(variaveis_svc, "mapa", lambda: VARIAVEIS)
    monkeypatch.setattr(cadastro_svc, "carregar", lambda cliente: {"email": "ana@gmail.com"} if cliente == "ANA LIMA" else {})
    with patch("services.proof_papelaria_service.load_cliente_alteracao_prova", return_value=None):
        ctx = models_svc.build_os_context(2026, 6000)
    assert ctx["prefill"]["email"] == "ana@gmail.com"
    assert ctx["cadastro_cliente"] == {"email": "ana@gmail.com"}


@pytest.fixture
def client():
    from routers import papelaria_routes

    app = FastAPI()
    app.include_router(papelaria_routes.router, prefix="/api")
    app.dependency_overrides[papelaria_routes._require_papelaria_access] = lambda: type(
        "S", (), {"ponto": "222", "nome": "Bruno"}
    )()
    return TestClient(app)


def test_rota_usa_cliente_da_os_e_nao_do_payload(client, monkeypatch):
    from routers import papelaria_routes

    monkeypatch.setattr(papelaria_routes, "_sp_livre", lambda *_a: None)
    monkeypatch.setattr(papelaria_routes.db, "execute_query", lambda *_a, **_k: [{"Titular": None, "NomeUsuario": "Ana Lima"}])
    with patch.object(cadastro_svc, "salvar", return_value={"email": "x@y.br"}) as salvar:
        res = client.put(
            "/api/papelaria/os/2026/6000/cadastro-cliente",
            json={"campos": {"email": "x@y.br", "nome_deputado": "Outra Pessoa"}},
        )
    assert res.status_code == 200
    assert res.json() == {"cadastro_cliente": {"email": "x@y.br"}}
    assert salvar.call_args.args[0] == "ANA LIMA"
    assert salvar.call_args.args[2] == "222"


def test_rota_recusa_409_com_sp_em_uso(client, monkeypatch):
    from routers import papelaria_routes

    def em_uso(*_a):
        raise HTTPException(409, {"code": "os_edit_locked", "holder_nome": "Ana"})

    monkeypatch.setattr(papelaria_routes, "_sp_livre", em_uso)
    with patch.object(cadastro_svc, "salvar") as salvar:
        res = client.put("/api/papelaria/os/2026/6000/cadastro-cliente", json={"campos": {"email": "x@y.br"}})
    assert res.status_code == 409
    salvar.assert_not_called()
