from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
from urllib.parse import urlparse
from pathlib import Path
from threading import RLock

import pikepdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import analise_routes as routes
from services import portal_pt_pdf, portal_pt_uploads


def print_pdf(*, feature=None):
    stream = BytesIO()
    with pikepdf.Pdf.new() as pdf:
        page = pdf.add_blank_page(page_size=(595, 842))
        if feature == "javascript":
            pdf.Root.OpenAction = pikepdf.Dictionary(S=pikepdf.Name.JavaScript, JS="void(0)")
        elif feature == "link":
            page.Annots = pikepdf.Array([pikepdf.Dictionary(
                Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link,
                Rect=[0, 0, 100, 100],
                A=pikepdf.Dictionary(S=pikepdf.Name.URI, URI="https://example.com"),
            )])
        elif feature == "embedded":
            pdf.attachments["nota.txt"] = b"exemplo sem conteudo ativo"
        elif feature == "external_stream":
            page.Contents.F = pikepdf.String("figura.bin")
        elif feature == "encrypted":
            pdf.save(stream, encryption=pikepdf.Encryption(owner="abc", user="def"))
            return stream.getvalue()
        pdf.save(stream)
    return stream.getvalue()


class PortalDatabase:
    def __init__(self):
        self.items = [
            {"ID": 1, "componenteOrigem": "Capa", "versaoOrigem": "v9"},
            {"ID": 2, "componenteOrigem": "Miolo", "versaoOrigem": "v9"},
            {"ID": 3, "componenteOrigem": "Encarte", "versaoOrigem": "v9", "corrigidoSefoc": 1},
            {"ID": 4, "componenteOrigem": "Outro", "versaoOrigem": "v8"},
        ]
        self.version = "v9"
        self.links = {"token-valid": {
            "ID": 1, "ID_Analise": 11, "Token": "token-valid",
            "DataExpiracao": None, "VersaoPortal": None, "ItensPortal": None,
        }}
        self.rounds = {}
        self.movements = []
        self.fail_next_update = False
        self.lock = RLock()
        self.rows = []

    def execute_query(self, sql, args=None):
        with self.lock:
            self.execute(sql, args)
            return self.fetchall()

    def execute_transaction(self, operations):
        with self.lock:
            snapshot = deepcopy((self.items, self.links, self.rounds, self.movements))
            try:
                return [operation(self) for operation in operations]
            except Exception:
                self.items, self.links, self.rounds, self.movements = snapshot
                raise

    def execute(self, sql, args):
        sql = " ".join(sql.split()).lower()
        if sql.startswith("select t.id_analise, t.dataexpiracao"):
            link = self.links.get(args[2]) if args[:2] == (31, 2026) else None
            self.rows = [{
                **link, "Versao": self.version, "VersaoLegada": "v9",
                "Substituido": not link["VersaoPortal"] and any(r["VersaoPortal"] for r in self.links.values()),
            }] if link else []
        elif sql.startswith("select id, token, dataexpiracao, itensportal"):
            self.rows = [row for row in reversed(self.links.values()) if row["VersaoPortal"]]
        elif sql.startswith("insert into tabclienttokens"):
            analysis, _, _, token, version, ids, report = args
            self.links[token] = {
                "ID": len(self.links) + 1, "ID_Analise": analysis, "Token": token, "DataExpiracao": None,
                "VersaoPortal": version, "ItensPortal": ids, "RelatorioPortal": report,
            }
        elif sql.startswith("update tabclienttokens set itensportal"):
            row = next(row for row in self.links.values() if row["ID"] == args[2])
            row.update(ItensPortal=args[0], RelatorioPortal=args[1])
        elif sql.startswith("select id, versao, componente from tabanalises"):
            self.rows = [{"ID": 11, "Versao": self.version, "Componente": "Capa"}]
        elif sql.startswith("select id, versao, componente, relatoriohtml"):
            self.rows = [{"ID": 11, "Versao": self.version, "Componente": "Capa", "RelatorioHTML": "HTML legado"}]
        elif sql.startswith("select versao from tabanalises"):
            self.rows = [{"Versao": self.version}]
        elif sql.startswith("update tabanalises set versao"):
            self.version = args[0]
        elif sql.startswith("update tabanalises set relatoriohtml") or sql.startswith("update tabprotocolos"):
            self.rows = []
        elif sql.startswith("select titulo, tipopublicacaolink"):
            self.rows = []
        elif sql.startswith("select i.id as uniqueid"):
            self.rows = [{**item, "uniqueId": item["ID"]} for item in deepcopy(self.items)]
        elif sql.startswith("select nroprotocolo from tabprotocolos"):
            self.rows = [{"NroProtocolo": 31}]
        elif sql.startswith("select i.id as item_id, i.componente as componenteorigem"):
            self.rows = [{**item, "item_id": item["ID"]} for item in deepcopy(self.items)]
        elif sql.startswith("select resolucaoobrigatoria"):
            self.rows = [
                {"ResolucaoObrigatoria": False, "Desconsiderado": item.get("desconsiderado"), "Resolver": item.get("resolver")}
                for item in self.items if item["ID"] == args[0] and args[1] == 11
            ]
        elif sql.startswith("update tabanaliseitens set desconsiderado"):
            next(item for item in self.items if item["ID"] == args[-2])["desconsiderado"] = True
        elif sql.startswith("select pasta, revisao from tabportalptenvios"):
            self.rows = [{"Pasta": row["Pasta"], "Revisao": row["Revisao"]} for row in self.rounds.values()]
        elif sql.startswith("select pasta, revisao, arquivos"):
            self.rows = [self.rounds[args]] if args in self.rounds else []
        elif sql.startswith("insert into tabportalptenvios"):
            self.rounds[args[:4]] = {"Pasta": args[4], "Revisao": args[5], "Arquivos": "{}", "CodStatus": None}
        elif sql.startswith("update tabportalptenvios"):
            if self.fail_next_update:
                self.fail_next_update = False
                raise OSError("MySQL unavailable")
            self.rounds[args[2:]].update(Arquivos=args[0], CodStatus=args[1])
        elif sql.startswith("update tabclienttokens set dataexpiracao"):
            self.links[args[-1]]["DataExpiracao"] = True
        else:
            raise AssertionError(sql)

    def fetchone(self):
        return deepcopy(self.rows[0]) if self.rows else None

    def fetchall(self):
        return deepcopy(self.rows)


@pytest.fixture
def portal(tmp_path, monkeypatch):
    db = PortalDatabase()
    monkeypatch.setattr(routes, "db", db)
    monkeypatch.setattr(portal_pt_uploads, "db", db)
    monkeypatch.setattr(routes, "_get_os_folder_path", lambda *_: str(tmp_path))
    monkeypatch.setattr(routes, "_refresh_analise_item_versao_column_flag", lambda: None)
    monkeypatch.setattr(routes, "_refresh_analise_item_corrigido_column_flag", lambda: None)
    monkeypatch.setattr(routes, "_analise_item_versao_column_exists", True)
    monkeypatch.setattr(routes, "_analise_item_corrigido_column_exists", True)
    monkeypatch.setattr(routes, "_notify_portal_upload_complete", lambda *_: None)
    monkeypatch.setattr(routes, "_analise_item_titulo_sql_parts", lambda: ("", ""))

    def add_movement(cursor, os_id, ano, status, sector, point, obs, **options):
        assert cursor is db
        db.movements.append((status, sector, obs, options))
        return "001312026-02"

    monkeypatch.setattr(routes, "add_movement_internal", add_movement)
    for name in ("Original", *(f"Original V{n}" for n in range(2, 10))):
        (tmp_path / name).mkdir()
    app = FastAPI()
    app.include_router(routes.router, prefix="/api")
    return TestClient(app), db, tmp_path


def upload(client, component, data, name="arte.pdf", token="token-valid"):
    return client.post(
        "/api/client/upload-files",
        data={"os_id": "31", "ano": "2026", "token": token, "ponto": "123456", "componente": component},
        files={"files": (name, data, "application/pdf")},
    )


@pytest.mark.parametrize(
    ("feature", "name"),
    [
        ("plain", "arte.png"), ("plain", "CON.pdf"), ("plain", "..\\arte.pdf"),
        ("fake", "arte.pdf"), ("broken", "arte.pdf"),
        ("javascript", "arte.pdf"), ("link", "arte.pdf"),
        ("embedded", "arte.pdf"), ("external_stream", "arte.pdf"), ("encrypted", "arte.pdf"),
    ],
)
def test_rejects_files_before_writing_to_network(portal, feature, name):
    client, db, folder = portal
    if feature == "fake":
        data = b"simulacao de arquivo com a extensao trocada"
    elif feature == "broken":
        data = b"%PDF-1.7\nsem uma estrutura PDF"
    else:
        data = print_pdf(feature=feature)
    before = sorted(folder.iterdir())
    response = upload(client, "Capa", data, name)
    assert response.status_code == 400, response.text
    assert not db.rounds and not db.movements
    assert sorted(folder.iterdir()) == before


def test_accepts_two_components_into_one_original_and_launches_once(portal):
    client, db, folder = portal
    data = print_pdf()
    first = upload(client, "Capa", data)
    assert first.status_code == 200, first.text
    assert first.json()["folder"] == "Original V10"
    assert first.json()["componentesEnviados"] == ["Capa"]
    assert not first.json()["portalComplete"] and not db.movements
    assert upload(client, "Encarte", data).status_code == 400
    second = upload(client, "Miolo", data)
    assert second.status_code == 200, second.text
    assert second.json()["folder"] == "Original V10"
    assert second.json()["portalComplete"]
    assert second.json()["componentesEnviados"] == ["Capa", "Miolo"]
    files = list((folder / "Original V10").iterdir())
    assert len(files) == 2 and all(p.suffix == ".pdf" and p.read_bytes() == data for p in files)
    assert db.movements == [("Saída p/", "SEFOC", "Analisar v10", {
        "prefix_obs_time": False, "conferencia_original": True,
    })]
    assert upload(client, "Miolo", data).status_code == 403
    assert len(db.movements) == 1
    assert Path(routes._resolve_original_folder_path(str(folder), "v10", os_id=31, ano=2026)) == folder / "Original V10"
    assert routes._resolve_version_display_label(2026, 31, "v10") == "v10 (Original V10)"


def test_approved_batch_with_failed_database_write_can_retry_into_same_folder(portal):
    client, db, folder = portal
    db.fail_next_update = True
    data = print_pdf()
    failed = upload(client, "Capa", data)
    assert failed.status_code == 503, failed.text
    assert len(db.rounds) == 1 and not db.movements
    retried = upload(client, "Capa", data)
    assert retried.status_code == 200, retried.text
    assert retried.json()["folder"] == "Original V10"
    assert list((folder / "Original V10").iterdir()) == [folder / "Original V10" / "arte.pdf"]


def test_simultaneous_uploads_for_two_components_share_round(portal):
    client, db, folder = portal
    data = print_pdf()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(upload, client, component, data, f"{component}.pdf") for component in ("Capa", "Miolo")]
        responses = [job.result() for job in jobs]
    assert [r.status_code for r in responses] == [200, 200]
    assert [r.json()["folder"] for r in responses] == ["Original V10", "Original V10"]
    assert len(db.movements) == 1
    assert {p.name for p in (folder / "Original V10").iterdir()} == {"Capa.pdf", "Miolo.pdf"}


def test_disregarding_last_uncovered_component_can_complete_an_active_round(portal):
    client, db, _ = portal
    assert upload(client, "Capa", print_pdf()).status_code == 200
    body = {"os_id": 31, "ano": 2026, "token": "token-valid", "ponto": "123456", "nome_cliente": "Teste", "id_item": 2}
    response = client.post("/api/client/desconsiderar-item", json=body)
    assert response.status_code == 200, response.text
    assert response.json() == {"moved": True, "portalComplete": True}
    assert db.movements[0][:3] == ("Saída p/", "SEFOC", "Analisar v10")


def test_enforces_sizes_and_reports_proxy_compatible_status(portal, monkeypatch):
    client, db, _ = portal
    assert portal_pt_pdf.MAX_UPLOAD_BYTES == 500 * 1024 * 1024
    monkeypatch.setattr(routes, "MAX_UPLOAD_BYTES", 10)
    response = upload(client, "Capa", print_pdf())
    assert response.status_code == 413, response.text
    assert not db.rounds


def test_existing_numeric_and_named_folders_keep_their_previous_labels():
    historical = ["Original", "Original 2025", "Original V10", "Original V4"]
    registered = {"original v12": 12}
    versions = portal_pt_uploads.number_original_folders(sorted([*historical, "Original V12"]), registered)
    assert versions == {1: historical[0], 2: historical[1], 3: historical[2], 4: historical[3], 12: "Original V12"}
    lookup = lambda: versions
    assert not routes._item_matches_analise_version("v1", "v12", lookup)
    assert routes._item_matches_analise_version("Original V10", "v3", lookup)
    assert routes._item_matches_analise_version("v3 (Original V10)", "v3", lookup)
    assert not routes._item_matches_analise_version("Original", "Original V10", lookup)



@pytest.mark.parametrize("feature", [None, "javascript"])
def test_drive_confirmation_uses_the_same_local_pdf_policy(portal, monkeypatch, feature):
    drive = pytest.importorskip("services.gdrive_portal_upload")
    from unittest.mock import Mock

    client, db, folder = portal
    data = print_pdf(feature=feature)
    service = Mock()
    monkeypatch.setattr(drive, "is_portal_gdrive_upload_enabled", lambda: True)
    monkeypatch.setattr(drive, "gdrive_config_ready", lambda: True)
    monkeypatch.setattr(drive, "get_drive_service", lambda: service)
    monkeypatch.setattr(drive, "get_staging_folder_id", lambda _: "staging")

    def fetch(_, file_id, folder_id, destination, **kwargs):
        assert (file_id, folder_id) == ("file", "staging")
        assert kwargs["expected_component"] == "Capa" and not kwargs["consume"]
        target = Path(destination)
        assert not target.is_relative_to(folder)
        target.write_bytes(data)

    monkeypatch.setattr(drive, "fetch_and_consume_staging_file", fetch)
    response = client.post("/api/client/upload-complete", json={
        "os_id": 31, "ano": 2026, "ponto": "123456", "token": "token-valid",
        "componente": "Capa", "files": [{"name": "capa.pdf", "drive_file_id": "file"}],
    })
    if feature:
        assert response.status_code == 400, response.text
        assert not db.rounds and not (folder / "Original V10").exists()
        service.files.assert_not_called()
    else:
        assert response.status_code == 200, response.text
        assert (folder / "Original V10" / "capa.pdf").read_bytes() == data
        service.files().delete.assert_called_once_with(fileId="file", supportsAllDrives=True)



def issue_from_classic(client, versao):
    response = client.post("/api/analise/2026/31/generate-link", json={"versao": versao, "usuario": "123456"})
    assert response.status_code == 200, response.text
    return urlparse(response.json()["url"]).path.split("/")[-1]


def portal_data(client, token):
    response = client.get("/api/analise/client/2026/31", params={"token": token})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def link_generation(portal, monkeypatch):
    from services import activation_email_service, analise_lab_report_service, pt_report_pdf_service

    client, db, folder = portal
    monkeypatch.setattr(activation_email_service, "resolve_link_web_base", lambda: "https://example.com")
    monkeypatch.setattr(routes, "get_session_from_request", lambda _: None)
    monkeypatch.setattr(routes, "log_link_generated_db", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "_persist_relatorio_analise", lambda *args, **kwargs: None)
    monkeypatch.setattr(routes, "build_consolidated_pt_inner_html", lambda *args, versao, **kw: f"<p>{versao}</p>")
    monkeypatch.setattr(pt_report_pdf_service, "refresh_pt_analysis_pdf", lambda *args, **kwargs: None)
    monkeypatch.setattr(analise_lab_report_service, "db", db)
    monkeypatch.setattr(analise_lab_report_service, "mirror_items_to_analise", lambda *args, **kwargs: 11)
    monkeypatch.setattr(
        analise_lab_report_service, "build_lab_consolidated_html",
        lambda *args, versao_label, **kwargs: f"<p>Lab {versao_label}</p>",
    )
    return client, db, folder


def test_new_version_gets_new_link_and_upload_round(link_generation):
    from services import analise_lab_report_service

    client, db, folder = link_generation
    first = issue_from_classic(client, "v9")
    assert issue_from_classic(client, "9") == first
    assert upload(client, "Capa", print_pdf(), token=first).status_code == 200

    db.items.append({"ID": 5, "componenteOrigem": "Capa", "versaoOrigem": "v10"})
    db.version = "v10"
    second_result = analise_lab_report_service.conclude(2026, 31, {"id": 1}, versao="v10")
    second = urlparse(second_result["url"]).path.split("/")[-1]
    assert second != first
    assert issue_from_classic(client, "v10") == second

    # Neither the new, mutable header nor the new report changes the old link.
    old = portal_data(client, first)
    assert [row["uniqueId"] for row in old["items"]] == [1, 2]
    assert old["relatorioHtml"] == "<p>9</p>"
    assert old["componentesEnviados"] == ["Capa"]
    assert not old["portalComplete"]
    current = portal_data(client, second)
    assert [row["uniqueId"] for row in current["items"]] == [5]
    assert current["componentesEnviados"] == []
    assert not current["portalComplete"]

    sent_old = upload(client, "Miolo", print_pdf(), token=first)
    assert sent_old.status_code == 200, sent_old.text
    assert sent_old.json()["folder"] == "Original V10"
    assert portal_data(client, first)["portalComplete"]
    assert not portal_data(client, second)["portalComplete"]
    sent_new = upload(client, "Capa", print_pdf(), token=second)
    assert sent_new.status_code == 200, sent_new.text
    assert sent_new.json()["portalComplete"]
    assert sent_new.json()["folder"] == "Original V11"
    assert [move[:3] for move in db.movements] == [
        ("Saída p/", "SEFOC", "Analisar v10"), ("Saída p/", "SEFOC", "Analisar v11"),
    ]


def test_completed_link_survives_and_new_problem_opens_another_round(link_generation):
    client, db, _ = link_generation
    old = issue_from_classic(client, "v9")
    for component in ("Capa", "Miolo"):
        assert upload(client, component, print_pdf(), token=old).status_code == 200
    assert issue_from_classic(client, "v9") == old

    db.items.append({"ID": 5, "componenteOrigem": "Capa", "versaoOrigem": "v9"})
    new = issue_from_classic(client, "v9")
    assert new != old
    assert issue_from_classic(client, "v9") == new
    assert portal_data(client, old)["portalComplete"]
    assert portal_data(client, new)["componentesEnviados"] == []
    assert upload(client, "Capa", print_pdf(), token=new).json()["folder"] == "Original V11"


def test_completed_legacy_token_is_not_reused_by_new_version(link_generation):
    client, db, _ = link_generation
    for component in ("Capa", "Miolo"):
        assert upload(client, component, print_pdf()).status_code == 200
    db.items.append({"ID": 5, "componenteOrigem": "Capa", "versaoOrigem": "v10"})
    token = issue_from_classic(client, "v10")
    assert token != "token-valid"
    assert portal_data(client, "token-valid")["portalComplete"]
    assert [row["uniqueId"] for row in portal_data(client, token)["items"]] == [5]
    assert upload(client, "Capa", print_pdf(), token=token).json()["portalComplete"]



def test_same_revision_reuses_link_when_folder_label_becomes_available(link_generation, monkeypatch):
    client, _, _ = link_generation
    with monkeypatch.context() as temporary:
        temporary.setattr(routes, "_resolve_version_display_label", lambda _ano, _os, version: version)
        first = issue_from_classic(client, "v9")
    assert issue_from_classic(client, "v9 (Original V9)") == first
    assert issue_from_classic(client, "9") == first


def test_public_indication_rewrite_keeps_token_on_local_urls_only():
    local = '<img src="/sagra/api/analise/item/12/indication/img.png">'
    external = '<img src="https://example.invalid/api/analise/item/12/indication/img.png">'
    relative_host = '<img src="//example.invalid/api/analise/item/12/indication/img.png">'
    assert "img.png?token=portal-token&os=31&ano=2026" in routes._rewrite_indication_urls_for_client(
        local, "portal-token", 31, 2026
    )
    assert routes._rewrite_indication_urls_for_client(external + relative_host, "portal-token", 31, 2026) == external + relative_host


def test_previous_public_resolution_route_cannot_modify_items(portal):
    client, _, _ = portal
    assert client.post("/api/client/resolver-item", json={"id_item": 1}).status_code == 404
    assert client.post("/api/analise/client/resolver-item", json={"id_item": 1}).status_code == 403



def test_legacy_link_cannot_follow_a_newer_draft(link_generation):
    client, db, _ = link_generation
    db.items.append({"ID": 5, "componenteOrigem": "Capa", "versaoOrigem": "v10"})
    db.version = "v10"
    previous = portal_data(client, "token-valid")
    assert [row["uniqueId"] for row in previous["items"]] == [1, 2]
    assert previous["relatorioHtml"] is None
    issue_from_classic(client, "v10")
    response = client.get("/api/analise/client/2026/31", params={"token": "token-valid"})
    assert response.status_code == 403
