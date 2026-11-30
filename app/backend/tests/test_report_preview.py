from unittest.mock import patch

import pytest
from fastapi import HTTPException

from routers.report_custom_routes import ReportColumn, ReportPreviewRequest, fetch_report_data, report_preview


def test_preview_passes_pagination_and_returns_only_requested_page():
    request = ReportPreviewRequest(
        filters={"home_search": True},
        columns=[ReportColumn(id="os", label="Número OS", db_field="p.NroProtocolo")],
        sort_by="p.NroProtocolo",
        page=2,
        page_size=2,
    )
    with patch("routers.report_custom_routes.fetch_report_data", return_value=[
        {"Número OS": 1}, {"Número OS": 2}, {"Número OS": 3},
    ]) as fetch:
        result = report_preview(request)
    assert result == {"rows": [{"Número OS": 1}, {"Número OS": 2}], "has_next": True}
    fetch.assert_called_once_with(request, limit=3, offset=2)


def test_preview_query_uses_parameterized_limit_and_offset():
    request = ReportPreviewRequest(
        filters={}, columns=[ReportColumn(id="os", label="Número OS", db_field="p.NroProtocolo")],
    )
    with patch("routers.report_custom_routes.db.execute_query", return_value=[]) as query:
        fetch_report_data(request, limit=51, offset=50)
    sql, params = query.call_args.args
    assert "LIMIT %(report_limit)s OFFSET %(report_offset)s" in sql
    assert params["report_limit"] == 51
    assert params["report_offset"] == 50


@pytest.mark.parametrize("direction", ["ASC", "DESC"])
def test_default_report_order_applies_direction_to_year_and_number(direction):
    request = ReportPreviewRequest(
        filters={},
        columns=[ReportColumn(id="os", label="Número OS", db_field="p.NroProtocolo")],
        sort_by="p.AnoProtocolo DESC, p.NroProtocolo",
        sort_order=direction,
    )
    with patch("routers.report_custom_routes.db.execute_query", return_value=[]) as query:
        fetch_report_data(request)
    sql, _ = query.call_args.args
    assert f"ORDER BY p.AnoProtocolo {direction}, p.NroProtocolo {direction}" in sql


@pytest.mark.parametrize("field,label,sort", [
    ("p.NroProtocolo; DROP TABLE tabProtocolos", "Número OS", "p.NroProtocolo"),
    ("p.NroProtocolo", "OS` FROM tabProtocolos --", "p.NroProtocolo"),
    ("p.NroProtocolo", "Número OS", "p.NroProtocolo DESC; DROP TABLE x"),
])
def test_preview_rejects_untrusted_sql_identifiers(field, label, sort):
    request = ReportPreviewRequest(
        filters={}, columns=[ReportColumn(id="os", label=label, db_field=field)], sort_by=sort,
    )
    with patch("routers.report_custom_routes.fetch_report_data") as fetch:
        with pytest.raises(HTTPException) as error:
            report_preview(request)
    assert error.value.status_code == 400
    fetch.assert_not_called()
