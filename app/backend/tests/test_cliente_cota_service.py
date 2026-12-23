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
    """Responde às consultas de cota por trecho de SQL; consumo e seleção por semestre."""

    def __init__(self, consumo):
        self.consumo = consumo  # {(inicio_iso): valor}
        self.selecao = {}  # {(ano, numero, tipo): linha}

    def execute_query(self, sql, params=None):
        if "ORDER BY DataEntrada DESC" in sql:
            return [{"cod": "Dep-00012"}]
        if "FROM tabCotaSemestre" in sql:
            return []
        if "SUM(p.CotaRepro)" in sql:
            return [{"consumo": self.consumo.get(params["inicio"].isoformat(), 0)}]
        if "INSERT INTO tabCotaAcumulo" in sql:
            assert params[3] == "Dep-00012"
            self.selecao[params[:3]] = dict(
                zip(("Valor", "Antecipado", "Retido", "Meses"), params[6:10])
            )
            return None
        if "FROM tabCotaAcumulo" in sql:
            key = (params["ano"], params["numero"], params["tipo"])
            return [self.selecao[key]] if key in self.selecao else []
        raise AssertionError(sql)


CLIENTE = {"categoria": "Deputado", "nome_usuario": "João", "nro_protocolo": 100}
S1 = [f"2026-{m:02d}" for m in range(1, 7)]
S2 = [f"2026-{m:02d}" for m in range(7, 13)]


def _patch_cota(fake, semestre=(2026, 2)):
    return (
        patch("services.cliente_cota_service.db", fake),
        patch("services.cliente_cota_service.semestre_from_date", return_value=semestre),
    )


def test_obter_saldo_cota_atual_semestre_do_calendario():
    fake = _FakeCotaDb({"2026-07-01": 30_000, "2026-01-01": 100_000})
    p1, p2 = _patch_cota(fake)
    with p1, p2:
        saldo = obter_saldo_cota_atual(categoria="Deputado", nome_usuario="João", nro_protocolo=100)
    assert saldo == 90_000


def test_obter_saldo_cota_atual_nao_deputado():
    assert obter_saldo_cota_atual(categoria="Orgao", nome_usuario="DEAPA", nro_protocolo=100) is None


def _selecionar(fake, meses, semestre=(2026, 2), **extra):
    from services.cliente_cota_service import salvar_selecao_cota

    p1, p2 = _patch_cota(fake, semestre)
    with p1, p2:
        return salvar_selecao_cota(meses, **{**CLIENTE, **extra})


def _listar(fake, semestre=(2026, 2)):
    from services.cliente_cota_service import cota_semestres_selecao

    p1, p2 = _patch_cota(fake, semestre)
    with p1, p2:
        return cota_semestres_selecao(**CLIENTE)


def test_cota_semestres_padrao_e_o_semestre_atual():
    info = _listar(_FakeCotaDb({"2026-07-01": 30_000, "2026-01-01": 100_000}))
    assert [(s["semestre"], s["disponivel"]) for s in info["semestres"]] == [
        ("2026/1", 20_000),
        ("2026/2", 90_000),
        ("2027/1", 120_000),
    ]
    assert info["selecionados"] == S2 and info["saldo_atual"] == 90_000


def test_selecao_soma_semestres_e_janeiro_sem_somar_duas_vezes():
    fake = _FakeCotaDb({"2026-07-01": 30_000, "2026-01-01": 100_000})
    meses = S1 + S2 + ["2027-01"]
    assert _selecionar(fake, meses)["saldo_atual"] == 20_000 + 90_000 + 20_000
    info = _selecionar(fake, meses)
    assert info["saldo_atual"] == 130_000
    assert info["selecionados"] == meses
    assert info["semestres"][2]["disponivel"] == 120_000
    fake.consumo["2026-07-01"] += 10_000  # nova OP continua abatendo
    assert _listar(fake)["saldo_atual"] == 120_000


def test_janeiro_antecipado_sai_do_semestre_seguinte():
    fake = _FakeCotaDb({"2026-07-01": 130_000})
    assert _selecionar(fake, S2 + ["2027-01"])["saldo_atual"] == 10_000  # excedente abate
    info = _listar(fake, (2027, 1))
    assert info["saldo_atual"] == 100_000
    assert info["semestres"][0]["disponivel"] == 10_000  # antecipado e não usado


def test_meses_nao_selecionados_continuam_disponiveis_depois():
    fake = _FakeCotaDb({"2026-07-01": 30_000})
    assert _selecionar(fake, ["2026-12"])["saldo_atual"] == 15_000
    assert _listar(fake, (2027, 1))["semestres"][0]["disponivel"] == 90_000


def test_selecao_sp_arredonda_por_semestre():
    fake = _FakeCotaDb({})
    assert _selecionar(fake, S2, nro_protocolo=6000)["saldo_atual"] == 10_000
    assert _selecionar(fake, S2[:2], nro_protocolo=6000)["saldo_atual"] == 3_333


def test_acumulo_antigo_aparece_como_semestre_anterior_selecionado():
    fake = _FakeCotaDb({"2026-01-01": 100_000})
    fake.selecao[(2026, 2, "os")] = {"Valor": 20_000, "Antecipado": 0, "Retido": 0, "Meses": None}
    info = _listar(fake)
    assert info["selecionados"] == S1 + S2 and info["saldo_atual"] == 140_000


def test_selecao_invalida_recusa():
    import pytest

    fake = _FakeCotaDb({})
    for meses in ([], ["2025-12"], ["2027-07"]):
        with pytest.raises(ValueError):
            _selecionar(fake, meses)
    with pytest.raises(ValueError):
        _selecionar(fake, S2, categoria="Orgao")
    assert fake.selecao == {}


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


def test_rota_selecao_exige_permissao_e_devolve_400():
    from fastapi.testclient import TestClient
    from fastapi import FastAPI, Request
    from routers import os_routes
    from types import SimpleNamespace
    from security.session_auth import require_session

    perms = {}
    app = FastAPI()

    @app.middleware("http")
    async def _permissoes(request: Request, call_next):
        request.state.sagra_permissions = perms
        return await call_next(request)

    app.include_router(os_routes.router)
    app.dependency_overrides[require_session] = lambda: SimpleNamespace(ponto="918713")
    client = TestClient(app)
    body = {"categoria": "Deputado", "nome_usuario": "João", "nro_os": 100, "meses": ["2020-01"]}
    with patch(
        "services.cliente_cota_service.salvar_selecao_cota",
        side_effect=ValueError("Mês fora dos semestres disponíveis para seleção."),
    ) as salvar:
        assert client.post("/gerencia/cota-selecao", json=body).status_code == 403
        assert client.get("/gerencia/cota-semestres").status_code == 403
        assert salvar.call_count == 0
        perms["sb_cotas_graf"] = True
        assert client.post("/gerencia/cota-selecao", json=body).status_code == 400
    assert salvar.call_args.kwargs["ponto"] == 918713
