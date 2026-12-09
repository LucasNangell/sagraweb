"""Andamentos órfãos de OS excluída no Access (sync_os_deletes.cleanup_orphan_andamentos).

Caso real (09/12/2026): a OS 2079/2026 foi excluída no Access, mas o andamento
020792026-01 ficou na tabAndamento do MDB. O sync excluiu a OS no MySQL e gravou o
tombstone; o andamento órfão ficou bloqueado para sempre e o cabeçalho ficou vermelho.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_os_deletes as osdel  # noqa: E402

KEY = (2079, 2026)
ORFAO_MDB = {
    "CodStatus": "020792026-01",
    "NroProtocoloLink": 2079,
    "AnoProtocoloLink": 2026,
    "SituacaoLink": "Entrada Inicial",
    "SetorLink": "SECOG",
    "Data": datetime(2026, 12, 9),
    "UltimoStatus": True,
    "Observaçao": "",
    "Ponto": "923.935",
}
ANTIGO = datetime.now() - timedelta(hours=1)


@pytest.fixture(autouse=True)
def _limites(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_CLEANUP_ENABLED", True)
    monkeypatch.setattr(osdel, "OS_ORPHAN_SCAN_INTERVAL_SECONDS", 0)
    monkeypatch.setattr(osdel, "OS_DELETE_MIN_CONFIRM", 2)
    monkeypatch.setattr(osdel, "OS_DELETE_DWELL_SECONDS", 0)
    monkeypatch.setattr(osdel, "OS_ORPHAN_OS_PER_RUN", 5)
    monkeypatch.setattr(osdel, "OS_ORPHAN_SAFETY_MAX_OS", 30)
    monkeypatch.setattr(osdel, "OS_ORPHAN_MAX_ANDAMENTOS_PER_OS", 200)
    monkeypatch.delenv("MYSQL_ONLY", raising=False)
    monkeypatch.delenv("SYNC_ALLOW_MDB_DELETE", raising=False)


class FakeCursor:
    """Cursor que registra (sql, params) e responde às consultas de trava."""

    def __init__(self, *, tombstone=True, protocolo_mysql=False, fail_on=None, rowcount=1):
        self.calls = []
        self.tombstone = tombstone
        self.protocolo_mysql = protocolo_mysql
        self.fail_on = fail_on
        self.rowcount = rowcount
        self._last = ""

    def execute(self, sql, params=None):
        self.calls.append((" ".join(str(sql).split()), params))
        self._last = str(sql)
        if self.fail_on and self.fail_on in str(sql):
            raise RuntimeError("falha simulada")

    def fetchone(self):
        if "FROM deleted_os" in self._last:
            return (1 if self.tombstone else 0,)
        if "FROM tabProtocolos" in self._last:
            return (1 if self.protocolo_mysql else 0,)
        return None

    def fetchall(self):
        return []

    def close(self):
        pass

    def sqls(self):
        return [sql for sql, _ in self.calls]


def _conn(cursor):
    conn = MagicMock()
    conn.cursor.return_value = cursor
    return conn


def _mgr(
    *,
    tombstones=None,
    mdb_rows=None,
    mysql_rows=None,
    verify=True,
    mysql_cur=None,
    mdb_cur=None,
):
    sync = MagicMock()
    sync._svc_log = MagicMock()
    sync.logger = MagicMock()
    sync._os_orphan_last_scan = None
    sync._os_orphan_seen = {}
    mysql_cur = mysql_cur or FakeCursor()
    mdb_cur = mdb_cur or FakeCursor()
    mysql = _conn(mysql_cur)
    mdb = _conn(mdb_cur)
    sync.conn_mgr.get_mysql.return_value = mysql
    sync.conn_mgr.get_mdb_os.return_value = mdb
    sync.conn_mgr.get_mdb_pap.return_value = mdb
    mgr = osdel.OsDeleteManager(sync)
    mgr._load_os_tombstones = MagicMock(
        return_value={KEY: ANTIGO} if tombstones is None else tombstones
    )
    mgr._read_mdb_orphan_andamentos = MagicMock(
        return_value=[("OS_Atual", dict(ORFAO_MDB))] if mdb_rows is None else mdb_rows
    )
    mgr._read_mysql_andamentos = MagicMock(return_value=mysql_rows or {})
    mgr.verify_os_absent_both_mdbs = MagicMock(return_value=verify)
    return mgr, sync, mysql, mysql_cur, mdb, mdb_cur


def _duas_varreduras(mgr, present=None, policy="on"):
    primeira = mgr.cleanup_orphan_andamentos(present or {}, policy)
    segunda = mgr.cleanup_orphan_andamentos(present or {}, policy)
    return primeira, segunda


def _mdb_deletes(cur):
    return [(sql, p) for sql, p in cur.calls if sql.startswith("DELETE FROM tabAndamento")]


def test_caso_2079_apaga_orfao_do_mdb_com_backup_e_tombstone_antes():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr()

    primeira, segunda = _duas_varreduras(mgr)

    assert primeira == (0, 0)  # 1ª varredura só confirma
    assert segunda == (0, 1)
    deletes = _mdb_deletes(mcur)
    assert len(deletes) == 1
    sql, params = deletes[0]
    assert params == ("020792026-01", 2079, 2026, 2079, 2026)
    assert "NOT EXISTS (SELECT NroProtocolo FROM tabProtocolos" in sql
    mdb.commit.assert_called()
    ysqls = ycur.sqls()
    assert any(s.startswith("INSERT INTO backup_os") for s in ysqls)
    assert any(s.startswith("INSERT INTO backup_andamentos") for s in ysqls)
    tomb = [p for s, p in ycur.calls if s.startswith("INSERT INTO deleted_andamentos")]
    assert tomb and tomb[0][0] == "020792026-01" and tomb[0][3] == "OS_Atual"
    assert tomb[0][5] == osdel.ORPHAN_MOTIVO  # tombstone do sync, nunca da API
    # backup/tombstone confirmados no MySQL antes de tocar o Access
    mysql.commit.assert_called_once()
    mgr.verify_os_absent_both_mdbs.assert_called_with(2079, 2026)


def test_apaga_orfao_no_mysql_somente_com_tombstone_e_sem_protocolo():
    row = dict(ORFAO_MDB, CodStatus="020792026-03")
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mdb_rows=[], mysql_rows={KEY: [row]})

    _, segunda = _duas_varreduras(mgr)

    assert segunda == (1, 0)
    dels = [s for s in ycur.sqls() if s.startswith("DELETE FROM tabandamento")]
    assert len(dels) == 1
    assert "EXISTS (SELECT 1 FROM deleted_os" in dels[0]
    assert "NOT EXISTS ( SELECT 1 FROM tabProtocolos" in dels[0]
    assert _mdb_deletes(mcur) == []


def test_primeira_varredura_nunca_apaga():
    mgr, *_ , mcur = _mgr()
    assert mgr.cleanup_orphan_andamentos({}, "on") == (0, 0)
    assert _mdb_deletes(mcur) == []


def test_dwell_por_tempo(monkeypatch):
    monkeypatch.setattr(osdel, "OS_DELETE_DWELL_SECONDS", 120)
    mgr, *_ , mcur = _mgr()
    _duas_varreduras(mgr)  # visto 2x, mas há menos de 120 s
    assert _mdb_deletes(mcur) == []


def test_tombstone_recente_nao_apaga(monkeypatch):
    monkeypatch.setattr(osdel, "OS_DELETE_DWELL_SECONDS", 120)
    mgr, sync, *_ , mcur = _mgr(tombstones={KEY: datetime.now()})
    sync._os_orphan_seen = {KEY: (datetime.now() - timedelta(hours=1), 5)}
    assert mgr.cleanup_orphan_andamentos({}, "on") == (0, 0)
    assert _mdb_deletes(mcur) == []
    mgr._read_mdb_orphan_andamentos.assert_not_called()


def test_os_presente_no_mdb_nao_apaga():
    mgr, *_ , mcur = _mgr()
    _duas_varreduras(mgr, present={KEY: "OS_Atual"})
    assert _mdb_deletes(mcur) == []
    mgr._read_mdb_orphan_andamentos.assert_not_called()


def test_protocolo_reapareceu_na_reverificacao_nao_apaga():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(verify=False)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []
    assert ycur.calls == []


def test_reverificacao_com_erro_de_leitura_nao_apaga():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(verify=None)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []
    assert ycur.calls == []


def test_falha_lendo_mdb_nao_apaga():
    mgr, *_ , mcur = _mgr()
    mgr._read_mdb_orphan_andamentos = MagicMock(return_value=None)
    assert _duas_varreduras(mgr) == ((0, 0), (0, 0))
    assert _mdb_deletes(mcur) == []


def test_falha_lendo_mysql_nao_apaga():
    mgr, *_ , mcur = _mgr()
    mgr._read_mysql_andamentos = MagicMock(return_value=None)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []


def test_falha_lendo_tombstones_nao_apaga():
    mgr, *_ , mcur = _mgr()
    mgr._load_os_tombstones = MagicMock(return_value=None)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []


def test_orfao_de_os_sem_tombstone_e_ignorado():
    """Andamento sem protocolo no Access, mas OS nunca excluída pelo sync: não é nosso."""
    outro = dict(ORFAO_MDB, CodStatus="020802026-01", NroProtocoloLink=2080)
    mgr, *_ , mcur = _mgr(mdb_rows=[("OS_Atual", outro)])
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []


def test_tombstone_sumiu_antes_de_apagar():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mysql_cur=FakeCursor(tombstone=False))
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []
    assert not any(s.startswith("INSERT") for s in ycur.sqls())


def test_os_recriada_no_mysql_nao_apaga():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mysql_cur=FakeCursor(protocolo_mysql=True))
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []
    assert not any(s.startswith("INSERT") or s.startswith("DELETE") for s in ycur.sqls())


def test_falha_no_backup_nao_toca_o_access():
    ycur = FakeCursor(fail_on="INSERT INTO backup_os")
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mysql_cur=ycur)
    _duas_varreduras(mgr)
    mysql.rollback.assert_called()
    mysql.commit.assert_not_called()
    assert _mdb_deletes(mcur) == []


def test_delete_no_mdb_que_afetaria_varias_linhas_e_revertido():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mdb_cur=FakeCursor(rowcount=2))
    _, segunda = _duas_varreduras(mgr)
    assert segunda == (0, 0)
    mdb.rollback.assert_called_once()
    mdb.commit.assert_not_called()


def test_dryrun_so_registra():
    mgr, sync, mysql, ycur, mdb, mcur = _mgr()
    assert _duas_varreduras(mgr, policy="dryrun") == ((0, 0), (0, 0))
    assert _mdb_deletes(mcur) == []
    assert ycur.calls == []


def test_policy_off_nao_faz_nada():
    mgr, *_ , mcur = _mgr()
    _duas_varreduras(mgr, policy="off")
    mgr._load_os_tombstones.assert_not_called()


def test_kill_switch(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_CLEANUP_ENABLED", False)
    mgr, *_ , mcur = _mgr()
    _duas_varreduras(mgr)
    mgr._load_os_tombstones.assert_not_called()


@pytest.mark.parametrize("env", [("SYNC_ALLOW_MDB_DELETE", "false"), ("MYSQL_ONLY", "true")])
def test_mdb_bloqueado_mantem_access_e_limpa_so_o_mysql(monkeypatch, env):
    monkeypatch.setenv(*env)
    row = dict(ORFAO_MDB, CodStatus="020792026-03")
    mgr, sync, mysql, ycur, mdb, mcur = _mgr(mysql_rows={KEY: [row]})
    _, segunda = _duas_varreduras(mgr)
    assert segunda == (1, 0)
    assert _mdb_deletes(mcur) == []


def test_anomalia_com_muitas_os_nao_apaga(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_SAFETY_MAX_OS", 2)
    tombs = {(n, 2026): ANTIGO for n in (2001, 2002, 2003)}
    rows = [
        ("OS_Atual", dict(ORFAO_MDB, CodStatus=f"0{n}2026-01", NroProtocoloLink=n))
        for n in (2001, 2002, 2003)
    ]
    mgr, *_ , mcur = _mgr(tombstones=tombs, mdb_rows=rows)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []


def test_limite_de_os_por_varredura(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_OS_PER_RUN", 2)
    tombs = {(n, 2026): ANTIGO for n in (2001, 2002, 2003)}
    rows = [
        ("OS_Atual", dict(ORFAO_MDB, CodStatus=f"0{n}2026-01", NroProtocoloLink=n))
        for n in (2001, 2002, 2003)
    ]
    mgr, *_ , mcur = _mgr(tombstones=tombs, mdb_rows=rows)
    _, segunda = _duas_varreduras(mgr)
    assert segunda == (0, 2)
    assert len(_mdb_deletes(mcur)) == 2


def test_os_com_andamentos_demais_nao_e_limpa(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_MAX_ANDAMENTOS_PER_OS", 1)
    rows = [
        ("OS_Atual", dict(ORFAO_MDB, CodStatus=f"020792026-0{i}")) for i in (1, 2)
    ]
    mgr, *_ , mcur = _mgr(mdb_rows=rows)
    _duas_varreduras(mgr)
    assert _mdb_deletes(mcur) == []


def test_intervalo_entre_varreduras(monkeypatch):
    monkeypatch.setattr(osdel, "OS_ORPHAN_SCAN_INTERVAL_SECONDS", 3600)
    mgr, *_ = _mgr()
    _duas_varreduras(mgr)
    assert mgr._load_os_tombstones.call_count == 1


def test_leitura_de_orfaos_no_mdb_usa_left_join_e_fecha_transacao():
    sync = MagicMock()
    sync._svc_log = MagicMock()
    cur = MagicMock()
    cur.description = [("CodStatus",), ("NroProtocoloLink",), ("AnoProtocoloLink",)]
    cur.fetchall.return_value = [("020792026-01", 2079, 2026)]
    conn = _conn(cur)
    sync.conn_mgr.get_mdb_os.return_value = conn
    sync.conn_mgr.get_mdb_pap.return_value = conn
    mgr = osdel.OsDeleteManager(sync)

    rows = mgr._read_mdb_orphan_andamentos()

    assert rows[0] == (
        "OS_Atual",
        {"CodStatus": "020792026-01", "NroProtocoloLink": 2079, "AnoProtocoloLink": 2026},
    )
    sql = cur.execute.call_args_list[0].args[0]
    assert "LEFT JOIN tabProtocolos" in sql and "p.NroProtocolo IS NULL" in sql
    assert conn.commit.call_count == 2


def test_run_phase_chama_limpeza_e_expoe_contagens():
    sync = MagicMock()
    sync._svc_log = MagicMock()
    mysql = MagicMock()
    cur = MagicMock()
    cur.fetchall.return_value = []
    mysql.cursor.return_value = cur
    sync.conn_mgr.get_mysql.return_value = mysql
    mgr = osdel.OsDeleteManager(sync)
    mgr.read_mdb_os_keys = MagicMock(return_value={})
    mgr.load_cache = MagicMock(return_value={})
    mgr.upsert_cache = MagicMock()
    mgr.release_reused_tombstones = MagicMock(return_value=0)
    mgr.cleanup_orphan_andamentos = MagicMock(return_value=(1, 2))
    policies = {
        "tabProtocolos": {"delete_policy": "on"},
        "tabDetalhesServico": {"delete_policy": "on"},
    }

    result = mgr.run_phase(policies)

    mgr.cleanup_orphan_andamentos.assert_called_once_with({}, "on")
    assert result.as_dict()["orphans_mysql"] == 1
    assert result.as_dict()["orphans_mdb"] == 2
