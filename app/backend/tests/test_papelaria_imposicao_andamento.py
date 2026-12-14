"""Criar imposição lança Em Execução/SEFOC «Preparando imposição» em todas as SPs do lote."""
from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from routers import papelaria_routes as routes


def test_gerar_imposicao_lanca_andamento_em_todo_o_lote():
    payload = routes.PapelariaImposicaoPayload(
        ano=2026,
        nro=6000,
        modelo_id=1,
        juntada_os=[{"ano": 2026, "nro": 6101}],
    )
    with patch(
        "services.papelaria_jobs_service.create_imposicao_job", return_value={"id": 9}
    ), patch(
        "services.papelaria_jobs_service.register_preparando_prova_andamento"
    ) as reg, patch.object(routes, "_sp_activity", return_value=nullcontext()), patch.object(
        routes, "_sp_livre"
    ):
        out = routes.gerar_imposicao_os(
            2026, 6000, payload, session=SimpleNamespace(ponto="918713")
        )

    assert out == {"id": 9}
    assert [c.args for c in reg.call_args_list] == [
        (2026, 6000, "918713", "Preparando imposição"),
        (2026, 6101, "918713", "Preparando imposição"),
    ]
