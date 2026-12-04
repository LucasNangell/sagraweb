"""Tabela materializada + busca OS otimizada + ordenação default."""
from __future__ import annotations

import pytest

from unittest.mock import MagicMock, patch

from services.os_search_service import (
    OS_SEARCH_DEFAULT_ORDER,
    _build_os_search_order_clause,
    _details_filter_exists_sql,
    _legacy_andamento_join_sql,
    _materialized_andamento_join_sql,
    _os_search_default_date_sql,
    _os_search_priority_rank_sql,
    _parse_os_search_sorts,
    execute_os_search,
)
from services.os_ultimo_andamento_service import (
    fetch_operacional_row,
    refresh_os_ultimo_andamento_operacional,
)

_MAT_POPULATED = "services.os_search_service.materialized_table_populated"


class TestOsSearchDefaultOrder:
    def test_priority_rank_prometido_before_solicitado_before_normal(self):
        sql = _os_search_priority_rank_sql()
        assert "Prometido p/" in sql
        assert "Solicitado p/" in sql
        assert "THEN 1" in sql
        assert "THEN 2" in sql
        assert "ELSE 3" in sql

    def test_default_date_uses_entregdata_with_dataentrada_fallback(self):
        sql = _os_search_default_date_sql()
        assert "COALESCE(p.EntregData, p.DataEntrada)" in sql

    def test_default_order_includes_priority_date_and_tiebreak(self):
        sql = OS_SEARCH_DEFAULT_ORDER
        assert "COALESCE(p.EntregData, p.DataEntrada) ASC" in sql
        assert "p.AnoProtocolo DESC" in sql
        assert "p.NroProtocolo DESC" in sql

    def test_ano_asc_tiebreaks_by_number_asc(self):
        sql = _build_os_search_order_clause(
            "ano",
            "asc",
            "",
            situacao_col="a_op.situacao",
            setor_col="a_op.setor",
        )
        assert "p.AnoProtocolo ASC" in sql
        assert "p.NroProtocolo ASC" in sql
        assert "p.AnoProtocolo DESC" not in sql
        assert "p.NroProtocolo DESC" not in sql

    def test_nr_os_desc_tiebreaks_by_year_desc(self):
        sql = _build_os_search_order_clause(
            "nr_os",
            "desc",
            "",
            situacao_col="a_op.situacao",
            setor_col="a_op.setor",
        )
        assert "p.NroProtocolo DESC" in sql
        assert "p.AnoProtocolo DESC" in sql

    def test_data_entrada_orders_by_tabprotocolos(self):
        sql = _build_os_search_order_clause(
            "data_entrada",
            "desc",
            "",
            situacao_col="a_op.situacao",
            setor_col="a_op.setor",
        )
        assert "p.DataEntrada DESC" in sql
        assert "p.AnoProtocolo DESC" in sql
        assert "p.NroProtocolo DESC" in sql

    def test_multi_sorts_orders_each_key_without_extra_tiebreak(self):
        sql = _build_os_search_order_clause(
            "ano",
            "desc",
            "",
            situacao_col="a_op.situacao",
            setor_col="a_op.setor",
            sorts=[("ano", "desc"), ("nr_os", "asc")],
        )
        assert sql.strip() == (
            "ORDER BY p.AnoProtocolo DESC, p.NroProtocolo ASC"
        )

    def test_parse_sorts_tokens_prefer_queue_over_legacy(self):
        parsed = _parse_os_search_sorts(
            ["ano:desc", "nr_os:asc"],
            "solicitante",
            "desc",
        )
        assert parsed == [("ano", "desc"), ("nr_os", "asc")]
        assert _parse_os_search_sorts(None, "ano", "asc") == [("ano", "asc")]
        assert _parse_os_search_sorts([], None, None) == []


class TestOperacionalSelectSql:
    def test_ranking_usa_ultimostatus1_tabandamento(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "cod_status": "000012026-02",
            "situacao": "Em Execução",
            "setor": "SEFOC",
            "data": "2026-01-01",
            "observacao": "obs",
            "ponto": "12345",
            "ultimo_status": 1,
        }
        row = fetch_operacional_row(1, 2026, cursor=cursor)
        assert row["cod_status"] == "000012026-02"
        sql = " ".join(str(c.args[0]) for c in cursor.execute.call_args_list)
        assert "UltimoStatus = 1" in sql
        assert "`Data` DESC" in sql
        assert "CodStatus DESC" in sql
        assert "cod_status_espelho" in sql.lower()


class TestRefreshMaterialized:
    def test_delete_quando_sem_andamento(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = None
        refresh_os_ultimo_andamento_operacional(99, 2026, cursor=cursor)
        delete_calls = [
            c for c in cursor.execute.call_args_list if "DELETE FROM" in str(c.args[0])
        ]
        assert delete_calls

    def test_upsert_quando_ha_andamento(self):
        cursor = MagicMock()
        cursor.fetchone.return_value = {
            "cod_status": "x",
            "situacao": "s",
            "setor": "SEFOC",
            "data": None,
            "observacao": None,
            "ponto": None,
            "ultimo_status": 1,
        }
        refresh_os_ultimo_andamento_operacional(1, 2026, cursor=cursor)
        upsert_calls = [
            c for c in cursor.execute.call_args_list if "INSERT INTO" in str(c.args[0])
        ]
        assert upsert_calls


class TestOsSearchDetailsFilter:
    def test_exists_em_vez_de_join_global(self):
        params: dict = {}
        sql = _details_filter_exists_sql(
            produto_term="folder",
            titulo_term=None,
            params=params,
        )
        assert "EXISTS" in sql
        assert "tabDetalhesServico" in sql
        assert "produto_like" in params


class TestOsSearchDetailsEnrich:
    @patch("services.os_search_service.db")
    def test_enrich_overwrites_null_placeholders(self, mock_db):
        from services.os_search_service import _enrich_rows_with_details

        mock_db.execute_query.return_value = [
            {
                "nr_os": 988,
                "ano": 2026,
                "titulo": "Adesivo",
                "produto": "Impresso",
                "formato": "A4",
                "tiragem": 1500,
                "maquina": "Digital Colorida",
            }
        ]
        rows = [
            {
                "nr_os": 988,
                "ano": 2026,
                "titulo": None,
                "produto": None,
                "formato": None,
                "tiragem": None,
                "maquina": None,
            }
        ]
        out = _enrich_rows_with_details(rows)
        assert out[0]["titulo"] == "Adesivo"
        assert out[0]["produto"] == "Impresso"
        assert out[0]["formato"] == "A4"
        assert out[0]["tiragem"] == 1500
        assert out[0]["maquina"] == "Digital Colorida"
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "d.Tiragem AS tiragem" in sql
        assert "d.MaquinaLink AS maquina" in sql


class TestOsSearchMaterializedAndamento:
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_join_materializada_sem_row_number(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(simple_pagination=True)
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "tab_os_ultimo_andamento_operacional" in sql
        assert "ROW_NUMBER()" not in sql
        assert "a_op.situacao" in sql
        assert "a_live.SituacaoLink" in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_default_uses_tabandamento_live_join(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(simple_pagination=True)
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "ROW_NUMBER()" in sql
        assert "a_op.SituacaoLink" in sql
        assert "tab_os_ultimo_andamento_operacional" not in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_setor_filter_uses_left_join_not_inner_driver(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(
            simple_pagination=True,
            include_finished=False,
            setor=["SEFOC"],
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "FROM tabProtocolos" in sql
        assert "LEFT JOIN tab_os_ultimo_andamento_operacional" in sql
        assert "INNER JOIN tabProtocolos" not in sql
        assert "subfx_setor" in sql
        assert "a_live.SetorLink" in sql


class TestOsSearchActiveFilter:
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_active_filter_allows_null_or_non_finished(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(solicitante="Gab", simple_pagination=True)
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "IS NULL OR" in sql
        assert "'Entregue'" in sql
        assert "a_live.SituacaoLink" in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_active_filter_live_uses_situacao_link(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(solicitante="Gab", simple_pagination=True)
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "IS NULL OR" in sql
        assert "a_live.SituacaoLink" in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_excludes_finished_when_not_included(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(simple_pagination=True, include_finished=False)
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "'Entregue'" in sql
        assert "'Cancelada'" in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_skips_setor_situacao_filters(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(
            nr_os=2244,
            ano=2026,
            situacao=["Em Execução"],
            setor=["SEFOC"],
            prioridade=["Normal"],
            exact_os_lookup=True,
            simple_pagination=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "p.NroProtocolo = %(nr_os)s" in sql
        assert "subfx_setor" not in sql
        assert "subfx_sit" not in sql
        assert "prio_0" not in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_multiple_nr_os_uses_in_clause(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(
            nros=[2244, 2250, 2244],
            exact_os_lookup=True,
            simple_pagination=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        params = mock_db.execute_query.call_args.args[1]
        assert "p.NroProtocolo IN (%(nr_os_sel_0)s, %(nr_os_sel_1)s)" in sql
        assert params["nr_os_sel_0"] == 2244
        assert params["nr_os_sel_1"] == 2250
        assert "nr_os" not in params

    @patch("services.os_search_service.db")
    def test_multiple_nr_os_rejects_over_limit(self, _mock_db):
        with pytest.raises(ValueError):
            execute_os_search(nros=list(range(1, 200)), exact_os_lookup=True)

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch(
        "services.os_search_service._enrich_operacional_from_live",
        side_effect=lambda rows: [
            {
                **r,
                "situacao": "Em Execução" if int(r["ano"]) == 2026 else "Entregue",
                "setor": "SEFOC" if int(r["ano"]) == 2026 else "OUTRO",
            }
            for r in rows
        ],
    )
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_applies_choice_filters_after_enrich(
        self, _enrich, _live, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = [
            {
                "nr_os": 2244,
                "ano": 2026,
                "prioridade": "Normal",
                "has_sub_os": False,
            },
            {
                "nr_os": 2244,
                "ano": 2025,
                "prioridade": "Normal",
                "has_sub_os": False,
            },
        ]
        result = execute_os_search(
            nr_os=2244,
            situacao=["Em Execução"],
            setor=["SEFOC"],
            prioridade=["Normal"],
            exact_os_lookup=True,
            simple_pagination=True,
            include_finished=True,
        )
        assert len(result["data"]) == 1
        assert result["data"][0]["ano"] == 2026
        assert result["data"][0]["situacao"] == "Em Execução"

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch(
        "services.os_search_service._enrich_operacional_from_live",
        side_effect=lambda rows: rows,
    )
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_applies_os_sp_toggles_after_enrich(
        self, _enrich, _live, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = [
            {"nr_os": 100, "ano": 2026, "prioridade": "Normal", "has_sub_os": False},
            {"nr_os": 5100, "ano": 2026, "prioridade": "Normal", "has_sub_os": False},
        ]
        result = execute_os_search(
            nr_os=100,
            include_os=False,
            include_sp=True,
            exact_os_lookup=True,
            simple_pagination=True,
            include_finished=True,
        )
        assert [int(r["nr_os"]) for r in result["data"]] == [5100]

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_skips_os_sp_toggles(self, _enrich, mock_db, _pop, _prefer):
        mock_db.execute_query.return_value = []
        execute_os_search(
            nr_os=100,
            include_os=False,
            include_sp=False,
            exact_os_lookup=True,
            simple_pagination=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "p.NroProtocolo >= 5000" not in sql
        assert "p.NroProtocolo < 5000" not in sql

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_skips_global_andamento_join(
        self, _enrich, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = []
        execute_os_search(
            nr_os=2244,
            exact_os_lookup=True,
            simple_pagination=True,
            include_total=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "p.NroProtocolo = %(nr_os)s" in sql
        assert "ROW_NUMBER()" not in sql
        assert "tabAndamento" not in sql
        assert mock_db.execute_query.call_count == 1

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_skips_count_even_when_requested(
        self, _enrich, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = []
        execute_os_search(
            nr_os=2244,
            exact_os_lookup=True,
            simple_pagination=True,
            include_total=True,
        )
        assert mock_db.execute_query.call_count == 1
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "COUNT(DISTINCT" not in sql
        assert "ROW_NUMBER()" not in sql


class TestOsSearchSimplePagination:
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_simple_pagination_sem_count(self, _enrich, mock_db, _pop):
        mock_db.execute_query.return_value = [{"nr_os": 1, "ano": 2026}]
        result = execute_os_search(simple_pagination=True, include_total=False)
        assert result["meta"]["simple_pagination"] is True
        assert "total_records" not in result["meta"]
        assert mock_db.execute_query.call_count == 1


class TestOsSearchDisplayedAndamentoFilter:
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch(
        "services.os_search_service._enrich_operacional_from_live",
        side_effect=lambda rows: [
            {
                **r,
                "situacao": "Na Fila",
                "setor": "Impressão",
            }
            for r in rows
        ],
    )
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_paginated_search_drops_rows_after_live_enrich_mismatch(
        self, _enrich, _live, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = [
            {
                "nr_os": 100,
                "ano": 2026,
                "situacao": "Em Execução",
                "setor": "SEFOC",
                "has_sub_os": False,
            }
        ]
        result = execute_os_search(
            simple_pagination=True,
            include_finished=True,
            situacao=["Em Execução"],
            setor=["SEFOC"],
        )
        assert result["data"] == []

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch(
        "services.os_search_service._enrich_operacional_from_live",
        side_effect=lambda rows: [
            {
                **r,
                "situacao": "Em Execução",
                "setor": "SEFOC",
            }
            for r in rows
        ],
    )
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_paginated_search_keeps_rows_when_live_enrich_matches(
        self, _enrich, _live, mock_db, _pop, _prefer
    ):
        mock_db.execute_query.return_value = [
            {
                "nr_os": 100,
                "ano": 2026,
                "situacao": "Em Execução",
                "setor": "SEFOC",
                "has_sub_os": False,
            }
        ]
        result = execute_os_search(
            simple_pagination=True,
            include_finished=True,
            situacao=["Em Execução"],
            setor=["SEFOC"],
        )
        assert len(result["data"]) == 1
        assert result["data"][0]["nr_os"] == 100

    @patch("services.os_search_service.fetch_home_sub_os_rows_for_pairs", return_value=[])
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch(
        "services.os_search_service._enrich_operacional_from_live",
        side_effect=lambda rows: [
            {
                **r,
                "situacao": "Na Fila",
                "setor": "SEFOC",
            }
            for r in rows
        ],
    )
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_exact_os_lookup_does_not_keep_row_via_sub_os(
        self, _enrich, _live, mock_db, _pop, _prefer, _fetch_subs
    ):
        mock_db.execute_query.return_value = [
            {
                "nr_os": 2244,
                "ano": 2026,
                "prioridade": "Normal",
                "has_sub_os": True,
            }
        ]
        result = execute_os_search(
            nr_os=2244,
            situacao=["Em Execução"],
            setor=["SEFOC"],
            exact_os_lookup=True,
            simple_pagination=True,
            include_finished=True,
        )
        assert result["data"] == []

    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    @patch("services.os_search_service._enrich_rows_with_details", side_effect=lambda r: r)
    def test_paginated_situacao_filter_uses_live_scalar_like_nr_os_lookup(
        self, _enrich, mock_db, _pop, _prefer
    ):
        """Lista sem Nr OS deve filtrar o mesmo UltimoStatus=1 live do lookup exato."""
        mock_db.execute_query.return_value = []
        execute_os_search(
            simple_pagination=True,
            include_finished=True,
            situacao=["Comentário"],
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "a_live.SituacaoLink" in sql
        assert "subfx_sit_0" in sql
        assert "a_op.nro_protocolo IS NULL" not in sql


class TestLegacyAndamentoJoinExport:
    def test_materialized_join_exposed(self):
        sql = _materialized_andamento_join_sql()
        assert "tab_os_ultimo_andamento_operacional" in sql
        assert "ROW_NUMBER()" not in sql

    def test_legacy_live_join_still_available(self):
        with patch(
            "services.os_search_service.get_andamento_table",
            return_value="tabAndamento",
        ):
            sql = _legacy_andamento_join_sql()
        assert "ROW_NUMBER()" in sql
        assert "UltimoStatus = 1" in sql
        assert "FROM tabAndamento AS a2" in sql
        assert "cod_status_espelho" in sql.lower()


class TestHomeFetchAllFastPathSql:
    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_skips_row_number_and_count_distinct(
        self, mock_db, _pop, _prefer, _ft
    ):
        mock_db.execute_query.return_value = []
        result = execute_os_search(
            fetch_all=True,
            anos=[2026],
            include_finished=True,
            include_os=True,
            include_sp=True,
            sort_by="ano",
            sort_dir="asc",
            include_total=True,
            simple_pagination=True,
        )
        assert mock_db.execute_query.call_count == 1
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "ROW_NUMBER()" not in sql
        assert "COUNT(DISTINCT" not in sql
        assert "s_cnt" not in sql
        assert "FROM tabProtocolos AS p" in sql
        assert "LIMIT %(limit)s" in sql
        assert result["meta"]["total_records"] == 0
        assert result["meta"].get("fetch_all_fast_path") is True
        assert mock_db.execute_query.call_args.args[1]["limit"] == 100_000

    @patch("services.os_ultimo_andamento_service.fetch_operacional_rows_batch", return_value={})
    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_total_records_matches_protocol_count(
        self, mock_db, _pop, _prefer, _ft, _live
    ):
        mock_db.execute_query.side_effect = [
            [
                {
                    "nr_os": 10,
                    "ano": 2026,
                    "solicitante": "Gab",
                    "prioridade": "Normal",
                    "titulo": None,
                    "produto": None,
                    "situacao": None,
                    "setor": None,
                    "last_update": None,
                    "observacao": None,
                    "formato": None,
                    "data_entrega": None,
                    "entreg_periodo": None,
                    "sub_os_count": 0,
                    "has_sub_os": 0,
                }
            ],
            [],
            [],
        ]
        result = execute_os_search(
            fetch_all=True,
            anos=[2026],
            include_finished=True,
            sort_by="ano",
            sort_dir="asc",
            include_total=True,
            simple_pagination=True,
        )
        assert result["meta"]["total_records"] == 1
        assert len(result["data"]) == 1
        assert "formato" not in result["data"][0]
        assert "observacao" not in result["data"][0]
        assert "entreg_periodo" not in result["data"][0]
        sqls = [str(c.args[0]) for c in mock_db.execute_query.call_args_list]
        assert all("ROW_NUMBER()" not in s for s in sqls)
        assert all("COUNT(DISTINCT" not in s for s in sqls)
        assert any("GROUP BY s_cnt.nro_protocolo" in s for s in sqls)
        details_sql = next(s for s in sqls if "tabDetalhesServico AS d" in s)
        assert "FormatoLink" not in details_sql

    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_setor_without_year_keeps_classic_join(
        self, mock_db, _pop, _prefer, _ft
    ):
        mock_db.execute_query.return_value = []
        execute_os_search(
            fetch_all=True,
            include_finished=True,
            setor=["SEFOC"],
            sort_by="ano",
            simple_pagination=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "ROW_NUMBER()" in sql

    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=True)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=False)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_fetch_all_keeps_titulo_filter_on_protocolos(
        self, mock_db, _pop, _prefer, _ft
    ):
        mock_db.execute_query.return_value = []
        execute_os_search(
            fetch_all=True,
            anos=[2026],
            include_finished=True,
            titulo="relatorio",
            sort_by="ano",
            sort_dir="asc",
            simple_pagination=True,
        )
        sql = str(mock_db.execute_query.call_args.args[0])
        assert "FROM tabProtocolos AS p" in sql
        assert "INNER JOIN tabProtocolos AS p" not in sql
        assert "MATCH" in sql
        assert "ROW_NUMBER()" not in sql
        assert "COUNT(DISTINCT" not in sql


class TestHomeFetchAllMaterializedEnrich:
    @patch(
        "services.os_ultimo_andamento_service.fetch_operacional_rows_batch",
        return_value={
            (10, 2026): {
                "nro_protocolo": 10,
                "ano_protocolo": 2026,
                "situacao": "Saída p/",
                "setor": "Correspondência",
                "data": "2026-11-13 00:00:00",
            }
        },
    )
    @patch(
        "services.os_ultimo_andamento_service.fetch_materialized_operacional_rows_batch",
        return_value={
            (10, 2026): {
                "nro_protocolo": 10,
                "ano_protocolo": 2026,
                "situacao": "Saída p/",
                "setor": "SEFOC",
                "data": "2026-11-17 19:28:43",
            }
        },
    )
    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_home_fetch_all_uses_live_ultimo_not_stale_snapshot(
        self, mock_db, _pop, _prefer, _ft, mock_mat, mock_live
    ):
        mock_db.execute_query.side_effect = [
            [
                {
                    "nr_os": 10,
                    "ano": 2026,
                    "solicitante": "Gab",
                    "prioridade": "Normal",
                    "titulo": None,
                    "produto": None,
                    "situacao": None,
                    "setor": None,
                    "last_update": None,
                    "observacao": None,
                    "formato": None,
                    "data_entrega": None,
                    "entreg_periodo": None,
                    "sub_os_count": 0,
                    "has_sub_os": 0,
                }
            ],
            [],  # details
            [],  # sub_os counts
        ]
        result = execute_os_search(
            fetch_all=True,
            anos=[2026],
            include_finished=True,
            sort_by="ano",
            sort_dir="asc",
            include_total=True,
            simple_pagination=True,
        )
        assert result["data"][0]["situacao"] == "Saída p/"
        assert result["data"][0]["setor"] == "Correspondência"
        mock_live.assert_called()
        mock_mat.assert_not_called()

    @patch(
        "services.os_ultimo_andamento_service.fetch_operacional_rows_batch",
        return_value={
            (11, 2026): {
                "nro_protocolo": 11,
                "ano_protocolo": 2026,
                "situacao": "Entregue",
                "setor": "Arte",
                "data": "2026-02-01 09:00:00",
            }
        },
    )
    @patch(
        "services.os_ultimo_andamento_service.fetch_materialized_operacional_rows_batch",
        return_value={},
    )
    @patch("services.os_search_service.fulltext_text_search_indexes_ready", return_value=False)
    @patch("services.os_search_service._prefer_materialized_andamento", return_value=True)
    @patch(_MAT_POPULATED, return_value=True)
    @patch("services.os_search_service.db")
    def test_gaps_fall_back_to_live(
        self, mock_db, _pop, _prefer, _ft, mock_mat, mock_live
    ):
        mock_db.execute_query.side_effect = [
            [
                {
                    "nr_os": 11,
                    "ano": 2026,
                    "solicitante": "Gab",
                    "prioridade": "Normal",
                    "titulo": None,
                    "produto": None,
                    "situacao": None,
                    "setor": None,
                    "last_update": None,
                    "observacao": None,
                    "formato": None,
                    "data_entrega": None,
                    "entreg_periodo": None,
                    "sub_os_count": 0,
                    "has_sub_os": 0,
                }
            ],
            [],
            [],
        ]
        result = execute_os_search(
            fetch_all=True,
            anos=[2026],
            include_finished=True,
            sort_by="ano",
            sort_dir="asc",
            include_total=True,
            simple_pagination=True,
        )
        assert result["data"][0]["situacao"] == "Entregue"
        assert result["data"][0]["setor"] == "Arte"
        mock_mat.assert_not_called()
        mock_live.assert_called_once()
