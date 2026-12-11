import json
from unittest.mock import Mock

from routers import analise_routes
from services import analise_file_reviews


REVIEW = {
    "pasta": "Original V2",
    "arquivos": [{"nome": "Capa.pdf", "componente": "Capa", "semProblemas": True}],
}


def test_full_analysis_reads_only_that_analysis_file_reviews(monkeypatch):
    def query(sql, params):
        if sql.startswith("SELECT ID, Versao, Componente"):
            assert params == (1818, 2026)
            return [{"ID": 19, "Versao": "v2", "Componente": "Capa"}]
        if "FROM tabAnaliseArquivosRevisados" in sql:
            assert params == (19,)
            return [{"Pasta": REVIEW["pasta"], "Arquivos": json.dumps(REVIEW["arquivos"])}]
        if "FROM tabAnaliseItens" in sql:
            return []
        raise AssertionError(sql)

    monkeypatch.setattr(analise_routes.db, "execute_query", query)
    monkeypatch.setattr(analise_routes, "_refresh_analise_item_versao_column_flag", Mock())
    monkeypatch.setattr(analise_routes, "_refresh_analise_item_corrigido_column_flag", Mock())
    monkeypatch.setattr(analise_routes, "_analise_item_titulo_sql_parts", lambda: ("i.ID", ""))

    assert analise_routes.get_full_analysis(2026, 1818)["revisoesArquivos"] == [REVIEW]


def test_execution_stores_file_review_with_movement(monkeypatch):
    cursor = Mock()
    cursor.fetchone.return_value = {"ID": 19}
    db = analise_routes.db
    monkeypatch.setattr(db, "execute_transaction", lambda operations: [operations[0](cursor)])
    monkeypatch.setattr(analise_routes, "add_movement_internal", lambda *args: "123")
    monkeypatch.setattr(analise_routes, "_push_movement_to_mdb", Mock())
    monkeypatch.setattr("routers.realtime.broadcast_os_system_update", Mock())

    result = analise_routes.register_execution_movement(
        analise_routes.ExecutionMovementRequest(
            os_id=1818, ano=2026, ponto="918713", observacao="Dar prosseguimento.",
            revisao_arquivos=REVIEW,
        )
    )

    assert result["cod_status"] == "123"
    sql, params = cursor.execute.call_args.args
    assert "ON DUPLICATE KEY UPDATE" in sql
    analysis_id, folder, files, _ = params
    assert (analysis_id, folder, json.loads(files)) == (19, "original v2", REVIEW["arquivos"])


def test_pt_link_records_the_review_even_when_reusing_the_current_link(monkeypatch):
    cursor = Mock()
    cursor.fetchall.return_value = [{
        "ID": 2, "Token": "existing", "DataExpiracao": None, "VersaoPortal": "v2 (Original V2)"
    }]
    monkeypatch.setattr(
        analise_routes.db, "execute_transaction", lambda operations: [operations[0](cursor)]
    )
    monkeypatch.setattr(analise_routes, "_require_portal_os", Mock())
    monkeypatch.setattr(analise_routes, "_resolve_version_display_label", lambda *args: args[-1])
    monkeypatch.setattr(analise_routes, "_portal_upload_items", lambda *args, **kwargs: [])

    token = analise_routes._issue_client_pt_link(
        1818, 2026, 19, "v2 (Original V2)", "", analise_file_reviews.AnaliseFileReview(**REVIEW)
    )

    assert token == "existing"
    saved = cursor.execute.call_args_list[0].args
    assert "INSERT INTO tabAnaliseArquivosRevisados" in saved[0]
    assert json.loads(saved[1][2]) == REVIEW["arquivos"]
