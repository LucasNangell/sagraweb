"""Monitor contínuo da fila PrintQ; executado pelo NSSM no DEV ou produção."""
import logging
import os
import signal
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).absolute().parent
sys.path.insert(0, str(ROOT / "app" / "backend"))
from services.printq_queue_service import DEFAULT_PRINTED_PATH, read_printq_queue  # noqa: E402
from services.printq_monitor_store import database_snapshot, ensure_schema, record_error, update_snapshot  # noqa: E402
from services.printq_andamento_service import publish_changes  # noqa: E402
from system_watchdog_service import InstanceMutex  # noqa: E402


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log = logging.getLogger("printq_monitor")
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", signal.SIGTERM)):
        try:
            signal.signal(sig, lambda *_: stop.set())
        except (OSError, ValueError):
            pass
    mutex = InstanceMutex(r"Global\SagraPrintqMonitor-" + (os.getenv("ENV", "production").lower()))
    if not mutex.acquire():
        log.error("Outro monitor PrintQ já está em execução neste ambiente")
        return 2
    ready = False
    try:
        while not stop.is_set():
            try:
                if not ready:
                    ensure_schema()
                    ready = True
                snapshot = read_printq_queue()
                printed = read_printq_queue(os.getenv("SAGRA_CTP_PRINTED_XML") or DEFAULT_PRINTED_PATH)
                changes = update_snapshot(snapshot, printed_snapshot=printed, sync_history=True)
                try:
                    publish_changes(changes)
                except Exception:
                    log.exception("Falha no pós-processamento dos andamentos PrintQ já gravados")
            except Exception:
                log.exception("Falha no ciclo de monitoramento PrintQ")
                if ready:
                    try:
                        record_error()
                    except Exception:
                        log.exception("Falha ao registrar indisponibilidade no banco")
                ready = False
            stop.wait(2)
    finally:
        mutex.release()
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--check-since":
        from datetime import datetime, timezone
        data = database_snapshot()
        try:
            read_at = datetime.fromisoformat(data["meta"]["read_at"])
            started = datetime.fromisoformat(sys.argv[2])
            ok = not data["meta"]["error"] and read_at.astimezone(timezone.utc) >= started.astimezone(timezone.utc)
        except (TypeError, ValueError):
            ok = False
        raise SystemExit(0 if ok else 1)
    raise SystemExit(main())
