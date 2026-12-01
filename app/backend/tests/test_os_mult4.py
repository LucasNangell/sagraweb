"""Aviso "Múltiplo de 4" (tabDetalhesServico.Mult4): leitura, gravação MySQL e réplica no MDB."""
from __future__ import annotations

import inspect
import re

from mdb_helpers import BOOL_FIELDS, prepare_os_detalhes_params
from routers import mdb_writer
from routers.os_routes import SaveOSRequest, _mult4_sql, get_os_details, save_os


def _insert_detalhes_sql() -> str:
    src = inspect.getsource(save_os)
    bloco = src.split("INSERT INTO tabDetalhesServico", 1)[1]
    return bloco.split('"""', 1)[0]


class TestPayload:
    def test_mult4_opcional_none_nao_altera(self):
        assert SaveOSRequest().Mult4 is None
        assert SaveOSRequest(Mult4=True).Mult4 is True

    def test_formato_texto_do_mysql(self):
        assert _mult4_sql(True) == "1"
        assert _mult4_sql(False) == "0"
        assert _mult4_sql(None) is None


class TestSqlMysql:
    def test_update_preserva_valor_quando_ausente(self):
        src = inspect.getsource(save_os)
        assert "Mult4=COALESCE(%s, Mult4)" in src
        assert "_mult4_sql(data.Mult4)," in src

    def test_insert_tem_mult4_e_placeholders_batem(self):
        sql = _insert_detalhes_sql()
        colunas_txt, valores_txt = sql.split("VALUES", 1)
        assert "Mult4" in colunas_txt
        colunas_fixas = [
            c.strip()
            for c in colunas_txt.split("(", 1)[1].replace("{calc_cols_sql}", "").split(",")
            if c.strip() and c.strip() != ")"
        ]
        placeholders = valores_txt.count("%s")
        assert placeholders == len(colunas_fixas)

    def test_insert_grava_zero_quando_sem_valor(self):
        src = inspect.getsource(save_os)
        assert '_mult4_sql(data.Mult4) or "0"' in src

    def test_diff_usa_mesmo_formato_do_mysql(self):
        """'1'/'0' no det_written para o diff não marcar Mult4 como alterado à toa."""
        src = inspect.getsource(save_os)
        assert 'det_written["Mult4"] = _mult4_sql(data.Mult4)' in src

    def test_detalhes_retorna_mult4(self):
        src = inspect.getsource(get_os_details)
        assert re.search(r"d\.ElemGrafAssinatura,\s*d\.Mult4", src)


class TestMdb:
    def test_campo_replicado_no_mdb(self):
        assert "Mult4" in mdb_writer.DETALHES_MDB_SYNC_FIELDS

    def test_sim_nao_do_access(self):
        assert "Mult4" in BOOL_FIELDS
        assert prepare_os_detalhes_params({"Mult4": "1"})["Mult4"] is True
        assert prepare_os_detalhes_params({"Mult4": "0"})["Mult4"] is False
        assert prepare_os_detalhes_params({"Mult4": None})["Mult4"] is None
