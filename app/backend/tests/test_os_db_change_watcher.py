"""Alteração direta no MySQL vira aviso para as telas (services/os_db_change_watcher)."""
import time

import pytest

import routers.realtime as realtime
import services.os_andamento_post_change_service as post_change
import services.os_db_change_watcher as watcher


@pytest.fixture
def banco(monkeypatch):
    eventos = [_ev(10, 1)]
    avisos, andamentos = [], []

    def consulta(sql, params=None):
        if "MAX(id)" in sql:
            return [{"id": max(e["id"] for e in eventos)}]
        assert "origem = 'mysql_trigger'" in sql
        return sorted((e for e in eventos if e["id"] > params[0]), key=lambda e: e["id"])

    monkeypatch.setattr(watcher.db, "execute_query", consulta)
    monkeypatch.setattr(realtime, "schedule_broadcast", avisos.append)
    monkeypatch.setattr(realtime, "_last_os_broadcast_at", {})
    monkeypatch.setattr(
        post_change, "after_andamento_changed", lambda *a, **k: andamentos.append((a, k))
    )
    return eventos, avisos, andamentos


def _ev(id_, nro, tabela="tabDetalhesServico", idade_s=0.2):
    return {"id": id_, "nro": nro, "ano": 2026, "tabela": tabela, "idade_s": idade_s}


def _leitor():
    leitor = watcher.LeitorAlteracoes()
    leitor.ciclo()  # posiciona no fim da fila
    return leitor


def test_avisa_uma_vez_e_ignora_o_que_ja_existia(banco):
    eventos, avisos, andamentos = banco
    leitor = _leitor()
    eventos += [_ev(11, 6300), _ev(12, 6300)]
    for _ in range(4):
        leitor.ciclo()
    assert [(a["type"], a["id"], a["ano"]) for a in avisos] == [("system_update", 6300, 2026)]
    assert andamentos == []


def test_nao_repete_aviso_que_a_web_ja_deu(banco):
    eventos, avisos, _ = banco
    leitor = _leitor()
    eventos.append(_ev(11, 6300))
    leitor.ciclo()
    realtime._last_os_broadcast_at[(6300, 2026)] = time.monotonic()
    leitor.ciclo()
    assert avisos == []


def test_aviso_anterior_a_alteracao_nao_conta(banco):
    eventos, avisos, _ = banco
    leitor = _leitor()
    realtime._last_os_broadcast_at[(6300, 2026)] = time.monotonic() - 5
    eventos.append(_ev(11, 6300))
    leitor.ciclo()
    leitor.ciclo()
    assert len(avisos) == 1


def test_transacao_confirmada_fora_de_ordem(banco):
    eventos, avisos, _ = banco
    leitor = _leitor()
    eventos.append(_ev(13, 6300))
    leitor.ciclo()
    eventos.append(_ev(12, 6301))  # id menor, visível só agora
    leitor.ciclo()
    leitor.ciclo()
    assert sorted(a["id"] for a in avisos) == [6300, 6301]


def test_andamento_refaz_situacao_sem_notificar_pessoas(banco):
    eventos, avisos, andamentos = banco
    leitor = _leitor()
    eventos.append(_ev(11, 6300, "tabAndamento"))
    leitor.ciclo()
    leitor.ciclo()
    assert len(avisos) == 1
    assert andamentos[0][0][:2] == (6300, 2026)
    assert andamentos[0][1]["notify"] is False


def test_carga_grande_vira_um_aviso(banco):
    eventos, avisos, _ = banco
    leitor = _leitor()
    eventos += [_ev(20 + i, 6000 + i) for i in range(watcher.MAX_AVISOS + 1)]
    leitor.ciclo()
    leitor.ciclo()
    assert [a["type"] for a in avisos] == ["force_refresh"]


def test_tabela_ausente_desliga():
    import pymysql

    erro = RuntimeError("x")
    erro.__cause__ = pymysql.err.ProgrammingError(1146, "Table doesn't exist")
    assert watcher._sem_estrutura(erro)
    erro.__cause__ = pymysql.err.OperationalError(2003, "sem conexão")
    assert not watcher._sem_estrutura(erro)
