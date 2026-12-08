from unittest.mock import patch

from services.os_search_service import (
    _enrich_operacional_from_live,
    _main_matches_situacao_setor,
    _painel_previous_filter_sql,
    execute_os_search,
)


def test_partial_exit_includes_previous_operational_status_and_author():
    rows = [{"nr_os": 123, "ano": 2026}]
    current = {(123, 2026): {
        "cod_status": "123-2026-5", "situacao": "Saída parcial p/",
        "setor": "SEIMP", "andamento_usuario": "Maria",
    }}
    previous = [{"nr_os": 123, "ano": 2026, "situacao": "Em Execução",
                 "setor": "Gravação", "andamento_usuario": "Ana"}]
    with patch("services.os_ultimo_andamento_service.fetch_operacional_rows_batch", return_value=current), \
         patch("services.os_search_service.db.execute_query", return_value=previous) as query:
        result = _enrich_operacional_from_live(rows, include_user=True, include_previous_partial=True)
    assert result[0]["situacao"] == "Saída parcial p/"
    assert result[0]["andamento_usuario"] == "Maria"
    assert result[0]["andamento_anterior"]["situacao"] == "Em Execução"
    assert result[0]["andamento_anterior"]["andamento_usuario"] == "Ana"
    assert _main_matches_situacao_setor(result[0]["andamento_anterior"], situacoes=["Em Execução"], setores=["Gravação"])
    sql, params = query.call_args.args
    assert "cod_status_espelho" in sql
    assert "SUBSTRING_INDEX" in sql
    assert params == (123, 2026, "123-2026-5")


def test_no_previous_query_for_non_partial_status():
    with patch("services.os_ultimo_andamento_service.fetch_operacional_rows_batch", return_value={
        (123, 2026): {"cod_status": "123-2026-5", "situacao": "Recebido"}
    }), patch("services.os_search_service.db.execute_query") as query:
        result = _enrich_operacional_from_live([{"nr_os": 123, "ano": 2026}], include_previous_partial=True)
    query.assert_not_called()
    assert "andamento_anterior" not in result[0]


def test_sector_filter_requires_latest_partial_and_immediate_previous():
    sql = _painel_previous_filter_sql(["Gravação"], ["Em Execução"])
    assert "a_current.SituacaoLink" in sql
    assert "a_prev.SetorLink IN (%(subfx_setor_0)s)" in sql
    assert "a_prev.SituacaoLink IN (%(subfx_sit_0)s)" in sql
    assert "a_between.CodStatus" in sql
    assert "NOT EXISTS" in sql
    assert "cod_status_espelho" in sql


def test_search_keeps_partial_exit_when_previous_sector_matches():
    row = {"nr_os": 123, "ano": 2026, "situacao": "Saída parcial p/", "setor": "SEIMP",
           "andamento_anterior": {"situacao": "Em Execução", "setor": "Gravação"}}
    with patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False), \
         patch("services.os_search_service.materialized_table_populated", return_value=False), \
         patch("services.os_search_service._prefer_materialized_andamento", return_value=False), \
         patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda rows: rows), \
         patch("services.os_search_service._enrich_operacional_from_live", side_effect=lambda rows, **kwargs: rows), \
         patch("services.os_search_service._enrich_painel_fornecedores_gravacao_externa", side_effect=lambda rows: rows), \
         patch("services.os_search_service.db.execute_query", return_value=[row]) as query:
        result = execute_os_search(painel=True, setor=["Gravação"], include_finished=False)
    assert result["data"][0]["andamento_anterior"]["situacao"] == "Em Execução"
    assert any("a_prev.SetorLink IN (%(subfx_setor_0)s)" in call.args[0] for call in query.call_args_list)



def test_multiple_partial_exits_follow_chain_until_non_partial():
    current = {(123, 2026): {"cod_status": "123-2026-5", "situacao": "Saída parcial p/", "setor": "SEIMP"}}
    previous = [
        [{"nr_os": 123, "ano": 2026, "cod_status": "123-2026-4", "situacao": "Saída parcial p/", "setor": "SEFOC"}],
        [{"nr_os": 123, "ano": 2026, "cod_status": "123-2026-3", "situacao": "Em Execução", "setor": "Gravação"}],
    ]
    with patch("services.os_ultimo_andamento_service.fetch_operacional_rows_batch", return_value=current), \
         patch("services.os_search_service.db.execute_query", side_effect=previous) as query:
        result = _enrich_operacional_from_live([{"nr_os": 123, "ano": 2026}], include_previous_partial=True)
    assert [entry["setor"] for entry in result[0]["andamentos_anteriores"]] == ["SEFOC", "Gravação"]
    assert query.call_count == 2


def test_partial_filter_executes_with_mirrors_and_stops_at_non_partial():
    import re
    import sqlite3

    con = sqlite3.connect(":memory:")
    con.create_function("SUBSTRING_INDEX", 3, lambda value, sep, count: value.split(sep)[-1])
    con.create_collation("utf8mb4_general_ci", lambda x, y: (x.lower() > y.lower()) - (x.lower() < y.lower()))
    con.executescript("""
        CREATE TABLE tabAndamento (CodStatus TEXT, NroProtocoloLink INT, AnoProtocoloLink INT,
            SituacaoLink TEXT, SetorLink TEXT, UltimoStatus INT);
        CREATE TABLE tab_os_sub_os_andamento (cod_status_espelho TEXT);
        CREATE TABLE tabProtocolos (NroProtocolo INT, AnoProtocolo INT);
        INSERT INTO tabProtocolos VALUES (123, 2026);
        INSERT INTO tabAndamento VALUES
            ('123-2026-1', 123, 2026, 'Em Execução', 'ANTIGO', 0),
            ('123-2026-2', 123, 2026, 'Em Execução', 'Gravação', 0),
            ('123-2026-3', 123, 2026, 'Saída parcial p/', 'SEFOC', 0),
            ('123-2026-4', 123, 2026, 'Recebido', 'ESPELHO', 0),
            ('123-2026-5', 123, 2026, 'Saída parcial p/', 'SEIMP', 1);
        INSERT INTO tab_os_sub_os_andamento VALUES ('123-2026-4');
    """)
    with patch("services.os_search_service.get_andamento_table", return_value="tabAndamento"), \
         patch("services.os_search_service._live_operacional_scalar", return_value="'123-2026-5'"):
        sql = _painel_previous_filter_sql(["Gravação"], [])
    sql = re.sub(r"%\(([^)]+)\)s", r":\1", sql).replace("%%", "%")
    def matches(sector):
        return con.execute("SELECT " + sql + " FROM tabProtocolos p", {"subfx_setor_0": sector}).fetchone()[0]
    assert matches("Gravação") == 1
    assert matches("SEFOC") == 1
    assert matches("ANTIGO") == 0
    assert matches("ESPELHO") == 0
    con.execute("UPDATE tabAndamento SET SituacaoLink = 'Recebido' WHERE CodStatus = '123-2026-3'")
    assert matches("Gravação") == 0
