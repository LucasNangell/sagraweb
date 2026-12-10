from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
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
        self.expired = False
        self.rounds = {}
        self.movements = []
        self.fail_next_update = False
        self.lock = RLock()
        self.rows = []

    def execute_query(self, sql, args):
        with self.lock:
            self.execute(sql, args)
            return self.fetchall()

    def execute_transaction(self, operations):
        with self.lock:
            snapshot = deepcopy((self.items, self.expired, self.rounds, self.movements))
            try:
                return [operation(self) for operation in operations]
            except Exception:
                self.items, self.expired, self.rounds, self.movements = snapshot
                raise

    def execute(self, sql, args):
        sql = " ".join(sql.split()).lower()
        if "from tabclienttokens" in sql:
            self.rows = [{"DataExpiracao": self.expired, "ID_Analise": 11, "Versao": "v9"}] if "token-valid" in args else []
        elif sql.startswith("select versao from tabanalises"):
            self.rows = [{"Versao": "v9"}]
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
        elif sql.startswith("update tabclienttokens"):
            self.expired = True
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
