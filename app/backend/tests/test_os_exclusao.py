"""Excluir OS: só a última da faixa (regra do Access), MySQL + MDB atômicos, log e permissão."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from services import os_exclusao_service as svc
from services.os_exclusao_service import (
    OsExclusaoError,
    confirmacao_valida,
    excluir_os,
    preview_exclusao,
    texto_confirmacao,
)


class FakeDb:
    """Banco em memória mínimo: tabelas como listas de dicts, transação com rollback."""

    def __init__(self, tabelas: Dict[str, List[Dict[str, Any]]]):
        self.tabelas = {k.lower(): [dict(r) for r in v] for k, v in tabelas.items()}
        self.executados: List[Tuple[str, tuple]] = []
        self.commits = 0

    def execute_transaction(self, ops):
        copia = {k: [dict(r) for r in v] for k, v in self.tabelas.items()}
        try:
            res = [op(FakeCursor(self)) for op in ops]
        except Exception:
            self.tabelas = copia
            raise
        self.commits += 1
        return res


class FakeCursor:
    def __init__(self, db: FakeDb):
        self.db = db
        self._rows: List[Dict[str, Any]] = []
        self.rowcount = 0

    # -- utilidades ---------------------------------------------------------
    def _tab(self, nome: str) -> List[Dict[str, Any]]:
        nome = nome.lower()
        if nome not in self.db.tabelas:
            raise RuntimeError(f"Table '{nome}' doesn't exist")
        return self.db.tabelas[nome]

    @staticmethod
    def _filtro(where: str, params: tuple):
        where = where.strip()
        m_in = re.fullmatch(r"(\w+) IN \(([%s, ]+)\)", where)
        if m_in:
            col, vals = m_in.group(1), set(params)
            return lambda r: r.get(col) in vals
        if " OR " in where:
            partes = [p.strip().strip("()") for p in where.split(" OR ")]
            filtros, i = [], 0
            for parte in partes:
                n = parte.count("%s")
                filtros.append(FakeCursor._filtro(parte, params[i:i + n]))
                i += n
            return lambda r: any(f(r) for f in filtros)
        conds = [c.strip() for c in where.split(" AND ")]
        cols = []
        for c in conds:
            m = re.fullmatch(r"(?:\w+\.)?(\w+) = %s", c)
            if m:
                cols.append(m.group(1))
                continue
            m = re.fullmatch(r"NroProtocolo (<|>=) 5000", c)
            assert m, c
            op = m.group(1)
            cols.append(("faixa", op))
        vals = list(params)

        def _ok(r):
            j = 0
            for col in cols:
                if isinstance(col, tuple):
                    v = r["NroProtocolo"]
                    if not (v < 5000 if col[1] == "<" else v >= 5000):
                        return False
                else:
                    if r.get(col) != vals[j]:
                        return False
                    j += 1
            return True

        return _ok

    # -- DB-API -------------------------------------------------------------
    def execute(self, sql: str, params: tuple = ()):
        self.db.executados.append((sql, params))
        s = " ".join(sql.split())
        if s.startswith("CREATE TABLE") or "information_schema" in s:
            self._rows = [{"total": 1}]
            return
        if s.startswith("INSERT INTO"):
            tabela = re.match(r"INSERT INTO (\w+)", s).group(1)
            self.db.tabelas.setdefault(tabela.lower(), []).append({"params": params})
            self.rowcount = 1
            return
        m = re.match(r"SELECT p\.NroProtocolo.* FROM tabProtocolos p LEFT JOIN", s)
        if m:
            nro, ano = params
            prot = [r for r in self._tab("tabProtocolos") if (r["NroProtocolo"], r["AnoProtocolo"]) == (nro, ano)]
            det = [r for r in self._tab("tabDetalhesServico")
                   if (r["NroProtocoloLinkDet"], r["AnoProtocoloLinkDet"]) == (nro, ano)]
            self._rows = [{**prot[0], "Titulo": det[0].get("Titulo") if det else None}] if prot else []
            return
        m = re.match(r"SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos WHERE (.+?) ORDER BY", s)
        if m:
            f = self._filtro(m.group(1), ())
            rows = sorted((r for r in self._tab("tabProtocolos") if f(r)),
                          key=lambda r: (r["AnoProtocolo"], r["NroProtocolo"]), reverse=True)
            self._rows = rows[:1]
            return
        m = re.match(r"SELECT COUNT\(\*\) AS n FROM (\w+) WHERE (.+)$", s)
        if m:
            f = self._filtro(m.group(2), params)
            self._rows = [{"n": sum(1 for r in self._tab(m.group(1)) if f(r))}]
            return
        m = re.match(r"SELECT \* FROM (\w+) WHERE (.+?)( ORDER BY .*)?$", s)
        if m:
            f = self._filtro(m.group(2), params)
            self._rows = [dict(r) for r in self._tab(m.group(1)) if f(r)]
            return
        m = re.match(r"DELETE FROM (\w+) WHERE (.+)$", s)
        if m:
            tab = self._tab(m.group(1))
            f = self._filtro(m.group(2), params)
            antes = len(tab)
            tab[:] = [r for r in tab if not f(r)]
            self.rowcount = antes - len(tab)
            return
        raise AssertionError(f"SQL não suportado no fake: {s}")

    def executemany(self, sql, rows):
        tabela = re.match(r"\s*INSERT INTO (\w+)", sql).group(1)
        self.db.tabelas.setdefault(tabela.lower(), []).extend(list(rows))

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


def _base(nro=1932, ano=2026, **extra):
    and1 = {"CodStatus": f"0{nro}{ano}-01", "NroProtocoloLink": nro, "AnoProtocoloLink": ano,
            "SituacaoLink": "Recebido", "SetorLink": "SEFOC", "Data": None, "Ponto": "1.234",
            "Observação": "Entrada"}
    and2 = dict(and1, CodStatus=f"0{nro}{ano}-02", SituacaoLink="Em Produção")
    tabelas = {
        "tabProtocolos": [
            {"NroProtocolo": 1931, "AnoProtocolo": ano, "Solicitante": "A"},
            {"NroProtocolo": nro, "AnoProtocolo": ano, "Solicitante": "Gab. X", "NomeUsuario": "Fulano"},
            {"NroProtocolo": 1999, "AnoProtocolo": ano - 1, "Solicitante": "ano anterior"},
            {"NroProtocolo": 6292, "AnoProtocolo": ano, "Solicitante": "Papelaria"},
        ],
        "tabDetalhesServico": [
            {"NroProtocoloLinkDet": nro, "AnoProtocoloLinkDet": ano, "Titulo": "Cartilha"},
            {"NroProtocoloLinkDet": 1931, "AnoProtocoloLinkDet": ano, "Titulo": "Outra"},
        ],
        "tabandamento": [and1, and2,
                         {"CodStatus": "x", "NroProtocoloLink": 1931, "AnoProtocoloLink": ano}],
        "tabAnd1TipoPend": [{"CodAndamTipoPend": 7, "CodStatusLink": and2["CodStatus"]}],
        "tabAnd2Contatos": [{"CodAndamContato": 1, "CodAndamTipoPendLink": 7}],
        "tabMidiaDigital": [{"NroProtocoloLinkMidia": nro, "AnoProtocoloLinkMidia": ano, "Qtde": 1}],
        "tabMaterialEntregue": [],
        "tabSelecionados": [],
        "tabOSVinculadas": [],
        "tab_os_sub_os": [],
        "tabProvaWeb": [],
        "tab_os_ultimo_andamento_operacional": [{"nro_protocolo": nro, "ano_protocolo": ano}],
        "tabProofTokens": [{"NroProtocolo": nro, "AnoProtocolo": ano, "token": "abc"}],
        "deleted_andamentos": [{"codstatus": and1["CodStatus"], "nro": nro, "ano": ano}],
        "deleted_os": [{"nro": nro, "ano": ano}],
        "cache_os_mdb": [{"nro": nro, "ano": ano}],
        "cache_andamentos_mdb": [{"nro": nro, "ano": ano}],
        "sync_os_baseline": [{"nro": nro, "ano": ano}],
        "sync_andamento_baseline": [{"CodStatus": and2["CodStatus"]}],
    }
    tabelas.update(extra)
    return FakeDb(tabelas)


@pytest.fixture(autouse=True)
def _sem_ddl_cache():
    svc._TABELAS_PRONTAS = False
    yield


def _mdb(ligado: bool):
    return patch("config_manager.config_manager.is_mdb_write_enabled", return_value=ligado)


def _os(db, nro, ano):
    return [r for r in db.tabelas["tabprotocolos"] if (r["NroProtocolo"], r["AnoProtocolo"]) == (nro, ano)]


class TestConfirmacao:
    def test_texto(self):
        assert texto_confirmacao(1932) == "EXCLUIR 1932"

    @pytest.mark.parametrize("txt", ["EXCLUIR 1932", " excluir 1932 ", "Excluir   1932"])
    def test_aceita(self, txt):
        assert confirmacao_valida(txt, 1932)

    @pytest.mark.parametrize("txt", [None, "", "EXCLUIR", "EXCLUIR 1931", "EXCLUIR1932", "1932"])
    def test_recusa(self, txt):
        assert not confirmacao_valida(txt, 1932)


class TestPreview:
    def test_ultima_da_faixa_pode(self):
        db = _base()
        with _mdb(False):
            p = preview_exclusao(1932, 2026, db_obj=db)
        assert p.pode_excluir, p.motivos
        assert p.faixa == "OS Atual"
        assert p.titulo == "Cartilha" and p.solicitante == "Gab. X"
        assert [a["situacao"] for a in p.andamentos] == ["Recebido", "Em Produção"]
        assert p.andamentos[0]["observacao"] == "Entrada"
        d = p.as_dict()
        assert d["confirmacao_esperada"] == "EXCLUIR 1932"
        assert d["ultima_mysql"] == {"nro": 1932, "ano": 2026}

    def test_nao_ultima_recusa(self):
        db = _base()
        with _mdb(False):
            p = preview_exclusao(1931, 2026, db_obj=db)
        assert not p.pode_excluir
        assert "última OS" in p.motivos[0] and "1932/2026" in p.motivos[0]

    def test_ano_anterior_nao_e_ultima(self):
        db = _base()
        with _mdb(False):
            p = preview_exclusao(1999, 2025, db_obj=db)
        assert not p.pode_excluir

    def test_papelaria_tem_faixa_propria(self):
        db = _base()
        with _mdb(False):
            p = preview_exclusao(6292, 2026, db_obj=db)
        assert p.pode_excluir and p.faixa == "Papelaria"

    def test_bloqueios_listados(self):
        db = _base(tabOSVinculadas=[{"os_principal_numero": 1, "os_principal_ano": 2026,
                                     "os_vinculada_numero": 1932, "os_vinculada_ano": 2026}],
                   tabProvaWeb=[{"NroProtocolo": 1932, "AnoProtocolo": 2026}])
        with _mdb(False):
            p = preview_exclusao(1932, 2026, db_obj=db)
        assert not p.pode_excluir
        assert "1 vínculos com outras OS" in p.bloqueios
        assert "1 provas web" in p.bloqueios

    def test_mdb_divergente_recusa(self):
        db = _base()
        with _mdb(True), patch("routers.mdb_writer.mdb_ultima_os", return_value=(1933, 2026)):
            p = preview_exclusao(1932, 2026, db_obj=db)
        assert not p.pode_excluir
        assert any("No MDB" in m and "1933/2026" in m for m in p.motivos)

    def test_mdb_indisponivel_recusa(self):
        db = _base()
        with _mdb(True), patch("routers.mdb_writer.mdb_ultima_os", side_effect=OSError("rede")):
            p = preview_exclusao(1932, 2026, db_obj=db)
        assert p.mdb_status == "erro" and not p.pode_excluir

    def test_mdb_ok(self):
        db = _base()
        with _mdb(True), patch("routers.mdb_writer.mdb_ultima_os", return_value=(1932, 2026)):
            p = preview_exclusao(1932, 2026, db_obj=db)
        assert p.pode_excluir and p.mdb_status == "ok"


def _excluir(db, nro=1932, ano=2026, *, mdb=False, mdb_delete=None, conf=None):
    with _mdb(mdb):
        return excluir_os(
            nro, ano,
            confirmacao=conf if conf is not None else f"EXCLUIR {nro}",
            ponto="1.234", usuario="Fulano", client_ip="10.0.0.5",
            db_obj=db, mdb_delete=mdb_delete,
        )


class TestExcluir:
    def test_apaga_tudo_da_os_e_so_dela(self):
        db = _base()
        r = _excluir(db)
        t = db.tabelas
        assert not _os(db, 1932, 2026) and _os(db, 1931, 2026)
        assert [a["CodStatus"] for a in t["tabandamento"]] == ["x"]
        assert t["tabdetalhesservico"] == [{"NroProtocoloLinkDet": 1931, "AnoProtocoloLinkDet": 2026, "Titulo": "Outra"}]
        assert t["tabmidiadigital"] == [] and t["taband1tipopend"] == [] and t["taband2contatos"] == []
        assert t["tab_os_ultimo_andamento_operacional"] == [] and t["tabprooftokens"] == []
        assert r["andamentos"] == 2 and r["mdb"] == "desligado"

    def test_limpa_tombstones_e_caches_do_sync(self):
        db = _base()
        _excluir(db)
        for tabela in ("deleted_andamentos", "deleted_os", "cache_os_mdb",
                       "cache_andamentos_mdb", "sync_os_baseline", "sync_andamento_baseline"):
            assert db.tabelas[tabela] == [], tabela
        # Exclusão pela web não cria tombstone (o número volta a ser usado).
        assert not any("INSERT INTO deleted" in sql for sql, _ in db.executados)

    def test_grava_log_e_auditoria(self):
        db = _base()
        _excluir(db)
        log = db.tabelas["tab_os_exclusao_log"][0]["params"]
        assert log[:8] == (1932, 2026, "OS Atual", "1.234", "Fulano", "10.0.0.5", 2, "desligado")
        assert '"Em Produção"' in log[8] and '"Cartilha"' in log[8]
        audit = db.tabelas["tab_os_audit_log"][0]
        assert audit["acao"] == "OS_DELETE" and audit["nro_protocolo"] == 1932
        assert audit["client_ip"] == "10.0.0.5" and "Fulano" in audit["descricao"]

    def test_ddl_fora_da_transacao_da_exclusao(self):
        db = _base()
        _excluir(db)
        idx_create = max(i for i, (sql, _) in enumerate(db.executados) if "CREATE TABLE" in sql)
        idx_delete = min(i for i, (sql, _) in enumerate(db.executados) if sql.startswith("DELETE"))
        assert idx_create < idx_delete
        assert db.commits == 2  # DDL + exclusão

    def test_confirmacao_errada_nao_apaga(self):
        db = _base()
        with pytest.raises(OsExclusaoError) as exc:
            _excluir(db, conf="EXCLUIR 1931")
        assert exc.value.status_code == 400
        assert _os(db, 1932, 2026)

    def test_nao_ultima_409(self):
        db = _base()
        with pytest.raises(OsExclusaoError) as exc:
            _excluir(db, 1931)
        assert exc.value.status_code == 409
        assert _os(db, 1931, 2026)

    def test_inexistente_404(self):
        with pytest.raises(OsExclusaoError) as exc:
            _excluir(_base(), 4000)
        assert exc.value.status_code == 404

    def test_bloqueio_409_nada_apagado(self):
        db = _base(tab_os_sub_os=[{"nro_protocolo": 1932, "ano_protocolo": 2026}])
        with pytest.raises(OsExclusaoError) as exc:
            _excluir(db)
        assert exc.value.status_code == 409 and "sub-OS" in exc.value.detail
        assert _os(db, 1932, 2026) and len(db.tabelas["tabandamento"]) == 3

    def test_mdb_ligado_apaga_no_mdb_dentro_da_transacao(self):
        db = _base()
        chamadas = []

        def _mdb_delete(nro, ano):
            # MySQL já apagado (mesma transação, ainda sem commit).
            chamadas.append((nro, ano, bool(_os(db, nro, ano))))
            return {"tabProtocolos": 1}

        r = _excluir(db, mdb=True, mdb_delete=_mdb_delete)
        assert chamadas == [(1932, 2026, False)]
        assert r["mdb"] == "excluido" and r["removidos_mdb"] == {"tabProtocolos": 1}

    def test_falha_no_mdb_desfaz_mysql(self):
        db = _base()

        def _falha(nro, ano):
            raise RuntimeError("lock")

        with pytest.raises(OsExclusaoError) as exc:
            _excluir(db, mdb=True, mdb_delete=_falha)
        assert exc.value.status_code == 503 and "nada foi excluído" in exc.value.detail
        assert _os(db, 1932, 2026) and len(db.tabelas["tabandamento"]) == 3
        assert db.tabelas["deleted_os"]  # tombstones também voltam
        assert db.tabelas.get("tab_os_exclusao_log", []) == []

    def test_mdb_com_os_mais_nova_409(self):
        from routers.mdb_writer import MdbOsNaoEUltimaError

        db = _base()

        def _nao_ultima(nro, ano):
            raise MdbOsNaoEUltimaError(nro, ano, (1933, 2026))

        with pytest.raises(OsExclusaoError) as exc:
            _excluir(db, mdb=True, mdb_delete=_nao_ultima)
        assert exc.value.status_code == 409 and "1933/2026" in exc.value.detail
        assert _os(db, 1932, 2026)


class TestMdbWriter:
    def _cursor(self, ultima, existe=1):
        cur = MagicMock()
        cur.rowcount = 1
        cur.fetchone.side_effect = lambda: (ultima if cur.execute.call_args.args[0].startswith("SELECT TOP 1")
                                            else (existe,))
        return cur

    def _run(self, cur, nro=1932, ano=2026, has_table=True):
        from routers import mdb_writer

        def _fake_tx(n, stage, work, recover_if=None):
            try:
                work(MagicMock(), cur)
            except Exception as e:
                raise mdb_writer.MdbSyncError(stage, n, "x.mdb", e, attempts=1) from e

        with patch.object(mdb_writer, "_execute_mdb_transaction", side_effect=_fake_tx), \
                patch.object(mdb_writer, "_mdb_path_for_connection", return_value=("x", "x")), \
                patch.object(mdb_writer, "_mdb_has_table", return_value=has_table):
            return mdb_writer.delete_os_from_mdb(nro, ano)

    def test_apaga_tabelas_na_ordem(self):
        cur = self._cursor((1932, 2026))
        r = self._run(cur)
        deletes = [c.args[0] for c in cur.execute.call_args_list if c.args[0].startswith("DELETE")]
        assert [re.search(r"\[(\w+)\]", d).group(1) for d in deletes] == [
            "tabAndamento", "tabMidiaDigital", "tabMaterialEntregue",
            "tabDetalhesServico", "tabSelecionados", "tabProtocolos",
        ]
        assert r["tabProtocolos"] == 1

    def test_faixa_papelaria(self):
        cur = self._cursor((6292, 2026))
        self._run(cur, 6292)
        assert "NroProtocolo >= 5000" in cur.execute.call_args_list[0].args[0]

    def test_tabelas_locais_ausentes_sao_puladas(self):
        cur = self._cursor((1932, 2026))
        r = self._run(cur, has_table=False)
        assert "tabSelecionados" not in r and "tabMaterialEntregue" not in r

    def test_nao_ultima_no_mdb(self):
        from routers.mdb_writer import MdbOsNaoEUltimaError

        cur = self._cursor((1933, 2026))
        with pytest.raises(MdbOsNaoEUltimaError) as exc:
            self._run(cur)
        assert exc.value.ultima == (1933, 2026)
        assert not any(c.args[0].startswith("DELETE") for c in cur.execute.call_args_list)

    def test_os_ja_ausente_no_mdb_e_idempotente(self):
        cur = self._cursor((1931, 2026), existe=0)
        r = self._run(cur)
        assert r["tabProtocolos"] == 1  # DELETE executado sem erro (nada a apagar)


class TestRotas:
    def _req(self, perms):
        req = MagicMock()
        req.state.sagra_permissions = perms
        return req

    def test_sem_permissao_403(self):
        from routers import os_routes

        with pytest.raises(HTTPException) as exc:
            os_routes.preview_excluir_os(2026, 1932, self._req({"ctx_duplicar_os": True}), MagicMock())
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            os_routes.excluir_os_endpoint(
                2026, 1932, os_routes.ExcluirOsRequest(confirmacao="EXCLUIR 1932"),
                self._req({}), MagicMock(),
            )
        assert exc.value.status_code == 403

    def test_excluir_repassa_usuario_ip_e_avisa_clientes(self):
        from routers import os_routes

        sess = MagicMock(ponto=1234, nome="Fulano")
        with patch("services.os_exclusao_service.excluir_os", return_value={"nro": 1932}) as exc_fn, \
                patch("security.api_auth.resolve_client_ip", return_value="10.0.0.5"), \
                patch.object(os_routes, "_broadcast_os_system_update") as bc:
            r = os_routes.excluir_os_endpoint(
                26, 1932, os_routes.ExcluirOsRequest(confirmacao="excluir 1932"),
                self._req({"ctx_excluir_os": True}), sess,
            )
        assert r == {"nro": 1932}
        args, kw = exc_fn.call_args
        assert args == (1932, 2026)
        assert kw["ponto"] == "1.234" and kw["usuario"] == "Fulano" and kw["client_ip"] == "10.0.0.5"
        bc.assert_called_once_with(1932, 2026, "os_deleted")

    def test_erro_do_servico_vira_http(self):
        from routers import os_routes

        with patch("services.os_exclusao_service.excluir_os",
                   side_effect=OsExclusaoError(409, "Só a última")), \
                patch("security.api_auth.resolve_client_ip", return_value="x"), \
                patch.object(os_routes, "_broadcast_os_system_update") as bc:
            with pytest.raises(HTTPException) as exc:
                os_routes.excluir_os_endpoint(
                    2026, 1931, os_routes.ExcluirOsRequest(confirmacao="EXCLUIR 1931"),
                    self._req({"ctx_excluir_os": True}), MagicMock(ponto=1, nome="x"),
                )
        assert exc.value.status_code == 409
        bc.assert_not_called()
