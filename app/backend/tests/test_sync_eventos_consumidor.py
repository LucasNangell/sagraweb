"""E3 do plano de sync orientado a eventos: consumidor de sync_eventos em modo sombra."""
from __future__ import annotations

import collections
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import sync_andamentos_service as svc  # noqa: E402
import sync_eventos_consumidor as ce  # noqa: E402

TABELAS_DE_DADOS = re.compile(
    r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+`?(tabandamento|tabprotocolos|tabdetalhesservico)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Banco falso
# ---------------------------------------------------------------------------

class CursorFalso:
    def __init__(self, banco):
        self.banco = banco
        self._linhas = []
        self.lastrowid = None
        self.description = None

    def execute(self, sql, params=None):
        texto = " ".join(str(sql).split())
        self.banco.sql.append((texto, params))
        if self.banco.falhar_em and self.banco.falhar_em in texto:
            raise RuntimeError("falha simulada")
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


class BancoFalso:
    def __init__(self, responder=None):
        self.sql = []
        self.responder = responder or (lambda sql, params: [])
        self.falhar_em = None
        self.proximo_id = 100

    def cursor(self, buffered=False, dictionary=False):
        return CursorFalso(self)

    def close(self):
        pass

    def comandos(self, prefixo):
        return [(s, p) for s, p in self.sql if s.upper().startswith(prefixo.upper())]


def _regras():
    regras = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    regras._svc_log = MagicMock()
    regras.config = MagicMock(dias_monitoramento=15)
    return regras


def _consumidor(banco=None, **kw):
    banco = banco or BancoFalso()
    allow = {
        spec["table"]: svc.ResilientSynchronizer._effective_related_allowlist(spec)
        for spec in svc._RELATED_TABLE_SPECS
    }
    cons = ce.ConsumidorEventos(
        _regras(), lambda: banco, lambda b: MagicMock(), MagicMock(),
        modo="sombra", allowlists=allow, decisao_antiga=svc.decide_related_column, **kw,
    )
    return cons, banco


def _andamento(cod, nro=1438, ano=2026, situacao="Em produção", setor="SEFOC", data=None, obs="10h00\r\nok"):
    return {
        "CodStatus": cod, "NroProtocoloLink": nro, "AnoProtocoloLink": ano,
        "SituacaoLink": situacao, "SetorLink": setor,
        "Data": data or datetime.now().replace(microsecond=0), "UltimoStatus": 0,
        "Observaçao": obs, "Ponto": "123",
    }


def _estado(a_mdb=None, a_mysql=None, base_a=None, p_mdb=None, p_mysql=None, base_rel=None, **kw):
    estado = {
        "mdb": {"A": a_mdb or {}, "P": p_mdb, "D": None},
        "mysql": {"A": a_mysql or {}, "P": p_mysql, "D": None},
        "base_A": base_a or {},
        "base_rel": base_rel or {},
        "tombstones": kw.get("tombstones", set()),
        "os_excluida": kw.get("os_excluida", False),
        "web_recente": kw.get("web_recente", False),
        "colunas_mdb": {"P": list((p_mdb or {}).keys()), "D": []},
    }
    return estado


# ---------------------------------------------------------------------------
# Funções puras
# ---------------------------------------------------------------------------

class TestChaves:
    @pytest.mark.parametrize(
        "tabela,chave,esperado",
        [
            ("tabAndamento", "014382026-03", (1438, 2026)),
            ("tabAndamento", "061732026-04", (6173, 2026)),
            ("tabProtocolos", "1438/2026", (1438, 2026)),
            ("tabDetalhesServico", " 75/2025 ", (75, 2025)),
            ("tabAndamento", "1438/2026", (1438, 2026)),
            ("tabProtocolos", "014382026-03", None),
            ("tabAndamento", "lixo", None),
            ("tabAndamento", "", None),
        ],
    )
    def test_os_da_chave(self, tabela, chave, esperado):
        assert ce.os_da_chave(tabela, chave) == esperado

    def test_banco_pelo_numero(self):
        assert ce.banco_do_nro(4999) == "OS_Atual"
        assert ce.banco_do_nro(5000) == "Papelaria"


class TestDecisaoAndamento:
    @pytest.mark.parametrize(
        "mdb,mysql,base,kw,acao,motivo",
        [
            (None, None, None, {}, "nada", "inexistente"),
            ("h1", "h1", None, {}, "nada", "igual"),
            ("h2", "h1", "h1", {}, "mdb_para_mysql", "so_mdb"),
            ("h1", "h2", "h1", {}, "mysql_para_mdb", "so_mysql"),
            ("h2", "h3", "h1", {}, "conflito", "mdb_vence"),
            ("h2", "h1", None, {}, "mdb_para_mysql", "sem_baseline"),
            ("h1", None, None, {}, "inserir_mysql", "novo_no_mdb"),
            ("h1", None, "h1", {}, "excluir_mdb", "excluido_no_mysql"),
            ("h1", None, None, {"tombstone": True}, "excluir_mdb", "tombstone"),
            (None, "h1", None, {}, "inserir_mdb", "novo_no_mysql"),
            (None, "h1", "h1", {}, "excluir_mysql", "excluido_no_mdb"),
            (None, "h1", None, {"evento_d": True}, "excluir_mysql", "evento_d"),
            (None, "h1", None, {"tombstone": True}, "excluir_mysql", "tombstone"),
            ("h2", "h1", "h1", {"os_excluida": True}, "bloqueado", "os_excluida"),
            ("h1", "h1", "h0", {"os_excluida": True}, "nada", "igual"),
        ],
    )
    def test_tres_vias(self, mdb, mysql, base, kw, acao, motivo):
        resultado = ce.decidir_andamento(mdb, mysql, base, **kw)
        assert resultado[:2] == (acao, motivo)

    def test_esperado_de_exclusao_e_ausente(self):
        assert ce.decidir_andamento(None, "h1", "h1")[2] == ce.AUSENTE
        assert ce.decidir_andamento("h1", None, "h1")[2] == ce.AUSENTE

    def test_esperado_segue_o_vencedor(self):
        assert ce.decidir_andamento("m", "y", "b")[2] == "m"  # conflito: MDB vence
        assert ce.decidir_andamento("b", "y", "b")[2] == "y"  # só a web mudou: web vence


class TestDecisaoCampo:
    @pytest.mark.parametrize(
        "mdb,mysql,base,acao,motivo",
        [
            ("a", "a", None, "nada", "igual"),
            ("a", "", None, "mdb_para_mysql", "sem_baseline"),
            ("", "a", None, "nulo_protegido", "sem_baseline"),
            ("a", "b", None, "conflito", "sem_baseline"),
            ("a", "b", "a", "mysql_para_mdb", "so_mysql"),
            ("b", "a", "a", "mdb_para_mysql", "so_mdb"),
            ("", "a", "a", "mdb_para_mysql", "nulo_confirmar"),
            ("b", "c", "a", "conflito", "mdb_vence"),
        ],
    )
    def test_tres_vias(self, mdb, mysql, base, acao, motivo):
        assert ce.decidir_campo(mdb, mysql, base)[:2] == (acao, motivo)

    def test_edicao_so_da_web_nao_e_desfeita(self):
        # Hoje a reconciliação (MDB -> MySQL) gravaria o valor do MDB por cima da web.
        assert svc.decide_related_column("a", "b", "a", recent_web=False) == svc.RELATED_ACTION_WRITE
        assert ce.decidir_campo("a", "b", "a")[0] == "mysql_para_mdb"


class TestVerificacao:
    DEC = [
        {"t": "A", "k": "1", "a": "mdb_para_mysql", "e": "h2"},
        {"t": "A", "k": "2", "a": "nada", "e": "h1"},
        {"t": "P", "k": "1/2026", "c": "Titulo", "a": "nulo_protegido", "e": None},
    ]

    def test_igual(self):
        atual = {("A:1", ""): "h2"}
        assert ce.classificar_verificacao(self.DEC, atual, dict(atual), houve_evento_depois=False)[0] == "igual"

    def test_diferente_sem_evento_novo(self):
        atual = {("A:1", ""): "h9"}
        res, cont, dif = ce.classificar_verificacao(self.DEC, atual, dict(atual), houve_evento_depois=False)
        assert res == "diferente" and cont == {"diferente": 1} and dif[0]["k"] == "1"

    def test_substituido_com_evento_novo(self):
        atual = {("A:1", ""): "h9"}
        assert ce.classificar_verificacao(self.DEC, atual, dict(atual), houve_evento_depois=True)[0] == "substituido"

    def test_nao_convergiu(self):
        res = ce.classificar_verificacao(
            self.DEC, {("A:1", ""): "h2"}, {("A:1", ""): "h1"}, houve_evento_depois=False
        )
        assert res[0] == "nao_convergiu"

    def test_exclusao_confirmada(self):
        dec = [{"t": "A", "k": "9", "a": "excluir_mysql", "e": ce.AUSENTE}]
        assert ce.classificar_verificacao(dec, {}, {}, houve_evento_depois=False)[0] == "igual"

    def test_sem_acao(self):
        assert ce.classificar_verificacao(self.DEC[1:], {}, {}, houve_evento_depois=False)[0] == "sem_acao"


class TestConcordancia:
    def test_mesma_decisao(self):
        assert ce.concordancia("upd_m2y", ["mdb_para_mysql"]) == 1
        assert ce.concordancia("upd_m2y", ["conflito"]) == 1
        assert ce.concordancia("ins_m2y", ["inserir_mysql"]) == 1
        assert ce.concordancia("rel_upd", ["mdb_para_mysql", "conflito"]) == 1

    def test_decisao_diferente(self):
        assert ce.concordancia("upd_m2y", ["mysql_para_mdb"]) == 0
        assert ce.concordancia("rel_upd", ["mdb_para_mysql", "mysql_para_mdb"]) == 0

    def test_sem_decisao(self):
        assert ce.concordancia("upd_m2y", []) is None
        assert ce.concordancia("acao_desconhecida", ["nada"]) is None


class TestModo:
    @pytest.mark.parametrize(
        "valor,esperado",
        [(None, "desligado"), ("", "desligado"), ("SOMBRA", "sombra"), ("ativo", "ativo"), ("x", "desligado")],
    )
    def test_modo(self, monkeypatch, valor, esperado):
        if valor is None:
            monkeypatch.delenv("SYNC_EVENTOS_MODO", raising=False)
        else:
            monkeypatch.setenv("SYNC_EVENTOS_MODO", valor)
        assert ce.modo_configurado() == esperado

    def test_ativo_roda_como_sombra(self):
        cons = ce.ConsumidorEventos(_regras(), MagicMock(), MagicMock(), MagicMock(), modo="ativo")
        assert cons.modo == "sombra"


# ---------------------------------------------------------------------------
# Decisão sobre o estado lido
# ---------------------------------------------------------------------------

class TestDecidirEstado:
    def test_andamento_novo_no_mdb_e_campo_editado_na_web(self):
        cons, _ = _consumidor()
        novo = _andamento("014382026-04")
        igual = _andamento("014382026-03", situacao="Recebido")
        h_igual = cons.regras._payload_hash(igual)
        estado = _estado(
            a_mdb={"014382026-03": igual, "014382026-04": novo},
            a_mysql={"014382026-03": dict(igual)},
            base_a={"014382026-03": h_igual},
            p_mdb={"NroProtocolo": 1438, "AnoProtocolo": 2026, "Titulo": "Antigo"},
            p_mysql={"NroProtocolo": 1438, "AnoProtocolo": 2026, "Titulo": "Novo pela web"},
            base_rel={"tabProtocolos": {"Titulo": "Antigo"}},
        )
        cons.allowlists = {"tabProtocolos": {"Titulo"}, "tabDetalhesServico": set()}
        decisoes, conflitos = cons.decidir_estado(estado, 1438, 2026, [])
        por_chave = {(d["t"], d["k"], d.get("c")): d for d in decisoes}
        assert por_chave[("A", "014382026-03", None)]["a"] == "nada"
        assert por_chave[("A", "014382026-04", None)]["a"] == "inserir_mysql"
        titulo = por_chave[("P", "1438/2026", "Titulo")]
        assert titulo["a"] == "mysql_para_mdb"
        assert titulo["o"] == svc.RELATED_ACTION_WRITE  # o ciclo antigo desfaria a edição
        assert conflitos == []

    def test_conflito_vai_para_a_lista(self):
        cons, _ = _consumidor()
        base = _andamento("014382026-03", situacao="Recebido")
        mdb = _andamento("014382026-03", situacao="Em produção")
        web = _andamento("014382026-03", situacao="Expedido")
        estado = _estado(
            a_mdb={"014382026-03": mdb}, a_mysql={"014382026-03": web},
            base_a={"014382026-03": cons.regras._payload_hash(base)},
        )
        decisoes, conflitos = cons.decidir_estado(estado, 1438, 2026, [])
        assert decisoes[0]["a"] == "conflito"
        assert decisoes[0]["e"] == cons.regras._payload_hash(mdb)
        assert conflitos[0]["tabela"] == "tabAndamento" and conflitos[0]["regra"] == "mdb_vence"

    def test_evento_d_do_cliente(self):
        cons, _ = _consumidor()
        rec = _andamento("014382026-05")
        estado = _estado(a_mysql={"014382026-05": rec})
        eventos = [{"id": 1, "tabela": "tabAndamento", "operacao": "D", "chave": "014382026-05"}]
        decisoes, _ = cons.decidir_estado(estado, 1438, 2026, eventos)
        assert decisoes[0]["a"] == "excluir_mysql" and decisoes[0]["m"] == "evento_d"

    def test_andamento_antigo_marcado_fora_da_janela(self):
        cons, _ = _consumidor()
        antigo = _andamento("014382026-01", data=datetime.now() - timedelta(days=40))
        estado = _estado(a_mdb={"014382026-01": antigo})
        decisoes, _ = cons.decidir_estado(estado, 1438, 2026, [])
        assert decisoes[0]["a"] == "inserir_mysql" and decisoes[0]["fj"] == 1


# ---------------------------------------------------------------------------
# Fluxo com banco falso: só tabelas de controle são gravadas
# ---------------------------------------------------------------------------

class TestProcessarOs:
    def _cons_com_estado(self, estado):
        cons, banco = _consumidor()
        cons.ler_os = MagicMock(return_value=estado)
        return cons, banco

    def test_registra_sombra_e_marca_eventos_sem_tocar_nos_dados(self):
        cons, _ = _consumidor()
        novo = _andamento("014382026-04")
        cons2, banco = self._cons_com_estado(_estado(a_mdb={"014382026-04": novo}))
        eventos = [
            {"id": 7, "tabela": "tabAndamento", "operacao": "I", "chave": "014382026-04", "banco": "OS_Atual"},
            {"id": 8, "tabela": "tabProtocolos", "operacao": "O", "chave": "1438/2026", "banco": "OS_Atual"},
        ]
        cons2.processar_os((1438, 2026), eventos)

        assert not [s for s, _ in banco.sql if TABELAS_DE_DADOS.search(s)]
        sombra = banco.comandos("INSERT INTO sync_sombra")
        assert len(sombra) == 1
        params = sombra[0][1]
        assert params[:3] == ("OS_Atual", 1438, 2026)
        assert params[3] == "7,8" and params[4] == 8
        decisoes = json.loads(params[8])
        assert [d["a"] for d in decisoes] == ["inserir_mysql"]
        assert params[-1] == "pendente"
        marcar = banco.comandos("UPDATE sync_eventos")
        assert len(marcar) == 1 and "status = 'sombra'" in marcar[0][0]
        assert marcar[0][1] == [1438, 2026, None, 7, 8]

    def test_nada_a_fazer_fica_sem_acao(self):
        rec = _andamento("014382026-03")
        cons, banco = self._cons_com_estado(_estado(a_mdb={"x": rec}, a_mysql={"x": dict(rec)}))
        cons.processar_os((1438, 2026), [{"id": 3, "tabela": "tabAndamento", "operacao": "U", "chave": "x"}])
        params = banco.comandos("INSERT INTO sync_sombra")[0][1]
        assert params[6] == 0 and params[-1] == "sem_acao"

    def test_papelaria_pelo_numero(self):
        cons, banco = self._cons_com_estado(_estado())
        cons.processar_os((6173, 2026), [{"id": 1, "tabela": "tabProtocolos", "operacao": "O", "chave": "6173/2026", "banco": "OS_Atual"}])
        cons.ler_os.assert_called_once_with(6173, 2026, "Papelaria")

    def test_chave_sem_os(self):
        cons, banco = _consumidor()
        cons.processar_os(None, [{"id": 5}])
        marcar = banco.comandos("UPDATE sync_eventos")
        assert marcar[0][1] == [None, None, "chave sem OS", 5]
        assert not banco.comandos("INSERT INTO sync_sombra")

    def test_erro_de_leitura_reagenda_com_espera_crescente(self):
        cons, banco = _consumidor()
        cons.ler_os = MagicMock(side_effect=RuntimeError("[HY001] -1812 arquivo travado"))
        cons.processar_os((1438, 2026), [
            {"id": 1, "tentativas": 0}, {"id": 2, "tentativas": 1}, {"id": 3, "tentativas": 7},
        ])
        upd = banco.comandos("UPDATE sync_eventos")
        assert [p[0] for _, p in upd] == [1, 2, 8]          # tentativas
        assert [p[1] for _, p in upd] == ["pendente", "pendente", "erro"]
        assert [p[3] for _, p in upd] == [5, 30, 600]       # espera (s)
        assert not banco.comandos("INSERT INTO sync_sombra")
        assert cons._stats["erros"] == 1

    def test_sem_gravar_nao_escreve_nada(self, capsys):
        cons, banco = _consumidor(gravar=False)
        cons.ler_os = MagicMock(return_value=_estado(a_mdb={"014382026-04": _andamento("014382026-04")}))
        cons.processar_os((1438, 2026), [{"id": 7}])
        assert not [s for s, _ in banco.sql if s.upper().startswith(("INSERT", "UPDATE", "DELETE"))]
        assert "inserir_mysql" in capsys.readouterr().out

    def test_conflito_gravado(self):
        cons, _ = _consumidor()
        base = _andamento("c", situacao="A")
        estado = _estado(
            a_mdb={"c": _andamento("c", situacao="B")}, a_mysql={"c": _andamento("c", situacao="C")},
            base_a={"c": cons.regras._payload_hash(base)},
        )
        cons2, banco = self._cons_com_estado(estado)
        cons2.processar_os((1438, 2026), [{"id": 9}])
        conf = banco.comandos("INSERT INTO sync_conflitos")
        assert len(conf) == 1
        assert conf[0][1][0] == "sombra" and conf[0][1][4] == "tabAndamento"


class TestAgrupar:
    def test_agrupa_por_os_na_ordem_do_primeiro_evento(self):
        cons, _ = _consumidor()
        cons._os_do_codstatus = MagicMock(return_value=None)
        eventos = [
            {"id": 1, "tabela": "tabProtocolos", "operacao": "O", "chave": "20/2026"},
            {"id": 2, "tabela": "tabAndamento", "operacao": "U", "chave": "000102026-01"},
            {"id": 3, "tabela": "tabAndamento", "operacao": "I", "chave": "000202026-02"},
            {"id": 4, "tabela": "x", "operacao": "U", "chave": "?"},
        ]
        grupos = cons.agrupar(eventos)
        assert [(g[0], [e["id"] for e in g[1]]) for g in grupos] == [
            ((20, 2026), [1, 3]), ((10, 2026), [2]), (None, [4]),
        ]

    def test_os_real_do_andamento_vem_do_mysql(self):
        banco = BancoFalso(lambda sql, p: [(777, 2025)] if "FROM tabandamento WHERE CodStatus" in sql else [])
        cons, _ = _consumidor(banco)
        assert cons._os_do_evento({"tabela": "tabAndamento", "operacao": "U", "chave": "000102026-01"}) == (777, 2025)


class TestVerificarVencidas:
    def test_atualiza_resultado(self):
        dec = [{"t": "A", "k": "c", "a": "inserir_mysql", "e": None}]
        rec = _andamento("c")
        cons, _ = _consumidor()
        dec[0]["e"] = cons.regras._payload_hash(rec)

        def responder(sql, params):
            if sql.startswith("SELECT id, banco, nro, ano, evento_max_id"):
                return [{"id": 50, "banco": "OS_Atual", "nro": 1438, "ano": 2026,
                         "evento_max_id": 8, "decisoes": json.dumps(dec)}]
            if sql.startswith("SELECT COUNT(*) FROM sync_eventos WHERE nro"):
                return [(0,)]
            return []

        banco = BancoFalso(responder)
        cons, _ = _consumidor(banco)
        cons.ler_os = MagicMock(return_value=_estado(a_mdb={"c": rec}, a_mysql={"c": dict(rec)}))
        assert cons.verificar_vencidas() == 1
        upd = banco.comandos("UPDATE sync_sombra")
        assert upd[0][1][0] == "igual" and upd[0][1][2] == 50

    def test_decisao_superada_nao_rele_a_os(self):
        def responder(sql, params):
            if sql.startswith("SELECT id, banco, nro, ano, evento_max_id"):
                return [{"id": 50, "banco": "OS_Atual", "nro": 1438, "ano": 2026,
                         "evento_max_id": 8, "decisoes": "[]"}]
            if sql.startswith("SELECT COUNT(*) FROM sync_sombra WHERE nro"):
                return [(1,)]
            return []

        banco = BancoFalso(responder)
        cons, _ = _consumidor(banco)
        cons.ler_os = MagicMock()
        cons.verificar_vencidas()
        cons.ler_os.assert_not_called()
        assert banco.comandos("UPDATE sync_sombra")[0][1][0] == "substituido"


class TestCobertura:
    def test_gravacao_antiga_com_evento_e_mesma_decisao(self):
        quando = datetime.now() - timedelta(seconds=120)
        dec = [{"t": "A", "k": "014382026-04", "a": "inserir_mysql", "e": "h"}]

        def responder(sql, params):
            if sql.startswith("SELECT id FROM sync_eventos"):
                return [{"id": 41}]
            if sql.startswith("SELECT id, decisoes FROM sync_sombra"):
                return [{"id": 60, "decisoes": json.dumps(dec)}]
            return []

        banco = BancoFalso(responder)
        cons, _ = _consumidor(banco, escritas_sync=collections.deque())
        cons.escritas_sync.append((quando, "tabAndamento", "ins_m2y", "014382026-04", 1438, 2026, "OS_Atual", None))
        cons.escritas_sync.append((datetime.now(), "tabAndamento", "ins_m2y", "x", 1, 2026, "OS_Atual", None))
        assert cons.conferir_cobertura() == 1
        assert len(cons.escritas_sync) == 1  # a recente espera o atraso
        ins = banco.comandos("INSERT INTO sync_cobertura")[0][1]
        assert ins[3] == "mdb_para_mysql" and ins[9] == "com_evento"
        assert ins[10:] == (41, 60, "inserir_mysql", 1)

    def test_sem_evento_e_contado(self):
        banco = BancoFalso()
        cons, _ = _consumidor(banco, escritas_sync=collections.deque())
        cons.escritas_sync.append(
            (datetime.now() - timedelta(minutes=5), "tabProtocolos", "rel_upd", "1438/2026", 1438, 2026, "OS_Atual", ["Titulo"])
        )
        cons.conferir_cobertura()
        ins = banco.comandos("INSERT INTO sync_cobertura")[0][1]
        assert ins[5] == "Titulo" and ins[9] == "sem_evento" and ins[13] is None
        assert cons._stats["cobertura_sem_evento"] == 1

    def test_gravacao_para_o_mdb_e_da_web(self):
        banco = BancoFalso()
        cons, _ = _consumidor(banco, escritas_sync=collections.deque())
        cons.escritas_sync.append(
            (datetime.now() - timedelta(minutes=5), "tabAndamento", "upd_y2m", "c", 1, 2026, "OS_Atual", None)
        )
        cons.conferir_cobertura()
        ins = banco.comandos("INSERT INTO sync_cobertura")[0][1]
        assert ins[3] == "mysql_para_mdb" and ins[9] == "web"


class TestSchema:
    def _responder(self, colunas, indice=0, tabela=1):
        def responder(sql, params):
            if "information_schema.TABLES" in sql:
                return [(tabela,)]
            if "information_schema.COLUMNS" in sql:
                return list(colunas.items())
            if "information_schema.STATISTICS" in sql:
                return [(indice,)]
            return []
        return responder

    def test_aplica_o_que_falta(self):
        banco = BancoFalso(self._responder({
            "origem": "enum('cliente_mdb','mysql_trigger','web')",
            "status": "enum('pendente','processado','ignorado','erro')",
            "tentativas": "int(11)",
        }))
        feito = ce.garantir_schema(banco.cursor())
        alter = [s for s, _ in banco.sql if s.startswith("ALTER TABLE sync_eventos")]
        assert len(alter) == 2
        assert "ADD COLUMN proxima_tentativa" in alter[0] and "'sombra'" in alter[0] and "'varredura'" in alter[0]
        assert "idx_sync_eventos_os" in alter[1]
        assert len(feito) == 6
        assert len([s for s, _ in banco.sql if s.startswith("CREATE TABLE IF NOT EXISTS")]) == 4

    def test_idempotente(self):
        banco = BancoFalso(self._responder({
            "origem": ce._ENUM_ORIGEM, "status": ce._ENUM_STATUS,
            "nro": "int(11)", "ano": "smallint(6)", "proxima_tentativa": "datetime(6)",
        }, indice=1))
        assert ce.garantir_schema(banco.cursor()) == []
        assert not [s for s, _ in banco.sql if s.startswith("ALTER")]

    def test_sem_sync_eventos(self):
        banco = BancoFalso(self._responder({}, tabela=0))
        with pytest.raises(RuntimeError):
            ce.garantir_schema(banco.cursor())


class TestPasso:
    def test_sem_lock_nao_processa(self):
        banco = BancoFalso(lambda sql, p: [(0,)] if "GET_LOCK" in sql else [])
        cons, _ = _consumidor(banco)
        cons._schema_ok = True
        assert cons.passo() == 30.0
        assert not [s for s, _ in banco.sql if "FROM sync_eventos" in s]

    def test_erro_de_schema_nao_propaga(self):
        banco = BancoFalso()
        banco.falhar_em = "information_schema.TABLES"
        cons, _ = _consumidor(banco)
        assert cons.passo() == 30.0
        assert cons._stats["erros"] == 1

    def test_executar_engole_erros(self):
        cons, _ = _consumidor()
        chamadas = []

        def passo():
            chamadas.append(1)
            raise RuntimeError("MySQL fora")

        cons.passo = passo
        cons.executar(lambda: len(chamadas) >= 1)
        assert cons._stats["erros"] == 1


# ---------------------------------------------------------------------------
# Integração com o serviço
# ---------------------------------------------------------------------------

class TestIntegracaoServico:
    def test_sem_consumidor_nao_anota(self):
        sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        sync._registrar_escrita("tabAndamento", "ins_m2y", "c", 1, 2026, "OS_Atual")
        assert getattr(sync, "_escritas_sync", None) is None

    def test_com_consumidor_anota(self):
        sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        sync._escritas_sync = collections.deque()
        sync._registrar_escrita("tabProtocolos", "rel_upd", "1/2026", "1", 2026, "OS_Atual", ["Titulo"])
        item = sync._escritas_sync[0]
        assert item[1:] == ("tabProtocolos", "rel_upd", "1/2026", 1, 2026, "OS_Atual", ["Titulo"])

    def test_anotacao_nunca_quebra_o_ciclo(self):
        sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        sync._escritas_sync = collections.deque()
        sync._registrar_escrita("tabAndamento", "ins_m2y", "c", "abc", None, "OS_Atual")
        assert not sync._escritas_sync

    def test_desligado_nao_inicia(self, monkeypatch):
        monkeypatch.setenv("SYNC_EVENTOS_MODO", "desligado")
        assert ce.iniciar_thread(MagicMock(), MagicMock(), svc) is None

    def test_falha_ao_iniciar_nao_propaga(self, monkeypatch):
        monkeypatch.setenv("SYNC_EVENTOS_MODO", "sombra")
        svc_quebrado = MagicMock()
        svc_quebrado.ResilientConnectionManager.side_effect = RuntimeError("config inválida")
        log = MagicMock()
        assert ce.iniciar_thread(MagicMock(), log, svc_quebrado) is None
        log.warning.assert_called()

    def test_inicia_thread_em_sombra(self, monkeypatch):
        monkeypatch.setenv("SYNC_EVENTOS_MODO", "sombra")
        sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
        sync.config = MagicMock(dias_monitoramento=15)
        sync.running = False  # a thread sai na primeira checagem
        thread = ce.iniciar_thread(sync, MagicMock(), svc)
        assert thread is not None
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert isinstance(sync._escritas_sync, collections.deque)
