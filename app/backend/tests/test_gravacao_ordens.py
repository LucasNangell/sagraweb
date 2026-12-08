from unittest.mock import patch

import pytest
from fastapi import HTTPException, Request

from routers.gravacao_routes import gravacao_ordens


def test_ordens_require_gravacao_permission():
    request = Request({"type": "http", "method": "GET", "path": "/api/gravacao/ordens", "headers": []})
    with patch("services.os_search_service.execute_os_search") as search:
        with pytest.raises(HTTPException) as exc:
            gravacao_ordens(request)
        assert exc.value.status_code == 403
        search.assert_not_called()


def test_ordens_reuse_sector_panel_search_including_partial_exits():
    request = Request({"type": "http", "method": "GET", "path": "/api/gravacao/ordens", "headers": []})
    request.state.sagra_permissions = {"sb_gravacao": True}
    result = {"data": [{"nr_os": 5001, "ano": 2026}], "meta": {"has_next": False}}
    with patch("services.os_search_service.execute_os_search", return_value=result) as search:
        assert gravacao_ordens(request) == result
    search.assert_called_once_with(
        setor=["Gravação"], painel=True, include_finished=False,
        fetch_all=True, sort_by="nr_os", sort_dir="asc",
    )
