"""Refazer imposição: lote volta a Aguard. Juntada e PDF é invalidado."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


def test_refazer_imposicao_restaura_andamento_e_limpa_pdf(tmp_path):
    from services import papelaria_imposicao_v2_service as v2_svc

    sefoc = tmp_path / "sefoc"
    offset = sefoc / "Offset"
    offset.mkdir(parents=True)
    pdf = offset / "06000-Imposicao.pdf"
    pdf.write_bytes(b"%PDF")
    gerado = offset / "06000-Nome_Offset_2Up_320x450.pdf"
    gerado.write_bytes(b"%PDF")
    espelho = offset / "06000-Nome-Espelho.pdf"  # espelho de chapa: não pode sair
    espelho.write_bytes(b"%PDF")

    job = {
        "id": 99,
        "tipo_job": "imposicao",
        "status": "completed",
        "arquivo_pdf": "Offset/06000-Imposicao.pdf",
        "ano_protocolo": 2026,
        "nro_protocolo": 6000,
        "dados": {
            "juntada_lote": [
                {"ano": 2026, "nro": 6000},
                {"ano": 2026, "nro": 6101},
            ],
            "juntada_membros": [{"ano": 2026, "nro": 6101}],
        },
    }

    jobs = MagicMock()
    jobs.TIPO_JOB_IMPOSICAO = "imposicao"
    jobs.STATUS_COMPLETED = "completed"
    jobs.list_jobs_for_os.return_value = [job]
    jobs.resolve_os_papelaria_dir.return_value = str(sefoc)
    jobs.get_job.return_value = {**job, "arquivo_pdf": None}

    with patch.object(v2_svc, "_jobs", return_value=jobs), patch(
        "database.db.execute_transaction",
        return_value=[
            [
                {"ano": 2026, "nro": 6000, "cod_status": "c1"},
                {"ano": 2026, "nro": 6101, "cod_status": "c2"},
            ]
        ],
    ), patch(
        "database.db.execute_query"
    ) as exec_q, patch(
        "routers.mdb_writer.push_andamento_to_mdb_after_mysql"
    ), patch(
        "services.andamento_operacional.next_cod_status_for_os",
        side_effect=["c1", "c2"],
    ), patch(
        "services.andamento_operacional.insert_andamento_as_ultimo"
    ):
        out = v2_svc.refazer_imposicao(ano=2026, nro=6000, solicitado_por="P_1")

    assert out["situacao"] == "Aguard. Juntada"
    assert {(a["ano"], a["nro"]) for a in out["afetadas"]} == {
        (2026, 6000),
        (2026, 6101),
    }
    # UPDATE limpa ArquivoPdfGerado
    assert any(
        "ArquivoPdfGerado = NULL" in str(c.args[0])
        for c in exec_q.call_args_list
        if c.args
    )
    jobs.append_job_log.assert_called()
    assert not pdf.is_file()
    assert not gerado.is_file()
    assert espelho.is_file()
    archived = list(offset.glob("_refazer_*_06000-Imposicao.pdf"))
    assert archived


def test_listar_os_juntadas_imposicao_pronta_poe_a_propria_os_primeiro():
    from services import papelaria_imposicao_v2_service as v2_svc

    job = {
        "dados": {
            "ancora": {"ano": 2026, "nro": 6000},
            "juntada_lote": [{"ano": 2026, "nro": 6101}, {"ano": 2026, "nro": 6000}],
        }
    }
    with patch.object(v2_svc, "_localizar_job_imposicao_pronta", return_value=job):
        assert v2_svc.listar_os_juntadas_imposicao_pronta(2026, 6101) == [
            (2026, 6101),
            (2026, 6000),
        ]
    with patch.object(v2_svc, "_localizar_job_imposicao_pronta", return_value=None):
        assert v2_svc.listar_os_juntadas_imposicao_pronta(2026, 6101) == [(2026, 6101)]
