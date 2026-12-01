"""Histórico da OS para alterações feitas no Access (1.153.0).

O sync grava no MySQL o que mudou no MDB e, depois do COMMIT, registra em
tab_os_audit_log o antes/depois, atribuído pelo evento do cliente em sync_eventos
(usuário do Windows, máquina, IP, rotina). Nada disso pode derrubar o sync.
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from routers import os_audit_service as audit  # noqa: E402
from services import os_audit_access_service as acc  # noqa: E402

EVENTO = {
    "id": 77,
    "usuario": "P_923935",
    "maquina": "DC-402437",
    "ip_origem": "10.41.12.27",
    "rotina": "AdicionarEditarAndamento",
    "recebido_em": datetime(2026, 12, 1, 11, 38, 20),
}


@pytest.fixture(autouse=True)
def _colunas_resetadas(monkeypatch):
    monkeypatch.setattr(audit, "_AUDIT_ORIGEM_COLUMNS_READY", False)
    monkeypatch.setattr(audit, "_AUDIT_ORIGEM_RETRY_AT", 0.0)
    monkeypatch.setattr(audit, "_AUDIT_ORIGEM_CRIAR_RETRY_AT", 0.0)


class _Cursor:
    def __init__(self, colunas=("id", "client_ip"), eventos=None, falhar_em=None):
        self.colunas = list(colunas)
        self.eventos = eventos or {}
        self.falhar_em = falhar_em
        self.sql = []
        self.inseridos = []
        self._ultimo = None

    def execute(self, sql, params=None):
        texto = " ".join(str(sql).split())
        self.sql.append((texto, params))
        if self.falhar_em and self.falhar_em in texto:
            raise RuntimeError("falha simulada")
        if texto.startswith("ALTER TABLE tab_os_audit_log ADD COLUMN"):
            self.colunas.append(texto.split()[5])
        self._ultimo = (texto, params)

    def executemany(self, sql, rows):
        self.sql.append((" ".join(str(sql).split()), None))
        self.inseridos.extend(rows)

    def fetchall(self):
        texto = self._ultimo[0] if self._ultimo else ""
        if "information_schema.COLUMNS" in texto and "COLUMN_NAME AS nome" in texto:
            return [{"nome": c} for c in self.colunas]
        if "information_schema" in texto:
            return [{"COLUMN_NAME": c} for c in self.colunas]
        return []

    def fetchone(self):
        texto, params = self._ultimo or ("", None)
        if "FROM sync_eventos" in texto:
            return self.eventos.get((params[0], params[1]))
        if "information_schema" in texto:
            return {"COLUMN_NAME": "client_ip"}
        return None

    def close(self):
        pass


class _Conn:
    def __init__(self, cursor):
        self.cur = cursor
        self.commits = 0
        self.rollbacks = 0

    def cursor(self, *a, **kw):
        return self.cur

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def _and(**kw):
    row = {
        "CodStatus": "010152026-03", "NroProtocoloLink": 1015, "AnoProtocoloLink": 2026,
        "SituacaoLink": "Em Produção", "SetorLink": "SECOG",
        "Data": datetime(2026, 12, 1, 11, 38), "Observaçao": "novo", "Ponto": "923935",
    }
    row.update(kw)
    return row


# ---------------------------------------------------------------------------
# montagem das linhas
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "usuario,esperado",
    [("P_923935", "923935"), ("p923935", "923935"), ("usr_sefoc", None), (None, None)],
)
def test_ponto_do_usuario_windows(usuario, esperado):
    assert acc.ponto_do_usuario_windows(usuario) == esperado


def test_andamento_add_tem_quem_ip_maquina_e_rotina():
    [linha] = acc.entradas_andamento("add", 1015, 2026, "010152026-03", _and(), None, EVENTO)
    assert linha["acao"] == "ANDAMENTO_ADD"
    assert linha["origem"] == "ACCESS"
    assert linha["client_ip"] == "10.41.12.27"
    assert linha["maquina"] == "DC-402437"
    assert linha["usuario_rede"] == "P_923935"
    assert linha["rotina"] == "AdicionarEditarAndamento"
    assert linha["ref_cod"] == "010152026-03"
    assert linha["evento_em"] == EVENTO["recebido_em"]
    assert "Em Produção" in linha["descricao"] and "no Access" in linha["descricao"]
    assert json.loads(linha["valor_novo"])["observacao"] == "novo"


def test_andamento_update_uma_linha_por_campo_alterado():
    antigo = _and(SituacaoLink="Produção Suspensa", Observaçao="antigo")
    linhas = acc.entradas_andamento("update", 1015, 2026, "c", _and(), antigo, EVENTO)
    campos = {l["campo"]: (l["valor_anterior"], l["valor_novo"]) for l in linhas}
    assert len(linhas) == 2
    assert all(l["acao"] == "ANDAMENTO_UPDATE" for l in linhas)
    assert ("Produção Suspensa", "Em Produção") in campos.values()
    assert ("antigo", "novo") in campos.values()


def test_andamento_update_data_compara_so_o_dia():
    antigo = _and(Data=datetime(2026, 12, 1, 8, 0))
    assert acc.entradas_andamento("update", 1015, 2026, "c", _and(), antigo, None) == []


def test_andamento_delete_usa_quem_excluiu_e_guarda_o_antigo():
    antigo = _and(Ponto="111111")
    [linha] = acc.entradas_andamento("delete", 1015, 2026, "c", None, antigo, EVENTO)
    assert linha["acao"] == "ANDAMENTO_DELETE"
    assert linha["ponto"] == audit.normalize_ponto("923935")
    assert json.loads(linha["valor_anterior"])["situacao"] == "Em Produção"


def test_sem_evento_fica_so_access():
    [linha] = acc.entradas_andamento("add", 1015, 2026, "c", _and(), None, None)
    assert linha["origem"] == "ACCESS"
    assert linha["client_ip"] is None and linha["usuario_rede"] is None
    assert linha["descricao"].endswith("no Access")


def test_relacionadas_ignora_calc_controle_e_chaves():
    antigo = {"NroProtocolo": 1015, "Titulo": "A", "CalcTotal": 1, "lastupdate": 1}
    novos = {"NroProtocolo": 1015, "Titulo": "B", "CalcTotal": 2, "lastupdate": 2}
    linhas = acc.entradas_relacionadas(
        "tabProtocolos", 1015, 2026, antigo, novos, EVENTO, ["NroProtocolo"]
    )
    assert [(l["campo"], l["valor_anterior"], l["valor_novo"]) for l in linhas] == [
        (audit.field_label("Titulo"), "A", "B")
    ]
    assert linhas[0]["entidade"] == "protocolo"
    assert linhas[0]["acao"] == "UPDATE"
    assert linhas[0]["ponto"] == audit.normalize_ponto("923935")


def test_relacionadas_insert_vira_create_sem_campos_vazios():
    linhas = acc.entradas_relacionadas(
        "tabDetalhesServico", 1015, 2026, None, {"Qtde": 10, "Obs": None}, None
    )
    assert [(l["acao"], l["entidade"], l["valor_novo"]) for l in linhas] == [
        ("CREATE", "detalhes", "10")
    ]


# ---------------------------------------------------------------------------
# atribuição e gravação
# ---------------------------------------------------------------------------
def test_atribuir_prefere_o_evento_do_andamento():
    cur = _Cursor(eventos={
        ("tabAndamento", "c"): {"id": 2, "usuario": "P_1"},
        ("tabProtocolos", "1015/2026"): {"id": 1, "usuario": "P_2"},
    })
    assert acc.atribuir(cur, 1015, 2026, "c")["usuario"] == "P_1"
    assert acc.atribuir(cur, 1015, 2026, "outro")["usuario"] == "P_2"
    assert acc.atribuir(cur, 1015, 2026)["usuario"] == "P_2"
    assert acc.atribuir(_Cursor(), 1, 2026, "c") is None


def test_gravar_cria_colunas_insere_com_origem_e_commita():
    cur = _Cursor(eventos={("tabProtocolos", "1015/2026"): EVENTO})
    conn = _Conn(cur)
    ok = acc.gravar(conn, [
        {"tipo": "andamento", "acao": "add", "nro": 1015, "ano": 2026,
         "cod_status": "c", "novo": _and()},
        {"tipo": "relacionada", "tabela": "tabProtocolos", "nro": 1015, "ano": 2026,
         "antigo": {"Titulo": "A"}, "novos": {"Titulo": "B"}},
    ])
    assert ok is True
    alters = [s for s, _ in cur.sql if s.startswith("ALTER TABLE tab_os_audit_log ADD COLUMN")]
    assert len([a for a in alters if "maquina" in a or "usuario_rede" in a or "rotina" in a]) == 3
    assert any("usuario_rede" in s and s.startswith("INSERT") for s, _ in cur.sql)
    assert len(cur.inseridos) == 2
    assert all(r["client_ip"] == "10.41.12.27" for r in cur.inseridos)
    assert conn.commits == 1


def test_gravar_nunca_levanta_erro():
    conn = _Conn(_Cursor(falhar_em="FROM sync_eventos"))
    ok = acc.gravar(conn, [{"tipo": "andamento", "acao": "add", "nro": 1, "ano": 2026,
                            "cod_status": "c", "novo": _and()}])
    assert ok is False
    assert conn.rollbacks == 1
    assert acc.gravar(None, [{"tipo": "x"}]) is False  # item malformado: ignorado
    assert acc.gravar(None, [{"tipo": "andamento", "acao": "add", "nro": 1, "ano": 2026,
                              "cod_status": "c", "novo": _and()}]) is True
    assert acc.gravar(_Conn(_Cursor()), []) is True


def test_api_nunca_faz_alter_dentro_da_transacao():
    cur = _Cursor()
    assert audit._ensure_origem_columns(cur, criar=False) is False
    assert not any(s.startswith("ALTER") for s, _ in cur.sql)
    # sem as colunas o insert segue no formato antigo
    audit.insert_entries(cur, [audit._entry(nro=1, ano=2026, acao="UPDATE", entidade="x")])
    assert not any("usuario_rede" in s for s, _ in cur.sql if s.startswith("INSERT"))


def test_falha_ao_criar_colunas_espera_antes_de_tentar_de_novo():
    cur = _Cursor(falhar_em="ALTER TABLE")
    assert audit._ensure_origem_columns(cur, criar=True) is False
    n = len(cur.sql)
    assert audit._ensure_origem_columns(cur, criar=True) is False
    assert len(cur.sql) == n  # não insiste a cada ciclo


def test_patch_so_de_calc_nao_abre_cursor():
    conn = MagicMock()
    assert acc.gravar(conn, [{"tipo": "relacionada", "tabela": "tabDetalhesServico",
                              "nro": 1, "ano": 2026, "antigo": {"CalcPgs1": None},
                              "novos": {"CalcPgs1": 12}}]) is True
    conn.cursor.assert_not_called()
    conn.commit.assert_not_called()


def test_diff_entity_fields_registra_todos_os_campos_alterados():
    linhas = audit.diff_entity_fields(
        nro=1, ano=2026, entidade="protocolo", acao_create="CREATE", acao_update="UPDATE",
        old_row={"Titulo": "A", "Qtde": 1, "Obs": "x"},
        new_values={"Titulo": "B", "Qtde": 2, "Obs": "x"},
        ponto="1",
    )
    assert len(linhas) == 2


# ---------------------------------------------------------------------------
# ganchos no sync
# ---------------------------------------------------------------------------
@pytest.fixture
def sync_svc():
    import sync_andamentos_service as svc

    sync = svc.ResilientSynchronizer.__new__(svc.ResilientSynchronizer)
    sync._svc_log = MagicMock()
    sync.conn_mgr = MagicMock()
    sync._os_alvo_lock = threading.Lock()
    return svc, sync


def test_fila_do_ciclo_tem_teto_e_flush_grava_e_esvazia(sync_svc, monkeypatch):
    svc, sync = sync_svc
    gravados = []
    monkeypatch.setattr(acc, "gravar", lambda conn, itens: gravados.append(list(itens)))
    monkeypatch.setattr(svc.ResilientSynchronizer, "_AUDITORIA_MAX_POR_CICLO", 3)
    for i in range(5):
        sync._auditar_andamento("add", 1015, 2026, f"c{i}", novo=_and())
    assert len(sync._auditoria_ciclo) == 3
    sync._flush_auditoria()
    assert len(gravados) == 1 and len(gravados[0]) == 3
    assert sync._auditoria_ciclo == []
    sync._flush_auditoria()  # vazio: não grava de novo
    assert len(gravados) == 1


def test_erro_no_historico_nao_derruba_o_sync(sync_svc, monkeypatch):
    svc, sync = sync_svc

    def explode(conn, itens):
        raise RuntimeError("boom")

    monkeypatch.setattr(acc, "gravar", explode)
    sync._auditar_andamento("add", 1015, 2026, "c", novo=_and())
    sync._flush_auditoria()  # não levanta
    sync.conn_mgr.get_mysql.side_effect = RuntimeError("sem mysql")
    sync._auditar_andamento("add", 1015, 2026, "c", novo=_and())
    sync._flush_auditoria()  # não levanta
    sync._auditar_andamento("add", "x", 2026, "c")  # dados ruins: ignorado


def test_kill_switch_desliga_o_historico(sync_svc, monkeypatch):
    svc, sync = sync_svc
    monkeypatch.setattr(svc, "SYNC_HISTORICO_ACCESS", False)
    sync._auditar_andamento("add", 1015, 2026, "c", novo=_and())
    assert not getattr(sync, "_auditoria_ciclo", None)


def test_update_do_mdb_entra_no_historico(sync_svc):
    svc, sync = sync_svc
    sync._cycle_stats = svc._empty_cycle_stats()
    sync._baseline, sync._baseline_dirty, sync._baseline_deleted = {}, {}, set()
    sync._ultimo_ok_cycle = set()
    sync.sync_os_data_from_mdb = MagicMock()
    sync.update_mysql = MagicMock()
    sync._registrar_escrita = MagicMock()
    sync.ensure_mysql_ultimo_status_from_mdb = MagicMock()
    novo, antigo = _and(), _and(Observaçao="antigo")
    sync._mysql_andamentos_por_codigo = MagicMock(return_value={"010152026-03": novo})
    sync._atualizar_mysql_do_mdb(
        "010152026-03", novo, antigo, "OS_Atual", set(), "[T]", "alvo_upd"
    )
    [item] = sync._auditoria_ciclo
    assert item["acao"] == "update" and item["antigo"]["Observaçao"] == "antigo"
