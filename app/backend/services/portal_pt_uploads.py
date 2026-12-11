"""Persist the portal PT's destination and approved components per analysis."""
import json
import os
import re
from pathlib import Path

from database import db
from services.portal_pt_pdf import sha256_pdf


def ensure_portal_pt_upload_schema() -> None:
    db.execute_query(
        """
        CREATE TABLE IF NOT EXISTS tabPortalPtEnvios (
            NroProtocolo INT NOT NULL,
            AnoProtocolo INT NOT NULL,
            AnaliseId BIGINT NOT NULL,
            VersaoOrigem CHAR(64) CHARACTER SET ascii NOT NULL,
            Pasta VARCHAR(255) NOT NULL,
            Revisao INT NOT NULL,
            Arquivos LONGTEXT NOT NULL,
            CodStatus VARCHAR(32) DEFAULT NULL,
            PRIMARY KEY (NroProtocolo, AnoProtocolo, AnaliseId, VersaoOrigem)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
    )


def ensure_portal_pt_link_schema() -> None:
    columns = {
        row["Field"] for row in db.execute_query("SHOW COLUMNS FROM tabClientTokens")
    }
    additions = [
        definition
        for name, definition in (
            ("VersaoPortal", "ADD COLUMN VersaoPortal VARCHAR(255) CHARACTER SET utf8mb4 NULL"),
            ("ItensPortal", "ADD COLUMN ItensPortal LONGTEXT NULL"),
            ("RelatorioPortal", "ADD COLUMN RelatorioPortal LONGTEXT CHARACTER SET utf8mb4 NULL"),
        )
        if name not in columns
    ]
    if additions:
        db.execute_query("ALTER TABLE tabClientTokens " + ", ".join(additions))


def same_portal_revision(left: str, right: str) -> bool:
    left, right = (value.strip().casefold() for value in (left, right))
    if left == right:
        return True

    pattern = r"v?\s*(\d+)\b(?:\s*\(([^)]+)\))?"
    old, new = re.fullmatch(pattern, left), re.fullmatch(pattern, right)
    if not old or not new:
        return bool((old and old[2] == right) or (new and new[2] == left))
    if old[2] and new[2]:
        return old[2] == new[2]
    return int(old[1]) == int(new[1])


def load_round(key, cursor=None):
    sql = """
        SELECT Pasta, Revisao, Arquivos, CodStatus FROM tabPortalPtEnvios
        WHERE NroProtocolo=%s AND AnoProtocolo=%s AND AnaliseId=%s AND VersaoOrigem=%s
    """
    if cursor is not None:
        cursor.execute(sql + " FOR UPDATE", key)
        row = cursor.fetchone()
    else:
        rows = db.execute_query(sql, key)
        row = rows[0] if rows else None
    return {**row, "Arquivos": json.loads(row["Arquivos"])} if row else None


def registered_revisions(os_id: int, ano: int, cursor=None) -> dict[str, int]:
    sql = "SELECT Pasta, Revisao FROM tabPortalPtEnvios WHERE NroProtocolo=%s AND AnoProtocolo=%s"
    if cursor is None:
        rows = db.execute_query(sql, (os_id, ano))
    else:
        cursor.execute(sql, (os_id, ano))
        rows = cursor.fetchall()
    return {row["Pasta"].casefold(): int(row["Revisao"]) for row in rows}


def number_original_folders(folders, registered=None):
    """Keep the historical order for old folders and use the reserved revision for PT uploads."""
    registered = registered or {}
    reserved = {registered[folder.casefold()] for folder in folders if folder.casefold() in registered}
    revisions = {}
    next_version = 1
    for folder in folders:
        number = registered.get(folder.casefold())
        if number is None:
            while next_version in reserved:
                next_version += 1
            number = next_version
            next_version += 1
        revisions[number] = folder
    return dict(sorted(revisions.items()))


def choose_revision(folder_names, baseline: int) -> int:
    occupied = {name.casefold() for name in folder_names}
    revision = baseline + 1
    while f"original v{revision}" in occupied:
        revision += 1
    return revision


def reserve_round(cursor, key, folder: str, revision: int):
    cursor.execute(
        """
        INSERT INTO tabPortalPtEnvios
            (NroProtocolo, AnoProtocolo, AnaliseId, VersaoOrigem, Pasta, Revisao, Arquivos)
        VALUES (%s, %s, %s, %s, %s, %s, '{}')
        """,
        (*key, folder, revision),
    )
    return {"Pasta": folder, "Revisao": revision, "Arquivos": {}, "CodStatus": None}


def update_round(cursor, key, files, movement):
    cursor.execute(
        """
        UPDATE tabPortalPtEnvios SET Arquivos=%s, CodStatus=%s
        WHERE NroProtocolo=%s AND AnoProtocolo=%s AND AnaliseId=%s AND VersaoOrigem=%s
        """,
        (json.dumps(files, ensure_ascii=False), movement, *key),
    )


def publish_pdf(source: Path, directory: Path, name: str, digest: str, group: str, files: dict) -> str:
    """Move a validated copy into place and recover retries after a database failure."""
    stem = Path(name).stem
    component = re.sub(r"[^a-zA-Z0-9]+", "-", group).strip("-")[:20] or "componente"
    registered = {
        item.casefold(): key
        for key, entries in files.items()
        for item in entries
    }
    existing = {path.name.casefold(): path.name for path in directory.iterdir()}
    serial = 0
    while True:
        if serial == 0:
            candidate = name
        else:
            tag = f"{component}-{digest[:12]}" + (f"-{serial}" if serial > 1 else "")
            candidate = f"{stem[:150]} ({tag}).pdf"
        folded = candidate.casefold()
        path = directory / existing.get(folded, candidate)
        if folded not in registered or registered[folded] == group:
            if not path.exists():
                os.replace(source, path)
                return path.name
            if path.is_file() and not path.is_symlink() and sha256_pdf(path) == digest:
                return path.name
        serial += 1
