"""Fila e catálogo MySQL, independentes da sessão em edição."""
from __future__ import annotations

import json
from uuid import uuid4

from database import db
from services.andamento_operacional import MIRROR_EXCLUDE_CLAUSE, ULTIMO_ORDER_BY_SQL

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabPreparacao (
    Ano INT NOT NULL,
    Os INT NOT NULL,
    Evento VARCHAR(100) NOT NULL,
    Tipo VARCHAR(12) NOT NULL,
    Versao INT NULL,
    Estado VARCHAR(16) NOT NULL DEFAULT 'pending',
    Reserva CHAR(32) NULL,
    Tentativas INT NOT NULL DEFAULT 0,
    Proxima DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    Catalogo JSON NULL,
    Erro VARCHAR(255) NULL,
    PRIMARY KEY (Ano, Os, Evento),
    KEY idx_lab_preparacao_estado (Estado, Proxima)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_DISK_SCHEMA = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabVolume (
    Ambiente VARCHAR(16) PRIMARY KEY,
    Nivel INT NOT NULL,
    Normal INT NOT NULL,
    Pendente BOOLEAN NOT NULL,
    Livre BIGINT NOT NULL,
    Total BIGINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def ensure_queue_schema(cursor) -> None:
    cursor.execute(_SCHEMA)
    cursor.execute(_DISK_SCHEMA)


def movements(cursor, ano: int, os_id: int) -> list[dict]:
    cursor.execute(
        f"""
        SELECT CodStatus, SituacaoLink, SetorLink, `Observaçao`
        FROM tabAndamento a
        WHERE a.AnoProtocoloLink = %s AND a.NroProtocoloLink = %s
          AND {MIRROR_EXCLUDE_CLAUSE}
        {ULTIMO_ORDER_BY_SQL}
        """,
        (ano, os_id),
    )
    return list(cursor.fetchall())


def discover_orders(cursor) -> list[tuple[int, int]]:
    cursor.execute(
        """
        SELECT DISTINCT AnoProtocoloLink AS Ano, NroProtocoloLink AS Os
        FROM tabAndamento
        WHERE `Data` >= CURRENT_DATE - INTERVAL 7 DAY
          AND ((SetorLink = 'SEFOC' AND SituacaoLink IN ('Saída p/', 'Em Execução', 'Recebido'))
            OR (SituacaoLink = 'Recebido' AND
              (SetorLink IN ('Expedição', 'Correspondência', 'SEDIR') OR SetorLink LIKE 'SEDIR %%')))
        UNION
        SELECT Ano, Os FROM tabAnaliseLabPreparacao
        WHERE Estado IN ('pending', 'running', 'closing') OR (Tipo = 'prepare' AND Estado = 'ready')
        """
    )
    return [(row["Ano"], row["Os"]) for row in cursor.fetchall()]


def enqueue(cursor, ano: int, os_id: int, event: str, kind: str, version: int | None) -> None:
    cursor.execute(
        """
        INSERT INTO tabAnaliseLabPreparacao (Ano, Os, Evento, Tipo, Versao)
        VALUES (%s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE Evento = VALUES(Evento)
        """,
        (ano, os_id, event, kind, version),
    )


def reserve(cursor, ano: int, os_id: int, event: str) -> str | None:
    token = uuid4().hex
    cursor.execute(
        """
        UPDATE tabAnaliseLabPreparacao
        SET Estado = 'running', Reserva = %s, Tentativas = Tentativas + 1,
            Proxima = TIMESTAMPADD(MINUTE, 4, NOW(6))
        WHERE Ano = %s AND Os = %s AND Evento = %s
          AND Estado IN ('pending', 'running') AND Proxima <= NOW(6)
        """,
        (token, ano, os_id, event),
    )
    return token if cursor.rowcount == 1 else None


def renew(cursor, ano: int, os_id: int, event: str, token: str) -> None:
    cursor.execute(
        """
        UPDATE tabAnaliseLabPreparacao SET Proxima = TIMESTAMPADD(MINUTE, 4, NOW(6))
        WHERE Ano = %s AND Os = %s AND Evento = %s AND Reserva = %s
          AND Estado = 'running' AND Proxima > NOW(6)
        """,
        (ano, os_id, event, token),
    )
    if cursor.rowcount != 1:
        raise OSError("A reserva da preparação mudou ou venceu.")


def finish(cursor, ano: int, os_id: int, event: str, token: str, *, catalog: dict | None, error: str | None = None, terminal: bool = False) -> bool:
    state = "ready" if error is None else "error" if terminal else "pending"
    cursor.execute(
        """
        UPDATE tabAnaliseLabPreparacao
        SET Estado = %s, Catalogo = %s, Erro = %s, Reserva = NULL,
            Proxima = TIMESTAMPADD(SECOND, LEAST(300, 5 * Tentativas), NOW(6))
        WHERE Ano = %s AND Os = %s AND Evento = %s AND Reserva = %s
          AND Estado = 'running' AND Proxima > NOW(6)
        """,
        (state, json.dumps(catalog) if catalog is not None else None, error, ano, os_id, event, token),
    )
    return cursor.rowcount == 1


def read_catalog(ano: int, os_id: int, *, for_cleanup: bool = False, cursor=None) -> list[dict]:
    state_filter = "Estado IN ('ready', 'closing')" if for_cleanup else "Estado NOT IN ('closed', 'closing')"
    limit = "" if for_cleanup else "LIMIT 20"
    sql = f"""
        SELECT Evento, Versao, Estado, Catalogo, Erro
        FROM tabAnaliseLabPreparacao
        WHERE Ano = %s AND Os = %s AND Tipo = 'prepare' AND {state_filter}
        ORDER BY CAST(SUBSTRING_INDEX(Evento, '-', -1) AS UNSIGNED) DESC, Proxima DESC, Evento DESC
        {limit}
        """
    if cursor is None:
        rows = db.execute_query(sql, (ano, os_id))
    else:
        cursor.execute(sql, (ano, os_id))
        rows = cursor.fetchall()
    for row in rows:
        if isinstance(row["Catalogo"], str):
            row["Catalogo"] = json.loads(row["Catalogo"])
    return list(rows)


def read_ready_catalog(ano: int, os_id: int, event: str) -> dict | None:
    rows = db.execute_query(
        """
        SELECT Catalogo FROM tabAnaliseLabPreparacao
        WHERE Ano = %s AND Os = %s AND Evento = %s AND Tipo = 'prepare' AND Estado = 'ready'
        """,
        (ano, os_id, event),
    )
    if not rows:
        return None
    catalog = rows[0]["Catalogo"]
    return json.loads(catalog) if isinstance(catalog, str) else catalog
