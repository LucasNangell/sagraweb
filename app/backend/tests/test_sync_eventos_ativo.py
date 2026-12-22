"""E5 do plano de sync orientado a eventos: consumidor em modo ativo.

O consumidor grava Protocolos/Detalhes (MDB -> MySQL) com as mesmas regras da
reconciliação estável e acorda o ciclo principal para os andamentos.
"""
from __future__ import annotations

import re
import sys
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_andamentos_service as svc  # noqa: E402
import sync_eventos_consumidor as ce  # noqa: E402

GRAVA_DADOS = re.compile(
    r"^(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+`?(tabandamento|tabprotocolos|tabdetalhesservico)\b",
    re.IGNORECASE,
)


class Cursor:
    def __init__(self, banco):
        self.banco = banco
        self._linhas = []
        self.lastrowid = None

    def execute(self, sql, params=None):
        texto = " ".join(str(sql).split())
        self.banco.sql.append((texto, params))
        self._linhas = list(self.banco.responder(texto, params) or [])
        if texto.upper().startswith("INSERT"):
            self.banco.proximo_id += 1
            self.lastrowid = self.banco.proximo_id

    def fetchone(self):
        return self._linhas[0] if self._linhas else None

    def fetchall(self):
        return list(self._linhas)

    def close(self):
        pass


class Banco:
    def __init__(self, vivo=None):
        self.sql = []
        self.vivo = vivo  # linha devolvida pelo SELECT ... FOR UPDATE
        self.proximo_id = 100
        self.commits = 0
        self.rollbacks = 0

    def responder(self, sql, params):
        if "FOR UPDATE" in sql:
            return [self.vivo] if self.vivo is not None else []
        return []

    def cursor(self, buffered=False, dictionary=False):
        return Cursor(self)

    def start_transaction(self):
        self.sql.append(("START TRANSACTION", None))

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass

    def comandos(self, prefixo):
        return [(s, p) for s, p in self.sql if s.upper().startswith(prefixo.upper())]

    def gravacoes_de_dados(self):
        return [(s, p) for s, p in self.sql if GRAVA_DADOS.search(s)]


def _regras(politicas=None):
    regras = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    regras._svc_log = MagicMock()
    regras.logger = MagicMock()
    regras.config = MagicMock(dias_monitoramento=15)
    regras._acordar_ciclo = threading.Event()
    regras._load_related_policies = MagicMock(return_value=politicas if politicas is not None else {})
    return regras


def _consumidor(banco, politicas=None, modo="ativo"):
    allow = {
        spec["table"]: svc.ResilientSynchronizer._effective_related_allowlist(spec)
        for spec in svc._RELATED_TABLE_SPECS
    }
    cons = ce.ConsumidorEventos(
        _regras(politicas), lambda: banco, lambda b: MagicMock(), MagicMock(),
        modo=modo, allowlists=allow, decisao_antiga=svc.decide_related_column,
        portao=svc.StableRelatedMismatchGate(3), specs_relacionadas=svc._RELATED_TABLE_SPECS,
    )
    return cons


def _det(**valores):
    base = {"NroProtocoloLinkDet": 6312, "AnoProtocoloLinkDet": 2026, "Titulo": "Cartão",
            "Cores": "Policromia", "CalcCor1": "Policromia", "Observ": None}
    base.update(valores)
    return base


def _estado(d_mdb=None, d_mysql=None, base_det=None, a_mdb=None, a_mysql=None, **kw):
    colunas = list((d_mdb or _det()).keys())
    return {
        "mdb": {"A": a_mdb or {}, "P": None, "D": d_mdb},
        "mysql": {"A": a_mysql or {}, "P": None, "D": d_mysql},
        "base_A": {},
        "base_rel": {"tabDetalhesServico": base_det} if base_det is not None else {},
        "tombstones": set(),
        "os_excluida": kw.get("os_excluida", False),
        "web_recente": kw.get("web_recente", False),
        "colunas_mdb": {"P": [], "D": colunas},
    }


def _evento(i=53):
    return {"id": i, "tabela": "tabProtocolos", "operacao": "O", "chave": "6312/2026",
            "banco": "Papelaria", "recebido_em": datetime.now(), "tentativas": 0}


def _rodar(cons, estado, vezes):
    cons.ler_os = MagicMock(return_value=estado)
    for _ in range(vezes):
        cons.processar_os((6312, 2026), [_evento()])


BASE = {"Titulo": "Cartão", "Cores": "Policromia", "CalcCor1": "Policromia", "Observ": ""}


class TestModoAtivo:
    def test_ativo_com_regras_fica_ativo(self):
        cons = _consumidor(Banco())
        assert cons.modo == "ativo" and cons.ativo
        assert cons.verificar_apos == 60.0

    def test_evento_so_e_lido_depois_do_cache_do_access(self):
        # O Jet mostra a gravação de outro processo ~5s depois: evento mais novo fica na fila.
        banco = Banco()
        cons = _consumidor(banco)
        assert cons.atraso_leitura_s == 6.0
        cons.buscar_pendentes()
        sql, params = [(s, p) for s, p in banco.sql if "FROM sync_eventos" in s][-1]
        assert "recebido_em <= NOW(6) - INTERVAL %s MICROSECOND" in sql
        assert params == (6_000_000, cons.lote)

    def test_sem_portao_volta_para_sombra(self):
        cons = ce.ConsumidorEventos(_regras(), MagicMock(), MagicMock(), MagicMock(), modo="ativo")
        assert cons.modo == "sombra" and not cons.ativo


class TestDetalhesMdbParaMysql:
    """O caso real da OS 6312/2026: Cores e CalcCor1 trocados no client da Papelaria."""

    def _estado_mudanca(self):
        mdb = _det(Cores="Preto", CalcCor1="Preto")
        mysql = _det()
        return _estado(d_mdb=mdb, d_mysql=mysql, base_det=dict(BASE)), mysql

    def test_espera_as_confirmacoes_antes_de_gravar(self):
        estado, mysql = self._estado_mudanca()
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, estado, 2)
        assert not banco.gravacoes_de_dados()
        adiar = [p for s, p in banco.comandos("UPDATE sync_eventos") if "MICROSECOND" in s]
        assert len(adiar) == 2 and adiar[0][0] == 1_000_000  # 1 s entre as leituras
        assert not banco.comandos("INSERT INTO sync_sombra")  # só na decisão final

    def test_grava_na_terceira_leitura_com_baseline_e_marca_processado(self):
        estado, mysql = self._estado_mudanca()
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, estado, 3)
        dados = banco.gravacoes_de_dados()
        assert len(dados) == 1
        sql, params = dados[0]
        assert sql.startswith("UPDATE `tabDetalhesServico` SET `Cores` = %s, `CalcCor1` = %s")
        assert params == ["Preto", "Preto", 6312, 2026]
        base = banco.comandos("INSERT INTO sync_related_baseline")
        assert len(base) == 1 and '"Cores":"Preto"' in base[0][1][3]
        assert ("START TRANSACTION", None) in banco.sql and banco.commits == 1
        marcar = [s for s, _ in banco.comandos("UPDATE sync_eventos") if "processado_em" in s]
        assert marcar and "status = 'processado'" in marcar[-1]
        assert len(banco.comandos("INSERT INTO sync_sombra")) == 1
        # não é anotado como gravação do ciclo antigo (cobertura)
        assert getattr(cons.regras, "_escritas_sync", None) is None

    def test_valor_mudou_no_meio_recomeca_a_contagem(self):
        estado, mysql = self._estado_mudanca()
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, estado, 2)
        estado["mdb"]["D"]["Cores"] = "Preto e Branco"  # usuário ainda editando
        _rodar(cons, estado, 2)
        assert not banco.gravacoes_de_dados()
        _rodar(cons, estado, 1)
        assert len(banco.gravacoes_de_dados()) == 1

    def test_mysql_mudou_durante_a_confirmacao_nao_sobrescreve(self):
        estado, mysql = self._estado_mudanca()
        banco = Banco(vivo=_det(Cores="Editado na web", CalcCor1="Policromia"))
        cons = _consumidor(banco)
        _rodar(cons, estado, 3)
        assert not banco.gravacoes_de_dados()
        assert banco.rollbacks == 0 and banco.commits == 1  # transação só com o SELECT
        ultimo = banco.comandos("UPDATE sync_eventos")[-1][0]
        assert "MICROSECOND" in ultimo  # continua pendente para nova leitura

    def test_linha_ausente_no_mysql_e_inserida(self):
        mdb = _det()
        banco = Banco(vivo=None)
        cons = _consumidor(banco)
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=None), 3)
        dados = banco.gravacoes_de_dados()
        assert len(dados) == 1 and dados[0][0].startswith("INSERT INTO `tabDetalhesServico`")


class TestRegrasDoSyncAtual:
    def test_edicao_recente_da_web_adia_e_nao_grava(self):
        mdb = _det(Titulo="Titulo do Access")
        mysql = _det(Titulo="Titulo da web")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=mysql, base_det=dict(BASE), web_recente=True), 3)
        assert not banco.gravacoes_de_dados()
        adiar = [p for s, p in banco.comandos("UPDATE sync_eventos") if "MICROSECOND" in s]
        assert adiar[-1][0] == 30_000_000

    def test_null_guard_nao_apaga_valor_do_mysql(self):
        mdb = _det(CalcCor1=None)
        mysql = _det(CalcCor1="Policromia")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        # sem baseline convergente: MDB vazio nunca apaga o MySQL
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=mysql, base_det={"CalcCor1": "Outro"}), 3)
        assert not banco.gravacoes_de_dados()
        cons.regras._svc_log.warning.assert_called()

    def test_null_com_baseline_convergente_grava_null(self):
        mdb = _det(Observ=None)
        mysql = _det(Observ="antiga")
        base = dict(BASE, Observ="antiga")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=mysql, base_det=base), 3)
        dados = banco.gravacoes_de_dados()
        assert len(dados) == 1 and dados[0][1] == [None, 6312, 2026]

    def test_coluna_fora_da_allowlist_e_coluna_so_da_web_ignoradas(self):
        mdb = _det(email_pt_data="2026-11-30", ColunaQualquer="x")
        mysql = _det(email_pt_data=None, ColunaQualquer="y")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=mysql, base_det=dict(BASE)), 3)
        assert not banco.gravacoes_de_dados()

    def test_politica_desligada_nao_grava(self):
        estado = _estado(d_mdb=_det(Cores="Preto"), d_mysql=_det(), base_det=dict(BASE))
        banco = Banco(vivo=_det())
        cons = _consumidor(banco, politicas={"tabDetalhesServico": {"enabled": False}})
        _rodar(cons, estado, 3)
        assert not banco.gravacoes_de_dados()

    def test_politica_indisponivel_reagenda_sem_gravar(self):
        estado = _estado(d_mdb=_det(Cores="Preto"), d_mysql=_det(), base_det=dict(BASE))
        banco = Banco(vivo=_det())
        cons = _consumidor(banco)
        cons.regras._load_related_policies = MagicMock(return_value=None)
        _rodar(cons, estado, 1)
        assert not banco.gravacoes_de_dados()
        upd = banco.comandos("UPDATE sync_eventos")
        assert upd and "tentativas" in upd[-1][0]

    def test_os_excluida_nao_grava(self):
        estado = _estado(d_mdb=_det(Cores="Preto"), d_mysql=_det(), base_det=dict(BASE),
                         os_excluida=True)
        banco = Banco(vivo=_det())
        cons = _consumidor(banco)
        _rodar(cons, estado, 3)
        assert not banco.gravacoes_de_dados()

    def test_mysql_para_mdb_nao_e_gravado(self):
        """Protocolos/Detalhes seguem só MDB -> MySQL (política uni); o MDB é do dual-write."""
        mdb = _det()
        mysql = _det(Titulo="Novo pela web")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        mdb_conn = MagicMock()
        cons._abrir_mdb = lambda b: mdb_conn
        # baseline = MDB: pela regra atual (sem web recente) o MDB vence
        _rodar(cons, _estado(d_mdb=mdb, d_mysql=mysql, base_det=dict(BASE)), 3)
        mdb_conn.cursor.assert_not_called()
        dados = banco.gravacoes_de_dados()
        assert len(dados) == 1 and dados[0][1][0] == "Cartão"  # mesma decisão do ciclo antigo

    def test_adiado_demais_encerra_e_deixa_para_a_reconciliacao(self):
        mdb = _det(Titulo="a")
        mysql = _det(Titulo="b")
        banco = Banco(vivo=dict(mysql))
        cons = _consumidor(banco)
        cons.ler_os = MagicMock(return_value=_estado(
            d_mdb=mdb, d_mysql=mysql, base_det=dict(BASE), web_recente=True))
        ev = _evento()
        ev["recebido_em"] = datetime.now() - timedelta(hours=1)
        cons.processar_os((6312, 2026), [ev])
        assert "status = 'processado'" in banco.comandos("UPDATE sync_eventos")[-1][0]


class TestAndamentos:
    def test_andamento_acorda_o_ciclo_e_o_consumidor_nao_grava(self):
        rec = {"CodStatus": "063122026-09", "NroProtocoloLink": 6312, "AnoProtocoloLink": 2026,
               "SituacaoLink": "Em produção", "SetorLink": "SEFOC",
               "Data": datetime.now().replace(microsecond=0), "UltimoStatus": 1,
               "Observaçao": "10h00", "Ponto": "1"}
        banco = Banco()
        cons = _consumidor(banco)
        _rodar(cons, _estado(a_mdb={"063122026-09": rec}), 1)
        assert cons.regras._acordar_ciclo.is_set()
        assert not banco.gravacoes_de_dados()
        assert "status = 'processado'" in banco.comandos("UPDATE sync_eventos")[-1][0]

    def test_sem_mudanca_marca_ignorado(self):
        banco = Banco()
        cons = _consumidor(banco)
        _rodar(cons, _estado(d_mdb=_det(), d_mysql=_det(), base_det=dict(BASE)), 1)
        assert not cons.regras._acordar_ciclo.is_set()
        assert "status = 'ignorado'" in banco.comandos("UPDATE sync_eventos")[-1][0]


class TestSombraContinuaSemGravar:
    def test_sombra_nunca_grava_dados(self):
        estado = _estado(d_mdb=_det(Cores="Preto"), d_mysql=_det(), base_det=dict(BASE))
        banco = Banco(vivo=_det())
        cons = _consumidor(banco, modo="sombra")
        _rodar(cons, estado, 3)
        assert not banco.gravacoes_de_dados()
        assert all("status = 'sombra'" in s for s, _ in banco.comandos("UPDATE sync_eventos"))


class TestCicloAcordado:
    def _sync(self):
        sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        sync._acordar_ciclo = threading.Event()
        return sync

    def test_respeita_intervalo_minimo(self):
        sync = self._sync()
        sync._acordar_ciclo.set()
        assert not sync._ciclo_acordado(time.time())
        assert sync._acordar_ciclo.is_set()
        assert sync._ciclo_acordado(time.time() - svc.SYNC_EVENTOS_CICLO_MIN_S - 0.1)
        assert not sync._acordar_ciclo.is_set()

    def test_sem_evento_nao_acorda(self):
        sync = self._sync()
        assert not sync._ciclo_acordado(time.time() - 60)
        legado = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        assert not legado._ciclo_acordado(time.time() - 60)


class TestRegraUnica:
    def test_reconciliacao_e_consumidor_decidem_igual(self):
        regras = _regras()
        mdb = _det(Cores="Preto", CalcCor1="Preto", Observ=None)
        mysql = _det(Observ="x")
        plano = regras._related_patch_for_record(
            "tabDetalhesServico", (6312, 2026), mdb, mysql,
            ["Titulo", "Cores", "CalcCor1", "Observ"], dict(BASE, Observ="x"), False,
        )
        assert plano["patch"] == {"Cores": "Preto", "CalcCor1": "Preto", "Observ": None}
        assert plano["baseline"]["Observ"] == "" and plano["baseline"]["Cores"] == "Preto"
        assert plano["desired_hash"] != plano["current_hash"]
