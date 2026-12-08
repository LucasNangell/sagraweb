"""Persistência da fila PrintQ e dos tempos de gravação em UTC."""
import datetime as dt
import hashlib
import json

from database import db

UTC = dt.timezone.utc
STALE_SECONDS = 15


def ensure_schema():
    db.execute_query("""CREATE TABLE IF NOT EXISTS printq_monitor_state (
        id TINYINT NOT NULL PRIMARY KEY,
        last_success DATETIME(6) NULL,
        last_error VARCHAR(255) NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    db.execute_query("""CREATE TABLE IF NOT EXISTS printq_monitor_jobs (
        job_key CHAR(64) NOT NULL PRIMARY KEY,
        position INT NOT NULL,
        in_queue TINYINT(1) NOT NULL,
        status VARCHAR(100) NULL,
        started_at DATETIME(6) NULL,
        finished_at DATETIME(6) NULL,
        time_source VARCHAR(16) NULL,
        last_seen DATETIME(6) NOT NULL,
        data_json MEDIUMTEXT NOT NULL,
        INDEX idx_printq_current (in_queue, position),
        INDEX idx_printq_history (last_seen)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    db.execute_query("INSERT IGNORE INTO printq_monitor_state (id) VALUES (1)")


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, TypeError):
        return None


def _iso(value):
    return value.replace(tzinfo=UTC).isoformat() if value else None


def _key(ticket):
    if not ticket.get("name"):
        raise ValueError("Ticket sem nome no XML")
    identity = [ticket.get("name"), ticket.get("template"), ticket.get("created_at")]
    return hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode("utf-8")).hexdigest()


def update_snapshot(snapshot, now=None, printed_snapshot=None, *, sync_history=False):
    now = now or dt.datetime.now(UTC).replace(tzinfo=None)
    current = snapshot["tickets"]
    keys = [_key(ticket) for ticket in current]
    if len(keys) != len(set(keys)):
        raise ValueError("Tickets com identidade duplicada no XML")
    current_keys = set(keys)
    printed = (printed_snapshot or {}).get("tickets", [])
    printed_keys = [_key(ticket) for ticket in printed]
    if len(printed_keys) != len(set(printed_keys)):
        raise ValueError("Tickets com identidade duplicada no XML de gravados")
    entries = [(key, ticket, True) for key, ticket in zip(keys, current)]
    entries.extend((key, ticket, False) for key, ticket in zip(printed_keys, printed) if key not in current_keys)

    def apply(cursor):
        cursor.execute("SELECT last_success FROM printq_monitor_state WHERE id=1 FOR UPDATE")
        state = cursor.fetchone() or {}
        last_success = state.get("last_success")
        continuous = last_success is not None and 0 <= (now - last_success).total_seconds() <= STALE_SECONDS
        all_keys = [key for key, _, _ in entries]
        query = "SELECT job_key, status, in_queue, started_at, finished_at, time_source, last_seen, data_json FROM printq_monitor_jobs WHERE in_queue=1"
        if all_keys:
            query += " OR job_key IN (" + ",".join(["%s"] * len(all_keys)) + ")"
        cursor.execute(query, tuple(all_keys) if all_keys else None)
        previous = {row["job_key"]: row for row in cursor.fetchall()}
        from services.printq_andamento_service import restore_tracking, sync_andamentos_cursor

        for key, ticket, _ in entries:
            restore_tracking(ticket, previous.get(key) or {})
        changes = sync_andamentos_cursor(cursor, entries, now) if sync_history else []
        cursor.execute("UPDATE printq_monitor_jobs SET in_queue=0 WHERE in_queue=1")
        for position, (key, ticket, in_queue) in enumerate(entries):
            old = previous.get(key) or {}
            status = (ticket.get("status") or "").casefold()
            source_start = _parse_time(ticket.get("source_started_at"))
            started = source_start or old.get("started_at")
            source = "xml" if source_start else old.get("time_source")
            if not started and in_queue and status == "printing" and continuous and (old.get("status") or "").casefold() == "ready":
                started, source = now, "observado"
            printable = [p for p in ticket["paths"] if (p.get("print") or "true").casefold() != "false"]
            complete = status != "part printed" and bool(printable) and all((p.get("status") or "").casefold() == "printed" for p in printable)
            finish_times = [_parse_time(p.get("printed_at")) for p in printable]
            finish_times = [value for value in finish_times if value]
            finished = max(finish_times) if complete and finish_times else None
            if finished and started and finished < started:
                finished = None
            if not finished and complete and continuous and old.get("in_queue"):
                finished = old.get("finished_at") or now
                source = "observado"
            ticket["started_at"] = _iso(started)
            ticket["finished_at"] = _iso(finished)
            ticket["time_source"] = source
            cursor.execute("""INSERT INTO printq_monitor_jobs
                (job_key, position, in_queue, status, started_at, finished_at, time_source, last_seen, data_json)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE position=VALUES(position), in_queue=VALUES(in_queue), status=VALUES(status),
                started_at=VALUES(started_at), finished_at=VALUES(finished_at), time_source=VALUES(time_source),
                last_seen=VALUES(last_seen), data_json=VALUES(data_json)""",
                (key, position, in_queue, (ticket.get("status") or "")[:100] or None, started, finished, source,
                 now if in_queue or old.get("in_queue") or not old else old.get("last_seen") or now,
                 json.dumps(ticket, ensure_ascii=False)))
        cursor.execute("UPDATE printq_monitor_state SET last_success=%s, last_error=NULL WHERE id=1", (now,))
        return changes

    return db.execute_transaction([apply])[0]


def record_error():
    db.execute_query("UPDATE printq_monitor_state SET last_error=%s WHERE id=1", ("Falha ao ler a fila PrintQ.",))


def database_snapshot(now=None):
    now = now or dt.datetime.now(UTC).replace(tzinfo=None)
    try:
        state = db.execute_query("SELECT last_success, last_error FROM printq_monitor_state WHERE id=1")
        row = state[0] if state else {}
        last_success = row.get("last_success")
        if not last_success or (now - last_success).total_seconds() > STALE_SECONDS or row.get("last_error"):
            return {"tickets": [], "history": [], "meta": {"read_at": _iso(last_success), "error": "Monitor da fila PrintQ indisponível ou sem leitura recente."}}
        records = db.execute_query("SELECT data_json FROM printq_monitor_jobs WHERE in_queue=1 ORDER BY position")
        past = db.execute_query("SELECT data_json FROM printq_monitor_jobs WHERE in_queue=0 ORDER BY COALESCE(finished_at, last_seen) DESC LIMIT 100")
        tickets = [json.loads(record["data_json"]) for record in records]
        history = [json.loads(record["data_json"]) for record in past]
        return {"tickets": tickets, "history": history, "meta": {"read_at": _iso(last_success), "error": None}}
    except Exception:
        return {"tickets": [], "history": [], "meta": {"read_at": None, "error": "Não foi possível consultar o monitor PrintQ no banco."}}
