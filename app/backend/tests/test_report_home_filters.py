from unittest.mock import patch

import pytest
from fastapi import HTTPException

from routers.report_custom_routes import ReportColumn, ReportRequest, fetch_report_data, report_preview_count


def test_report_and_preview_use_home_search_and_parameterized_protocol_keys():
    filters = {"home_search": True, "nros": ["2244", "2250"], "anos": ["2025"],
               "produtos": ["Livro", "Cartaz"], "include_sp": False}
    result = {"data": [{"nr_os": 2244, "ano": 2025}, {"nr_os": 2250, "ano": 2025}],
              "meta": {"has_next": False}}
    request = ReportRequest(filters=filters, columns=[ReportColumn(id="nr", label="OS", db_field="p.NroProtocolo")])
    with patch("routers.report_custom_routes.execute_os_search", return_value=result) as search, \
         patch("routers.report_custom_routes.db.execute_query", return_value=[{"OS": 2244}, {"OS": 2250}]) as query:
        assert report_preview_count(filters) == {"count": 2}
        assert len(fetch_report_data(request)) == 2
    assert search.call_args.kwargs["nros"] == [2244, 2250]
    assert search.call_args.kwargs["produtos"] == ["Livro", "Cartaz"]
    assert search.call_args.kwargs["exact_os_lookup"] is False
    assert search.call_args.kwargs["include_sp"] is False
    sql, params = query.call_args.args
    assert "(p.NroProtocolo, p.AnoProtocolo) IN" in sql
    assert set(params.values()) == {2244, 2250, 2025}


def test_home_report_search_reads_all_pages_and_deduplicates_keys():
    pages = [
        {"data": [{"nr_os": 1, "ano": 2025}], "meta": {"has_next": True}},
        {"data": [{"nr_os": 1, "ano": 2025}, {"nr_os": 2, "ano": 2025}], "meta": {"has_next": False}},
    ]
    with patch("routers.report_custom_routes.execute_os_search", side_effect=pages) as search:
        assert report_preview_count({"home_search": True}) == {"count": 2}
    assert [call.kwargs["page"] for call in search.call_args_list] == [1, 2]


def test_invalid_home_filter_is_rejected():
    with pytest.raises(HTTPException) as error:
        report_preview_count({"home_search": True, "nros": ["abc"]})
    assert error.value.status_code == 400


def test_debitar_cgraf_chega_na_busca_do_relatorio():
    result = {"data": [], "meta": {"has_next": False}}
    with patch("routers.report_custom_routes.execute_os_search", return_value=result) as search:
        report_preview_count({"home_search": True, "debitar_cgraf": True})
    assert search.call_args.kwargs["debitar_cgraf"] is True
