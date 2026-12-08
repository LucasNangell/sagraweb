"""Exigência por produto e bloqueio antes de gravar andamentos ao SEFOC."""
from __future__ import annotations

import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from services.os_maquina_obrigatoria_service import validate_maquina_saida_sefoc


class Cursor:
    def __init__(self, connection):
        self.raw = connection.cursor()
        self.queries = []

    def execute(self, sql, params=()):
        self.queries.append(sql)
        self.raw.execute(sql.replace("%s", "?"), params)

    def fetchall(self):
        return [dict(row) for row in self.raw.fetchall()]

    def fetchone(self):
        row = self.raw.fetchone()
        return dict(row) if row is not None else None


@pytest.fixture
def catalog_db():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE tabSystemCatalog (Categoria TEXT, Rotulo TEXT, MaquinaObrigatoria INTEGER);
        CREATE TABLE tabDetalhesServico (
            NroProtocoloLinkDet INTEGER, AnoProtocoloLinkDet INTEGER,
            TipoPublicacaoLink TEXT, MaquinaLink TEXT
        );
        INSERT INTO tabSystemCatalog VALUES ('produto', 'Folder', 1);
    """)
    yield connection
    connection.close()


@pytest.mark.parametrize("maquina", [None, "", "  ", "Ignorada", " ignorada ", "IGNORADA"])
def test_missing_machine_blocks_with_instructions(catalog_db, maquina):
    catalog_db.execute("INSERT INTO tabDetalhesServico VALUES (42, 2026, 'Folder', ?)", (maquina,))
    with pytest.raises(HTTPException) as error:
        validate_maquina_saida_sefoc(Cursor(catalog_db), 42, 2026, "Saída p/", "SEFOC")
    assert error.value.status_code == 400
    assert error.value.detail["code"] == "MAQUINA_OBRIGATORIA"
    assert error.value.detail["nr_os"] == 42
    assert error.value.detail["ano"] == 2026
    assert "Defina a máquina" in error.value.detail["message"]
    assert "SEGEP" in error.value.detail["message"]


@pytest.mark.parametrize("maquina", ["SM 74", "Impressora Digital", "  SM 74  "])
def test_real_machine_allows_exit(catalog_db, maquina):
    catalog_db.execute("INSERT INTO tabDetalhesServico VALUES (42, 2026, 'Folder', ?)", (maquina,))
    validate_maquina_saida_sefoc(Cursor(catalog_db), 42, 2026, "Saída p/", "SEFOC")


def test_optional_product_and_other_os_do_not_block(catalog_db):
    catalog_db.executescript("""
        INSERT INTO tabDetalhesServico VALUES (42, 2026, 'Folder', NULL);
        INSERT INTO tabDetalhesServico VALUES (43, 2026, 'Folder', 'SM 74');
        INSERT INTO tabDetalhesServico VALUES (44, 2026, 'Outro', NULL);
        INSERT INTO tabDetalhesServico VALUES (43, 2025, 'Folder', NULL);
    """)
    for nro in (43, 44):
        validate_maquina_saida_sefoc(Cursor(catalog_db), nro, 2026, "Saída p/", "SEFOC")
    catalog_db.execute("UPDATE tabSystemCatalog SET MaquinaObrigatoria = 0")
    validate_maquina_saida_sefoc(Cursor(catalog_db), 42, 2026, "Saída p/", "SEFOC")


@pytest.mark.parametrize("situacao,setor", [("Saída p/", "SEGEP"), ("Recebido", "SEFOC"), ("Em Execução", "SEFOC")])
def test_other_transitions_do_not_query_machine(situacao, setor):
    cursor = MagicMock()
    validate_maquina_saida_sefoc(cursor, 42, 2026, situacao, setor)
    cursor.execute.assert_not_called()


@pytest.mark.parametrize("operation", ["add", "update", "replicate", "sub_os", "operacional"])
def test_history_endpoints_reject_before_any_write(monkeypatch, catalog_db, operation):
    from routers import os_routes as routes
    from services import os_componentes_service, os_edit_lock_service, os_protocolo_guard, os_vinculo_grupo_service

    catalog_db.execute("INSERT INTO tabDetalhesServico VALUES (42, 2026, 'Folder', 'Ignorada')")
    cursor = Cursor(catalog_db)
    monkeypatch.setattr(routes.db, "execute_transaction", lambda operations: [op(cursor) for op in operations])
    monkeypatch.setattr(os_edit_lock_service, "enforce_interactive_lock", lambda *args: None)
    monkeypatch.setattr(os_protocolo_guard, "require_protocolo_mysql", lambda nro, ano: ano)
    monkeypatch.setattr(os_componentes_service, "os_has_active_componentes", lambda *args: False)
    monkeypatch.setattr(os_componentes_service, "count_sub_os", lambda *args: 0)
    monkeypatch.setattr(os_componentes_service, "get_sub_os", lambda *args: {"id": 7})
    monkeypatch.setattr(os_componentes_service, "is_os_frozen", lambda *args, **kwargs: (False, ""))
    monkeypatch.setattr(os_vinculo_grupo_service, "get_connected_os_members", lambda *args: [{"numero": 42, "ano": 2026}])
    request = MagicMock()
    payload = {"situacao": "Saída p/", "setor": "SEFOC", "usuario": "918713", "obs": ""}
    with pytest.raises(HTTPException) as error:
        if operation == "add":
            routes.add_os_history(2026, 42, routes.HistoryItem(**payload), request)
        elif operation == "update":
            routes.update_os_history(2026, 42, routes.HistoryUpdateItem(**payload, cod_status="000422026-01"), request)
        elif operation == "replicate":
            routes.replicate_history(2026, 42, routes.HistoryItem(**payload), request)
        elif operation == "sub_os":
            os_componentes_service.add_sub_os_history(nro=42, ano=2026, sub_os_id=7, **payload)
        else:
            from services.andamento_operacional import insert_andamento_as_ultimo

            insert_andamento_as_ultimo(cursor, cod_status="000422026-01", nro=42, ano=2026,
                                      situacao=payload["situacao"], setor=payload["setor"], obs="", ponto="918713")
    assert error.value.status_code == 400
    assert "SEGEP" in error.value.detail["message"]
    assert all(sql.lstrip().startswith("SELECT") for sql in cursor.queries)


@pytest.mark.parametrize("already_in_catalog", [False, True])
def test_configuration_persists_and_reloads_for_usage_and_catalog(monkeypatch, already_in_catalog):
    from services import system_catalog_service as catalog

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        CREATE TABLE tabSystemCatalog (
            ID INTEGER PRIMARY KEY AUTOINCREMENT, Categoria TEXT, Rotulo TEXT,
            MaquinaObrigatoria INTEGER NOT NULL DEFAULT 0,
            Ativo INTEGER NOT NULL DEFAULT 1, Ordem INTEGER DEFAULT 50,
            Origem TEXT DEFAULT 'catalog', AtualizadoPorPonto TEXT,
            EstadoAccess TEXT DEFAULT 'legado'
        );
        CREATE TABLE tabDetalhesServico (TipoPublicacaoLink TEXT);
        INSERT INTO tabDetalhesServico VALUES ('Folder');
    """)
    if already_in_catalog:
        connection.execute("INSERT INTO tabSystemCatalog (Categoria, Rotulo, Ativo) VALUES ('produto', 'Folder', 0)")

    def query(sql, params=()):
        return [dict(row) for row in connection.execute(sql.replace("%s", "?"), params).fetchall()]

    monkeypatch.setattr(catalog, "db", SimpleNamespace(execute_query=query))
    monkeypatch.setattr(catalog, "_ensure_schema", lambda: None)
    monkeypatch.setattr(catalog.mdb_sync, "schema_ok", lambda: False)
    try:
        assert catalog.list_admin_items("produto")[0]["maquina_obrigatoria"] is False
        for checked in (True, False):
            result = catalog.set_produto_maquina_obrigatoria("Folder", checked, updated_by_ponto="918713")
            assert result["maquina_obrigatoria"] is checked
            assert result["active"] is (not already_in_catalog)
            assert result["updated_by_ponto"] == "918713"
            assert catalog.list_admin_items("produto")[0]["maquina_obrigatoria"] is checked
        assert connection.execute("SELECT COUNT(*) FROM tabSystemCatalog").fetchone()[0] == 1
    finally:
        connection.close()


def test_configuration_post_requires_permission_and_receives_checkbox(monkeypatch):
    from fastapi import Request
    from pydantic import ValidationError
    from routers import admin_system_routes as routes
    from services import system_catalog_service as catalog

    session = SimpleNamespace(ponto=918713)
    path = "/api/admin/system/catalog/produto/maquina-obrigatoria"
    route = next(route for route in routes.router.routes if route.path == path)
    assert route.methods == {"POST"}
    assert any(dep.call is routes.require_admin_config_access for dep in route.dependant.dependencies)
    assert any(dep.call is routes.require_session for dep in route.dependant.dependencies)
    request = Request({"type": "http", "method": "POST", "path": path, "headers": []})
    access = MagicMock(side_effect=HTTPException(status_code=403, detail="Sem permissão"))
    monkeypatch.setattr(routes, "require_configuration_access", access)
    setter = MagicMock(return_value={"id": 7, "maquina_obrigatoria": True})
    monkeypatch.setattr(catalog, "set_produto_maquina_obrigatoria", setter)
    with pytest.raises(HTTPException) as error:
        routes.require_admin_config_access(request, session)
    assert error.value.status_code == 403
    access.assert_called_once_with(request, session, "sistema")
    setter.assert_not_called()

    response = routes.set_produto_maquina_obrigatoria(
        routes.ProdutoMaquinaObrigatoriaRequest(label="Folder", maquina_obrigatoria=True), session,
    )
    assert response["item"]["maquina_obrigatoria"] is True
    setter.assert_called_once_with("Folder", True, updated_by_ponto="918713")
    with pytest.raises(ValidationError):
        routes.ProdutoMaquinaObrigatoriaRequest(label="Folder")
