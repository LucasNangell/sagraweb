"""Histórico do Access não conta como "edição recente da web" no sync de Protocolos/Detalhes.

Regressão da 1.153.0: as linhas ``origem='ACCESS'`` que o próprio sync grava em
``tab_os_audit_log`` faziam o "MDB vence" ser adiado por 5 min a cada ação no Access.
"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_andamentos_service as svc  # noqa: E402
import sync_policy  # noqa: E402
from tests.test_sync_eventos_consumidor import BancoFalso, _consumidor  # noqa: E402


def test_filtro_exclui_so_o_access():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE tab_os_audit_log (nro INTEGER, origem TEXT)")
    db.executemany(
        "INSERT INTO tab_os_audit_log VALUES (?, ?)",
        [(1, "ACCESS"), (2, "API"), (3, None), (4, "PORTAL_CLIENTE"), (5, "ACCESS")],
    )
    nros = [r[0] for r in db.execute(
        f"SELECT nro FROM tab_os_audit_log WHERE {sync_policy.SQL_AUDIT_EDICAO_WEB} ORDER BY nro"
    )]
    assert nros == [2, 3, 4]


def _conn_mysql(responder):
    sql = []
    cur = MagicMock()

    def execute(texto, params=None):
        sql.append(" ".join(str(texto).split()))
        cur._linhas = responder(sql[-1])

    cur.execute.side_effect = execute
    cur.fetchall.side_effect = lambda: cur._linhas
    conn = MagicMock()
    conn.cursor.return_value = cur
    return conn, sql


def test_recent_web_ignora_linhas_do_access():
    def responder(texto):
        linhas = [
            {"nro_protocolo": 6344, "ano_protocolo": 2026, "origem": "ACCESS"},
            {"nro_protocolo": 1911, "ano_protocolo": 2026, "origem": "API"},
        ]
        if sync_policy.SQL_AUDIT_EDICAO_WEB in texto:
            linhas = [r for r in linhas if r["origem"] not in sync_policy.AUDIT_ORIGENS_DO_SYNC]
        return linhas

    sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    sync._svc_log = MagicMock()
    conn, sql = _conn_mysql(responder)
    assert sync._recent_web_os_keys(conn) == {(1911, 2026)}
    assert sync_policy.SQL_AUDIT_EDICAO_WEB in sql[0]


def test_alteracao_so_do_access_nao_e_adiada():
    # 6344/2026: o Access trocou o solicitante; a única linha recente no histórico é do Access.
    acao = svc.decide_related_column(
        "RUBENS PEREIRA JUNIOR", "JUAREZ COSTA", "JUAREZ COSTA",
        recent_web=(6344, 2026) in {(1911, 2026)},
    )
    assert acao == svc.RELATED_ACTION_WRITE


def test_consumidor_web_recente_ignora_access():
    def responder(texto, params):
        if "FROM tab_os_audit_log" in texto:
            return [(0,)] if sync_policy.SQL_AUDIT_EDICAO_WEB in texto else [(1,)]
        if texto.startswith("SELECT COUNT(*)"):
            return [(0,)]
        return []

    cons, banco = _consumidor(BancoFalso(responder))
    mcur = MagicMock(description=[])
    mcur.fetchall.return_value = []
    mdb = MagicMock()
    mdb.cursor.return_value = mcur
    cons._mdb_conn = lambda banco_nome: mdb
    estado = cons.ler_os(6344, 2026, "Papelaria")
    assert estado["web_recente"] is False
    assert any("FROM tab_os_audit_log" in s and sync_policy.SQL_AUDIT_EDICAO_WEB in s for s, _ in banco.sql)
