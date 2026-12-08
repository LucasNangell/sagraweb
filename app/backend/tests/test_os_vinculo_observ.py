"""Vincular OS: nota "Grupo de OS's" do Access no Observ e criação de OS vinculada."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from services.os_duplicate_service import duplicate_os_sql
from services.os_vinculo_observ_service import (
    CRLF,
    aplicar_nota_grupo_cursor,
    nota_grupo_os,
    acrescentar_observ,
    aplicar_grupo_cursor,
)


class TestNota:
    def test_texto_exato_do_access(self):
        assert nota_grupo_os(123, 2026, 456, 2026) == (
            "Grupo de OS's\r\nOS 123/26 ()\r\nOS 456/26 () \r\n-------"
        )

    def test_ano_com_dois_digitos(self):
        assert "OS 5001/25 ()" in nota_grupo_os(5001, 2025, 7, 2026)
        assert "OS 7/26 () " in nota_grupo_os(5001, 2025, 7, 2026)

    def test_observ_vazio_recebe_so_a_nota(self):
        nota = nota_grupo_os(1, 2026, 2, 2026)
        assert acrescentar_observ(None, nota) == nota
        assert acrescentar_observ("", nota) == nota
        assert acrescentar_observ("   ", nota) == nota

    def test_observ_existente_fica_acima_com_crlf(self):
        nota = nota_grupo_os(1, 2026, 2, 2026)
        assert acrescentar_observ("Texto antigo", nota) == "Texto antigo" + CRLF + nota

    def test_idempotente(self):
        nota = nota_grupo_os(1, 2026, 2, 2026)
        uma_vez = acrescentar_observ("x", nota)
        assert acrescentar_observ(uma_vez, nota) is None
        # Mesmo conteúdo com quebras LF (editado na web) também conta como presente.
        assert acrescentar_observ(uma_vez.replace("\r\n", "\n"), nota) is None

    def test_substitui_blocos_repetidos_e_preserva_texto_ao_redor(self):
        antiga = nota_grupo_os(1, 2026, 2, 2026)
        outra = nota_grupo_os(1, 2026, 3, 2026)
        nova = "Grupo de OS's\r\nOS 1/26 ()\r\nOS 2/26 ()\r\nOS 3/26 ()\r\n-------"
        observ = f"Observação inicial\r\n{antiga}\r\nTexto posterior\n{outra}\nFinal"
        assert acrescentar_observ(observ, nova) == f"Observação inicial\r\nTexto posterior\r\nFinal\r\n{nova}"

    def test_preserva_bloco_editado_manualmente(self):
        texto = "Grupo de OS's\r\nOS 1/26 (comentário do usuário)\r\n-------"
        nota = nota_grupo_os(1, 2026, 2, 2026)
        assert acrescentar_observ(texto, nota) == texto + CRLF + nota

    def test_grupo_desfeito_remove_somente_blocos_automaticos(self):
        antiga = nota_grupo_os(1, 2026, 2, 2026)
        assert acrescentar_observ(f"Texto\r\n{antiga}", "") == "Texto"


class TestAplicarCursor:
    def _cursor(self, observ):
        cur = MagicMock()
        cur.fetchone.return_value = None if observ is False else {"Observ": observ}
        return cur

    @patch("routers.os_audit_service.insert_entries")
    @patch("routers.os_audit_service.ensure_audit_table")
    def test_grava_na_os_alvo_e_audita(self, _ensure, insert):
        cur = self._cursor("Antes")
        assert aplicar_nota_grupo_cursor(
            cur, alvo_nro=20, alvo_ano=2026, nota=nota_grupo_os(10, 2026, 20, 2026), ponto="1.234"
        )
        sql, params = cur.execute.call_args_list[-1].args
        assert "UPDATE tabDetalhesServico SET Observ" in sql
        assert params == ("Antes" + CRLF + nota_grupo_os(10, 2026, 20, 2026), 20, 2026)
        entrada = insert.call_args.args[1][0]
        assert entrada["campo"] == "Observ"
        assert entrada["nro_protocolo"] == 20

    def test_sem_detalhes_nao_grava(self):
        cur = self._cursor(False)
        assert not aplicar_nota_grupo_cursor(
            cur, alvo_nro=20, alvo_ano=2026, nota=nota_grupo_os(10, 2026, 20, 2026)
        )
        assert cur.execute.call_count == 1  # só o SELECT

    def test_nota_ja_presente_nao_grava(self):
        cur = self._cursor(nota_grupo_os(10, 2026, 20, 2026))
        assert not aplicar_nota_grupo_cursor(
            cur, alvo_nro=20, alvo_ano=2026, nota=nota_grupo_os(10, 2026, 20, 2026)
        )
        assert cur.execute.call_count == 1



    @patch("services.os_vinculo_observ_service.aplicar_nota_grupo_cursor", return_value=True)
    def test_grupo_transitivo_recebe_mesma_nota_com_todos_os_membros(self, aplicar):
        cur = MagicMock()
        cur.fetchall.return_value = [
            {"principal_num": 10, "principal_ano": 2026, "vinc_num": 20, "vinc_ano": 2026},
            {"principal_num": 20, "principal_ano": 2026, "vinc_num": 30, "vinc_ano": 2025},
            {"principal_num": 40, "principal_ano": 2026, "vinc_num": 50, "vinc_ano": 2026},
        ]
        assert aplicar_grupo_cursor(cur, nro=10, ano=2026) == [(10, 2026), (20, 2026), (30, 2025)]
        notas = [call.kwargs["nota"] for call in aplicar.call_args_list]
        assert len(set(notas)) == 1
        assert notas[0] == "Grupo de OS's\r\nOS 10/26 ()\r\nOS 20/26 ()\r\nOS 30/25 ()\r\n-------"

    @patch("services.os_vinculo_observ_service.aplicar_nota_grupo_cursor", return_value=True)
    def test_os_isolada_remove_nota(self, aplicar):
        cur = MagicMock()
        cur.fetchall.return_value = []
        assert aplicar_grupo_cursor(cur, nro=10, ano=2026) == [(10, 2026)]
        assert aplicar.call_args.kwargs["nota"] == ""

class TestDuplicarComNota:
    @patch("services.os_duplicate_service.log_andamento_added")
    @patch("services.os_duplicate_service.log_os_duplicated")
    @patch("services.os_duplicate_service.proximo_numero_os", return_value=(77, None))
    @patch("services.os_duplicate_service.consultar_por_cursor")
    @patch("services.os_duplicate_service.consultar_mdb", return_value=None)
    def test_nota_observ_fn_substitui_repeticao(self, *_):
        cur = MagicMock()
        cur.fetchone.return_value = {"NroProtocolo": 10}
        cur.rowcount = 1
        dup = duplicate_os_sql(
            source_nro=10,
            source_ano=2026,
            usuario="1234",
            cursor=cur,
            nota_observ_fn=lambda n, a: nota_grupo_os(10, 2026, n, a),
        )
        assert dup.new_id == 77
        observ_calls = [
            c for c in cur.execute.call_args_list if "SET Observ = CASE" in c.args[0]
        ]
        assert len(observ_calls) == 1
        nota = observ_calls[0].args[1][0]
        assert nota.startswith("Grupo de OS's\r\nOS 10/26 ()\r\nOS 77/")
        assert "Repetição" not in nota


def _req(**kw):
    from routers.os_routes import VinculoRequest

    base = {"numero": 20, "ano": 2026, "criado_por": "1234",
            "andamentos": [{"situacao": "Recebido", "setor": "SEFOC"}]}
    base.update(kw)
    return VinculoRequest(**base)


class TestCreateVinculo:
    @patch("routers.os_routes._sync_observ_vinculo_mdb")
    @patch("routers.os_routes._pares_vinculo_validados", return_value=[{"situacao": "Recebido", "setor": "SEFOC"}])
    @patch("routers.os_routes.db")
    def test_vinculo_grava_nota_e_sincroniza_so_observ(self, db, _pares, sync):
        from routers import os_routes

        db.execute_query.side_effect = [[{"1": 1}], [{"1": 1}], []]
        db.execute_transaction.side_effect = lambda fns: [f(MagicMock()) for f in fns]
        with patch.object(os_routes, "_inserir_vinculo_cursor") as inserir, patch(
            "services.os_vinculo_observ_service.aplicar_grupo_cursor", return_value=[(10, 2026), (20, 2026)]
        ) as aplicar:
            os_routes.create_vinculo(2026, 10, _req())
        inserir.assert_called_once()
        kw = aplicar.call_args.kwargs
        assert (kw["nro"], kw["ano"]) == (10, 2026)
        assert sync.call_args_list == [((10, 2026),), ((20, 2026),)]

    @patch("routers.os_routes._sync_observ_vinculo_mdb")
    @patch("routers.os_routes._pares_vinculo_validados", return_value=[])
    @patch("routers.os_routes.db")
    def test_sem_mudanca_no_observ_nao_vai_ao_mdb(self, db, _pares, sync):
        from routers import os_routes

        db.execute_query.side_effect = [[{"1": 1}], [{"1": 1}], []]
        db.execute_transaction.side_effect = lambda fns: [f(MagicMock()) for f in fns]
        with patch.object(os_routes, "_inserir_vinculo_cursor"), patch(
            "services.os_vinculo_observ_service.aplicar_grupo_cursor", return_value=[]
        ):
            os_routes.create_vinculo(2026, 10, _req())
        sync.assert_not_called()

    def test_sync_mdb_envia_apenas_observ(self):
        from routers import os_routes

        with patch.object(os_routes, "_dispatch_mdb_sync") as dispatch, patch(
            "routers.mdb_writer.sync_os_from_mysql_to_mdb"
        ) as sync:
            os_routes._sync_observ_vinculo_mdb(20, 2026)
            callback = dispatch.call_args.args[1]
            callback()
        sync.assert_called_once_with(20, 2026, det_fields={"Observ"})

    def test_sem_grupo_aceita_sem_andamento(self):
        from routers.os_routes import _pares_vinculo_validados

        assert _pares_vinculo_validados(10, 2026, None, None, _req(andamentos=[])) == []

    def test_rejeita_par_incompleto(self):
        from routers.os_routes import _pares_vinculo_validados
        with pytest.raises(HTTPException) as exc:
            _pares_vinculo_validados(10, 2026, None, None, _req(andamentos=[], situacao="Recebido"))
        assert exc.value.status_code == 400


class TestDeleteVinculo:
    @patch("routers.os_routes._sync_observ_vinculo_mdb")
    @patch("routers.os_routes.log_vinculo_deleted")
    @patch("services.os_vinculo_observ_service.aplicar_grupo_cursor")
    @patch("routers.os_routes.db")
    def test_atualiza_os_dois_componentes_e_sincroniza(self, db, aplicar, _log, sync):
        from routers.os_routes import delete_vinculo

        db.execute_transaction.side_effect = lambda fns: [f(MagicMock()) for f in fns]
        aplicar.side_effect = [[(10, 2026), (20, 2026)], [(30, 2026)]]
        delete_vinculo(2026, 10, 30, 2026)
        assert [(c.kwargs["nro"], c.kwargs["ano"]) for c in aplicar.call_args_list] == [(10, 2026), (30, 2026)]
        assert {c.args for c in sync.call_args_list} == {(10, 2026), (20, 2026), (30, 2026)}


class TestNovaOsVinculada:
    @patch("routers.os_routes._sync_observ_vinculo_mdb")
    @patch("routers.os_routes._dispatch_mdb_sync")
    @patch("routers.os_routes._broadcast_os_system_update")
    @patch("routers.os_routes._pares_vinculo_validados", return_value=[{"situacao": "Recebido", "setor": "SEFOC"}])
    @patch("routers.os_routes.db")
    def test_duplica_com_nota_grupo_vincula_e_sincroniza(self, db, _pares, broadcast, dispatch, sync):
        from routers import os_routes
        from services.os_duplicate_service import DuplicateOsResult

        db.execute_transaction.side_effect = lambda fns: [f(MagicMock()) for f in fns]
        dup = DuplicateOsResult(new_id=77, new_year=2026, cod_status="000772026-01")
        with patch("services.os_duplicate_service.duplicate_os_sql", return_value=dup) as dup_fn, \
                patch.object(os_routes, "_inserir_vinculo_cursor") as inserir, \
                patch("services.os_vinculo_observ_service.aplicar_grupo_cursor", return_value=[(10, 2026), (77, 2026)]) as aplicar:
            resp = os_routes.create_vinculo_nova_os(
                2026, 10, os_routes.VinculoNovaOsRequest(usuario="1234")
            )
        assert (resp.new_id, resp.new_year) == (77, 2026)
        kw = dup_fn.call_args.kwargs
        assert kw["como_access"] is True
        assert kw["registrar_nota"] is False
        assert aplicar.call_args.kwargs["nro"] == 10
        sync.assert_called_once_with(10, 2026)
        ikw = inserir.call_args.kwargs
        assert (ikw["id"], ikw["ano"], ikw["numero"], ikw["ano_b"]) == (10, 2026, 77, 2026)
        broadcast.assert_called_once_with(77, 2026, "os_created")
        assert dispatch.call_args.kwargs["cod_status"] == "000772026-01"

    def test_usuario_obrigatorio(self):
        from routers import os_routes

        with pytest.raises(HTTPException) as exc:
            os_routes.create_vinculo_nova_os(2026, 10, os_routes.VinculoNovaOsRequest(usuario=" "))
        assert exc.value.status_code == 400
