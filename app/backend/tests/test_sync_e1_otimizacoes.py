"""E1 do plano de sync (0.139.0): menos gravações no MDB e transações MySQL curtas."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_andamentos_service as svc  # noqa: E402


def _sync(mdb_rows=None, mdb_erro=None):
    sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    sync._svc_log = MagicMock()
    sync.logger = MagicMock()
    sync._cycle_stats = svc._empty_cycle_stats()
    cur = MagicMock()
    if mdb_erro:
        cur.execute.side_effect = mdb_erro
    cur.fetchall.return_value = mdb_rows or []
    mdb_conn = MagicMock()
    mdb_conn.cursor.return_value = cur
    sync.conn_mgr = MagicMock()
    sync.conn_mgr.get_mdb_by_nro.return_value = mdb_conn
    sync.conn_mgr.mdb_os_conn = mdb_conn
    sync._mdb_cur = cur
    return sync


def _mirrors(*cods):
    return patch(
        "services.andamento_operacional.get_mirror_cod_statuses_for_os",
        return_value=list(cods),
    )


class TestPrecheckUltimoStatusMdb:
    def test_os_canonica_nao_grava(self):
        sync = _sync([("000882026-04", False), ("000882026-05", True)])
        with _mirrors(), patch.object(
            svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb"
        ) as push:
            sync._push_ultimo_status_to_mdb(886, 2026, "000882026-05")
        push.assert_not_called()
        assert sync._cycle_stats["ultimo_mdb_skip"] == 1

    @pytest.mark.parametrize(
        "rows",
        [
            [("000882026-04", True), ("000882026-05", True)],   # dois marcados
            [("000882026-04", True), ("000882026-05", False)],  # marcado errado
            [("000882026-04", False)],                          # promovido ausente
            [("000882026-04", False), ("000882026-05", 0)],     # nenhum marcado
        ],
    )
    def test_os_divergente_grava(self, rows):
        sync = _sync(rows)
        with _mirrors(), patch.object(
            svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb"
        ) as push:
            sync._push_ultimo_status_to_mdb(886, 2026, "000882026-05")
        push.assert_called_once_with(886, 2026, "000882026-05")
        assert sync._cycle_stats["ultimo_mdb_push"] == 1

    def test_promovido_espelho_sempre_grava(self):
        sync = _sync([("000882026-05", True)])
        with _mirrors("000882026-05"), patch.object(
            svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb"
        ) as push:
            sync._push_ultimo_status_to_mdb(886, 2026, "000882026-05")
        push.assert_called_once()

    def test_erro_na_leitura_grava_e_invalida_conexao(self):
        sync = _sync(mdb_erro=RuntimeError("-1812"))
        with _mirrors(), patch.object(
            svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb"
        ) as push:
            sync._push_ultimo_status_to_mdb(886, 2026, "000882026-05")
        push.assert_called_once()
        sync.conn_mgr.invalidate_mdb_os.assert_called_once()

    def test_sem_promovido_grava(self):
        sync = _sync([("000882026-05", True)])
        with patch.object(svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb") as push:
            sync._push_ultimo_status_to_mdb(886, 2026, None)
        push.assert_called_once()

    def test_kill_switch(self, monkeypatch):
        monkeypatch.setattr(svc, "SYNC_ULTIMO_MDB_PRECHECK", False)
        sync = _sync([("000882026-05", True)])
        with patch.object(svc.core.AndamentosSynchronizer, "_push_ultimo_status_to_mdb") as push:
            sync._push_ultimo_status_to_mdb(886, 2026, "000882026-05")
        push.assert_called_once()
        sync._mdb_cur.execute.assert_not_called()


class TestHealSemRepeticao:
    def _sync(self):
        sync = _sync()
        sync._recalc_mysql_ultimo_status_operacional = MagicMock(return_value="000882026-05")
        sync._assert_or_fix_ultimo_mysql = MagicMock(return_value=None)
        sync._push_ultimo_status_to_mdb = MagicMock()
        sync._ultimo_ok_cycle = set()
        return sync

    def test_os_ja_alinhada_no_ciclo_nao_repete(self):
        sync = self._sync()
        sync.ensure_mysql_ultimo_status_from_mdb(886, 2026)
        sync._heal_os_batch({(886, 2026), (887, 2026)})
        pushed = [c.args[:2] for c in sync._push_ultimo_status_to_mdb.call_args_list]
        assert pushed == [(886, 2026), (887, 2026)]

    def test_falha_no_alinhamento_refaz_no_heal(self):
        sync = self._sync()
        sync._push_ultimo_status_to_mdb.side_effect = [RuntimeError("mdb"), None]
        sync.ensure_mysql_ultimo_status_from_mdb(886, 2026)
        sync._heal_os_batch({(886, 2026)})
        assert sync._push_ultimo_status_to_mdb.call_count == 2

    def test_sem_conjunto_do_ciclo_mantem_comportamento(self):
        sync = self._sync()
        del sync._ultimo_ok_cycle
        sync._heal_os_batch({(886, 2026)})
        sync._push_ultimo_status_to_mdb.assert_called_once()


class TestTransacaoMysqlCurta:
    def test_fim_do_ciclo_encerra_transacao(self):
        sync = _sync()
        conn = MagicMock()
        sync.conn_mgr.mysql_conn = conn
        sync._end_mysql_transaction()
        conn.commit.assert_called_once()

    def test_falha_no_commit_descarta_conexao(self):
        sync = _sync()
        conn = MagicMock()
        conn.commit.side_effect = RuntimeError("gone")
        sync.conn_mgr.mysql_conn = conn
        sync._end_mysql_transaction()
        sync.conn_mgr.invalidate_mysql.assert_called_once()

    def test_perform_sync_encerra_mesmo_abortando(self):
        sync = _sync()
        sync._hb = MagicMock()
        sync._mdb_paths_available = MagicMock(return_value=False)
        sync._end_mysql_transaction = MagicMock()
        sync.perform_sync()
        sync._end_mysql_transaction.assert_called_once()

    def test_read_mysql_encerra_transacao_de_leitura(self):
        sync = _sync()
        sync.get_data_limite = MagicMock(return_value=None)
        conn = MagicMock()
        conn.cursor.return_value.fetchall.return_value = [{"CodStatus": "x"}]
        sync.conn_mgr.get_mysql.return_value = conn
        assert sync.read_mysql() == [{"CodStatus": "x"}]
        conn.commit.assert_called_once()


class TestConexaoMdbPersistenteReconciliacao:
    def test_reaproveita_e_recicla(self, monkeypatch):
        sync = _sync()
        abertas = []

        def fake_connect(*_a, **_k):
            c = MagicMock()
            abertas.append(c)
            return c

        monkeypatch.setattr(svc.pyodbc, "connect", fake_connect)
        monkeypatch.setattr(svc, "SYNC_CONN_RECYCLE_SECONDS", 900.0)
        agora = [1000.0]
        monkeypatch.setattr(svc.time, "monotonic", lambda: agora[0])

        c1 = sync._related_mdb_conn("a.mdb")
        assert sync._related_mdb_conn("a.mdb") is c1
        agora[0] += 901
        c2 = sync._related_mdb_conn("a.mdb")
        assert c2 is not c1
        c1.close.assert_called_once()
        assert len(abertas) == 2

    def test_descarta_conexao_ao_falhar(self, monkeypatch):
        sync = _sync()
        c = MagicMock()
        monkeypatch.setattr(svc.pyodbc, "connect", lambda *_a, **_k: c)
        sync._related_mdb_conn("a.mdb")
        sync._drop_related_mdb_conn("a.mdb")
        c.close.assert_called_once()
        assert sync._related_mdb_conn("a.mdb") is c


class TestTransacaoCurtaReconciliacao:
    def _sync(self):
        sync = _sync()
        sync._related_policies = {"tabProtocolos": {"enabled": True, "mode": "uni"}}
        sync._related_gate = MagicMock()
        sync._load_related_baselines = MagicMock(return_value={})
        sync._persist_related_baselines = MagicMock()
        return sync

    def test_tabela_sem_escritas_encerra_transacao(self):
        sync = self._sync()
        conn = MagicMock()
        sync._read_related_table = MagicMock(return_value=([], [], ["NroProtocolo", "AnoProtocolo"]))
        spec = {"table": "tabProtocolos", "pk_fields": ("NroProtocolo", "AnoProtocolo")}
        sync._reconcile_related_table(MagicMock(), conn, "OS_Atual", True, spec, set(), set())
        conn.commit.assert_called_once()
        conn.rollback.assert_not_called()

    def test_preambulo_encerra_transacao_antes_do_mdb(self, monkeypatch, tmp_path):
        sync = self._sync()
        conn = MagicMock()
        ordem = []
        conn.commit.side_effect = lambda: ordem.append("commit")
        monkeypatch.setattr(svc, "SYNC_RELATED_RECONCILE_ENABLED", True)
        monkeypatch.setattr(svc.mysql.connector, "connect", lambda **_k: conn)
        sync.config = MagicMock()
        sync.config.mdb_os_atual_path = str(tmp_path / "os.mdb")
        sync.config.mdb_papelaria_path = str(tmp_path / "pap.mdb")
        (tmp_path / "os.mdb").write_bytes(b"")
        sync._load_related_policies = MagicMock(return_value=sync._related_policies)
        sync._related_tombstones = MagicMock(return_value=set())
        sync._recent_web_os_keys = MagicMock(return_value=set())
        sync._related_mdb_conn = MagicMock(side_effect=lambda _p: ordem.append("mdb") or MagicMock())
        sync._drop_related_mdb_conn = MagicMock()
        monkeypatch.setattr(svc, "_RELATED_TABLE_SPECS", [])
        sync._reconcile_related_tables()
        assert ordem[:2] == ["commit", "mdb"]
