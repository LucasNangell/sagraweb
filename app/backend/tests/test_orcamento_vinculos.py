"""Vínculos de matéria-prima (aba Custos) e seed de insumos que não desfaz edições."""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import orcamento_schema
from configuracoes_permissions import configuration_api_tabs
from services import orcamento_vinculos_service as svc


# ------------------------------------------------------------------ seed / schema


class RecCursor:
    def __init__(self, fail_on: tuple[str, ...] = ()):
        self.sqls: list[str] = []
        self.fail_on = fail_on

    def execute(self, sql, params=None):
        flat = " ".join(sql.split())
        self.sqls.append(flat)
        if any(token in flat for token in self.fail_on):
            raise RuntimeError("ddl falhou")

    def fetchone(self):
        return {"n": 1, "COLUMN_NAME": "x", "INDEX_NAME": "x"}


def test_seed_nao_sobrescreve_insumo_editado_pelo_admin():
    cursor = RecCursor()
    orcamento_schema._seed_insumos(cursor)
    upserts = [s for s in cursor.sqls if s.startswith("INSERT INTO tab_orcamento_insumo")]
    assert len(upserts) == len(orcamento_schema._SEED_INSUMOS)
    sql = upserts[0]
    for campo in (
        "preco_bruto", "preco_unitario", "preco_bruto_digital", "preco_unitario_digital",
        "qtd_embalagem", "especificacao", "rendimento_a4",
    ):
        assert f"{campo}=IF(atualizado_por IS NULL, VALUES({campo}), {campo})" in sql
    assert "aliases_json=" not in sql.split("ON DUPLICATE KEY UPDATE", 1)[1]


def test_falha_nas_tabelas_de_vinculo_nao_derruba_schema(monkeypatch):
    cursor = RecCursor(fail_on=("tab_orcamento_vinculo_papel",))

    class FakeDb:
        @contextmanager
        def cursor(self):
            yield cursor

    monkeypatch.setattr(orcamento_schema, "Database", lambda: FakeDb())
    monkeypatch.setattr(
        "services.orcamento_passo_priors_seed.seed_orcamento_passos_priors_if_stale",
        lambda: None,
    )
    monkeypatch.setattr(
        "estoque_import_licitacoes.link_orcamento_insumos", lambda _c: 0
    )
    orcamento_schema.ensure_orcamento_schema()
    joined = "\n".join(cursor.sqls)
    assert "CREATE TABLE IF NOT EXISTS tab_orcamento_vinculo_acabamento" in joined
    assert "CREATE TABLE IF NOT EXISTS tab_orcamento_vinculo_papel" in joined


def test_parametro_liga_desliga_existe_e_vem_ligado():
    params = {chave: (valor, tipo) for chave, valor, tipo, _ in orcamento_schema._SEED_PARAMETROS}
    assert params["usar_vinculos_materia_prima"] == ("1", "bool")


def test_vinculos_sao_mysql_only():
    for ddl in (orcamento_schema._CREATE_VINCULO_PAPEL_SQL, orcamento_schema._CREATE_VINCULO_ACABAMENTO_SQL):
        assert "tabPapel" not in ddl
        assert "REFERENCES tab_orcamento_insumo(id)" in ddl


# ------------------------------------------------------------------ fake db


INSUMOS = {
    10: {"id": 10, "codigo": "p21", "categoria": "papel", "especificacao": "Papel Couchê fosco 115gr (66x96cm)", "ativo": 1},
    11: {"id": 11, "codigo": "p99", "categoria": "papel", "especificacao": "Papel inativo", "ativo": 0},
    20: {"id": 20, "codigo": "b1", "categoria": "bopp", "especificacao": "Bobina BOPP fosco", "ativo": 1},
}


class FakeDb:
    """Responde às consultas do serviço pelo trecho do SQL."""

    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []
        self.tx_calls: list[tuple[str, tuple]] = []
        self.vinculos_papel: dict[str, dict] = {}
        self.vinculos_acab: dict[int, dict] = {}
        self.catalog = {5: "acabamento", 6: "papel"}
        self.variacoes = {(50, 5)}

    def execute_query(self, sql, params=None):
        flat = " ".join(sql.split())
        params = tuple(params or ())
        self.calls.append((flat, params))
        if flat.startswith("SELECT id, codigo, categoria, especificacao, ativo FROM tab_orcamento_insumo"):
            item = INSUMOS.get(params[0])
            return [item] if item else []
        if flat.startswith("INSERT INTO tab_orcamento_vinculo_papel"):
            chave, rotulo, cod, insumo_id, origem, *_ = params
            prev = self.vinculos_papel.get(chave, {"id": len(self.vinculos_papel) + 1})
            self.vinculos_papel[chave] = {
                **prev, "papel_chave": chave, "papel_rotulo": rotulo, "cod_papel": cod,
                "insumo_id": insumo_id, "origem": origem,
            }
            return []
        if "FROM tab_orcamento_vinculo_papel v" in flat:
            rows = list(self.vinculos_papel.values())
            if "WHERE v.papel_chave" in flat:
                rows = [r for r in rows if r["papel_chave"] == params[0]]
            elif "WHERE v.id" in flat:
                rows = [r for r in rows if r["id"] == params[0]]
            return [self._papel_join(r) for r in rows]
        if flat.startswith("SELECT ID, Categoria FROM tabSystemCatalog"):
            cat = self.catalog.get(params[0])
            return [{"ID": params[0], "Categoria": cat}] if cat else []
        if flat.startswith("SELECT ID FROM tabSystemCatalogVariacao"):
            return [{"ID": params[0]}] if (params[0], params[1]) in self.variacoes else []
        if flat.startswith("SELECT id FROM tab_orcamento_vinculo_acabamento"):
            return [
                {"id": vid} for vid, v in self.vinculos_acab.items()
                if (v["catalog_id"], v["variacao_id"], v["insumo_id"]) == params
            ]
        if "FROM tab_orcamento_vinculo_acabamento v" in flat:
            rows = list(self.vinculos_acab.values())
            if "WHERE v.id" in flat:
                rows = [r for r in rows if r["id"] == params[0]]
            return [self._acab_join(r) for r in rows]
        if flat.startswith("UPDATE tab_orcamento_vinculo_acabamento SET catalog_id"):
            *vals, vid = params
            cid, var, iid, regra, fator, tec, ativo, _ponto = vals
            self.vinculos_acab[vid].update(
                catalog_id=cid, variacao_id=var, insumo_id=iid, regra=regra,
                fator=fator, tecnologia=tec, ativo=ativo,
            )
            return []
        if flat.startswith("DELETE FROM tab_orcamento_vinculo_papel"):
            self.vinculos_papel = {k: v for k, v in self.vinculos_papel.items() if v["id"] != params[0]}
            return []
        raise AssertionError(f"SQL inesperado: {flat}")

    def execute_transaction(self, ops):
        fake = self

        class Cur:
            lastrowid = 0

            def execute(self, sql, params=None):
                flat = " ".join(sql.split())
                fake.tx_calls.append((flat, tuple(params or ())))
                if flat.startswith("INSERT INTO tab_orcamento_vinculo_acabamento"):
                    cid, var, iid, regra, fator, tec, ativo, *_ = params
                    new_id = len(fake.vinculos_acab) + 1
                    fake.vinculos_acab[new_id] = {
                        "id": new_id, "catalog_id": cid, "variacao_id": var, "insumo_id": iid,
                        "regra": regra, "fator": fator, "tecnologia": tec, "ativo": ativo,
                    }
                    self.lastrowid = new_id
                else:
                    fake.execute_query(sql, params)

        cur = Cur()
        return [op(cur) for op in ops]

    @staticmethod
    def _papel_join(row):
        ins = INSUMOS.get(row["insumo_id"], {})
        return {
            **row,
            "insumo_codigo": ins.get("codigo"),
            "insumo_especificacao": ins.get("especificacao"),
            "insumo_ativo": ins.get("ativo"),
        }

    def _acab_join(self, row):
        ins = INSUMOS.get(row["insumo_id"], {})
        return {
            **row,
            "insumo_codigo": ins.get("codigo"),
            "insumo_especificacao": ins.get("especificacao"),
            "insumo_categoria": ins.get("categoria"),
            "insumo_ativo": ins.get("ativo"),
            "acabamento_rotulo": "Laminação" if row["catalog_id"] == 5 else None,
            "variacao_rotulo": "Fosca" if row["variacao_id"] == 50 else None,
        }


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDb()
    monkeypatch.setattr(svc, "db", fake)
    return fake


# ------------------------------------------------------------------ papel


def test_papel_chave_ignora_acento_caixa_e_espacos():
    assert svc.papel_chave("  Couchê   Fosco 115g ") == svc.papel_chave("couche fosco 115G")
    assert svc.papel_chave("") == ""


def test_salvar_vinculo_papel_grava_pela_chave_normalizada(fake_db):
    item = svc.salvar_vinculo_papel(papel_rotulo="  Couchê  Fosco 115g", insumo_id=10, ponto="918713")
    assert item["papel_rotulo"] == "Couchê Fosco 115g"
    assert item["papel_chave"] == "couche fosco 115g"
    assert item["insumo_codigo"] == "p21"
    # Mesmo papel escrito diferente troca o vínculo, sem duplicar.
    svc.salvar_vinculo_papel(papel_rotulo="COUCHE fosco 115g", insumo_id=10, ponto="918713")
    assert len(fake_db.vinculos_papel) == 1
    # Nada toca tabPapel.
    assert not any("tabPapel" in sql for sql, _ in fake_db.calls)


@pytest.mark.parametrize(
    "insumo_id, msg",
    [(20, "categoria papel"), (11, "inativo"), (999, "não encontrado")],
)
def test_salvar_vinculo_papel_valida_insumo(fake_db, insumo_id, msg):
    with pytest.raises(ValueError, match=msg):
        svc.salvar_vinculo_papel(papel_rotulo="Offset 75", insumo_id=insumo_id)


def test_salvar_vinculo_papel_rejeita_rotulo_vazio_e_origem_invalida(fake_db):
    with pytest.raises(ValueError, match="Informe"):
        svc.salvar_vinculo_papel(papel_rotulo="   ", insumo_id=10)
    with pytest.raises(ValueError, match="Origem"):
        svc.salvar_vinculo_papel(papel_rotulo="Offset 75", insumo_id=10, origem="robo")


def test_lote_e_tudo_ou_nada(fake_db):
    with pytest.raises(ValueError, match="repetido"):
        svc.salvar_vinculos_papel_lote(
            [
                {"papel_rotulo": "Couchê fosco 115", "insumo_id": 10},
                {"papel_rotulo": "couche FOSCO 115", "insumo_id": 10},
            ]
        )
    with pytest.raises(ValueError, match="categoria papel"):
        svc.salvar_vinculos_papel_lote(
            [
                {"papel_rotulo": "Couchê fosco 115", "insumo_id": 10},
                {"papel_rotulo": "BOPP", "insumo_id": 20},
            ]
        )
    assert fake_db.vinculos_papel == {}
    out = svc.salvar_vinculos_papel_lote(
        [
            {"papel_rotulo": "Couchê fosco 115", "insumo_id": 10, "origem": "sugerido"},
            {"papel_rotulo": "CF 115", "insumo_id": 10},
        ],
        ponto="1",
    )
    assert {v["papel_rotulo"] for v in out} == {"Couchê fosco 115", "CF 115"}
    assert len(fake_db.tx_calls) == 2


def test_status_dos_papeis(monkeypatch):
    insumo = {**INSUMOS[10], "aliases": ["cf 115"]}
    monkeypatch.setattr(
        svc,
        "_papeis_cadastro",
        lambda: [
            {"papel_rotulo": "Couchê Fosco 115g", "cod_papel": 7},
            {"papel_rotulo": "CF 115", "cod_papel": None},
            {"papel_rotulo": "Papel Vegetal", "cod_papel": 9},
        ],
    )
    monkeypatch.setattr(
        svc,
        "list_vinculos_papel",
        lambda: [
            {"papel_chave": "couche fosco 115g", "papel_rotulo": "Couchê Fosco 115g", "cod_papel": 7, "insumo_id": 10},
            {"papel_chave": "papel antigo", "papel_rotulo": "Papel Antigo", "cod_papel": None, "insumo_id": 10},
        ],
    )
    monkeypatch.setattr(svc, "_insumos_papel_ativos", lambda: [insumo])
    rows = {r["papel_rotulo"]: r for r in svc.list_papeis_status()}
    assert rows["Couchê Fosco 115g"]["status"] == "vinculado"
    assert rows["CF 115"]["status"] == "sugerido"
    assert rows["CF 115"]["sugestao"]["insumo_codigo"] == "p21"
    assert rows["Papel Vegetal"]["status"] == "sem_vinculo"
    assert rows["Papel Antigo"]["no_cadastro"] is False
    assert rows["Papel Antigo"]["status"] == "vinculado"


# ------------------------------------------------------------------ acabamento


def _acab(**over):
    base = {"catalog_id": 5, "variacao_id": 50, "insumo_id": 20, "regra": "laminacao_bopp", "fator": 1, "tecnologia": "qualquer"}
    base.update(over)
    return base


def test_criar_e_atualizar_vinculo_de_acabamento(fake_db):
    item = svc.salvar_vinculo_acabamento(**_acab(), ponto="1")
    assert item["acabamento_rotulo"] == "Laminação"
    assert item["variacao_rotulo"] == "Fosca"
    assert item["regra_label"].startswith("Laminação")
    upd = svc.salvar_vinculo_acabamento(vinculo_id=item["id"], **_acab(fator=2, tecnologia="offset"))
    assert upd["fator"] == 2.0 and upd["tecnologia"] == "offset"
    # Sem variação vira 0 no banco e None na resposta.
    geral = svc.salvar_vinculo_acabamento(**_acab(variacao_id=None))
    assert geral["variacao_id"] is None


def test_vinculo_de_acabamento_duplicado_e_recusado(fake_db):
    svc.salvar_vinculo_acabamento(**_acab())
    with pytest.raises(ValueError, match="já está vinculado"):
        svc.salvar_vinculo_acabamento(**_acab(regra="por_exemplar"))


@pytest.mark.parametrize(
    "over, msg",
    [
        ({"regra": "magica"}, "Regra"),
        ({"tecnologia": "laser"}, "Tecnologia"),
        ({"fator": -1}, "Fator"),
        ({"catalog_id": 6}, "não encontrado no catálogo"),
        ({"catalog_id": 404}, "não encontrado no catálogo"),
        ({"variacao_id": 51}, "Variação"),
        ({"insumo_id": 11}, "inativo"),
    ],
)
def test_validacoes_do_vinculo_de_acabamento(fake_db, over, msg):
    with pytest.raises(ValueError, match=msg):
        svc.salvar_vinculo_acabamento(**_acab(**over))


def test_atualizar_vinculo_inexistente_da_404(fake_db):
    with pytest.raises(KeyError):
        svc.salvar_vinculo_acabamento(vinculo_id=77, **_acab())


def test_load_vinculos_nunca_quebra_o_orcamento(monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("tabela ausente")

    monkeypatch.setattr(svc, "list_vinculos_papel", boom)
    monkeypatch.setattr(svc, "list_vinculos_acabamento", boom)
    assert svc.load_vinculos() == {"papel": {}, "acabamento": []}


# ------------------------------------------------------------------ rotas


@pytest.fixture
def client():
    from routers import custos_materia_prima_routes as routes
    from routers.admin_system_routes import require_admin_config_access
    from security.session_auth import SessionData

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[require_admin_config_access] = lambda: SessionData(
        ponto=918713, nome="Teste", ip="127.0.0.1", iat=0
    )
    return TestClient(app)


def test_rotas_sao_da_aba_custos():
    for path in (
        "/api/admin/system/custos/materia-prima/papeis",
        "/sagra/api/admin/system/custos/materia-prima/acabamentos/vinculos/1/excluir",
    ):
        assert configuration_api_tabs(path, "POST") == ("custos",)


def test_rotas_gravam_somente_por_post():
    from routers import custos_materia_prima_routes as routes

    metodos = {m for r in routes.router.routes for m in getattr(r, "methods", set())}
    assert metodos <= {"GET", "POST"}


def test_rota_vinculo_papel_repassa_ponto_e_trata_erros(client, monkeypatch):
    capturado = {}

    def fake_salvar(**kwargs):
        capturado.update(kwargs)
        if kwargs["insumo_id"] == 2:
            raise ValueError("O insumo b1 não é da categoria papel.")
        return {"id": 1, **kwargs}

    monkeypatch.setattr(svc, "salvar_vinculo_papel", fake_salvar)
    r = client.post(
        "/api/admin/system/custos/materia-prima/papeis/vinculos",
        json={"papel_rotulo": "Offset 75", "insumo_id": 1},
    )
    assert r.status_code == 200
    assert capturado["ponto"] == "918713" and capturado["origem"] == "manual"
    r = client.post(
        "/api/admin/system/custos/materia-prima/papeis/vinculos",
        json={"papel_rotulo": "Offset 75", "insumo_id": 2},
    )
    assert r.status_code == 400 and "categoria papel" in r.json()["detail"]


def test_rota_excluir_inexistente_da_404(client, monkeypatch):
    def fake_excluir(_vid):
        raise KeyError("x")

    monkeypatch.setattr(svc, "excluir_vinculo_acabamento", fake_excluir)
    r = client.post("/api/admin/system/custos/materia-prima/acabamentos/vinculos/9/excluir")
    assert r.status_code == 404


def test_rota_atualiza_insumo_por_post(client, monkeypatch):
    from services import orcamento_admin_service as adm

    recebido = {}

    def fake_upsert(**kwargs):
        recebido.update(kwargs)
        return {"id": kwargs["insumo_id"], "codigo": kwargs["codigo"]}

    monkeypatch.setattr(adm, "upsert_insumo", fake_upsert)
    r = client.post(
        "/api/admin/system/custos/materia-prima/insumos/3",
        json={"codigo": "p21", "categoria": "papel", "especificacao": "Couchê fosco 115", "preco_bruto": 300},
    )
    assert r.status_code == 200 and r.json()["item"]["id"] == 3
    assert recebido["ponto"] == "918713" and recebido["preco_bruto"] == 300


def test_erro_inesperado_nao_vaza_detalhe(client, monkeypatch):
    def boom():
        raise RuntimeError("senha=segredo")

    monkeypatch.setattr(svc, "list_papeis_status", boom)
    r = client.get("/api/admin/system/custos/materia-prima/papeis")
    assert r.status_code == 500 and "segredo" not in r.json()["detail"]
