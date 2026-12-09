"""Schema: instâncias, config remota, grupos e dispositivos do letreiro WPF.

As tabelas de comandos remotos (tabLetreiroComando, tabLetreiroComandoJob e
tabLetreiroAjuste) foram descontinuadas; a remoção é manual em
``deploy/sql/letreiro_remove_comandos_remotos.sql``.
"""
from __future__ import annotations

import logging

from database import Database

logger = logging.getLogger(__name__)

CREATE_TAB_LETREIRO_INSTANCIA = """
CREATE TABLE IF NOT EXISTS tabLetreiroInstancia (
    HostName VARCHAR(128) NOT NULL,
    WindowsUser VARCHAR(128) NOT NULL,
    Nome VARCHAR(128) NOT NULL DEFAULT '',
    Setor VARCHAR(128) NOT NULL DEFAULT '',
    Version VARCHAR(32) NOT NULL DEFAULT '',
    Ponto VARCHAR(32) NOT NULL DEFAULT '',
    LastSeen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (HostName, WindowsUser),
    KEY idx_letreiro_instancia_seen (LastSeen)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

_TAB_LETREIRO_INSTANCIA_COLUMNS = (
    ("Nome", "VARCHAR(128) NOT NULL DEFAULT '' AFTER WindowsUser"),
    ("Setor", "VARCHAR(128) NOT NULL DEFAULT '' AFTER Nome"),
)

HOST_USER_PRIMARY_KEY = ("HostName", "WindowsUser")
_HOST_USER_PK_TABLES = ("tabLetreiroInstancia", "tabLetreiroConfig")

CREATE_TAB_LETREIRO_CONFIG = """
CREATE TABLE IF NOT EXISTS tabLetreiroConfig (
    HostName VARCHAR(128) NOT NULL,
    WindowsUser VARCHAR(128) NOT NULL,
    Payload JSON NOT NULL,
    UpdatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UpdatedBy VARCHAR(128) NOT NULL DEFAULT '',
    PRIMARY KEY (HostName, WindowsUser),
    KEY idx_letreiro_config_updated (UpdatedAt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

CREATE_TAB_LETREIRO_DISPOSITIVO = """
CREATE TABLE IF NOT EXISTS tabLetreiroDispositivo (
    Id INT NOT NULL AUTO_INCREMENT,
    HostName VARCHAR(128) NOT NULL,
    WindowsUser VARCHAR(128) NOT NULL,
    TokenHash CHAR(64) NOT NULL,
    Status VARCHAR(16) NOT NULL DEFAULT 'pendente',
    Version VARCHAR(32) NOT NULL DEFAULT '',
    CreatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CreatedIp VARCHAR(64) NOT NULL DEFAULT '',
    DecidedAt DATETIME NULL,
    DecidedBy VARCHAR(128) NOT NULL DEFAULT '',
    LastSeen DATETIME NULL,
    LastIp VARCHAR(64) NOT NULL DEFAULT '',
    PRIMARY KEY (Id),
    UNIQUE KEY uk_letreiro_dispositivo_token (TokenHash),
    KEY idx_letreiro_dispositivo_host (HostName, WindowsUser),
    KEY idx_letreiro_dispositivo_status (Status, CreatedAt)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

CREATE_TAB_LETREIRO_GRUPO = """
CREATE TABLE IF NOT EXISTS tabLetreiroGrupo (
    Id INT NOT NULL AUTO_INCREMENT,
    Nome VARCHAR(128) NOT NULL,
    CreatedBy VARCHAR(128) NOT NULL DEFAULT '',
    UpdatedBy VARCHAR(128) NOT NULL DEFAULT '',
    CreatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UpdatedAt DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (Id),
    UNIQUE KEY uk_letreiro_grupo_nome (Nome)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

CREATE_TAB_LETREIRO_GRUPO_MEMBRO = """
CREATE TABLE IF NOT EXISTS tabLetreiroGrupoMembro (
    GrupoId INT NOT NULL,
    HostName VARCHAR(128) NOT NULL,
    WindowsUser VARCHAR(128) NOT NULL,
    PRIMARY KEY (GrupoId, HostName, WindowsUser),
    KEY idx_letreiro_grupo_membro_host (HostName, WindowsUser),
    CONSTRAINT fk_letreiro_grupo_membro_grupo
        FOREIGN KEY (GrupoId) REFERENCES tabLetreiroGrupo (Id)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""


def _ensure_instancia_profile_columns(cursor) -> None:
    cursor.execute(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'tabLetreiroInstancia'
        """
    )
    existing = {row["COLUMN_NAME"] for row in cursor.fetchall()}
    for col_name, col_ddl in _TAB_LETREIRO_INSTANCIA_COLUMNS:
        if col_name in existing:
            continue
        cursor.execute(f"ALTER TABLE tabLetreiroInstancia ADD COLUMN {col_name} {col_ddl}")
        logger.info("tabLetreiroInstancia: coluna adicionada — %s", col_name)


def fetch_index_specs(rows) -> list[tuple[str, tuple[str, ...], int]]:
    grouped: dict[str, list[tuple[int, str]]] = {}
    non_unique: dict[str, int] = {}
    for row in rows or []:
        name = str(row["INDEX_NAME"])
        grouped.setdefault(name, []).append((int(row["SEQ_IN_INDEX"]), str(row["COLUMN_NAME"])))
        non_unique[name] = int(row["NON_UNIQUE"])
    return [
        (name, tuple(col for _, col in sorted(parts)), non_unique[name])
        for name, parts in grouped.items()
    ]


def needs_host_user_primary(indexes: list[tuple[str, tuple[str, ...], int]]) -> bool:
    for name, cols, _non_unique in indexes:
        if name == "PRIMARY":
            return cols != HOST_USER_PRIMARY_KEY
    return True


def hostname_only_unique_names(indexes: list[tuple[str, tuple[str, ...], int]]) -> list[str]:
    names: list[str] = []
    for name, cols, non_unique in indexes:
        if name == "PRIMARY" or non_unique != 0:
            continue
        if cols == ("HostName",):
            names.append(name)
    return names


def _fetch_table_indexes(cursor, table: str) -> list[tuple[str, tuple[str, ...], int]]:
    cursor.execute(
        """
        SELECT INDEX_NAME, COLUMN_NAME, SEQ_IN_INDEX, NON_UNIQUE
        FROM INFORMATION_SCHEMA.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
        ORDER BY INDEX_NAME, SEQ_IN_INDEX
        """,
        (table,),
    )
    return fetch_index_specs(cursor.fetchall())


def _ensure_host_user_primary(cursor, table: str) -> None:
    if table not in _HOST_USER_PK_TABLES:
        raise ValueError(f"Tabela letreiro inesperada: {table}")
    indexes = _fetch_table_indexes(cursor, table)
    dropped = False
    for name in hostname_only_unique_names(indexes):
        cursor.execute(f"ALTER TABLE {table} DROP INDEX `{name}`")
        logger.info("%s: índice único em HostName removido — %s", table, name)
        dropped = True
    if dropped:
        indexes = _fetch_table_indexes(cursor, table)
    if not needs_host_user_primary(indexes):
        return
    pk_exists = any(name == "PRIMARY" for name, _cols, _non_unique in indexes)
    if pk_exists:
        cursor.execute(
            f"ALTER TABLE {table} DROP PRIMARY KEY, ADD PRIMARY KEY (HostName, WindowsUser)"
        )
    else:
        cursor.execute(f"ALTER TABLE {table} ADD PRIMARY KEY (HostName, WindowsUser)")
    logger.info("%s: chave primária ajustada para (HostName, WindowsUser)", table)


def _ensure_last_seen_not_auto_update(cursor) -> None:
    cursor.execute(
        """
        SELECT EXTRA
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'tabLetreiroInstancia'
          AND COLUMN_NAME = 'LastSeen'
        """
    )
    row = cursor.fetchone()
    extra = str((row or {}).get("EXTRA") or "").lower()
    if "on update" not in extra:
        return
    cursor.execute(
        "ALTER TABLE tabLetreiroInstancia MODIFY LastSeen DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP"
    )
    logger.info("tabLetreiroInstancia: LastSeen sem ON UPDATE CURRENT_TIMESTAMP")


def ensure_letreiro_schema() -> None:
    db = Database()
    try:
        with db.cursor() as cursor:
            cursor.execute(CREATE_TAB_LETREIRO_INSTANCIA)
            cursor.execute(CREATE_TAB_LETREIRO_CONFIG)
            cursor.execute(CREATE_TAB_LETREIRO_DISPOSITIVO)
            cursor.execute(CREATE_TAB_LETREIRO_GRUPO)
            cursor.execute(CREATE_TAB_LETREIRO_GRUPO_MEMBRO)
            _ensure_instancia_profile_columns(cursor)
            _ensure_last_seen_not_auto_update(cursor)
            for table in _HOST_USER_PK_TABLES:
                _ensure_host_user_primary(cursor, table)
        logger.info("Schema letreiro verificado")
    except Exception as exc:
        logger.error("Erro ao garantir schema letreiro: %s", exc)
        raise
