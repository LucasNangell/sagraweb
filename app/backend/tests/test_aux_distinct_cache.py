"""Situações/setores (DISTINCT em tabAndamento) ficam em cache por alguns minutos."""
from __future__ import annotations

from routers import auxiliar_routes


def test_distinct_consulta_o_banco_uma_vez_e_expira(monkeypatch):
    chamadas = []

    def fake_query(sql, *_a, **_k):
        chamadas.append(sql)
        return [{"v": "SEFOC "}, {"v": None}, {"v": "SELT"}]

    agora = [1000.0]
    monkeypatch.setattr(auxiliar_routes.db, "execute_query", fake_query)
    monkeypatch.setattr(auxiliar_routes.time, "monotonic", lambda: agora[0])
    monkeypatch.setattr(auxiliar_routes, "_distinct_cache", {})

    assert auxiliar_routes._distinct_andamento("SetorLink") == ["SEFOC", "SELT"]
    assert auxiliar_routes._distinct_andamento("SetorLink") == ["SEFOC", "SELT"]
    assert len(chamadas) == 1
    auxiliar_routes._distinct_andamento("SituacaoLink")
    assert len(chamadas) == 2

    agora[0] += auxiliar_routes._DISTINCT_TTL_SEC + 1
    auxiliar_routes._distinct_andamento("SetorLink")
    assert len(chamadas) == 3
