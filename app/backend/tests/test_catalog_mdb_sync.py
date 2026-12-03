"""Fase 2 — cadastros novos da aba Sistema gravados no Access (docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md).

Cobre: política por lista (puro), fila/executor (MySQL e MDB simulados), regras no catálogo
(desligado = igual a antes) e uma integração real numa MDB temporária criada via DAO.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from services import catalog_mdb_policy as pol_mod
from services import catalog_mdb_sync_service as sync
from services import system_catalog_service as svc

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(autouse=True)
def _sem_banco(monkeypatch):
    """Nenhum teste aqui toca o MySQL real."""
    monkeypatch.setattr(sync, "ensure_schema", lambda: None)
    monkeypatch.setattr(sync, "_schema_ok", True)
    monkeypatch.setattr(svc, "ensure_system_catalog_schema", lambda: None)
    monkeypatch.setattr(sync, "acordar", MagicMock())
    monkeypatch.delenv("CATALOGO_MDB_MODO", raising=False)


def _modo(monkeypatch, valor, mdb_ligado=True):
    monkeypatch.setenv("CATALOGO_MDB_MODO", valor)
    monkeypatch.setattr(sync, "_mdb_ligado", lambda: mdb_ligado)


# --------------------------------------------------------------------------- política


def test_validar_rotulo_limite_caracteres_e_codificacao():
    setor = pol_mod.politica("setor")
    assert pol_mod.validar_rotulo(setor, "Acabamento") is None
    assert "20 caracteres" in pol_mod.validar_rotulo(setor, "x" * 21)
    assert "'" in pol_mod.validar_rotulo(setor, "D'Ávila")
    assert "#" in pol_mod.validar_rotulo(setor, "Setor #2")
    assert "caracteres que o Access" in pol_mod.validar_rotulo(setor, "Setor → 2")
    assert pol_mod.validar_rotulo(setor, "   ") == "Informe um nome válido."
    assert "16 caracteres" in pol_mod.validar_rotulo(pol_mod.politica("cor"), "Azul Royal Metálico")


def test_categoria_nao_aceita_inclusao():
    assert pol_mod.politica("categoria").permite_incluir is False
    assert pol_mod.politica("cliente") is None
    assert pol_mod.politica("acabamento") is None


def test_montar_linha_setor_vai_para_o_fim_e_sem_proximo_setor():
    setor = pol_mod.politica("setor")
    linha = pol_mod.montar_linha(setor, "Expedição", ["Setor", "SetorSeq", "ProxSetor"], {"SetorSeq": 21})
    assert linha == {"Setor": "Expedição", "SetorSeq": 22, "ProxSetor": 0}
    # Copiando de outra base: mantém campos, zera ProxSetor, código da própria base.
    modelo = {"Setor": "Expedição", "SetorSeq": 5, "ProxSetor": 7, "SoNoModelo": 1}
    linha = pol_mod.montar_linha(setor, "Expedição", ["Setor", "SetorSeq", "ProxSetor"], {"SetorSeq": 30}, modelo)
    assert linha == {"Setor": "Expedição", "SetorSeq": 31, "ProxSetor": 0}


def test_montar_linha_padroes_de_papel_formato_e_situacao():
    papel = pol_mod.montar_linha(pol_mod.politica("papel"), "Offset 90g",
                                 ["CodPapel", "Papel", "Seq", "Disponivel"], {"CodPapel": 40, "Seq": 3})
    assert papel == {"CodPapel": 41, "Papel": "Offset 90g", "Seq": 3, "Disponivel": True}
    formato = pol_mod.montar_linha(pol_mod.politica("formato"), "A5",
                                   ["CodFormato", "Formato", "Seq", "CabemNoA4"], {"CodFormato": 26, "Seq": 9})
    assert formato == {"CodFormato": 27, "Formato": "A5", "Seq": 10, "CabemNoA4": 1}
    sit = pol_mod.montar_linha(pol_mod.politica("situacao"), "Aguardando papel",
                               ["Situacao", "Seq", "ProxSit", "Ocultar"], {})
    assert sit == {"Situacao": "Aguardando papel", "Seq": 2, "ProxSit": 0, "Ocultar": False}


def test_backoff_cresce_e_estabiliza():
    assert [pol_mod.backoff_segundos(n) for n in (0, 1, 2, 3, 4, 5, 50)] == [15, 15, 60, 300, 900, 1800, 1800]


# --------------------------------------------------------------------------- modo / estado inicial


def test_estado_inicial_por_modo(monkeypatch):
    assert sync.modo() == "desligado"
    assert sync.estado_inicial("setor") == "nao_aplica"
    _modo(monkeypatch, "simulacao")
    assert sync.estado_inicial("setor") == "simulado"
    _modo(monkeypatch, "ativo")
    assert sync.estado_inicial("setor") == "pendente"
    assert sync.estado_inicial("cliente") == "nao_aplica"
    _modo(monkeypatch, "ativo", mdb_ligado=False)
    assert sync.estado_inicial("setor") == "nao_aplica"
    monkeypatch.setenv("CATALOGO_MDB_MODO", "qualquer")
    assert sync.modo() == "desligado"


def test_enfileirar_no_cursor():
    cur = MagicMock()
    assert sync.enfileirar_no_cursor(cur, 7, "setor", "Expedição", "pendente", ponto="1") is True
    assert cur.execute.call_args[0][1] == (7, "setor", "Expedição", "ativo", "pendente", "1")
    cur.reset_mock()
    assert sync.enfileirar_no_cursor(cur, 7, "setor", "X", "simulado", ponto=None) is True
    assert cur.execute.call_args[0][1][3:5] == ("simulacao", "simular")
    cur.reset_mock()
    for estado in ("legado", "nao_aplica", "sincronizado"):
        assert sync.enfileirar_no_cursor(cur, 7, "setor", "X", estado, ponto=None) is False
    cur.execute.assert_not_called()


# --------------------------------------------------------------------------- executor


class _Registro:
    def __init__(self):
        self.ops = []
        self.itens = []
        self.alertas = []
        self.incluidos = []


@pytest.fixture
def executor(monkeypatch):
    reg = _Registro()
    _modo(monkeypatch, "ativo")
    monkeypatch.setattr(sync, "_circuito_aberto", lambda: False)
    monkeypatch.setattr(sync, "_atualizar_op", lambda op_id, **c: reg.ops.append(c))
    monkeypatch.setattr(sync, "_estado_item", lambda cid, est: reg.itens.append((cid, est)))
    monkeypatch.setattr(sync, "_alertar", lambda op, exc: reg.alertas.append(str(exc)))
    monkeypatch.setattr(sync, "_ler_modelo", lambda c, p, n: (None, {b: False for b in sync.ORDEM_BASES}))
    return reg


CAMINHOS = {b: f"C:/x/{b}.mdb" for b in sync.ORDEM_BASES}


def _op(**extra):
    op = {"ID": 1, "CatalogID": 9, "Categoria": "setor", "Rotulo": "Expedição", "Estado": "pendente",
          "Tentativas": 0, "EstadoPorMdb": None, "AlertaEnviado": 0}
    op.update(extra)
    return op


def test_executor_inclui_nas_quatro_bases_na_ordem(monkeypatch, executor):
    modelos = []

    def incluir(caminho, pol, nome, modelo):
        executor.incluidos.append(caminho)
        modelos.append(modelo)
        return {"estado": "incluido", "linha": {"Setor": nome, "SetorSeq": 22, "ProxSetor": 0}}

    monkeypatch.setattr(sync, "incluir_na_base", incluir)
    assert sync.processar_operacao(_op(), CAMINHOS) == "concluido"
    assert executor.incluidos == [CAMINHOS[b] for b in ("os_atual", "papelaria", "papelaria_antiga", "os_antiga")]
    assert modelos[0] is None and modelos[1] == {"Setor": "Expedição", "SetorSeq": 22, "ProxSetor": 0}
    assert executor.itens == [(9, "sincronizado")]
    assert executor.ops[-1]["Estado"] == "concluido"


def test_executor_retoma_de_onde_parou(monkeypatch, executor):
    feito = json.dumps({"os_atual": {"estado": "incluido"}, "papelaria": {"estado": "ja_existia"}})
    monkeypatch.setattr(sync, "incluir_na_base",
                        lambda c, p, n, m: executor.incluidos.append(c) or {"estado": "incluido", "linha": {}})
    assert sync.processar_operacao(_op(EstadoPorMdb=feito), CAMINHOS) == "concluido"
    assert executor.incluidos == [CAMINHOS["papelaria_antiga"], CAMINHOS["os_antiga"]]


def test_executor_lock_espera_e_nao_mostra_o_item(monkeypatch, executor):
    def incluir(caminho, pol, nome, modelo):
        if caminho == CAMINHOS["papelaria"]:
            raise RuntimeError("Could not use; file already in use. (-1032)")
        return {"estado": "incluido", "linha": {"Setor": nome}}

    monkeypatch.setattr(sync, "incluir_na_base", incluir)
    monkeypatch.setattr(sync, "_classificar", lambda exc: "esperar")
    assert sync.processar_operacao(_op(), CAMINHOS) == "pendente"
    assert executor.itens == []  # continua pendente (invisível), sem virar falha
    ultimo = executor.ops[-1]
    assert ultimo["Estado"] == "pendente" and ultimo["Tentativas"] == 1 and ultimo["ProximaTentativaEm"]
    salvo = [o for o in executor.ops if "EstadoPorMdb" in o][-1]["EstadoPorMdb"]
    assert json.loads(salvo)["os_atual"]["estado"] == "incluido"
    assert executor.alertas == []


def test_executor_erro_definitivo_marca_falha_e_avisa(monkeypatch, executor):
    def incluir(caminho, pol, nome, modelo):
        raise sync.FalhaDefinitiva("campo inexistente")

    monkeypatch.setattr(sync, "incluir_na_base", incluir)
    assert sync.processar_operacao(_op(), CAMINHOS) == "falhou"
    assert executor.itens == [(9, "falhou")]
    assert executor.alertas and "campo inexistente" in executor.alertas[0]


def test_executor_mdb_desligado_nao_grava(monkeypatch, executor):
    monkeypatch.setattr(sync, "_mdb_ligado", lambda: False)
    monkeypatch.setattr(sync, "incluir_na_base", lambda *a: pytest.fail("não deveria gravar"))
    assert sync.processar_operacao(_op(), CAMINHOS) == "pendente"
    assert executor.itens == []


def test_executor_categoria_sem_inclusao_e_cancelada(monkeypatch, executor):
    monkeypatch.setattr(sync, "incluir_na_base", lambda *a: pytest.fail("não deveria gravar"))
    assert sync.processar_operacao(_op(Categoria="categoria"), CAMINHOS) == "cancelado"


def test_executor_simulacao_so_le(monkeypatch, executor):
    monkeypatch.setattr(sync, "simular", lambda c, p, n: {b: {"estado": "incluiria"} for b in sync.ORDEM_BASES})
    monkeypatch.setattr(sync, "incluir_na_base", lambda *a: pytest.fail("simulação não grava"))
    assert sync.processar_operacao(_op(Estado="simular"), CAMINHOS) == "simulado"
    assert executor.itens == []


# --------------------------------------------------------------------------- catálogo


def _db_catalogo(monkeypatch, *, linhas=(), dinamicos=()):
    db = MagicMock()
    linha_nova = {"ID": 42, "Categoria": "setor", "Rotulo": "Expedição", "Ativo": 1, "Ordem": 50,
                  "Origem": "catalog", "EstadoAccess": "pendente"}

    def query(sql, params=None):
        if "SELECT ID FROM tabSystemCatalog" in sql:
            return [] if "ORDER BY ID DESC" not in sql else [{"ID": 42}]
        if "SELECT *" in sql and "WHERE ID" in sql:
            return [linha_nova]
        if "SELECT *" in sql:
            return list(linhas)
        if "SELECT DISTINCT" in sql:
            return [{"v": v} for v in dinamicos]
        return None

    db.execute_query.side_effect = query

    def transacao(ops):
        cur = MagicMock()
        cur.lastrowid = 42
        return [op(cur) for op in ops]

    db.execute_transaction.side_effect = transacao
    monkeypatch.setattr(svc, "db", db)
    return db


def test_desligado_cria_como_antes_sem_validar(monkeypatch):
    db = _db_catalogo(monkeypatch)
    svc.create_catalog_item("setor", label="Nome bem maior que vinte caracteres")
    db.execute_transaction.assert_not_called()
    sync.acordar.assert_not_called()
    meta = svc.get_category_meta("setor")
    assert "limite" not in meta and "access" not in meta


def test_ativo_valida_tamanho_caracteres_e_duplicado(monkeypatch):
    _modo(monkeypatch, "ativo")
    _db_catalogo(monkeypatch, dinamicos=["Arte"])
    with pytest.raises(ValueError, match="20 caracteres"):
        svc.create_catalog_item("setor", label="Nome bem maior que vinte caracteres")
    with pytest.raises(ValueError, match="não aceita"):
        svc.create_catalog_item("setor", label="Arte|2")
    with pytest.raises(ValueError, match="já existe"):
        svc.create_catalog_item("setor", label="ARTE")
    with pytest.raises(ValueError, match="não podem ser incluídas"):
        svc.create_catalog_item("categoria", label="Nova")
    assert svc.get_category_meta("setor")["limite"] == 20


def test_ativo_inclui_com_fila_na_mesma_transacao(monkeypatch):
    _modo(monkeypatch, "ativo")
    db = _db_catalogo(monkeypatch)
    enfileirados = []
    monkeypatch.setattr(sync, "enfileirar_no_cursor",
                        lambda cur, cid, cat, rot, est, ponto=None: enfileirados.append((cid, cat, rot, est)))
    item = svc.create_catalog_item("setor", label="Expedição", updated_by_ponto="1")
    db.execute_transaction.assert_called_once()
    assert enfileirados == [(42, "setor", "Expedição", "pendente")]
    sync.acordar.assert_called_once()
    assert item["estado_access"] == "pendente"


def test_item_em_uso_aberto_pela_web_nao_vai_ao_access(monkeypatch):
    _modo(monkeypatch, "ativo")
    db = _db_catalogo(monkeypatch)
    svc.get_or_create_catalog_item("produto", "Folder")
    db.execute_transaction.assert_not_called()


def test_listas_escondem_item_aguardando_ou_com_falha(monkeypatch):
    linhas = [
        {"Rotulo": "Legado", "Ativo": 1, "EstadoAccess": "legado"},
        {"Rotulo": "Pronto", "Ativo": 1, "EstadoAccess": "sincronizado"},
        {"Rotulo": "Aguardando", "Ativo": 1, "EstadoAccess": "pendente"},
        {"Rotulo": "Falhou", "Ativo": 1, "EstadoAccess": "falhou"},
        {"Rotulo": "Antigo", "Ativo": 1},
    ]
    monkeypatch.setattr(svc, "_fetch_catalog_rows", lambda key: linhas)
    assert svc.merge_catalog_labels("produto", []) == ["Antigo", "Legado", "Pronto"]


def test_renomear_bloqueado_so_com_modulo_ligado(monkeypatch):
    linha = {"ID": 5, "Categoria": "setor", "Rotulo": "Arte", "Ativo": 1, "Ordem": 50, "Origem": "catalog"}
    monkeypatch.setattr(svc, "_get_catalog_row", lambda key, item_id: linha)
    _modo(monkeypatch, "ativo")
    with pytest.raises(ValueError, match="Renomear não é permitido"):
        svc.update_catalog_item("setor", 5, label="Arte Final")


def test_excluir_item_ja_enviado_ao_access_e_bloqueado(monkeypatch):
    db = _db_catalogo(monkeypatch)
    linha = {"ID": 5, "Categoria": "setor", "Rotulo": "Expedição", "Ativo": 1, "EstadoAccess": "sincronizado"}
    monkeypatch.setattr(svc, "_get_catalog_row", lambda key, item_id: linha)
    monkeypatch.setattr(sync, "ja_foi_ao_access", lambda cid: False)
    with pytest.raises(ValueError, match="Desative-o"):
        svc.delete_catalog_item("setor", 5)
    linha["EstadoAccess"] = "legado"
    monkeypatch.setattr(sync, "ja_foi_ao_access", lambda cid: True)
    with pytest.raises(ValueError, match="Desative-o"):
        svc.delete_catalog_item("setor", 5)
    assert not any("DELETE" in str(c.args[0]) for c in db.execute_query.call_args_list)


# --------------------------------------------------------------------------- script de inativação


def _script():
    sys.path.insert(0, str(ROOT / "scripts"))
    spec = importlib.util.spec_from_file_location("inativar_catalogo_fora_mdb",
                                                  ROOT / "scripts" / "inativar_catalogo_fora_mdb.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_inativacao_pega_so_ativos_ausentes_de_todas_as_bases():
    mod = _script()
    nomes = {"tabSetor": {"os_atual": ["Arte"], "papelaria": ["Expedição "], "papelaria_antiga": [], "os_antiga": []},
             "tabMaquinas": {}}
    catalogo = [
        {"ID": 1, "Categoria": "setor", "Rotulo": "arte", "Ativo": 1},            # existe (maiúscula)
        {"ID": 2, "Categoria": "setor", "Rotulo": "Expedição", "Ativo": 1},       # existe numa base
        {"ID": 3, "Categoria": "setor", "Rotulo": "Só na web", "Ativo": 1},       # inativar
        {"ID": 4, "Categoria": "setor", "Rotulo": "Já inativo", "Ativo": 0},
        {"ID": 5, "Categoria": "setor", "Rotulo": "Novo", "Ativo": 1, "EstadoAccess": "pendente"},
        {"ID": 6, "Categoria": "cliente", "Rotulo": "Fulano", "Ativo": 1},        # lista sem Access
        {"ID": 7, "Categoria": "maquina", "Rotulo": "Sem leitura", "Ativo": 1},   # tabela não lida
    ]
    assert [a["id"] for a in mod.escolher_inativacoes(catalogo, nomes)] == [3]


# --------------------------------------------------------------------------- integração (MDB real)


def _criar_mdb(caminho: Path) -> bool:
    try:
        import win32com.client  # noqa: F401

        eng = win32com.client.Dispatch("DAO.DBEngine.120")
        db = eng.CreateDatabase(str(caminho), ";LANGID=0x0409;CP=1252;COUNTRY=0")
        db.Execute("CREATE TABLE tabSetor (Setor TEXT(20) CONSTRAINT pk PRIMARY KEY, SetorSeq INTEGER, ProxSetor INTEGER)")
        db.Execute("INSERT INTO tabSetor (Setor, SetorSeq, ProxSetor) VALUES ('Arte', 1, 2)")
        db.Execute("INSERT INTO tabSetor (Setor, SetorSeq, ProxSetor) VALUES ('Impressão', 2, 0)")
        db.Close()
        return True
    except Exception:
        return False


def test_integracao_inclui_uma_vez_e_preserva_linhas_existentes(tmp_path):
    pytest.importorskip("pyodbc")
    caminho = tmp_path / "teste.mdb"
    if not _criar_mdb(caminho):
        pytest.skip("DAO/Access indisponível nesta máquina")
    import pyodbc

    setor = pol_mod.politica("setor")
    r1 = sync.incluir_na_base(str(caminho), setor, "Expedição", None)
    r2 = sync.incluir_na_base(str(caminho), setor, "EXPEDIÇÃO", None)  # Access ignora maiúsculas
    assert r1["estado"] == "incluido" and r1["linha"] == {"Setor": "Expedição", "SetorSeq": 3, "ProxSetor": 0}
    assert r2["estado"] == "ja_existia"
    conn = pyodbc.connect(rf"DRIVER={{Microsoft Access Driver (*.mdb, *.accdb)}};DBQ={caminho};", readonly=True)
    try:
        rows = conn.cursor().execute("SELECT Setor, SetorSeq, ProxSetor FROM tabSetor ORDER BY SetorSeq").fetchall()
    finally:
        conn.close()
    assert [tuple(r) for r in rows] == [("Arte", 1, 2), ("Impressão", 2, 0), ("Expedição", 3, 0)]
