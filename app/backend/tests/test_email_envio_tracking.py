"""Validação síncrona do envio EWS e registro em tabEmailEnvios."""
from __future__ import annotations

from typing import Any, List, Tuple

import pytest
from fastapi import HTTPException
from lxml import etree

from services import email_envio_log_service as envio_log
from services import ews_service
from services.ews_service import EWSOperationError, EWSService, EWSSoapFaultError

M_NS = "http://schemas.microsoft.com/exchange/services/2006/messages"


def _response(response_class: str, code: str = "NoError") -> etree._Element:
    return etree.fromstring(
        f"""
        <soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/">
          <soap:Body>
            <CreateItemResponse xmlns="{M_NS}">
              <ResponseMessages>
                <CreateItemResponseMessage ResponseClass="{response_class}">
                  <ResponseCode>{code}</ResponseCode>
                  <MessageText>detalhe</MessageText>
                </CreateItemResponseMessage>
              </ResponseMessages>
            </CreateItemResponse>
          </soap:Body>
        </soap:Envelope>
        """.encode()
    )


class _FakeDb:
    def __init__(self) -> None:
        self.calls: List[Tuple[str, Any]] = []

    def execute_query(self, query, params=None):
        self.calls.append((" ".join(str(query).split()), params))
        return []

    def statements(self, prefix: str) -> List[Tuple[str, Any]]:
        return [c for c in self.calls if c[0].startswith(prefix)]


@pytest.fixture
def fake_db(monkeypatch):
    import database

    fake = _FakeDb()
    monkeypatch.setattr(database, "db", fake)
    monkeypatch.setenv("EMAIL_ENVIO_LOG_ENABLED", "true")
    monkeypatch.setattr(envio_log, "_schema_ready", False)
    return fake


@pytest.fixture(autouse=True)
def _reset_tracking_header(monkeypatch):
    monkeypatch.setattr(ews_service, "_tracking_header_supported", None)
    monkeypatch.delenv("EMAIL_TRACKING_HEADER_ENABLED", raising=False)


def _service(responses):
    service = EWSService(ews_url="https://example.test/EWS/Exchange.asmx")
    envelopes: List[str] = []

    def fake_post(envelope: str):
        envelopes.append(envelope)
        item = responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    service._post = fake_post  # type: ignore[method-assign]
    return service, envelopes


def _send(service, **extra):
    return service.send_email(
        to=["inexistente@example.test"],
        subject="Prova OS 123/2026",
        html_body="<p>Teste</p>",
        from_mailbox="sefoc@example.test",
        embed_images=False,
        **extra,
    )


def test_envio_com_sucesso_retorna_uid_e_envia_cabecalho_de_rastreio(fake_db):
    service, envelopes = _service([_response("Success")])

    envio_uid = _send(
        service,
        envio_context={"tipo": "proof", "ponto": "p_918713", "nro_os": 123, "ano_os": 2026},
    )

    assert len(envio_uid) == 32
    assert 'PropertyName="X-Sagra-Envio-Id"' in envelopes[0]
    assert f"<t:Value>{envio_uid}</t:Value>" in envelopes[0]

    inserts = fake_db.statements("INSERT INTO tabEmailEnvios")
    assert len(inserts) == 1
    params = inserts[0][1]
    assert params[0] == envio_uid
    assert params[1:6] == ("proof", "918713", 123, 2026, "sefoc@example.test")
    assert params[6] == '["inexistente@example.test"]'
    assert params[8] == envio_log.STATUS_ENVIANDO

    updates = fake_db.statements("UPDATE tabEmailEnvios")
    assert updates[-1][1] == (envio_log.STATUS_ENVIADO, 1, envio_uid)


def test_resposta_de_erro_sem_flag_de_confirmacao_agora_falha(fake_db):
    """Antes o ResponseClass=Error era ignorado e o usuário via 'enviado'."""
    service, _ = _service([_response("Error", "ErrorInvalidRecipients")])

    with pytest.raises(EWSOperationError) as error:
        _send(service, require_delivery_confirmation=False)

    assert error.value.response_code == "ErrorInvalidRecipients"
    assert "destinatários são inválidos" in error.value.user_message
    update = fake_db.statements("UPDATE tabEmailEnvios")[-1][1]
    assert update[0] == envio_log.STATUS_FALHA_ENVIO
    assert update[1] == "ErrorInvalidRecipients"
    assert "destinatários" in update[2]


def test_resposta_sem_response_message_e_tratada_como_falha(fake_db):
    empty = etree.fromstring(
        b'<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body/></soap:Envelope>'
    )
    service, _ = _service([empty])

    with pytest.raises(EWSOperationError) as error:
        _send(service)
    assert error.value.response_code == "SemResposta"


def test_warning_do_exchange_conta_como_enviado(fake_db):
    service, _ = _service([_response("Warning", "ErrorBatchProcessingStopped")])

    envio_uid = _send(service)

    assert fake_db.statements("UPDATE tabEmailEnvios")[-1][1][0] == envio_log.STATUS_ENVIADO
    assert envio_uid


def test_exchange_que_recusa_cabecalho_reenvia_sem_ele_e_desliga(fake_db):
    service, envelopes = _service(
        [
            EWSSoapFaultError("SOAP", "ErrorSchemaValidation", "ExtendedProperty"),
            _response("Success"),
            _response("Success"),
        ]
    )

    envio_uid = _send(service)

    assert len(envelopes) == 2
    assert "X-Sagra-Envio-Id" in envelopes[0]
    assert "X-Sagra-Envio-Id" not in envelopes[1]
    assert fake_db.statements("UPDATE tabEmailEnvios")[-1][1] == (
        envio_log.STATUS_ENVIADO,
        0,
        envio_uid,
    )

    _send(service)
    assert "X-Sagra-Envio-Id" not in envelopes[2]


def test_recusa_que_nao_e_do_cabecalho_nao_reenvia(fake_db):
    service, envelopes = _service([_response("Error", "ErrorSendAsDenied")])

    with pytest.raises(EWSOperationError):
        _send(service)
    assert len(envelopes) == 1


def test_cabecalho_pode_ser_desligado_por_configuracao(monkeypatch):
    monkeypatch.setenv("EMAIL_TRACKING_HEADER_ENABLED", "false")
    service, envelopes = _service([_response("Success")])

    _send(service)

    assert "X-Sagra-Envio-Id" not in envelopes[0]


def test_falha_no_banco_nao_impede_envio(monkeypatch):
    import database

    class _BrokenDb:
        def execute_query(self, *_a, **_kw):
            raise RuntimeError("MySQL fora")

    monkeypatch.setattr(database, "db", _BrokenDb())
    monkeypatch.setenv("EMAIL_ENVIO_LOG_ENABLED", "true")
    monkeypatch.setattr(envio_log, "_schema_ready", False)
    service, _ = _service([_response("Success")])

    assert _send(service)


def test_soap_fault_http_500_expoe_codigo_e_mantem_compatibilidade():
    import requests

    service = EWSService(ews_url="https://example.test/EWS/Exchange.asmx")
    fault = (
        b'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault>'
        b"<faultcode>a:ErrorSchemaValidation</faultcode><faultstring>invalid</faultstring>"
        b'<detail><e:ResponseCode xmlns:e="http://schemas.microsoft.com/exchange/services/2006/errors">'
        b"ErrorSchemaValidation</e:ResponseCode></detail></s:Fault></s:Body></s:Envelope>"
    )

    class _Resp:
        status_code = 500
        content = fault

        def raise_for_status(self):
            raise requests.HTTPError(response=self)

    service.session.post = lambda *_a, **_kw: _Resp()  # type: ignore[method-assign]

    with pytest.raises(EWSSoapFaultError) as error:
        service._post("<x/>")
    assert error.value.response_code == "ErrorSchemaValidation"
    assert isinstance(error.value, ews_service.EWSUnavailableError)
    assert str(error.value) == "Exchange retornou erro. Tente novamente em instantes."


@pytest.mark.parametrize(
    ("exc", "status"),
    [
        (EWSOperationError("CreateItem", "ErrorInvalidRecipients"), 422),
        (EWSOperationError("CreateItem", "ErrorSendAsDenied"), 422),
        (EWSSoapFaultError("SOAP", "ErrorServerBusy"), 503),
        (ews_service.EWSUnavailableError("Exchange não respondeu a tempo."), 503),
        (RuntimeError("boom interno"), 500),
    ],
)
def test_mapeamento_http_da_falha_de_envio(exc, status):
    from resilience.http_errors import ews_send_http_exception

    http_exc = ews_send_http_exception(exc)

    assert isinstance(http_exc, HTTPException)
    assert http_exc.status_code == status
    assert "boom interno" not in str(http_exc.detail)


def test_rota_send_devolve_motivo_legivel(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import email_routes
    from security.session_auth import SessionData, require_session

    class _Service:
        def send_email(self, **_kwargs):
            raise EWSOperationError("CreateItem", "ErrorInvalidRecipients", "x")

    monkeypatch.setattr(
        email_routes, "_resolve_ews_for_ponto", lambda _p: (_Service(), None)
    )
    app = FastAPI()
    app.include_router(email_routes.router)
    app.dependency_overrides[require_session] = lambda: SessionData(
        ponto=918713, nome="Teste", ip="127.0.0.1", iat=0
    )
    client = TestClient(app)
    prefix = email_routes.router.prefix or ""

    response = client.post(
        f"{prefix}/send",
        json={"to": ["inexistente@example.test"], "subject": "a", "html": "<p>b</p>"},
    )

    assert response.status_code == 422
    assert "destinatários são inválidos" in response.json()["detail"]
