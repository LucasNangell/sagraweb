from datetime import date
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from routers.cotas_graf_routes import get_cotas_graf_dashboard
from services.cotas_graf_dashboard_service import montar_dashboard


def _sem(id_, ano, numero, status="fechado", limite_os=120000, limite_sp=10000):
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
        "Status": status,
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
        semestres=[_sem(1, 2025, 2), _sem(2, 2026, 1, status="aberto", limite_os=1000, limite_sp=100)],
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
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 2), "Tipo": "os", "deputado": 1, "grafica_rapida": 0, "valor": 1300, "qtd": 3},
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 10), "Tipo": "os", "deputado": 1, "grafica_rapida": 1, "valor": 70, "qtd": 2},
            {"SemestreID": 2, "DataEntrada": date(2026, 1, 3), "Tipo": "sp", "deputado": 1, "grafica_rapida": 0, "valor": 60, "qtd": 2},
            {"SemestreID": 1, "DataEntrada": date(2025, 7, 2), "Tipo": "os", "deputado": 1, "grafica_rapida": 0, "valor": 100000, "qtd": 1},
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


def test_dashboard_resolve_semestre_aberto_e_compara_com_anterior():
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
    assert k["qtd_os"] == 3 and k["qtd_sp"] == 2
    assert k["consumo_grafica_rapida"] == 70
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
    assert por["> 100%"] == 1


def test_dashboard_filtro_sp():
    d = _dashboard(tipo="sp")
    assert d["tipo"] == "sp"
    assert [p["produto"] for p in d["por_produto"]] == ["Cartão"]
    assert d["top_deputados"][0]["cod"] == "Dep-9"


def test_dashboard_evolucao_acumula_por_semana():
    ev = _dashboard()["evolucao"]
    assert ev["atual_os"][0] == 32.5
    assert ev["atual_os"][1] == 34.25  # Gráfica Rápida na 2ª semana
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


def test_script_semestres_entre():
    from scripts.semestres_cotas_historico import semestres_entre

    assert semestres_entre((2024, 2), (2025, 2)) == [(2024, 2), (2025, 1), (2025, 2)]


def test_dashboard_avisa_quando_semestre_do_calendario_nao_foi_iniciado():
    d = _dashboard(hoje=date(2026, 12, 11))
    assert d["semestre"]["rotulo"] == "2026/1"  # cai no aberto
    assert "2026/2 ainda não foi iniciado" in d["aviso_semestre"]
    assert "30/06/2026" in d["aviso_semestre"]
    assert not any(s["atual"] for s in d["semestres"])


def test_dashboard_usa_semestre_do_calendario_por_padrao():
    semestres = [_sem(1, 2025, 2), _sem(2, 2026, 1), _sem(3, 2026, 2, status="aberto")]
    d = _dashboard(semestres=semestres, hoje=date(2026, 12, 11))
    assert d["semestre"]["rotulo"] == "2026/2"
    assert d["comparado"]["rotulo"] == "2026/1"
    assert d["aviso_semestre"] is None
    assert [s["rotulo"] for s in d["semestres"] if s["atual"]] == ["2026/2"]
    assert d["semestre"]["dias_decorridos"] == 164
