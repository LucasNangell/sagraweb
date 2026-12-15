from datetime import date
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from routers.cotas_graf_routes import get_cotas_graf_dashboard
from services.cotas_graf_dashboard_service import montar_dashboard, semestres_calendario


def _sem(id_, ano, numero, limite_os=120000, limite_sp=10000):
    inicio = date(ano, 1 if numero == 1 else 7, 1)
    fim = date(ano, 6, 30) if numero == 1 else date(ano, 12, 31)
    return {
        "ID": id_,
        "Ano": ano,
        "NumeroSemestre": numero,
        "DataInicio": inicio,
        "DataFim": fim,
        "LimiteOsDeputado": limite_os,
        "LimiteSpDeputado": limite_sp,
    }


def _cli(sem, cod, categoria, nome, os_=0, sp=0):
    return {
        "SemestreID": sem,
        "CodUsuarioLink": cod,
        "CategoriaLink": categoria,
        "NomeUsuario": nome,
        "SolicitanteExibicao": nome,
        "ConsumoOs": os_,
        "ConsumoSp": sp,
    }


CAMARA = [
    {"Nome": "Ana Silva", "NomeNormalizado": "ANA SILVA", "SiglaPartido": "PX", "SiglaUf": "SP", "UrlFoto": ""},
    {"Nome": "Bruno Lima", "NomeNormalizado": "BRUNO LIMA", "SiglaPartido": "PX", "SiglaUf": "RJ", "UrlFoto": ""},
    {"Nome": "Caio Reis", "NomeNormalizado": "CAIO REIS", "SiglaPartido": "PY", "SiglaUf": "SP", "UrlFoto": ""},
    {"Nome": "Dora Melo", "NomeNormalizado": "DORA MELO", "SiglaPartido": "PY", "SiglaUf": "MG", "UrlFoto": ""},
]


def _dashboard(**kwargs):
    base = dict(
        semestres=[_sem(1, 2025, 2), _sem(2, 2026, 1, limite_os=1000, limite_sp=100)],
        clientes=[
            # Mesmo deputado em duas chaves: conta uma vez na adesão.
            _cli(2, "Dep-1", "Deputado", "ANA SILVA", os_=600, sp=10),
            _cli(2, "Dep-1", "Deputado", "Ana Silva", os_=500),
            _cli(2, "Dep-2", "Deputado", "BRUNO LIMA", os_=200),
            _cli(2, "Dep-9", "Deputado", "EX DEPUTADO", sp=50),
            _cli(2, "Org-1", "Orgao", "Coord. X", os_=5000),
            _cli(2, "Mesa-1", "Mesa", "Mesa Diretora", os_=40),
            _cli(1, "Dep-1", "Deputado", "ANA SILVA", os_=100000),
        ],
        diario=[
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 2), "Tipo": "os", "deputado": 1, "cgraf": 0, "valor": 1300, "qtd": 3},
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 10), "Tipo": "os", "deputado": 1, "cgraf": 1, "valor": 70, "qtd": 2},
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 3), "Tipo": "sp", "deputado": 1, "cgraf": 0, "valor": 60, "qtd": 2},
            {"SemestreID": 1, "DataEntrada": date(2025, 7, 2), "Tipo": "os", "deputado": 1, "cgraf": 0, "valor": 100000, "qtd": 1},
        ],
        produtos=[
            {"produto": "Livro", "Tipo": "os", "valor": 900, "qtd": 2},
            {"produto": None, "Tipo": "os", "valor": 50, "qtd": 1},
            {"produto": "Cartão", "Tipo": "sp", "valor": 60, "qtd": 2},
        ],
        deputados_camara=CAMARA,
        semestre_id=None,
        comparar_com=None,
        tipo="ambos",
        hoje=date(2026, 3, 31),
    )
    base.update(kwargs)
    return montar_dashboard(**base)


def test_dashboard_resolve_semestre_atual_e_compara_com_anterior():
    d = _dashboard()
    assert d["semestre"]["rotulo"] == "2026/1"
    assert d["comparado"]["rotulo"] == "2025/2"
    assert [s["rotulo"] for s in d["semestres"]] == ["2026/1", "2025/2"]
    assert d["semestre"]["dias_decorridos"] == 90


def test_dashboard_kpis_usam_bancada_e_limite_do_semestre():
    k = _dashboard()["kpis"]
    # Bancada = 4 deputados da Câmara; limite do semestre = 1000 OS / 100 SP.
    assert k["cota_total_os"] == 4000
    assert k["consumo_dep_os"] == 1300
    assert k["pct_os"] == 32.5
    assert k["pct_sp"] == 15.0
    assert k["consumo_total_os"] == 6340  # inclui Órgãos e Mesa
    assert k["deputados_usuarios"] == 3  # Dep-1 deduplicado
    assert k["pct_adesao"] == 75.0
    assert k["deputados_esgotados"] == 1  # Dep-1 usou 110% da OS
    assert k["deputados_saldo_acumulado"] == 1
    assert k["excedente_saldo_acumulado"] == 100  # 1100 - 1000
    assert k["qtd_os"] == 5 and k["qtd_sp"] == 2  # as OPs da CGRAF também contam
    # OPs da CGRAF (solicitante DEAPA) vão para o KPI próprio.
    assert k["consumo_cgraf_os"] == 70 and k["qtd_cgraf"] == 2
    assert k["consumo_cgraf_comparado"] == 0
    assert k["projecao_pct_os"] == pytest.approx(32.5 * 181 / 90, abs=0.01)
    assert k["comparado"]["pct_os"] == pytest.approx(100000 * 100 / 480000, abs=0.01)


def test_dashboard_rankings_e_vinculo_camara():
    d = _dashboard()
    assert d["top_deputados"][0]["cod"] == "Dep-1"
    assert d["top_deputados"][0]["partido"] == "PX"
    assert d["deputados_sem_vinculo"] == 1
    assert d["por_orgao"][0]["nome"] == "Coord. X"
    assert {p["categoria"] for p in d["participacao"]} == {"Deputados", "Órgãos", "Mesa"}
    assert d["por_produto"][0]["produto"] == "Livro"
    assert any(p["produto"] == "Não informado" for p in d["por_produto"])
    px = next(p for p in d["por_partido"] if p["sigla"] == "PX")
    assert px["bancada"] == 2 and px["consumo"] == 1310 and px["media"] == 655


def test_dashboard_faixas_somam_bancada():
    faixas = _dashboard()["faixas_uso"]
    assert sum(f["deputados"] for f in faixas) == 4
    por = {f["faixa"]: f["deputados"] for f in faixas}
    assert por["0%"] == 2  # Dep-9 só tem SP; Dora/Caio não usaram
    assert por["1–25%"] == 1  # Bruno 20%
    assert por["> 100% (saldo acumulado)"] == 1


def test_dashboard_filtro_sp():
    d = _dashboard(tipo="sp")
    assert d["tipo"] == "sp"
    assert [p["produto"] for p in d["por_produto"]] == ["Cartão"]
    assert d["top_deputados"][0]["cod"] == "Dep-9"


def test_dashboard_evolucao_acumula_por_semana():
    ev = _dashboard()["evolucao"]
    assert ev["atual_os"][0] == 32.5
    assert ev["atual_os"][1] == 32.5  # a OS da CGRAF da 2ª semana não entra
    assert ev["atual_os"][-1] is None  # semanas futuras do semestre aberto
    assert ev["comparado_os"][0] == pytest.approx(20.83, abs=0.01)
    assert ev["ritmo_linear"][-1] == 100.0


def test_dashboard_sem_semestres():
    with pytest.raises(ValueError):
        _dashboard(semestres=[])


def test_route_dashboard_404_sem_semestre():
    with patch(
        "routers.cotas_graf_routes.carregar_dashboard",
        side_effect=ValueError("Nenhum semestre de cotas cadastrado."),
    ):
        with pytest.raises(HTTPException) as exc:
            get_cotas_graf_dashboard(semestre_id=None, comparar_com=None, tipo="ambos")
    assert exc.value.status_code == 404


def test_route_dashboard_repassa_filtros():
    with patch("routers.cotas_graf_routes.carregar_dashboard", return_value={"ok": 1}) as m:
        assert get_cotas_graf_dashboard(semestre_id=3, comparar_com=2, tipo="os") == {"ok": 1}
    m.assert_called_once_with(semestre_id=3, comparar_com=2, tipo="os")


def test_semestres_calendario_ate_o_atual_com_limites_cadastrados():
    sems = semestres_calendario(
        date(2026, 12, 11),
        [{"Ano": 2026, "NumeroSemestre": 1, "LimiteOsDeputado": 150000, "LimiteSpDeputado": 12000}],
        quantidade=3,
    )
    assert [(s["Ano"], s["NumeroSemestre"]) for s in sems] == [(2025, 2), (2026, 1), (2026, 2)]
    assert sems[1]["LimiteOsDeputado"] == 150000
    assert sems[2]["LimiteOsDeputado"] == 120000  # 2026/2 sem cadastro: padrão
    assert sems[2]["ID"] == 20262


def test_dashboard_usa_semestre_do_calendario_por_padrao():
    semestres = semestres_calendario(date(2026, 12, 11), quantidade=3)
    d = _dashboard(semestres=semestres, hoje=date(2026, 12, 11))
    assert d["semestre"]["rotulo"] == "2026/2"
    assert d["comparado"]["rotulo"] == "2026/1"
    assert [s["rotulo"] for s in d["semestres"] if s["atual"]] == ["2026/2"]
    assert d["semestre"]["dias_decorridos"] == 164


def test_cgraf_e_o_solicitante_deapa_e_nao_o_campo_debitar():
    from services import cotas_graf_dashboard_service as svc

    assert svc._CGRAF_EXPR == "(TRIM(p.NomeUsuario) = 'Coord. de Serviços Gráficos - DEAPA')"
    assert "DebitarCGRAF" not in svc._SQL_CLIENTES + svc._SQL_DIARIO + svc._SQL_PRODUTOS
    # A CGRAF é um solicitante como os demais: entra em órgãos e produtos.
    assert svc._CGRAF_EXPR not in svc._SQL_CLIENTES + svc._SQL_PRODUTOS


def test_ranking_traz_todos_os_deputados_que_usaram():
    clientes = [_cli(2, f"Dep-{i}", "Deputado", f"DEP {i}", os_=10 + i) for i in range(1, 31)]
    clientes.append(_cli(2, "Dep-0", "Deputado", "SEM USO"))
    top = _dashboard(clientes=clientes)["top_deputados"]
    assert len(top) == 30
    assert top[0]["cod"] == "Dep-30"


def test_ranking_ordena_pelo_percentual_exibido_e_nao_pela_soma_os_sp():
    clientes = [
        _cli(2, "Dep-A", "Deputado", "DEP A", os_=500, sp=200),  # 50% OS, soma OS+SP maior
        _cli(2, "Dep-B", "Deputado", "DEP B", os_=600),  # 60% OS
    ]
    top = _dashboard(clientes=clientes)["top_deputados"]
    assert [d["cod"] for d in top] == ["Dep-B", "Dep-A"]


def test_listar_ops_filtra_semestre_orgao_e_tipo():
    from services import cotas_graf_dashboard_service as svc

    linhas = [{"nr": 2039, "ano": 2026, "data": date(2026, 9, 1), "solicitante": "Coord. X", "titulo": "Livro", "produto": "Livro", "cota": 1993847}]
    with patch.object(svc.db, "execute_query", return_value=linhas) as q:
        ops = svc.listar_ops(semestre_id=20262, filtro="orgao", cod="Org-00103", nome="Coord. X", tipo="os")
    sql, params = q.call_args.args
    assert params["inicio"] == date(2026, 7, 1) and params["fim"] == date(2027, 1, 1)
    assert params["cod"] == "Org-00103" and params["nome"] == "Coord. X"
    assert "p.NroProtocolo < 5000" in sql and "ORDER BY p.CotaRepro DESC" in sql
    assert ops == [{"nr": 2039, "ano": 2026, "data": "2026-09-01", "solicitante": "Coord. X", "titulo": "Livro", "produto": "Livro", "cota": 1993847}]


@pytest.mark.parametrize(
    "kwargs, trecho, chave",
    [
        ({"filtro": "deputado", "cod": "Dep-1"}, "LIKE 'deputad%%'", "cod"),
        ({"filtro": "produto", "produto": "Livro"}, "TRIM(d.TipoPublicacaoLink) = %(produto)s", "produto"),
        ({"filtro": "produto", "produto": "Não informado"}, "NULLIF(TRIM(d.TipoPublicacaoLink), '') IS NULL", None),
    ],
)
def test_listar_ops_por_deputado_e_produto(kwargs, trecho, chave):
    from services import cotas_graf_dashboard_service as svc

    with patch.object(svc.db, "execute_query", return_value=[]) as q:
        svc.listar_ops(semestre_id=20261, **kwargs)
    sql, params = q.call_args.args
    assert trecho in sql
    assert params["fim"] == date(2026, 7, 1)
    if chave:
        assert params[chave] == kwargs[chave]


@pytest.mark.parametrize(
    "kwargs",
    [{"semestre_id": 20263, "filtro": "orgao", "nome": "X"}, {"semestre_id": 20261, "filtro": "deputado"}, {"semestre_id": 20261, "filtro": "x", "nome": "X"}],
)
def test_listar_ops_rejeita_parametros_invalidos(kwargs):
    from services import cotas_graf_dashboard_service as svc

    with pytest.raises(ValueError):
        svc.listar_ops(**kwargs)


def test_por_orgao_traz_chave_do_drill_down():
    orgao = next(o for o in _dashboard()["por_orgao"] if o["nome"] == "Coord. X")
    assert orgao["cod"] == "Org-1" and orgao["nome_usuario"] == "Coord. X"


def test_comparacao_padrao_e_o_mesmo_semestre_da_legislatura_anterior():
    semestres = semestres_calendario(date(2026, 12, 11))
    d = _dashboard(semestres=semestres, hoje=date(2026, 12, 11))
    assert d["semestre"]["rotulo"] == "2026/2"
    assert d["comparado"]["rotulo"] == "2022/2"
    # Escolha explícita continua valendo.
    d = _dashboard(semestres=semestres, hoje=date(2026, 12, 11), comparar_com=20261)
    assert d["comparado"]["rotulo"] == "2026/1"
