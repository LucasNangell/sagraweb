"""Resposta de e-mail com os modelos da categoria «E-mails de resposta»."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import email_routes
from security.session_auth import SessionData, require_session
from services import email_template_model_service as models
from services import email_template_service


def _model(**over):
    return {
        "id": 7,
        "grupo": "resposta",
        "variante": "sem_portal",
        "nome": "Recebido",
        "assunto": "",
        "html": "<p>OS {{nr_os}}/{{ano}} - {{titulo}} - {{operador}}</p>",
        **over,
    }


@pytest.fixture
def ctx(monkeypatch):
    state = SimpleNamespace(model=_model(), sent=[], andamentos=[], os_rows=[
        {"solicitante": "Maria", "produto": "Cartaz", "titulo": "Evento"}
    ])

    class _Service:
        def find_folder_id(self, *_a):
            return "pasta"

        def send_email(self, **kwargs):
            state.sent.append(kwargs)
            return "uid"

        def mark_as_read_and_categorize(self, **_kw):
            pass

    monkeypatch.setattr(
        email_routes,
        "_resolve_ews_for_ponto",
        lambda _p: (
            _Service(),
            SimpleNamespace(
                sent_folder_routing={},
                send_mailbox_os_lt_5000="",
                send_mailbox_os_gte_5000="",
            ),
        ),
    )
    monkeypatch.setattr(
        email_routes, "db", SimpleNamespace(execute_query=lambda *_a: state.os_rows)
    )
    monkeypatch.setattr(
        email_routes,
        "_register_pendencia_email_andamento",
        lambda **kw: state.andamentos.append(kw),
    )
    monkeypatch.setattr(
        email_template_service,
        "get_global_send_mailboxes",
        lambda: {"os_lt_5000": "a@x.br", "os_gte_5000": "b@x.br"},
    )
    monkeypatch.setattr(models, "get_email_template_model", lambda _id: state.model)
    monkeypatch.setattr(models, "list_email_template_models", lambda **_kw: [state.model])

    app = FastAPI()
    app.include_router(email_routes.router)
    app.dependency_overrides[require_session] = lambda: SessionData(
        ponto=918713, nome="Ana", ip="127.0.0.1", iat=0
    )
    state.client = TestClient(app)
    return state


def _send(ctx, **over):
    return ctx.client.post(
        "/email/send-pt",
        json={
            "os": 100,
            "ano": 2026,
            "to": ["cliente@x.br"],
            "ponto": "918713",
            "type": "reply",
            "email_entry_id": "item",
            "subject": "RE: Pedido",
            "template_model_id": 7,
            "register_andamento": True,
            **over,
        },
    )


def test_lista_modelos_preenchidos_com_a_os(ctx):
    response = ctx.client.get("/email/reply-templates?os=100&ano=2026")
    assert response.json() == {
        "templates": [
            {
                "id": 7,
                "nome": "Recebido",
                "subject": "",
                "html": "<p>OS 100/2026 - Evento - Ana</p>",
            }
        ]
    }
    ctx.os_rows = []
    assert ctx.client.get("/email/reply-templates?os=1&ano=2026").status_code == 404


def test_resposta_envia_o_modelo_escolhido(ctx):
    response = _send(ctx)
    assert response.status_code == 200, response.text
    assert ctx.sent[0]["html_body"] == "<p>OS 100/2026 - Evento - Ana</p>"
    assert ctx.sent[0]["subject"] == "RE: Pedido"
    assert ctx.sent[0]["to"] == ["cliente@x.br"]
    assert ctx.andamentos[0]["email_type"] == "reply"


def test_texto_editado_substitui_o_corpo_e_e_sanitizado(ctx):
    _send(ctx, html="<p>Texto editado</p><script>alert(1)</script>")
    body = ctx.sent[0]["html_body"]
    assert "<p>Texto editado</p>" in body
    assert "<script" not in body
    assert ctx.sent[0]["subject"] == "RE: Pedido"


def test_assunto_do_modelo_prevalece(ctx):
    ctx.model = _model(assunto="OS {{nr_os}} recebida")
    _send(ctx)
    assert ctx.sent[0]["subject"] == "OS 100 recebida"


def test_recusa_sem_modelo_ou_de_outra_categoria(ctx):
    assert _send(ctx, template_model_id=None).status_code == 400
    ctx.model = _model(grupo="prova_os")
    assert _send(ctx).status_code == 400
    assert ctx.sent == []


def _validate(**over):
    models._validate_model_fields(
        **{
            "grupo": "resposta",
            "variante": "sem_portal",
            "assunto": "",
            "html": "<p>Olá</p>",
            "anexar_pdf": False,
            **over,
        }
    )


def test_validacao_do_modelo_de_resposta():
    _validate()
    for invalid in (
        {"variante": "portal"},
        {"anexar_pdf": True},
        {"html": "<p>{{conteudo}}</p>"},
        {"grupo": "prova_os"},  # assunto só é opcional em respostas
    ):
        with pytest.raises(ValueError):
            _validate(**invalid)
