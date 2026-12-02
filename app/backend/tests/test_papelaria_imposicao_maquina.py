"""Tipo de imposição sugerido pela máquina da OS."""
from services import papelaria_imposicao_v2_service as svc


def test_variante_por_maquina():
    assert svc.variante_por_maquina("Digital Cor") == "digital"
    assert svc.variante_por_maquina("  digital pb ") == "digital"
    assert svc.variante_por_maquina("Komori") == "offset"
    assert svc.variante_por_maquina("SM74") == "offset"
    assert svc.variante_por_maquina("PM52") == "offset"
    assert svc.variante_por_maquina("Komori/SM74") == "offset"
    assert svc.variante_por_maquina("Digital Cor/PB") == "digital"
    assert svc.variante_por_maquina("Plotter") is None
    assert svc.variante_por_maquina("Ignorada") is None
    assert svc.variante_por_maquina("") is None
    assert svc.variante_por_maquina(None) is None


def test_maquina_os_le_tabdetalhes(monkeypatch):
    chamadas = []

    def fake_query(sql, params=None):
        chamadas.append((sql, params))
        return [{"MaquinaLink": " Komori "}]

    monkeypatch.setattr("database.db.execute_query", fake_query)
    assert svc._maquina_os(2026, 123) == "Komori"
    assert "tabDetalhesServico" in chamadas[0][0]
    assert chamadas[0][1] == (123, 2026)


def test_maquina_os_tolera_falha(monkeypatch):
    def boom(sql, params=None):
        raise RuntimeError("sem banco")

    monkeypatch.setattr("database.db.execute_query", boom)
    assert svc._maquina_os(2026, 1) is None
