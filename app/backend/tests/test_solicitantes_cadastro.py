"""Cadastro de solicitantes (tabDeputados / tabOrgaos / tabMesa) — regras do formUsuariosRS."""
from __future__ import annotations

import copy
from typing import Any, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services import solicitantes_cadastro_service as svc


class FakeRepo(svc._Repo):
    origem = "mdb"

    def __init__(self, tabelas: Dict[str, List[Dict[str, Any]]], os_por_cod=None):
        self.tabelas = tabelas
        self.os_por_cod = os_por_cod or {}

    def ler(self, cat):
        return [dict(r) for r in self.tabelas[cat.tabela]]

    def ler_coluna(self, tabela, coluna):
        return [r.get(coluna) for r in self.tabelas[tabela]]

    def inserir(self, tabela, valores):
        self.tabelas[tabela].append(dict(valores))

    def atualizar(self, tabela, chave, cod, valores):
        n = 0
        for r in self.tabelas[tabela]:
            if r.get(chave) == cod:
                r.update(valores)
                n += 1
        return n

    def excluir(self, tabela, chave, cod):
        antes = len(self.tabelas[tabela])
        self.tabelas[tabela] = [r for r in self.tabelas[tabela] if r.get(chave) != cod]
        return antes - len(self.tabelas[tabela])

    def conta_os_do_usuario(self, cod):
        return self.os_por_cod.get(cod, 0)

    def motivos(self):
        return ["Falecimento", "Posse como Secret. Estado", "Volta do Titular"]


def _base():
    return {
        "tabDeputados": [
            {"CodDep": "Dep-00001", "NomeDep": "ANA", "NomeCivil": "Ana Maria", "NroGab": "101",
             "Andar": "1", "Ramal": "55101", "Anexo": "IV", "Inativo": False,
             "CodigoRequisic": "31403", "MotivoAfastamento": ""},
            {"CodDep": "Dep-00002", "NomeDep": "BETO", "NomeCivil": "Roberto", "NroGab": "202",
             "Andar": "2", "Ramal": "55202", "Anexo": "IV", "Inativo": True,
             "CodigoRequisic": None, "MotivoAfastamento": "Renúncia"},
            {"CodDep": None, "NomeDep": "SEM CÓDIGO", "NomeCivil": None, "Inativo": False},
        ],
        "tabOrgaos": [
            {"CodOrgao": "Org-00232", "NomeOrgao": "Comissão X", "SiglaOrgao": "CX",
             "CodigoRequisic": "30612", "Foto": True},
            {"CodOrgao": "Org-00233", "NomeOrgao": "PMDF", "SiglaOrgao": "PMDF",
             "CodigoRequisic": None, "Foto": False},
        ],
        "tabMesa": [
            {"CodMesa": "Msa-00011", "NomeMesa": "Quarta Suplência", "CodigoRequisic": "20754",
             "TitularMesa": "Fulano", "Foto": False},
        ],
    }


@pytest.fixture
def banco(monkeypatch):
    estado = {"tabelas": _base(), "os": {}, "espelhos": []}

    def executar(operacao, *, escrita):
        trabalho = copy.deepcopy(estado["tabelas"])
        repo = FakeRepo(trabalho, estado["os"])
        resultado = operacao(repo)
        if escrita:
            estado["tabelas"] = repo.tabelas  # "commit" só quando não houve erro
        return resultado, "mdb"

    monkeypatch.setattr(svc, "executar", executar)
    monkeypatch.setattr(svc, "_conta_os_mysql", lambda cod: estado["os"].get(f"mysql:{cod}", 0))
    monkeypatch.setattr(
        svc, "espelhar_mysql", lambda tabela, cols, linhas: estado["espelhos"].append(tabela)
    )
    return estado


def _dep(estado, cod):
    return next(r for r in estado["tabelas"]["tabDeputados"] if r.get("CodDep") == cod)


# ------------------------------------------------------------------ regras puras


def test_proximo_codigo_segue_o_ultimo_da_tabela():
    cat = svc.obter_categoria("Deputado")
    assert svc.proximo_codigo(cat, ["Dep-02317", "Dep-00009", None, "lixo"]) == "Dep-02318"
    assert svc.proximo_codigo(svc.obter_categoria("Orgao"), []) == "Org-00001"
    assert svc.ultimo_codigo(cat, ["Dep-00010", "Dep-00002", None]) == "Dep-00010"


def test_proximo_codigo_rs_usa_as_tres_tabelas():
    assert svc.proximo_codigo_rs(["31403", "20754", None, "30612", ""]) == "31404"
    assert svc.proximo_codigo_rs([]) == "1"


def test_motivo_respeita_texto_20():
    assert svc.truncar_motivo(" Posse como Secret. Estado ") == "Posse como Secret. E"
    assert svc.truncar_motivo("  ") is None


def test_validacao_tamanhos_do_mdb():
    cat = svc.obter_categoria("Deputado")
    with pytest.raises(svc.SolicitanteErro, match="Gabinete: máximo de 5"):
        svc.validar_valores(cat, {"NomeDep": "X", "NomeCivil": "Y", "NroGab": "123456"}, criando=True)
    with pytest.raises(svc.SolicitanteErro, match="apenas números"):
        svc.validar_valores(cat, {"CodigoRequisic": "12a"}, criando=False)
    limpos = svc.validar_valores(
        cat, {"NomeDep": " Zé ", "EstadoDep": "df", "CotaSaldo": "9", "Ramal": ""}, criando=False
    )
    assert limpos == {"NomeDep": "Zé", "EstadoDep": "DF", "Ramal": None}


def test_categoria_aceita_rotulo_com_acento():
    assert svc.obter_categoria("Órgão").tabela == "tabOrgaos"
    with pytest.raises(svc.SolicitanteErro):
        svc.obter_categoria("Senado")


# ------------------------------------------------------------------ casos de uso


def test_listar_ordena_por_nome_e_marca_ultimo(banco):
    dados = svc.listar("Deputado")
    assert [i["nome"] for i in dados["itens"]] == ["ANA", "BETO", "SEM CÓDIGO"]
    assert [i["ultimo"] for i in dados["itens"]] == [False, True, False]
    assert dados["itens"][0]["Inativo"] is False
    assert "tabDeputados" in banco["espelhos"]


def test_criar_deputado_entra_inativo_com_codigo_seguinte(banco):
    res = svc.criar("Deputado", {"NomeDep": "NOVO", "NomeCivil": "Novo da Silva"})
    assert res == {"cod": "Dep-00003"}
    novo = _dep(banco, "Dep-00003")
    assert novo["Inativo"] is True and novo["NomeCivil"] == "Novo da Silva"


def test_criar_deputado_exige_nome_civil_unico(banco):
    with pytest.raises(svc.SolicitanteErro, match="nome civil"):
        svc.criar("Deputado", {"NomeDep": "NOVO"})
    with pytest.raises(svc.SolicitanteErro, match="já usado"):
        svc.criar("Deputado", {"NomeDep": "NOVO", "NomeCivil": "  ana   MARIA "})


def test_criar_deputado_substituindo_assume_gabinete(banco):
    svc.criar(
        "Deputado",
        {"NomeDep": "SUPLENTE", "NomeCivil": "Suplente"},
        substituir_cod="Dep-00001",
        motivo_substituido="Posse como Secret. Estado",
    )
    novo = _dep(banco, "Dep-00003")
    assert (novo["NroGab"], novo["Andar"], novo["Ramal"], novo["Anexo"]) == ("101", "1", "55101", "IV")
    assert novo["Inativo"] is False and novo["MotivoAfastamento"] == ""
    sai = _dep(banco, "Dep-00001")
    assert sai["Inativo"] is True and sai["MotivoAfastamento"] == "Posse como Secret. E"


def test_criar_orgao_e_mesa(banco):
    assert svc.criar("Orgao", {"NomeOrgao": "Nova Comissão", "SiglaOrgao": "NC"}) == {"cod": "Org-00234"}
    with pytest.raises(svc.SolicitanteErro, match="inclusão não permitida"):
        svc.criar("Mesa", {"NomeMesa": "X"})


def test_rs_duplicado_e_bloqueado(banco):
    with pytest.raises(svc.SolicitanteErro, match="31403 já pertence a ANA") as exc:
        svc.atualizar("Orgao", "Org-00233", {"CodigoRequisic": "31403"})
    assert exc.value.status == 409
    # manter o próprio código não acusa duplicidade
    assert svc.atualizar("Deputado", "Dep-00001", {"CodigoRequisic": "31403", "Ramal": "55999"}) == {
        "cod": "Dep-00001",
        "alterados": ["Ramal"],
    }


def test_gerar_codigo_rs(banco):
    assert svc.gerar_codigo_rs("Orgao", "Org-00233") == {"cod": "Org-00233", "codigo_rs": "31404"}
    with pytest.raises(svc.SolicitanteErro, match="já tem Código RS"):
        svc.gerar_codigo_rs("Orgao", "Org-00233")


def test_excluir_so_o_ultimo_sem_os(banco):
    with pytest.raises(svc.SolicitanteErro, match="não é o último"):
        svc.excluir("Orgao", "Org-00232")
    banco["os"]["Org-00233"] = 2
    with pytest.raises(svc.SolicitanteErro, match="serviço em seu nome"):
        svc.excluir("Orgao", "Org-00233")
    banco["os"].clear()
    banco["os"]["mysql:Org-00233"] = 1  # OS só no MySQL (outras faixas) também bloqueia
    with pytest.raises(svc.SolicitanteErro, match="serviço em seu nome"):
        svc.excluir("Orgao", "Org-00233")
    banco["os"].clear()
    assert svc.excluir("Orgao", "Org-00233") == {"cod": "Org-00233"}
    assert [r["CodOrgao"] for r in banco["tabelas"]["tabOrgaos"]] == ["Org-00232"]
    with pytest.raises(svc.SolicitanteErro, match="exclusão não permitida"):
        svc.excluir("Mesa", "Msa-00011")


def test_inativar_e_ativar(banco):
    svc.inativar("Deputado", "Dep-00001", "Licença Médica")
    assert _dep(banco, "Dep-00001")["Inativo"] is True
    assert _dep(banco, "Dep-00001")["MotivoAfastamento"] == "Licença Médica"
    svc.ativar("Deputado", "Dep-00002")
    assert _dep(banco, "Dep-00002")["Inativo"] is False
    assert _dep(banco, "Dep-00002")["MotivoAfastamento"] == ""
    with pytest.raises(svc.SolicitanteErro, match="motivo"):
        svc.inativar("Deputado", "Dep-00002", " ")
    with pytest.raises(svc.SolicitanteErro, match="Só deputados"):
        svc.inativar("Orgao", "Org-00232", "x")


def test_ativar_substituindo_deputado_ja_inativo_falha_sem_gravar(banco):
    antes = copy.deepcopy(banco["tabelas"])
    with pytest.raises(svc.SolicitanteErro, match="já está inativo"):
        svc.ativar("Deputado", "Dep-00001", substituir_cod="Dep-00002", motivo_substituido="X")
    assert banco["tabelas"] == antes


def test_usuario_inexistente(banco):
    with pytest.raises(svc.SolicitanteErro) as exc:
        svc.atualizar("Deputado", "Dep-09999", {"Ramal": "1"})
    assert exc.value.status == 404


# ------------------------------------------------------------------ rotas


@pytest.fixture
def client(banco, monkeypatch):
    from routers import solicitantes_cadastro_routes as routes
    from routers.admin_system_routes import require_admin_config_access
    from security.session_auth import SessionData

    monkeypatch.setattr(svc, "listar_motivos", lambda: ["Falecimento"])
    monkeypatch.setattr(svc, "mdb_ligado", lambda: True)
    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[require_admin_config_access] = lambda: SessionData(
        ponto=6214, nome="Teste", ip="127.0.0.1", iat=0
    )
    return TestClient(app)


def test_rotas_listar_criar_e_erros(client, banco):
    meta = client.get("/api/admin/system/solicitantes/meta").json()
    assert [c["chave"] for c in meta["categorias"]] == ["Deputado", "Orgao", "Mesa"]
    assert meta["motivos"] == ["Falecimento"]

    r = client.get("/api/admin/system/solicitantes/Orgao")
    assert r.status_code == 200 and len(r.json()["itens"]) == 2

    r = client.post("/api/admin/system/solicitantes/Orgao", json={"valores": {"NomeOrgao": "Nova"}})
    assert r.status_code == 200 and r.json() == {"cod": "Org-00234"}

    r = client.delete("/api/admin/system/solicitantes/Orgao/Org-00232")
    assert r.status_code == 409 and "último" in r.json()["detail"]

    r = client.put(
        "/api/admin/system/solicitantes/Mesa/Msa-00011", json={"valores": {"NroSala": "x" * 51}}
    )
    assert r.status_code == 400 and "50" in r.json()["detail"]

    r = client.get("/api/admin/system/solicitantes/Senado")
    assert r.status_code == 400


# ------------------------------------------------------------------ MySQL (espelho / MYSQL_ONLY)


class FakeCursor:
    def __init__(self, log):
        self.log = log
        self.rowcount = 1
        self.description = [("n",)]

    def execute(self, sql, params=None):
        self.log.append((" ".join(sql.split()), params))

    def executemany(self, sql, seq):
        self.log.append((" ".join(sql.split()), list(seq)))

    def fetchall(self):
        return []

    def fetchone(self):
        return {"n": 0}


class FakeDb:
    def __init__(self, colunas_text=None, linhas=0):
        self.log: list = []
        self.colunas_text = colunas_text or {}
        self.linhas = linhas

    def execute_query(self, sql, params=None):
        self.log.append((" ".join(sql.split()), params))
        if "information_schema" in sql:
            return [{"c": c, "t": "text"} for c in self.colunas_text.get(params[0], ())]
        if sql.strip().startswith("SELECT COUNT"):
            return [{"n": self.linhas}]
        return []

    def execute_transaction(self, ops):
        return [op(FakeCursor(self.log)) for op in ops]


@pytest.fixture
def fake_db(monkeypatch):
    import database

    fake = FakeDb(
        colunas_text={
            "tabOrgaos": ("CodOrgao", "Foto", "ColunaExtra"),
            "tabMotivoAfastamento": ("Seq", "MotivoAfastamento"),
        }
    )
    monkeypatch.setattr(database, "db", fake)
    svc.reset_schema_cache_for_tests()
    yield fake
    svc.reset_schema_cache_for_tests()


def test_schema_ajusta_tabelas_vazias_em_text_para_os_tipos_do_mdb(fake_db):
    svc.ensure_mysql_schema()
    sqls = [s for s, _ in fake_db.log]
    assert any(s.startswith("CREATE TABLE IF NOT EXISTS tabDeputados") and "NomeDep VARCHAR(51)" in s for s in sqls)
    alter = [s for s in sqls if s.startswith("ALTER TABLE `tabOrgaos`")]
    assert alter == [
        "ALTER TABLE `tabOrgaos` MODIFY `CodOrgao` VARCHAR(10) NULL, MODIFY `Foto` TINYINT(1) NOT NULL DEFAULT 0"
    ]
    assert any(s.startswith("ALTER TABLE `tabMotivoAfastamento`") and "VARCHAR(50)" in s for s in sqls)


def test_schema_nao_altera_tabela_com_dados(fake_db):
    fake_db.linhas = 5
    svc.ensure_mysql_schema()
    assert not [s for s, _ in fake_db.log if s.startswith("ALTER")]


def test_espelho_substitui_conteudo_so_quando_muda(fake_db):
    cat = svc.obter_categoria("Orgao")
    linhas = [svc.normalizar_linha(cat, r) for r in _base()["tabOrgaos"]]
    assert svc.espelhar_mysql(cat.tabela, cat.colunas, linhas) is True
    delete = [s for s, _ in fake_db.log if s.startswith("DELETE FROM `tabOrgaos`")]
    inserts = [p for s, p in fake_db.log if s.startswith("INSERT INTO `tabOrgaos`")]
    assert len(delete) == 1 and len(inserts[0]) == 2
    assert inserts[0][0][cat.colunas.index("Foto")] == 1  # bool → TINYINT
    fake_db.log.clear()
    assert svc.espelhar_mysql(cat.tabela, cat.colunas, linhas) is False
    assert fake_db.log == []


def test_mysql_repo_gera_sql_com_parametros():
    log: list = []
    repo = svc.MysqlRepo(FakeCursor(log))
    repo.inserir("tabDeputados", {"CodDep": "Dep-00003", "Inativo": True})
    repo.atualizar("tabDeputados", "CodDep", "Dep-00003", {"MotivoAfastamento": "", "Inativo": False})
    assert log == [
        ("INSERT INTO `tabDeputados` (`CodDep`, `Inativo`) VALUES (%s, %s)", ["Dep-00003", 1]),
        (
            "UPDATE `tabDeputados` SET `MotivoAfastamento` = %s, `Inativo` = %s WHERE `CodDep` = %s",
            ["", 0, "Dep-00003"],
        ),
    ]
