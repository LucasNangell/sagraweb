"""Testes — resolução de DOCX Timbrado A4 Digital e seed do modelo de e-mail."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from unittest.mock import MagicMock


def test_entrega_timbrado_grava_andamento_e_protocolo(monkeypatch):
    from routers import email_routes

    cursor = MagicMock()
    cursor.fetchone.return_value = None
    monkeypatch.setattr(email_routes.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    monkeypatch.setattr("routers.realtime.broadcast_os_system_update", lambda *a, **k: None)
    monkeypatch.setattr("routers.mdb_writer.dispatch_mdb_sync", lambda *a, **k: None)
    result = email_routes._register_pendencia_email_andamento(
        os=6355, ano=2026, ponto="881481", email_type="timbrado_digital",
        nova_versao="1", to=["cliente@example.com"],
    )
    assert result["situacao"] == "Entregue"
    assert "Entregue para:" in result["obs"]
    assert "cliente@example.com" in result["obs"]
    insert = next(call for call in cursor.execute.call_args_list if "INSERT INTO tabAndamento" in call.args[0])
    assert insert.args[1]["setor"] == "SEFOC"
    update = next(call for call in cursor.execute.call_args_list if "UPDATE tabProtocolos SET" in call.args[0])
    assert update.args[1][1] == "881.481"
    assert update.args[1][3:5] == ("881.481", "SEFOC")


@pytest.mark.parametrize("send_fails", [False, True])
def test_envio_timbrado_registra_apos_sucesso(monkeypatch, tmp_path, send_fails):
    from routers import email_routes
    from services import email_template_model_service, proof_files_service, email_template_service

    paths = [tmp_path / "cor.docx", tmp_path / "pb.docx"]
    for path in paths:
        path.write_bytes(b"docx")
    events = []
    service = MagicMock()
    def send(**kwargs):
        events.append("enviado")
        assert len(kwargs["attachments"]) == 2
        if send_fails:
            raise RuntimeError("falha EWS")
    service.send_email.side_effect = send
    service.find_folder_id.return_value = None
    cfg = MagicMock()
    monkeypatch.setattr(email_routes, "_resolve_ews_for_ponto", lambda *_: (service, cfg))
    monkeypatch.setattr(email_routes.db, "execute_query", lambda *a, **k: [])
    monkeypatch.setattr(email_template_model_service, "resolve_timbrado_digital_send_plan", lambda: {"model": None})
    monkeypatch.setattr(email_template_model_service, "render_timbrado_digital_email", lambda *a, **k: ("Assunto", "<p>teste</p>"))
    monkeypatch.setattr(proof_files_service, "resolve_timbrado_digital_docx_paths", lambda *a: {"cor_path": str(paths[0]), "pb_path": str(paths[1]), "cor_name": "cor.docx", "pb_name": "pb.docx"})
    monkeypatch.setattr(email_template_service, "get_global_send_mailboxes", lambda: {"os_gte_5000": None, "os_lt_5000": None})
    monkeypatch.setattr(email_routes, "_register_pendencia_email_andamento", lambda **k: events.append("entregue"))
    req = email_routes.EmailPTRequest(os=6355, ano=2026, to=["cliente@example.com"], ponto="881481", type="timbrado_digital")
    session = MagicMock(ponto="881481")
    if send_fails:
        with pytest.raises(HTTPException):
            email_routes._send_pt_email_impl(req, session)
        assert events == ["enviado"]
    else:
        result = email_routes._send_pt_email_impl(req, session)
        assert events == ["enviado", "entregue"]
        assert result["andamento_status"] == "registrado"


class TestResolveTimbradoDigitalDocx:
    def test_resolve_pair_under_sefoc(self, monkeypatch, tmp_path):
        from services import proof_files_service as svc

        sefoc = tmp_path / "Sefoc"
        sefoc.mkdir()
        cor = sefoc / "05954-Pasta-TimbradoA4Digital-Cor.docx"
        pb = sefoc / "05954-Pasta-TimbradoA4Digital-PB.docx"
        cor.write_bytes(b"cor")
        pb.write_bytes(b"pb")

        monkeypatch.setattr(svc, "_sefoc_dir", lambda ano, os_id: str(sefoc))

        resolved = svc.resolve_timbrado_digital_docx_paths(2026, 5954)
        assert resolved["cor_name"].endswith("-TimbradoA4Digital-Cor.docx")
        assert resolved["pb_name"].endswith("-TimbradoA4Digital-PB.docx")
        assert len(resolved["files"]) == 2

    def test_prefers_digital_subfolder(self, monkeypatch, tmp_path):
        from services import proof_files_service as svc

        sefoc = tmp_path / "Sefoc"
        digital = sefoc / "Digital"
        sefoc.mkdir()
        digital.mkdir()
        (sefoc / "old-TimbradoA4Digital-Cor.docx").write_bytes(b"old")
        (sefoc / "old-TimbradoA4Digital-PB.docx").write_bytes(b"old")
        (digital / "new-TimbradoA4Digital-Cor.docx").write_bytes(b"new")
        (digital / "new-TimbradoA4Digital-PB.docx").write_bytes(b"new")

        monkeypatch.setattr(svc, "_sefoc_dir", lambda ano, os_id: str(sefoc))

        resolved = svc.resolve_timbrado_digital_docx_paths(2026, 5954)
        assert resolved["cor_name"].startswith("new-")
        assert "Digital" in resolved["cor_path"]

    def test_missing_pb_raises(self, monkeypatch, tmp_path):
        from services import proof_files_service as svc

        sefoc = tmp_path / "Sefoc"
        sefoc.mkdir()
        (sefoc / "05954-Pasta-TimbradoA4Digital-Cor.docx").write_bytes(b"cor")

        monkeypatch.setattr(svc, "_sefoc_dir", lambda ano, os_id: str(sefoc))

        with pytest.raises(HTTPException) as exc:
            svc.resolve_timbrado_digital_docx_paths(2026, 5954)
        assert exc.value.status_code == 404

    def test_prefers_matching_prefix(self, monkeypatch, tmp_path):
        from services import proof_files_service as svc
        import time

        sefoc = tmp_path / "Sefoc"
        sefoc.mkdir()
        old_cor = sefoc / "old-TimbradoA4Digital-Cor.docx"
        old_pb = sefoc / "old-TimbradoA4Digital-PB.docx"
        new_cor = sefoc / "new-TimbradoA4Digital-Cor.docx"
        new_pb = sefoc / "new-TimbradoA4Digital-PB.docx"
        old_cor.write_bytes(b"old")
        old_pb.write_bytes(b"old")
        time.sleep(0.02)
        new_cor.write_bytes(b"new")
        new_pb.write_bytes(b"new")

        monkeypatch.setattr(svc, "_sefoc_dir", lambda ano, os_id: str(sefoc))

        resolved = svc.resolve_timbrado_digital_docx_paths(2026, 5954)
        assert resolved["cor_name"].startswith("new-")
        assert resolved["pb_name"].startswith("new-")


class TestTimbradoEmailTemplateSeed:
    def test_grupo_in_valid_grupos(self):
        from services.email_template_model_service import VALID_GRUPOS

        assert "timbrado_a4_digital" in VALID_GRUPOS

    def test_seed_spec_present(self):
        from services.email_template_model_service import (
            DEFAULT_TIMBRADO_A4_DIGITAL_SUBJECT,
            _SEED_SPECS,
        )

        specs = [s for s in _SEED_SPECS if s["grupo"] == "timbrado_a4_digital"]
        assert len(specs) == 1
        assert specs[0]["variante"] == "sem_portal"
        assert specs[0]["anexar_pdf"] == 1
        assert specs[0]["assunto_override"] == DEFAULT_TIMBRADO_A4_DIGITAL_SUBJECT
        assert "Timbrado A4 digital" in specs[0]["html_override"]

    def test_resolve_send_plan_uses_active_model(self, monkeypatch):
        from services import email_template_model_service as svc

        monkeypatch.setattr(
            svc,
            "resolve_active_email_template_for_grupo",
            lambda grupo: {
                "id": 99,
                "grupo": "timbrado_a4_digital",
                "variante": "sem_portal",
                "anexar_pdf": True,
                "assunto": "subj",
                "html": "<p>x</p>",
            }
            if grupo == "timbrado_a4_digital"
            else None,
        )
        plan = svc.resolve_timbrado_digital_send_plan()
        assert plan["use_attachment"] is True
        assert plan["model"]["id"] == 99

    def test_render_fallback_without_model(self, monkeypatch):
        from services import email_template_model_service as svc

        monkeypatch.setattr(
            svc,
            "resolve_timbrado_digital_send_plan",
            lambda: {
                "grupo": "timbrado_a4_digital",
                "variante": "sem_portal",
                "model": None,
                "use_attachment": True,
                "legacy_fallback": True,
            },
        )
        subject, html = svc.render_timbrado_digital_email(
            {"nr_os": 5954, "ano": 2026, "produto": "Timbrado A4 (Digital)"}
        )
        assert "5954/2026" in subject
        assert "Timbrado A4 digital" in html
