"""Recuperação e primeiro acesso por ponto, com Exchange e MySQL simulados."""

from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import auth_routes
from security.api_auth import APIAccessMiddleware
from services import account_password_service as recovery


@pytest.fixture
def account_flow(monkeypatch, session_secret):
    account = {"Nome": "Pessoa de teste", "Email": "pessoa@example.test", "EmailVerified": 1}
    updates = []
    sends = []
    cursor = SimpleNamespace(rowcount=1)

    def execute(sql, params):
        updates.append((" ".join(sql.split()), params))

    @contextmanager
    def db_cursor():
        yield cursor

    def query(sql, params):
        if "SELECT Nome, Email, EmailVerified" in sql:
            return [account.copy()] if params == (12345,) else []
        if "SELECT 1 FROM tabUsuarios" in sql:
            return []
        execute(sql, params)
        return []

    cursor.execute = execute
    monkeypatch.setattr(recovery.db, "cursor", db_cursor)
    monkeypatch.setattr(recovery.db, "execute_query", query)
    monkeypatch.setattr(recovery, "lookup_gal_contacts_for_ponto", lambda *_a, **_k: [])
    monkeypatch.setattr(recovery, "send_activation_email", lambda **kw: sends.append(("activate", kw)))
    monkeypatch.setattr(recovery, "send_password_reset_email", lambda **kw: sends.append(("reset", kw)))

    app = FastAPI()
    app.add_middleware(APIAccessMiddleware)
    app.include_router(auth_routes.router)
    with TestClient(app, client=("10.1.1.55", 50000), base_url="https://intranet.example") as client:
        yield client, account, cursor, updates, sends


def test_confirma_ponto_e_destinatario_sem_aceitar_email_digitado(account_flow):
    client, _, _, updates, sends = account_flow
    preview = client.post("/api/auth/password-email", json={"ponto": 12345}).json()
    assert preview["email"] == "pessoa@example.test"
    assert not updates and not sends

    body = {"ponto": 12345, "confirmation": preview["confirmation"]}
    assert client.post("/api/auth/forgot-password", json={**body, "email": "outro@example.test"}).status_code == 422
    assert client.post("/api/auth/forgot-password", json=body).status_code == 200
    assert "PasswordResetToken" in updates[0][0]
    assert sends[0][0] == "reset"
    assert sends[0][1]["to_email"] == "pessoa@example.test"
    assert sends[0][1]["strict"] is True


def test_primeiro_acesso_localiza_alias_exato_no_gal(account_flow, monkeypatch):
    client, account, _, updates, sends = account_flow
    account.update(Email=None, EmailVerified=0)

    def gal(digits, *, strict_tls):
        assert digits == "12345" and strict_tls
        return [
            {"alias": "p_123456", "email": "outro@camara.leg.br", "mailbox_type": "Mailbox"},
            {"alias": "P_12345", "email": "pessoa@camara.leg.br", "mailbox_type": "Mailbox"},
        ]

    monkeypatch.setattr(recovery, "lookup_gal_contacts_for_ponto", gal)
    preview = client.post("/api/auth/password-email", json={"ponto": 12345}).json()
    assert preview["email"] == "pessoa@camara.leg.br"
    assert not sends
    res = client.post("/api/auth/forgot-password", json={"ponto": 12345, "confirmation": preview["confirmation"]})
    assert res.status_code == 200
    assert "ActivationToken" in updates[0][0]
    assert sends[0][0] == "activate"
    assert sends[0][1]["to_email"] == "pessoa@camara.leg.br"


def test_sem_email_ou_com_resultado_ambiguo_orienta_contatar_administrador(account_flow, monkeypatch):
    client, account, _, updates, sends = account_flow
    account.update(Email=None, EmailVerified=0)
    absent = client.post("/api/auth/password-email", json={"ponto": 12345})
    assert absent.status_code == 404
    assert "João Lucas, na Sefoc, pelo ramal 6-2734" in absent.json()["detail"]

    monkeypatch.setattr(recovery, "lookup_gal_contacts_for_ponto", lambda *_a, **_k: [
        {"alias": "p_12345", "email": "um@camara.leg.br", "mailbox_type": "Mailbox"},
        {"alias": "p_12345", "email": "dois@camara.leg.br", "mailbox_type": "Mailbox"},
    ])
    assert client.post("/api/auth/password-email", json={"ponto": 12345}).status_code == 404
    assert not updates and not sends


def test_ponto_sem_cadastro_no_sagra_nao_consulta_exchange_nem_envia_link(account_flow, monkeypatch):
    client, _, _, updates, sends = account_flow

    def unexpected_directory_lookup(*_a, **_k):
        pytest.fail("A consulta institucional só é permitida para usuários cadastrados no SAGRA")

    monkeypatch.setattr(recovery, "lookup_gal_contacts_for_ponto", unexpected_directory_lookup)
    res = client.post("/api/auth/password-email", json={"ponto": 54321})
    assert res.status_code == 404
    assert "João Lucas, na Sefoc, pelo ramal 6-2734" in res.json()["detail"]
    res = client.post("/api/auth/forgot-password", json={"ponto": 54321, "confirmation": f"9999999999.{64 * 'a'}"})
    assert res.status_code == 404
    assert not updates and not sends


def test_exibe_email_mascarado_na_internet_e_rejeita_confirmacao_de_email_alterado(account_flow):
    client, account, _, updates, sends = account_flow
    res = client.post("/api/auth/password-email", json={"ponto": 12345}, headers={"Host": "cgraf.online"})
    assert res.json()["email"] == "p***@example.test"
    account["Email"] = "novo@example.test"
    body = {"ponto": 12345, "confirmation": res.json()["confirmation"]}
    assert client.post("/api/auth/forgot-password", json=body).status_code == 409
    assert not updates and not sends


def test_falha_no_envio_restaura_token_anterior(account_flow, monkeypatch):
    client, account, _, updates, _ = account_flow
    account.update(PasswordResetToken="token-anterior", PasswordResetExpires="2026-12-04 17:00:00")

    def fail(**_kw):
        raise RuntimeError("Exchange indisponível")

    monkeypatch.setattr(recovery, "send_password_reset_email", fail)
    preview = client.post("/api/auth/password-email", json={"ponto": 12345}).json()
    res = client.post("/api/auth/forgot-password", json={"ponto": 12345, "confirmation": preview["confirmation"]})
    assert res.status_code == 503
    assert updates[1][1][:3] == (account["Email"], account["PasswordResetToken"], account["PasswordResetExpires"])
    assert updates[1][1][4] == updates[0][1][1]


def test_link_de_senha_usa_prefixo_da_spa_e_token_no_fragmento(monkeypatch):
    from services import activation_email_service, password_reset_email_service

    monkeypatch.setattr(activation_email_service, "resolve_link_web_base", lambda: "https://intranet.example")
    monkeypatch.setattr(activation_email_service.config_manager, "uses_nginx_api_path", lambda: True)
    assert activation_email_service.build_activation_link("token-teste") == (
        "https://intranet.example/sagra/login/activate#token=token-teste"
    )
    assert password_reset_email_service.build_password_reset_link("token-teste") == (
        "https://intranet.example/sagra/login/reset#token=token-teste"
    )


def test_exchange_com_erro_soap_nao_confirma_envio(monkeypatch):
    from lxml import etree
    from services.ews_service import EWSOperationError, EWSService

    response = etree.fromstring(b"""
        <CreateItemResponseMessage ResponseClass="Error"
          xmlns="http://schemas.microsoft.com/exchange/services/2006/messages">
          <ResponseCode>ErrorAccessDenied</ResponseCode>
        </CreateItemResponseMessage>
    """)
    exchange = EWSService(ews_url="https://example.test/EWS")
    monkeypatch.setattr(exchange, "_post", lambda _envelope: response)
    with pytest.raises(EWSOperationError) as error:
        exchange.send_email(
            to=["pessoa@example.test"], subject="Teste", html_body="Teste",
            embed_images=False, require_delivery_confirmation=True,
        )
    assert error.value.response_code == "ErrorAccessDenied"
