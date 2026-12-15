"""Testes do serviço de cotas por cliente."""

from datetime import date
from unittest.mock import patch

from services.cliente_cota_service import (
    BACKFILL_DATA_INICIO,
    is_deputado_categoria,
    limites_para_categoria,
    obter_saldo_cota_atual,
    semestre_from_date,
    valor_cota_protocolo,
)


def test_is_deputado_categoria():
    assert is_deputado_categoria("Deputado")
    assert is_deputado_categoria("DEPUTADO")
    assert not is_deputado_categoria("Orgao")
    assert not is_deputado_categoria("")


def test_limites_deputado():
    os_lim, sp_lim = limites_para_categoria("Deputado")
    assert os_lim == 120_000
    assert sp_lim == 10_000


def test_limites_outras_categorias():
    os_lim, sp_lim = limites_para_categoria("Orgao")
    assert os_lim is None
    assert sp_lim is None


def test_valor_cota_protocolo_os():
    tipo, valor = valor_cota_protocolo(
        {"NroProtocolo": 1234, "CotaRepro": 1500.5, "CotaCartao": "999"}
    )
    assert tipo == "os"
    assert valor == 1501


def test_valor_cota_protocolo_sp():
    tipo, valor = valor_cota_protocolo(
        {"NroProtocolo": 6000, "CotaRepro": 250.2, "CotaCartao": "99999"}
    )
    assert tipo == "sp"
    assert valor == 251


def test_semestre_from_date():
    assert semestre_from_date(date(2026, 3, 15)) == (2026, 1)
    assert semestre_from_date(date(2026, 9, 1)) == (2026, 2)


def test_backfill_data_inicio():
    assert BACKFILL_DATA_INICIO == date(2026, 1, 1)


class _FakeCotaDb:
    """Responde às consultas de cota por trecho de SQL; consumo e acúmulo por semestre."""

    def __init__(self, consumo, acumulado=None):
        self.consumo = consumo  # {(inicio_iso): valor}
        self.acumulado = dict(acumulado or {})  # {(ano, numero, tipo): valor}
        self.inserts = []

    def execute_query(self, sql, params=None):
        if "ORDER BY DataEntrada DESC" in sql:
            return [{"cod": "Dep-00012"}]
        if "FROM tabCotaSemestre" in sql:
            return []
        if "SUM(p.CotaRepro)" in sql:
            return [{"consumo": self.consumo.get(params["inicio"].isoformat(), 0)}]
        if "INSERT INTO tabCotaAcumulo" in sql:
            self.inserts.append(params)
            self.acumulado[(params[0], params[1], params[2])] = params[6]
            return None
        if "FROM tabCotaAcumulo" in sql:
            key = (params["ano"], params["numero"], params["tipo"])
            return [{"acumulado": self.acumulado.get(key, 0)}]
        raise AssertionError(sql)


def _patch_cota(fake):
    return (
        patch("services.cliente_cota_service.db", fake),
        patch("services.cliente_cota_service.semestre_from_date", return_value=(2026, 2)),
    )


def test_obter_saldo_cota_atual_semestre_do_calendario():
    fake = _FakeCotaDb({"2026-07-01": 30_000, "2026-01-01": 100_000})
    p1, p2 = _patch_cota(fake)
    with p1, p2:
        saldo = obter_saldo_cota_atual(categoria="Deputado", nome_usuario="João", nro_protocolo=100)
    assert saldo == 90_000


def test_obter_saldo_cota_atual_nao_deputado():
    assert obter_saldo_cota_atual(categoria="Orgao", nome_usuario="DEAPA", nro_protocolo=100) is None


def test_cota_semestre_anterior_e_acumulo():
    from services.cliente_cota_service import acumular_cota_semestre_anterior, cota_semestre_anterior

    fake = _FakeCotaDb({"2026-07-01": 30_000, "2026-01-01": 100_000})
    p1, p2 = _patch_cota(fake)
    with p1, p2:
        info = cota_semestre_anterior(categoria="Deputado", nome_usuario="João", nro_protocolo=100)
        assert (info["semestre"], info["semestre_atual"]) == ("2026/1", "2026/2")
        assert info["restante"] == 20_000 and info["acumulado"] == 0
        depois = acumular_cota_semestre_anterior(
            ponto=918713, categoria="Deputado", nome_usuario="João", nro_protocolo=100
        )
        # reacumular substitui o valor, não soma de novo
        acumular_cota_semestre_anterior(categoria="Deputado", nome_usuario="João", nro_protocolo=100)
    assert depois["acumulado"] == 20_000
    assert depois["saldo_atual"] == 110_000  # 120.000 + 20.000 - 30.000
    assert fake.inserts[0][:4] == (2026, 2, "os", "Dep-00012")
    assert fake.acumulado[(2026, 2, "os")] == 20_000


def test_acumular_sem_restante_recusa():
    import pytest
    from services.cliente_cota_service import acumular_cota_semestre_anterior

    fake = _FakeCotaDb({"2026-01-01": 130_000})
    p1, p2 = _patch_cota(fake)
    with p1, p2, pytest.raises(ValueError):
        acumular_cota_semestre_anterior(categoria="Deputado", nome_usuario="João", nro_protocolo=100)
    assert fake.inserts == []


def test_fetch_protocolos_periodo_ignora_canceladas_e_mantem_os_da_cgraf():
    from services.cliente_cota_service import _fetch_protocolos_periodo

    with patch("services.cliente_cota_service.db") as mock_db:
        mock_db.execute_query.return_value = []
        _fetch_protocolos_periodo(date(2026, 7, 1), date(2026, 12, 31))
    sql, params = mock_db.execute_query.call_args[0]
    assert "NULLIF(TRIM(p.CancelamentoData), '') IS NULL" in sql
    assert "NOT LIKE 'Cancelad%%'" in sql
    assert "DEAPA" not in sql  # a CGRAF conta para ela mesma, como qualquer solicitante
    assert "DebitarCGRAF" not in sql
    assert params == {"inicio": date(2026, 7, 1), "fim": date(2027, 1, 1)}


def test_rebuild_cliente_agregados_soma_so_protocolos():
    from services.cliente_cota_service import rebuild_cliente_agregados

    with patch("services.cliente_cota_service.db") as mock_db, patch(
        "services.cliente_cota_service._fetch_solicitante_display_map", return_value={}
    ):
        mock_db.execute_query.side_effect = [
            [{"LimiteOsDeputado": 120000, "LimiteSpDeputado": 10000}],
            [],
            None,
            None,
        ]
        rebuild_cliente_agregados(1)
    sql, params = mock_db.execute_query.call_args_list[1][0]
    assert "Origem = %s" in sql and params == (1, "backfill")  # sem Gráfica Rápida


def test_rota_acumular_devolve_400_sem_restante():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI
    from routers import os_routes
    from types import SimpleNamespace
    from security.session_auth import require_session

    app = FastAPI()
    app.include_router(os_routes.router)
    app.dependency_overrides[require_session] = lambda: SimpleNamespace(ponto="918713")
    with patch(
        "services.cliente_cota_service.acumular_cota_semestre_anterior",
        side_effect=ValueError("Não há cota restante em 2026/1 para acumular."),
    ) as acumular:
        r = TestClient(app).post(
            "/gerencia/cota-acumular",
            json={"categoria": "Deputado", "nome_usuario": "João", "nro_os": 100},
        )
    assert r.status_code == 400
    assert acumular.call_args.kwargs["ponto"] == 918713
