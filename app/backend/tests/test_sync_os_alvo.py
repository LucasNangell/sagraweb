"""E5.1 (1.152.0): andamento fora da janela de dias e OS avisadas pelo consumidor.

Caso real (OS 1015/2026, 01/12/2026): o Access excluiu o andamento 03 (linha antiga, fora
da janela de 15 dias, então o ciclo não via a exclusão) e reaproveitou o CodStatus num
andamento novo. O insert_mysql do core devolvia True ("já existente") sem gravar e a
baseline passava a ter o hash do MDB, com o MySQL ainda na linha antiga.
"""
from __future__ import annotations

import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_andamentos_service as svc  # noqa: E402
import sync_eventos_consumidor as cons  # noqa: E402

COD = "010152026-03"


def _and(code=COD, nro=1015, ano=2026, **kw):
    row = {
        "CodStatus": code,
        "NroProtocoloLink": nro,
        "AnoProtocoloLink": ano,
        "SituacaoLink": "Produção Suspensa",
        "SetorLink": "SECOG",
        "Data": "2026-06-10 10:00:00",
        "UltimoStatus": 1,
        "Observaçao": "antigo",
        "Ponto": "1",
    }
    row.update(kw)
    return row


class _Bancos:
    """MySQL e MDB em memória ligados aos métodos do core usados pelas fases novas."""

    def __init__(self, sync, mysql=(), mdb=()):
        self.mysql = {r["CodStatus"]: dict(r) for r in mysql}
        self.mdb = {r["CodStatus"]: dict(r) for r in mdb}
        self.falhar_update = False
        sync._mysql_andamentos_por_codigo = MagicMock(side_effect=self._por_codigo)
        sync._ler_mysql_os_completa = MagicMock(side_effect=self._mysql_os)
        sync._ler_mdb_os_completa = MagicMock(side_effect=self._mdb_os)
        sync.update_mysql = MagicMock(side_effect=self._update)
        sync.insert_mysql = MagicMock(side_effect=self._insert)
        sync.delete_mysql = MagicMock(side_effect=self._delete)
        sync.verify_mdb_existence = MagicMock(side_effect=lambda c, o: c in self.mdb)

    def _por_codigo(self, codigos):
        return {c: dict(self.mysql[c]) for c in codigos if c in self.mysql}

    def _mysql_os(self, nro, ano):
        return [dict(r) for r in self.mysql.values()
                if (r["NroProtocoloLink"], r["AnoProtocoloLink"]) == (nro, ano)]

    def _mdb_os(self, nro, ano):
        return [dict(r) for r in self.mdb.values()
                if (r["NroProtocoloLink"], r["AnoProtocoloLink"]) == (nro, ano)]

    def _update(self, rec, origem):
        if not self.falhar_update:  # o core engole o erro do UPDATE
            self.mysql[rec["CodStatus"]] = dict(rec)

    def _insert(self, rec, origem):
        if rec["CodStatus"] in self.mysql:  # comportamento do core: "já existente"
            return True
        self.mysql[rec["CodStatus"]] = dict(rec)
        return True

    def _delete(self, code, rec):
        self.mysql.pop(code, None)


def _sync():
    sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    sync._svc_log = MagicMock()
    sync.logger = MagicMock()
    sync._cycle_stats = svc._empty_cycle_stats()
    sync._baseline = {}
    sync._baseline_dirty = {}
    sync._baseline_deleted = set()
    sync._ultimo_ok_cycle = set()
    sync._os_alvo_lock = threading.Lock()
    sync._os_alvo = {}
    sync._acordar_ciclo = threading.Event()
    sync.conn_mgr = MagicMock()
    sync.conn_mgr.get_mdb_name_by_nro.return_value = "OS_Atual"
    sync.sync_os_data_from_mdb = MagicMock()
    sync.ensure_mysql_ultimo_status_from_mdb = MagicMock()
    sync._registrar_escrita = MagicMock()
    sync.is_os_deleted = MagicMock(return_value=False)
    return sync


# ---------------------------------------------------------------------------
# A. ciclo principal: chave nova no MDB que já existe no MySQL fora da janela
# ---------------------------------------------------------------------------
class TestM2YChaveExistente:
    def test_chave_reaproveitada_mdb_vence_e_baseline_so_depois(self):
        sync = _sync()
        antigo = _and()
        novo = _and(Data="2026-12-01 11:38:17", SituacaoLink="Em Produção", Observaçao="novo")
        bancos = _Bancos(sync, mysql=[antigo], mdb=[novo])
        touched = set()

        assert sync._m2y_chave_existente(COD, novo, antigo, "OS_Atual", touched) is True

        assert bancos.mysql[COD]["Observaçao"] == "novo"
        assert sync._baseline[COD] == sync._payload_hash(novo)
        assert sync._cycle_stats["upd_m2y"] == 1
        assert sync._cycle_stats["m2y_chave_fora_janela"] == 1
        sync._registrar_escrita.assert_called_once_with(
            "tabAndamento", "upd_m2y", COD, 1015, 2026, "OS_Atual"
        )
        assert (1015, 2026) in touched

    def test_conteudo_igual_so_marca_baseline(self):
        sync = _sync()
        rec = _and()
        bancos = _Bancos(sync, mysql=[rec], mdb=[rec])
        assert sync._m2y_chave_existente(COD, rec, rec, "OS_Atual", set()) is True
        sync.update_mysql.assert_not_called()
        assert sync._baseline[COD] == sync._payload_hash(rec)
        assert bancos.mysql[COD] == rec

    def test_update_que_nao_grava_nao_envenena_baseline(self):
        sync = _sync()
        antigo, novo = _and(), _and(Observaçao="novo")
        bancos = _Bancos(sync, mysql=[antigo], mdb=[novo])
        bancos.falhar_update = True
        with pytest.raises(RuntimeError):
            sync._m2y_chave_existente(COD, novo, antigo, "OS_Atual", set())
        assert COD not in sync._baseline
        assert sync._cycle_stats["upd_m2y"] == 0

    def test_andamento_mudou_de_os_alinha_ultimo_status_das_duas(self):
        sync = _sync()
        antigo = _and(nro=1014, Observaçao="outra os")
        novo = _and()
        _Bancos(sync, mysql=[antigo], mdb=[novo])
        sync._m2y_chave_existente(COD, novo, antigo, "OS_Atual", set())
        alinhadas = {c.args for c in sync.ensure_mysql_ultimo_status_from_mdb.call_args_list}
        assert alinhadas == {(1015, 2026), (1014, 2026)}


def _wire_ciclo(sync, mysql_janela, mdb_janela, bancos):
    sync._hb = MagicMock()
    sync._mdb_paths_available = MagicMock(return_value=True)
    sync.read_mysql = MagicMock(return_value=mysql_janela)
    sync.read_mdb = MagicMock(side_effect=[mdb_janela, []])
    sync._mdb_fatal_tracker = MagicMock()
    sync._ensure_baseline_ready = MagicMock()
    sync._load_effective_policies = MagicMock(
        return_value={"tabAndamento": {"enabled": True, "mode": "bi"}}
    )
    sync.detect_and_register_deletions = MagicMock(return_value=set())
    sync.detect_mysql_side_deletions = MagicMock(return_value=set())
    sync.update_cache = MagicMock()
    sync.insert_mdb = MagicMock()
    sync.update_mdb = MagicMock()
    sync.delete_mdb = MagicMock()
    sync.is_deleted = MagicMock(return_value=False)
    sync._heal_os_batch = MagicMock()
    sync._heal_broken_ultimo_flags = MagicMock(return_value=0)
    sync.apply_formatting_to_recent_records = MagicMock()
    sync._maybe_prune_baseline = MagicMock()
    sync._flush_baseline = MagicMock()
    sync._end_mysql_transaction = MagicMock()
    sync._format_counter = 0


class TestCicloCasoOs1015:
    def test_ciclo_corrige_o_mysql_em_vez_de_ignorar_o_insert(self, monkeypatch):
        import sync_os_deletes

        monkeypatch.setattr(
            sync_os_deletes.OsDeleteManager, "run_phase",
            lambda self, p: sync_os_deletes.OsDeletePhaseResult(),
        )
        sync = _sync()
        antigo = _and()  # fora da janela: o read_mysql não devolve
        novo = _and(Data="2026-12-01 11:38:17", Observaçao="novo")
        bancos = _Bancos(sync, mysql=[antigo], mdb=[novo])
        sync._baseline[COD] = sync._payload_hash(novo)  # a baseline envenenada de produção
        _wire_ciclo(sync, [], [novo], bancos)

        sync.perform_sync()

        sync.insert_mysql.assert_not_called()
        assert bancos.mysql[COD]["Observaçao"] == "novo"
        assert sync._cycle_stats["m2y_chave_fora_janela"] == 1
        assert sync._cycle_stats["mdb_only_remaining"] == 0
        sync.update_mdb.assert_not_called()  # nunca reverte o Access

    def test_falha_na_conferencia_adia_os_inserts(self, monkeypatch):
        import sync_os_deletes

        monkeypatch.setattr(
            sync_os_deletes.OsDeleteManager, "run_phase",
            lambda self, p: sync_os_deletes.OsDeletePhaseResult(),
        )
        sync = _sync()
        novo = _and(Observaçao="novo")
        bancos = _Bancos(sync, mysql=[], mdb=[novo])
        sync._mysql_andamentos_por_codigo = MagicMock(return_value=None)
        _wire_ciclo(sync, [], [novo], bancos)

        sync.perform_sync()

        sync.insert_mysql.assert_not_called()
        assert COD not in sync._baseline


# ---------------------------------------------------------------------------
# B. fase de OS alvo (sem janela)
# ---------------------------------------------------------------------------
class TestOsAlvo:
    def _rodar(self, sync, excluidos=(), apagaveis=(), ja=(), exclusoes_no_ciclo=0):
        sync.pedir_os_alvo(1015, 2026, excluidos, apagaveis=apagaveis)
        touched = set()
        sync._sincronizar_os_alvo(set(ja), touched, exclusoes_no_ciclo=exclusoes_no_ciclo)
        return touched

    def test_pedido_acorda_o_ciclo(self):
        sync = _sync()
        assert sync.pedir_os_alvo("1015", "2026", [COD]) is True
        assert sync._acordar_ciclo.is_set()
        assert sync._os_alvo[(1015, 2026)]["excluidos"] == {COD}
        assert sync._os_alvo[(1015, 2026)]["apagaveis"] == set()
        assert sync.pedir_os_alvo("x", 2026) is False

    def test_exclusao_fora_da_janela_com_evento_d(self):
        sync = _sync()
        bancos = _Bancos(sync, mysql=[_and()], mdb=[])
        touched = self._rodar(sync, excluidos=[COD], apagaveis=[COD])
        assert COD not in bancos.mysql
        sync.delete_mysql.assert_called_once()
        assert sync._cycle_stats["alvo_del"] == 1
        assert COD in sync._baseline_deleted
        assert (1015, 2026) in touched
        assert sync._os_alvo == {}

    def test_sem_evento_d_nao_apaga(self):
        sync = _sync()
        bancos = _Bancos(sync, mysql=[_and()], mdb=[])
        self._rodar(sync)
        assert COD in bancos.mysql
        sync.delete_mysql.assert_not_called()

    def test_d_seguido_de_recriacao_nao_apaga(self):
        """excluidos sem apagaveis (o Access recriou a chave depois): não apaga."""
        sync = _sync()
        bancos = _Bancos(sync, mysql=[_and()], mdb=[])
        self._rodar(sync, excluidos=[COD], apagaveis=[])
        assert COD in bancos.mysql

    def test_ainda_visivel_no_mdb_fica_pendente(self):
        sync = _sync()
        bancos = _Bancos(sync, mysql=[_and()], mdb=[])
        sync.verify_mdb_existence = MagicMock(return_value=True)  # cache do Jet / erro
        self._rodar(sync, excluidos=[COD], apagaveis=[COD])
        assert COD in bancos.mysql
        assert sync._os_alvo[(1015, 2026)]["tentativas"] == 1
        assert sync._cycle_stats["alvo_pendentes"] == 1

    def test_pendente_desiste_depois_das_tentativas(self, monkeypatch):
        monkeypatch.setattr(svc, "SYNC_OS_ALVO_TENTATIVAS", 2)
        sync = _sync()
        _Bancos(sync, mysql=[_and()], mdb=[])
        sync.verify_mdb_existence = MagicMock(return_value=True)
        self._rodar(sync, excluidos=[COD], apagaveis=[COD])
        sync._sincronizar_os_alvo(set(), set())
        assert sync._os_alvo == {}

    def test_teto_de_cinco_exclusoes_por_ciclo(self):
        sync = _sync()
        linhas = [_and(code=f"010152026-{i:02d}") for i in range(1, 8)]
        codigos = [r["CodStatus"] for r in linhas]
        bancos = _Bancos(sync, mysql=linhas, mdb=[])
        self._rodar(sync, excluidos=codigos, apagaveis=codigos, exclusoes_no_ciclo=2)
        assert len(bancos.mysql) == 4  # 5 - 2 já feitas pelo ciclo = 3 apagadas
        assert (1015, 2026) in sync._os_alvo  # o resto fica para o próximo ciclo

    def test_reuso_de_chave_mdb_vence_mesmo_com_baseline_do_mysql(self):
        sync = _sync()
        antigo = _and()
        novo = _and(Observaçao="novo", Data="2026-07-01 08:00:00")
        bancos = _Bancos(sync, mysql=[antigo], mdb=[novo])
        sync._baseline[COD] = sync._payload_hash(novo)  # 3 vias diria "MySQL mudou"
        self._rodar(sync, excluidos=[COD])
        assert bancos.mysql[COD]["Observaçao"] == "novo"
        assert sync._cycle_stats["alvo_upd"] == 1

    def test_so_o_mysql_mudou_nao_grava_nada(self):
        sync = _sync()
        base = _and()
        web = _and(Observaçao="editado na web")
        bancos = _Bancos(sync, mysql=[web], mdb=[base])
        sync._baseline[COD] = sync._payload_hash(base)
        self._rodar(sync)
        assert bancos.mysql[COD]["Observaçao"] == "editado na web"
        sync.update_mysql.assert_not_called()

    def test_mdb_mudou_fora_da_janela(self):
        sync = _sync()
        base = _and()
        access = _and(Observaçao="editado no access")
        bancos = _Bancos(sync, mysql=[base], mdb=[access])
        sync._baseline[COD] = sync._payload_hash(base)
        self._rodar(sync)
        assert bancos.mysql[COD]["Observaçao"] == "editado no access"

    def test_so_no_mdb_insere_e_confere(self):
        sync = _sync()
        bancos = _Bancos(sync, mysql=[], mdb=[_and()])
        self._rodar(sync)
        assert COD in bancos.mysql
        assert sync._cycle_stats["alvo_ins"] == 1
        assert sync._baseline[COD] == sync._payload_hash(_and())

    def test_ressurreicao_bloqueada_pelo_core_nao_marca_baseline(self):
        sync = _sync()
        _Bancos(sync, mysql=[], mdb=[_and()])
        sync.insert_mysql = MagicMock(return_value=False)
        self._rodar(sync)
        assert COD not in sync._baseline
        assert sync._cycle_stats["alvo_ins"] == 0

    def test_codigos_do_ciclo_sao_ignorados(self):
        sync = _sync()
        _Bancos(sync, mysql=[_and()], mdb=[_and(Observaçao="novo")])
        self._rodar(sync, ja=[COD])
        sync.update_mysql.assert_not_called()

    def test_os_excluida_e_ano_antigo_nao_mexem(self):
        sync = _sync()
        _Bancos(sync, mysql=[_and(ano=2023)], mdb=[])
        sync.pedir_os_alvo(1015, 2023, [COD], apagaveis=[COD])
        sync._sincronizar_os_alvo(set(), set())
        sync.delete_mysql.assert_not_called()
        sync.is_os_deleted = MagicMock(return_value=True)
        _Bancos(sync, mysql=[_and()], mdb=[])
        self._rodar(sync, excluidos=[COD], apagaveis=[COD])
        sync.delete_mysql.assert_not_called()

    def test_erro_fica_interno_e_refaz(self):
        sync = _sync()
        _Bancos(sync, mysql=[_and()], mdb=[])
        sync._ler_mdb_os_completa = MagicMock(side_effect=RuntimeError("Jet"))
        self._rodar(sync, excluidos=[COD], apagaveis=[COD])  # não levanta
        assert sync._cycle_stats["row_errors"] == 1
        assert (1015, 2026) in sync._os_alvo

    def test_leitura_mdb_indisponivel_fica_pendente(self):
        sync = _sync()
        bancos = _Bancos(sync, mysql=[_and()], mdb=[])
        sync._ler_mdb_os_completa = MagicMock(return_value=None)
        self._rodar(sync, excluidos=[COD], apagaveis=[COD])
        assert COD in bancos.mysql
        assert (1015, 2026) in sync._os_alvo


class TestLeituraPorCodigo:
    def test_lotes_e_commit(self):
        sync = _sync()
        cur = MagicMock()
        cur.fetchall.side_effect = [[{"CodStatus": "a"}], [{"CodStatus": "b"}]]
        conn = MagicMock()
        conn.cursor.return_value = cur
        sync.conn_mgr.get_mysql.return_value = conn
        achados = sync._mysql_andamentos_por_codigo([f"c{i}" for i in range(600)] + ["a", "b"])
        assert set(achados) == {"a", "b"}
        assert cur.execute.call_count == 2
        conn.commit.assert_called_once()

    def test_falha_devolve_none(self):
        sync = _sync()
        sync._is_mysql_conn_error = MagicMock(return_value=True)
        sync.conn_mgr.get_mysql.side_effect = RuntimeError("2013 lost connection")
        assert sync._mysql_andamentos_por_codigo(["a"]) is None
        sync.conn_mgr.invalidate_mysql.assert_called_once()
        assert sync._mysql_andamentos_por_codigo([]) == {}


# ---------------------------------------------------------------------------
# C. consumidor: o que a fila de eventos autoriza
# ---------------------------------------------------------------------------
def _ev(i, op, chave=COD, origem="cliente_mdb"):
    return {"id": i, "tabela": "tabAndamento", "operacao": op, "chave": chave, "origem": origem}


class TestExclusoesDoCliente:
    def test_d_e_reuso_da_chave(self):
        # sequência real da OS 1015/2026: D 03 e depois o Access cria 03 de novo
        exc, apag = cons.exclusoes_do_cliente([_ev(223, "D"), _ev(224, "I")])
        assert exc == {COD} and apag == set()

    def test_d_como_ultimo_evento(self):
        exc, apag = cons.exclusoes_do_cliente([_ev(2, "D"), _ev(1, "I")])  # ordena por id
        assert exc == {COD} and apag == {COD}

    def test_evento_da_web_depois_anula_a_exclusao(self):
        exc, apag = cons.exclusoes_do_cliente([_ev(1, "D"), _ev(2, "I", origem="mysql_trigger")])
        assert exc == set() and apag == set()

    def test_sem_d(self):
        assert cons.exclusoes_do_cliente([_ev(1, "U")]) == (set(), set())

    def test_eventos_repetidos_do_lote_e_da_fila(self):
        exc, apag = cons.exclusoes_do_cliente([_ev(5, "D"), _ev(5, "D"), {"chave": None}])
        assert apag == {COD}


class TestConsumidorPedeOs:
    def _consumidor(self, linhas_fila=(), falhar_fila=False):
        c = cons.ConsumidorEventos.__new__(cons.ConsumidorEventos)
        c.regras = MagicMock()
        c.regras.pedir_os_alvo.return_value = True
        c.log = MagicMock()
        c._stats = __import__("collections").Counter()
        cur = MagicMock()
        if falhar_fila:
            cur.execute.side_effect = RuntimeError("mysql")
        cur.fetchall.return_value = list(linhas_fila)
        c._cursor = MagicMock(return_value=cur)
        return c

    def _estado(self, mdb=(COD,), mysql=(COD,)):
        return {"mdb": {"A": {k: {} for k in mdb}}, "mysql": {"A": {k: {} for k in mysql}}}

    def test_pede_com_exclusoes_da_fila(self):
        c = self._consumidor([_ev(223, "D"), _ev(224, "I")])
        c._pedir_os_alvo(self._estado(), 1015, 2026, [], [{"t": "A", "k": COD, "a": "mysql_para_mdb"}])
        c.regras.pedir_os_alvo.assert_called_once_with(1015, 2026, [COD], apagaveis=[])
        assert c._stats["os_alvo_pedidas"] == 1

    def test_nada_a_fazer_nao_pede(self):
        c = self._consumidor()
        c._pedir_os_alvo(self._estado(), 1015, 2026, [], [{"t": "A", "k": COD, "a": "nada"}])
        c.regras.pedir_os_alvo.assert_not_called()

    def test_falha_na_fila_usa_o_lote(self):
        c = self._consumidor(falhar_fila=True)
        c._pedir_os_alvo(
            self._estado(mdb=()), 1015, 2026, [_ev(9, "D")],
            [{"t": "A", "k": COD, "a": "excluir_mysql"}],
        )
        c.regras.pedir_os_alvo.assert_called_once_with(1015, 2026, [COD], apagaveis=[COD])

    def test_erro_nao_propaga(self):
        c = self._consumidor()
        c.regras.pedir_os_alvo.side_effect = RuntimeError("x")
        c._pedir_os_alvo(self._estado(), 1015, 2026, [], [{"t": "A", "k": COD, "a": "inserir_mysql"}])
        assert c._stats["os_alvo_falhas"] == 1

    def test_regras_antigas_sem_metodo(self):
        c = self._consumidor()
        c.regras = object()
        c._pedir_os_alvo(self._estado(), 1015, 2026, [], [{"t": "A", "a": "inserir_mysql"}])
