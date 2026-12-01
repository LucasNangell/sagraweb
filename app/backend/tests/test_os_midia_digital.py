"""Mídia digital da OS (tabMidiaDigital): plano de gravação, MySQL e réplica no MDB."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from services import os_midia_digital_service as svc
from services.os_midia_digital_service import MidiaRow


class FakeMdbCursor:
    """Cursor ODBC mínimo sobre tabProtocolos + tabMidiaDigital em memória."""

    def __init__(self, protocolos, midias):
        self.protocolos = set(protocolos)
        self.midias = [list(m) for m in midias]  # [nro, ano, tipo, qtde, desc]
        self.executed: list[tuple[str, tuple]] = []
        self._result: list = []

    def execute(self, sql, params=()):
        self.executed.append((" ".join(sql.split()), tuple(params)))
        s = " ".join(sql.split()).upper()
        if s.startswith("SELECT COUNT(*) FROM TABPROTOCOLOS"):
            self._result = [(1 if (params[0], params[1]) in self.protocolos else 0,)]
        elif s.startswith("SELECT MIDIADIGITALLINK"):
            rows = [m for m in self.midias if m[0] == params[0] and m[1] == params[1]]
            self._result = [(m[2], m[3], m[4]) for m in sorted(rows, key=lambda m: m[2])]
        elif s.startswith("DELETE FROM TABMIDIADIGITAL"):
            self.midias = [
                m for m in self.midias
                if not (m[0] == params[0] and m[1] == params[1] and m[2] == params[2])
            ]
        elif s.startswith("UPDATE TABMIDIADIGITAL"):
            for m in self.midias:
                if m[0] == params[1] and m[1] == params[2] and m[2] == params[3]:
                    m[4] = params[0]
        elif s.startswith("INSERT INTO TABMIDIADIGITAL"):
            self.midias.append(list(params))
        return self

    def fetchone(self):
        return self._result[0] if self._result else None

    def fetchall(self):
        return list(self._result)

    def writes(self):
        return [e for e in self.executed if not e[0].upper().startswith("SELECT")]


class TestTipos:
    def test_lista_oferecida_sem_cd_e_dvd(self):
        assert "CD" not in svc.MIDIA_TIPOS_DISPONIVEIS
        assert "Dvd" not in svc.MIDIA_TIPOS_DISPONIVEIS
        assert svc.MIDIA_TIPOS_DISPONIVEIS == (
            "Arquivo Sefoc", "Criação Sefoc", "eDoc", "E-mail", "Pasta Publica", "Pen Drive",
        )

    def test_nomes_cabem_no_campo_texto_20(self):
        for tipo in (*svc.MIDIA_TIPOS_DISPONIVEIS, *svc.MIDIA_TIPOS_LEGADOS):
            assert len(tipo) <= svc.MIDIA_TIPO_MAX_LEN

    def test_normaliza_para_o_texto_exato_do_access(self):
        assert svc.normalizar_tipos(["e-mail", "EDOC", " criação sefoc ", "E-mail"]) == [
            "E-mail", "eDoc", "Criação Sefoc",
        ]

    def test_legado_continua_aceito(self):
        assert svc.normalizar_tipos(["cd"]) == ["CD"]

    def test_tipo_desconhecido_e_rejeitado(self):
        with pytest.raises(ValueError):
            svc.normalizar_tipos(["Blu-ray"])

    def test_tipos_para_exibir_inclui_legado_gravado(self):
        assert svc.tipos_para_exibir(["E-mail", "CD"])[-1] == "CD"
        assert svc.tipos_para_exibir([]) == list(svc.MIDIA_TIPOS_DISPONIVEIS)


class TestDescricao:
    def test_vazio_vira_null(self):
        assert svc.normalizar_descricao("  ") is None
        assert svc.normalizar_descricao(None) is None

    def test_quebra_de_linha_crlf(self):
        assert svc.normalizar_descricao("a\nb") == "a\r\nb"

    def test_combinada_sem_repetir(self):
        rows = [MidiaRow("E-mail", 1, "Pdf"), MidiaRow("eDoc", 1, "Pdf"), MidiaRow("Pen Drive", 1, "Corel")]
        assert svc.descricao_combinada(rows) == "Pdf\r\nCorel"


class TestPlano:
    def test_sem_mudanca_nao_grava(self):
        atuais = [MidiaRow("E-mail", 1, "Pdf")]
        plano = svc.planejar_midia(atuais, ["E-mail"], "Pdf")
        assert plano.vazio

    def test_remove_desmarcado_e_insere_novo_com_qtde_1(self):
        atuais = [MidiaRow("E-mail", 1, None), MidiaRow("eDoc", 1, None)]
        plano = svc.planejar_midia(atuais, ["E-mail", "Pasta Publica"], "")
        assert plano.remover == ["eDoc"]
        assert plano.inserir == [MidiaRow("Pasta Publica", 1, None)]
        assert plano.atualizar_descricao == []

    def test_obs_alterada_regrava_todas_as_mantidas(self):
        atuais = [MidiaRow("E-mail", 3, "Pdf"), MidiaRow("eDoc", 1, None)]
        plano = svc.planejar_midia(atuais, ["E-mail", "eDoc"], "Corel")
        assert plano.atualizar_descricao == ["E-mail", "eDoc"]
        assert plano.descricao == "Corel"

    def test_novo_tipo_herda_obs_exibida(self):
        atuais = [MidiaRow("eDoc", 1, "Pdf")]
        plano = svc.planejar_midia(atuais, ["E-mail"], "Pdf")
        assert plano.remover == ["eDoc"]
        assert plano.inserir == [MidiaRow("E-mail", 1, "Pdf")]

    def test_desmarcar_tudo(self):
        atuais = [MidiaRow("E-mail", 1, "x"), MidiaRow("CD", 2, None)]
        plano = svc.planejar_midia(atuais, [], "x")
        assert sorted(plano.remover) == ["CD", "E-mail"]
        assert not plano.inserir


class TestMysql:
    def test_aplica_plano_com_sql_parametrizado(self):
        cur = MagicMock()
        svc._INDEX_OK = True
        plano = svc.MidiaPlano(
            remover=["eDoc"],
            inserir=[MidiaRow("E-mail", 1, "Pdf")],
            atualizar_descricao=["Pen Drive"],
            descricao="Pdf",
        )
        svc.aplicar_plano_mysql(cur, 12, 2026, plano)
        sqls = [" ".join(c.args[0].split()) for c in cur.execute.call_args_list]
        assert sqls[0].startswith("DELETE FROM tabMidiaDigital")
        assert cur.execute.call_args_list[0].args[1] == (12, 2026, "eDoc")
        assert sqls[1].startswith("UPDATE tabMidiaDigital")
        assert cur.execute.call_args_list[1].args[1] == ("Pdf", 12, 2026, "Pen Drive")
        assert sqls[2].startswith("INSERT INTO tabMidiaDigital")
        assert cur.execute.call_args_list[2].args[1] == (12, 2026, "E-mail", 1, "Pdf")

    def test_plano_vazio_nao_executa(self):
        cur = MagicMock()
        svc.aplicar_plano_mysql(cur, 1, 2026, svc.MidiaPlano())
        cur.execute.assert_not_called()


class TestMdb:
    def test_reconcilia_so_o_que_difere(self):
        cur = FakeMdbCursor(
            {(10, 2026)},
            [
                (10, 2026, "E-mail", 1, "Pdf"),
                (10, 2026, "eDoc", 2, None),
                (10, 2026, "CD", 1, None),
            ],
        )
        desejadas = [MidiaRow("E-mail", 1, "Pdf"), MidiaRow("eDoc", 2, "Corel"), MidiaRow("Pasta Publica", 1, "Corel")]
        plano = svc.reconciliar_midia_mdb_cursor(cur, 10, 2026, desejadas)
        assert plano.remover == ["CD"]
        assert [r.tipo for r in plano.inserir] == ["Pasta Publica"]
        assert plano.atualizar_descricao == ["eDoc"]
        final = sorted((m[2], m[3], m[4]) for m in cur.midias)
        assert final == [
            ("E-mail", 1, "Pdf"),
            ("Pasta Publica", 1, "Corel"),
            ("eDoc", 2, "Corel"),
        ]
        # placeholders ODBC (?) e nada além das três escritas necessárias
        assert len(cur.writes()) == 3
        assert all("%s" not in sql for sql, _ in cur.executed)

    def test_os_ausente_no_mdb_nao_grava(self):
        cur = FakeMdbCursor(set(), [])
        assert svc.reconciliar_midia_mdb_cursor(cur, 99, 2026, [MidiaRow("E-mail")]) is None
        assert cur.writes() == []

    def test_duplicata_do_access_removida_por_tipo(self):
        cur = FakeMdbCursor({(1083, 2024)}, [(1083, 2024, "eDoc", 1, None), (1083, 2024, "eDoc", 1, None)])
        svc.reconciliar_midia_mdb_cursor(cur, 1083, 2024, [])
        assert cur.midias == []

    def test_leitura_mdb_desligada_com_mysql_only(self):
        with patch("config_manager.config_manager.is_mdb_write_enabled", return_value=False):
            assert svc.ler_midia_mdb(10, 2026) is None


class TestObterMidia:
    def test_prefere_mdb_e_espelha(self):
        rows = [MidiaRow("E-mail", 1, "Pdf"), MidiaRow("CD", 1, None)]
        with patch.object(svc, "ler_midia_mdb_status", return_value=(svc.MDB_OK, rows)), patch.object(
            svc, "espelhar_no_mysql"
        ) as espelho, patch.object(svc, "ler_midia_mysql") as mysql:
            out = svc.obter_midia_os(10, 2026)
        espelho.assert_called_once_with(10, 2026, rows)
        mysql.assert_not_called()
        assert out["fonte"] == "mdb"
        assert out["tipos"] == ["E-mail", "CD"]
        assert out["descricao"] == "Pdf"
        assert "CD" in out["tipos_disponiveis"]
        assert out["editavel"] is True

    @pytest.mark.parametrize("status", [svc.MDB_DESLIGADO, svc.MDB_OS_AUSENTE])
    def test_sem_linhas_no_mdb_usa_mysql_e_edita(self, status):
        with patch.object(svc, "ler_midia_mdb_status", return_value=(status, None)), patch.object(
            svc, "ler_midia_mysql", return_value=[MidiaRow("eDoc", 1, None)]
        ):
            out = svc.obter_midia_os(10, 2026)
        assert out["fonte"] == "mysql"
        assert out["tipos"] == ["eDoc"]
        assert out["descricao"] == ""
        assert out["editavel"] is True

    def test_mdb_indisponivel_bloqueia_edicao(self):
        """MySQL pode estar sem as mídias do Access: salvar apagaria o MDB."""
        with patch.object(
            svc, "ler_midia_mdb_status", return_value=(svc.MDB_INDISPONIVEL, None)
        ), patch.object(svc, "ler_midia_mysql", return_value=[]):
            out = svc.obter_midia_os(1083, 2024)
        assert out["fonte"] == "mysql"
        assert out["editavel"] is False

    def test_status_indisponivel_com_circuito_aberto(self):
        from routers import mdb_writer

        with patch("config_manager.config_manager.is_mdb_write_enabled", return_value=True), patch.object(
            mdb_writer, "mdb_circuit_open", return_value=True
        ):
            assert svc.ler_midia_mdb_status(10, 2026) == (svc.MDB_INDISPONIVEL, None)

    def test_status_indisponivel_quando_conexao_falha(self):
        from routers import mdb_writer

        with patch("config_manager.config_manager.is_mdb_write_enabled", return_value=True), patch.object(
            mdb_writer, "mdb_circuit_open", return_value=False
        ), patch.object(mdb_writer, "get_connection", side_effect=OSError("rede")):
            assert svc.ler_midia_mdb_status(10, 2026) == (svc.MDB_INDISPONIVEL, None)

    def test_status_os_ausente_no_mdb(self):
        from routers import mdb_writer

        conn = MagicMock()
        conn.cursor.return_value = FakeMdbCursor(set(), [])
        with patch("config_manager.config_manager.is_mdb_write_enabled", return_value=True), patch.object(
            mdb_writer, "mdb_circuit_open", return_value=False
        ), patch.object(mdb_writer, "get_connection", return_value=conn):
            assert svc.ler_midia_mdb_status(10, 2026) == (svc.MDB_OS_AUSENTE, None)
        conn.close.assert_called_once()


class TestWriteOsToMdbCursor:
    def test_nova_os_conflitante_nao_grava_midia(self):
        from routers import mdb_writer

        cursor = MagicMock()
        with patch.object(mdb_writer, "_fetch_protocolo_row", return_value={"NomeUsuario": "Outro", "CategoriaLink": "X", "DataEntrada": None}), patch.object(
            svc, "reconciliar_midia_mdb_cursor"
        ) as rec:
            mdb_writer._write_os_to_mdb_cursor(
                cursor, 10, 2026, [{"NomeUsuario": "Web", "CategoriaLink": "Y", "DataEntrada": None}], {},
                sync_andamentos=False, cod_statuses=None, nova_os=True,
                midia_rows=[MidiaRow("E-mail")],
            )
        rec.assert_not_called()

    def test_midia_replicada_apos_os(self):
        from routers import mdb_writer

        cursor = MagicMock()
        with patch.object(mdb_writer, "_ensure_os_lookups"), patch.object(
            mdb_writer, "_write_protocolo"
        ), patch.object(mdb_writer, "_write_detalhes"), patch.object(
            mdb_writer, "prepare_os_protocol_params", side_effect=lambda r: r
        ), patch.object(mdb_writer, "prepare_os_detalhes_params", side_effect=lambda r: r), patch.object(
            svc, "reconciliar_midia_mdb_cursor"
        ) as rec:
            mdb_writer._write_os_to_mdb_cursor(
                cursor, 10, 2026, [{}], {},
                sync_andamentos=False, cod_statuses=None,
                midia_rows=[MidiaRow("E-mail")],
            )
        rec.assert_called_once_with(cursor, 10, 2026, [MidiaRow("E-mail")])
