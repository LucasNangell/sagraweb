"""Tokens públicos de portal — validação isolada (mock DB)."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException


class TestProofPortalToken:
    def test_valid_token_returns_row(self, monkeypatch):
        from routers.proof_portal_routes import _validate_proof_token

        row = {
            "ID": 1,
            "Versao": "1",
            "ArquivoProva": None,
            "Aprovado": None,
            "DataExpiracao": None,
        }
        monkeypatch.setattr(
            "routers.proof_portal_routes.db.execute_query",
            lambda *_a, **_k: [row],
        )
        result = _validate_proof_token(100, 2025, "valid-token")
        assert result["Versao"] == "1"

    def test_expired_token_rejected(self, monkeypatch):
        from routers.proof_portal_routes import _validate_proof_token

        row = {
            "ID": 1,
            "Versao": "1",
            "Aprovado": None,
            "DataExpiracao": datetime.now() - timedelta(days=1),
        }
        monkeypatch.setattr(
            "routers.proof_portal_routes.db.execute_query",
            lambda *_a, **_k: [row],
        )
        with pytest.raises(HTTPException) as exc:
            _validate_proof_token(100, 2025, "expired-token")
        assert exc.value.status_code == 403

    def test_wrong_os_rejected(self, monkeypatch):
        from routers.proof_portal_routes import _validate_proof_token

        monkeypatch.setattr(
            "routers.proof_portal_routes.db.execute_query",
            lambda *_a, **_k: [],
        )
        with pytest.raises(HTTPException) as exc:
            _validate_proof_token(999, 2025, "other-os-token")
        assert exc.value.status_code == 403

    def test_respond_reject_without_observacao_rejected(self, monkeypatch):
        from routers.proof_portal_routes import ProofResponseRequest, respond_proof

        row = {
            "ID": 1,
            "Versao": "1",
            "ArquivoProva": None,
            "Aprovado": None,
            "DataExpiracao": None,
        }
        monkeypatch.setattr(
            "routers.proof_portal_routes.db.execute_query",
            lambda *_a, **_k: [row],
        )
        req = ProofResponseRequest(
            token="valid-token-1234567890",
            os_id=100,
            ano=2025,
            aprovado=False,
            observacao="",
            nome_cliente="Cliente Teste",
            ponto="918713",
        )

        class DummyRequest:
            headers = {}
            client = type("C", (), {"host": "127.0.0.1"})()

        with pytest.raises(HTTPException) as exc:
            respond_proof(req, DummyRequest())
        assert exc.value.status_code == 400
        assert "Observações" in exc.value.detail


class TestProofAndamentoRegistration:
    def _mock_transaction(self, monkeypatch, *, offset=False):
        captured = {"inserts": [], "insert_sql": [], "mdb": []}

        def fake_transaction(fns):
            class Cursor:
                def execute(self, sql, params=None):
                    sql_str = str(sql)
                    if "INSERT INTO tabAndamento" in sql_str:
                        captured.setdefault("insert", params)
                        captured["inserts"].append(params)
                        captured["insert_sql"].append(sql_str)
                    elif "SELECT MAX" in sql_str:
                        captured["max_cod"] = True

                def fetchone(self):
                    return {"max_cod": "060002026-04"}

            return [fn(Cursor()) for fn in fns]

        monkeypatch.setattr(
            "routers.proof_portal_routes.db.execute_transaction",
            fake_transaction,
        )
        monkeypatch.setattr(
            "routers.proof_portal_routes.log_andamento_added",
            lambda *args, **kwargs: None,
        )
        monkeypatch.setattr(
            "routers.mdb_writer.push_andamento_to_mdb_after_mysql",
            lambda cod, *args, **kwargs: captured["mdb"].append(cod),
        )
        monkeypatch.setattr(
            "routers.proof_portal_routes._os_vai_para_offset",
            lambda os_id, ano: offset,
        )
        return captured

    def test_approve_obs_includes_cliente_and_ponto(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        self._mock_transaction(monkeypatch)
        result = _register_proof_andamento(
            os_id=100,
            ano=2025,
            versao="2",
            aprovado=True,
            observacao="",
            nome_cliente="João Silva",
            ponto_cliente="918713",
            client_ip="127.0.0.1",
        )

        assert result["situacao"] == "Saída p/"
        assert "Prova v2 aprovada pelo cliente (João Silva - 918.713)" in result["obs"]

    def test_approve_nao_offset_registra_so_saida_p(self, monkeypatch):
        """Máquina que não é offset (ex.: digital): só o "Saída p/" da aprovação."""
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch, offset=False)
        result = _register_proof_andamento(
            os_id=6000,
            ano=2026,
            versao="1",
            aprovado=True,
            observacao="",
            nome_cliente="Cliente Timbrado",
            ponto_cliente="12345",
            client_ip="127.0.0.1",
        )

        assert result["situacao"] == "Saída p/"
        assert "juntada" not in result
        assert len(captured["inserts"]) == 1
        insert = captured["inserts"][0]
        assert insert[0] == "060002026-05"
        assert insert[3] == "Saída p/"
        assert insert[4] == "SEFOC"
        assert insert[5] == 1  # UltimoStatus
        assert captured["mdb"] == ["060002026-05"]

    def test_approve_offset_registra_saida_p_e_aguard_juntada(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch, offset=True)
        result = _register_proof_andamento(
            os_id=6000,
            ano=2026,
            versao="2",
            aprovado=True,
            observacao="",
            nome_cliente="Cliente Offset",
            ponto_cliente="12345",
            client_ip="127.0.0.1",
        )

        saida, juntada = captured["inserts"]
        # 1º: Saída p/ com o ponto do cliente; deixa de ser o último andamento.
        assert saida[0] == "060002026-05"
        assert saida[3] == "Saída p/"
        assert saida[4] == "SEFOC"
        assert saida[5] == 0
        assert "Prova v2 aprovada pelo cliente" in saida[6]
        assert saida[7] == "12.345"
        # 2º: Aguard. Juntada, SEFOC, ponto 918.713, observação vazia, último.
        assert juntada[0] == "060002026-06"
        assert juntada[3] == "Aguard. Juntada"
        assert juntada[4] == "SEFOC"
        assert juntada[5] == 1
        assert juntada[6] is None
        assert juntada[7] == "918.713"
        assert "INTERVAL 1 SECOND" in captured["insert_sql"][1]
        assert captured["mdb"] == ["060002026-05", "060002026-06"]
        assert result["cod_status"] == "060002026-05"
        assert result["situacao"] == "Saída p/"
        assert result["juntada"]["situacao"] == "Aguard. Juntada"

    def test_reprovacao_offset_nao_registra_juntada(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch, offset=True)
        result = _register_proof_andamento(
            os_id=6000,
            ano=2026,
            versao="1",
            aprovado=False,
            observacao="Trocar a cor",
            nome_cliente="Cliente Offset",
            ponto_cliente="12345",
            client_ip="127.0.0.1",
        )

        assert len(captured["inserts"]) == 1
        assert captured["inserts"][0][3] == "Saída p/"
        assert "juntada" not in result

    def test_reject_registers_saida_p_sefoc_with_alteracoes(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch)
        result = _register_proof_andamento(
            os_id=100,
            ano=2025,
            versao="1",
            aprovado=False,
            observacao="Trocar cor do logo\nAjustar margem",
            nome_cliente="Maria Souza",
            ponto_cliente="12345",
            client_ip="127.0.0.1",
        )

        assert result["situacao"] == "Saída p/"
        assert (
            "O cliente (Maria Souza - 12.345) solicitou as seguintes alterações:"
            in result["obs"]
        )
        assert "Trocar cor do logo" in result["obs"]
        assert "Ajustar margem" in result["obs"]

        insert = captured["insert"]
        assert insert[3] == "Saída p/"
        assert insert[4] == "SEFOC"
        assert insert[7] == "12.345"

    def test_reject_papelaria_registers_alterar_prova(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch)
        result = _register_proof_andamento(
            os_id=5001,
            ano=2025,
            versao="3",
            aprovado=False,
            observacao="",
            nome_cliente="Cliente Papelaria",
            ponto_cliente="918713",
            client_ip="127.0.0.1",
            papelaria_alteracao=True,
        )

        assert result["situacao"] == "Saída p/"
        assert "Alterar Prova 3" in result["obs"]
        insert = captured["insert"]
        assert insert[3] == "Saída p/"
        assert insert[4] == "SEFOC"

    def test_reject_papelaria_registers_descricao_detalhada(self, monkeypatch):
        from routers.proof_portal_routes import _register_proof_andamento

        captured = self._mock_transaction(monkeypatch)
        descricao = 'Alterar Prova 3\nCampos alterados pelo cliente:\n- Nome: de "Ana" para "Ana Maria"'
        result = _register_proof_andamento(
            os_id=5001,
            ano=2025,
            versao="3",
            aprovado=False,
            observacao="",
            nome_cliente="Cliente Papelaria",
            ponto_cliente="918713",
            client_ip="127.0.0.1",
            papelaria_alteracao=True,
            descricao_alteracao=descricao,
        )

        assert "Alterar Prova 3" in result["obs"]
        assert '- Nome: de "Ana" para "Ana Maria"' in result["obs"]
        assert '- Nome: de "Ana" para "Ana Maria"' in captured["insert"][6]


class TestOsArquivosToken:

    def test_valid_token_for_os(self, monkeypatch):
        from services.os_arquivos_service import validate_os_arquivos_token

        monkeypatch.setattr(
            "services.os_arquivos_service.ensure_tokens_table",
            lambda: None,
        )
        monkeypatch.setattr(
            "services.os_arquivos_service.db.execute_query",
            lambda *_a, **_k: [{"ID": 1, "DataExpiracao": None}],
        )
        row = validate_os_arquivos_token(100, 2025, "tok-abc")
        assert row["ID"] == 1

    def test_token_for_other_os_rejected(self, monkeypatch):
        from services.os_arquivos_service import validate_os_arquivos_token

        monkeypatch.setattr(
            "services.os_arquivos_service.ensure_tokens_table",
            lambda: None,
        )
        monkeypatch.setattr(
            "services.os_arquivos_service.db.execute_query",
            lambda *_a, **_k: [],
        )
        with pytest.raises(ValueError, match="inválido"):
            validate_os_arquivos_token(200, 2025, "tok-abc")

    def test_expired_arquivos_token_rejected(self, monkeypatch):
        from services.os_arquivos_service import validate_os_arquivos_token

        monkeypatch.setattr(
            "services.os_arquivos_service.ensure_tokens_table",
            lambda: None,
        )
        monkeypatch.setattr(
            "services.os_arquivos_service.db.execute_query",
            lambda *_a, **_k: [{"ID": 1, "DataExpiracao": datetime.now()}],
        )
        with pytest.raises(ValueError, match="expirado"):
            validate_os_arquivos_token(100, 2025, "tok-expired")


class TestClientAnalysisToken:
    def test_client_token_wrong_os(self, monkeypatch):
        from routers.analise_routes import _validate_client_token_row

        monkeypatch.setattr(
            "routers.analise_routes.db.execute_query",
            lambda *_a, **_k: [],
        )
        with pytest.raises(HTTPException) as exc:
            _validate_client_token_row(999, 2025, "client-tok")
        assert exc.value.status_code == 403


class TestOsVaiParaOffset:
    def test_maquinas(self, monkeypatch):
        from routers import proof_portal_routes as mod

        for maquina, esperado in (
            ("Komori", True),
            ("Komori/SM74", True),
            ("PM52", True),
            ("Digital Xerox", False),
            ("Plotter", False),
            (None, False),
        ):
            monkeypatch.setattr(
                "services.papelaria_imposicao_v2_service._maquina_os",
                lambda ano, nro, m=maquina: m,
            )
            assert mod._os_vai_para_offset(10, 2026) is esperado, maquina
