"""Worker de preparação. A API consulta somente o catálogo publicado."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import time
from pathlib import Path

from config_manager import config_manager
from database import db
from services import analise_lab_queue as queue
from services import analise_lab_fleet as fleet
from services.analise_lab_archive import _within, archive_root, capacity, capacity_transition, os_path
from services.analise_lab_preprocess import classify_movement, list_original_pdfs, prepare_catalog

logger = logging.getLogger(__name__)


def _update_capacity(cursor, root, environment, reserve, *, test_recipient=None):
    if test_recipient is not None and environment != "development":
        raise ValueError("O destinatário de teste só pode ser usado em DEV.")
    sample = capacity(root)
    cursor.execute("SELECT Nivel, Normal, Pendente FROM tabAnaliseLabVolume WHERE Ambiente = %s", (environment,))
    previous = cursor.fetchone() or {"Nivel": 0, "Normal": 0, "Pendente": False}
    level, normal_count, changed = capacity_transition(sample, reserve, previous["Nivel"], previous["Normal"])
    pending = changed or previous["Pendente"]
    cursor.execute(
        """
        INSERT INTO tabAnaliseLabVolume (Ambiente, Nivel, Normal, Pendente, Livre, Total)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE Nivel = VALUES(Nivel), Normal = VALUES(Normal),
          Pendente = VALUES(Pendente), Livre = VALUES(Livre), Total = VALUES(Total)
        """,
        (environment, level, normal_count, pending, sample.free, sample.total),
    )
    if pending:
        from services.support_settings import list_admin_notify_pontos
        from services.notification_push_service import push_user_notification

        message = (
            f"Análise Lab {environment} · {root.drive} · "
            f"{['espaço normalizado', 'aviso de espaço', 'espaço crítico', 'fila pausada'][level]} · "
            f"{sample.free / 1024 ** 3:.1f} de {sample.total / 1024 ** 3:.1f} GiB livres"
        )
        if environment == "development" and test_recipient is None:
            logger.warning("Aviso DEV simulado. %s", message)
            cursor.execute("UPDATE tabAnaliseLabVolume SET Pendente = FALSE WHERE Ambiente = %s", (environment,))
        else:
            recipients = [test_recipient] if test_recipient is not None else list_admin_notify_pontos()
            if not recipients:
                logger.warning("Análise Lab sem destinatários de avisos administrativos.")
                return
            details = json.dumps({"type": "analise_lab_volume", "level": level})

            def deliver(transaction_cursor):
                notifications = []
                for ponto in dict.fromkeys(recipients):
                    transaction_cursor.execute(
                        """
                        INSERT INTO tabNotificacoes (Ponto, NroProtocolo, AnoProtocolo, Mensagem, DetalhesJson)
                        VALUES (%s, 0, 0, %s, %s)
                        """,
                        (ponto, message, details),
                    )
                    notifications.append((ponto, transaction_cursor.lastrowid))
                transaction_cursor.execute("UPDATE tabAnaliseLabVolume SET Pendente = FALSE WHERE Ambiente = %s", (environment,))
                return notifications

            deliveries, = db.execute_transaction([deliver])
            for ponto, notification_id in deliveries:
                push_user_notification(target_ponto=ponto, nro=0, ano=0, mensagem=message, notification_id=notification_id)


def _selected_event(cursor, ano, os_id):
    returned_to_sefoc = False
    for row in queue.movements(cursor, ano, os_id):
        if str(row.get("SetorLink") or "").strip().upper() == "SEFOC" and row.get("SituacaoLink") == "Recebido":
            returned_to_sefoc = True
        event = classify_movement(row)
        if event:
            if event.kind == "cleanup" and returned_to_sefoc:
                return None
            code = str(row["CodStatus"])
            stamp = hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()[:16]
            return f"{stamp}-{code}", event
    return None


def _sources(ano, os_id, synthetic_root, revision):
    from services.portal_pt_uploads import registered_revisions

    if synthetic_root is not None:
        folder = os_path(synthetic_root, ano, os_id)
        registered = {}
    else:
        from routers.analise_routes import _get_os_folder_path

        source = _get_os_folder_path(ano, os_id)
        if not source:
            raise FileNotFoundError("Pasta de originais ausente.")
        folder = Path(source)
        registered = registered_revisions(os_id, ano)
    versions = fleet.original_versions(folder, registered)
    selected = revision if revision is not None else max(versions, default=0)
    if selected not in versions:
        raise FileNotFoundError("A revisão indicada ainda não tem pasta Original.")
    return _within(folder, versions[selected]), selected


def _catalog_files(root, ano, os_id, catalog):
    paths = set()
    for file in catalog.get("files", []):
        key = file["key"]
        if len(key) != 64 or any(char not in "0123456789abcdef" for char in key):
            raise ValueError("Identificador de derivado inválido.")
        paths.add(os_path(root, ano, os_id, "masters", key, "index.json"))
        for page in file["pages"]:
            number = int(page["page"])
            if not 0 < number <= 1600:
                raise ValueError("Número de página inválido.")
            for kind in ("masters", "previews", "thumbnails"):
                paths.add(os_path(root, ano, os_id, kind, key, f"{number}.png"))
    return paths


def _cleanup(cursor, root, ano, os_id, code, *, apply):
    catalogs = queue.read_catalog(ano, os_id, for_cleanup=True, cursor=cursor)
    paths = set()
    for row in catalogs:
        catalog = row["Catalogo"]
        if catalog:
            paths.update(_catalog_files(root, ano, os_id, catalog))
    logger.info("OS %s/%s evento %s. Limpeza %s, %s arquivos registrados.", os_id, ano, code, "ativa" if apply else "simulada", len(paths))
    if not apply:
        for path in sorted(paths):
            logger.info("Inventário da limpeza %s: %s", code, path.relative_to(root))
        return None
    # Uma vez ocultos, permanecem no catálogo para concluir uma remoção interrompida.
    cursor.execute(
        "UPDATE tabAnaliseLabPreparacao SET Estado = 'closing', Reserva = NULL WHERE Ano = %s AND Os = %s AND Tipo = 'prepare' AND Estado != 'closed'",
        (ano, os_id),
    )
    removed = 0
    for path in sorted(paths):
        current = _selected_event(cursor, ano, os_id)
        if not current or current[0] != code:
            raise OSError("A OS mudou de andamento durante a limpeza.")
        path = _within(root, *path.relative_to(root).parts)
        if path.is_file():
            size = path.stat().st_size
            path.unlink()
            removed += size
    cursor.execute(
        "UPDATE tabAnaliseLabPreparacao SET Estado = 'closed' WHERE Ano = %s AND Os = %s AND Estado = 'closing'",
        (ano, os_id),
    )
    logger.info("OS %s/%s evento %s. Limpeza concluída, %s bytes liberados.", os_id, ano, code, removed)
    return {"removedBytes": removed, "catalogedFiles": len(paths), "trigger": code}


def _run_os(cursor, root, ano, os_id, synthetic_root, stable, *, cleanup, reserve, demand=None):
    selected = _selected_event(cursor, ano, os_id)
    if fleet.enabled() and not demand and selected and selected[1].kind == "cleanup":
        fleet.retire(cursor, ano, os_id)
    if demand:
        from services.analise_lab_preprocess import LabEvent
        selected = (selected[0] if selected and selected[1].kind == "prepare" else "manual-0",
                    LabEvent("prepare", demand["Revisao"]))
    if not selected:
        stable.pop((ano, os_id), None)
        return
    movement_code, event = selected
    code = movement_code
    snapshot = None
    if event.kind == "prepare":
        try:
            original, revision = _sources(ano, os_id, synthetic_root, event.version)
            inventory = list_original_pdfs(original)
        except OSError:
            return
        serialized = json.dumps([revision, original.name, inventory], sort_keys=True)
        inventory_id = hashlib.sha256(serialized.encode()).hexdigest()[:20]
        code = f"{inventory_id}-{movement_code}"
        snapshot = (code, original, inventory)
    if fleet.enabled() and event.kind == "prepare":
        _coordinate(cursor, root, ano, os_id, stable, reserve, original, revision, inventory, code,
                    None if demand else movement_code)
        return
    queue.enqueue(cursor, ano, os_id, code, event.kind, event.version)
    if event.kind == "cleanup" and not cleanup:
        if stable.get((ano, os_id)) != code:
            _cleanup(cursor, root, ano, os_id, code, apply=False)
            stable[(ano, os_id)] = code
        return
    token = queue.reserve(cursor, ano, os_id, code)
    if not token:
        return

    last_check = 0.0

    def checkpoint(*, immediate=False):
        nonlocal last_check
        now = time.monotonic()
        if not immediate and now - last_check < 5:
            return
        queue.renew(cursor, ano, os_id, code, token)
        current = _selected_event(cursor, ano, os_id)
        if not current or current[0] != movement_code:
            raise OSError("O andamento mudou durante a preparação.")
        last_check = now

    try:
        if event.kind == "cleanup":
            checkpoint()
            catalog = _cleanup(cursor, root, ano, os_id, code, apply=True)
        else:
            previous = stable.get((ano, os_id))
            stable[(ano, os_id)] = snapshot
            if not inventory or previous != snapshot:
                raise OSError("Aguardando estabilidade dos originais.")
            free = capacity(root)
            if free.level(reserve, sum(size for size, _ in inventory.values())) == 3:
                raise OSError("Aguardando espaço para preparar a revisão.")
            catalog = prepare_catalog(root, ano, os_id, original, inventory, checkpoint=checkpoint)
            catalog["revision"] = revision
        checkpoint(immediate=True)
        queue.finish(cursor, ano, os_id, code, token, catalog=catalog)
    except (ValueError, OSError, RuntimeError) as exc:
        logger.warning("OS %s/%s evento %s: %s", os_id, ano, code, exc)
        queue.finish(cursor, ano, os_id, code, token, catalog=None, error=type(exc).__name__, terminal=isinstance(exc, ValueError))


def _coordinate(c, root, year, order, stable, reserve, original, revision, inventory, code, movement):
    key = (year, order, revision)
    c.execute("SELECT * FROM tabLabDemanda WHERE Ano=%s AND Os=%s AND Revisao=%s", key)
    control = c.fetchone() or {}
    generation = control.get("Geracao", 0)
    code = f"fleet{generation}-{code}"
    if stable.get(("ready", key)) == code and not control.get("Prioridade"):
        stable[("next", year, order)] = time.monotonic() + 30
        return
    if stable.get(key) != code:
        stable[key] = code
        stable[("since", key)] = time.monotonic()
        return
    if time.monotonic() - stable[("since", key)] < 4:
        return
    if not inventory:
        return
    fleet.retire(c, year, order, code, revision, bool(movement))
    queue.enqueue(c, year, order, code, "prepare", revision)
    ident = (year, order, code)
    c.execute("SELECT Estado FROM tabAnaliseLabPreparacao WHERE Ano=%s AND Os=%s AND Evento=%s", ident)
    state = c.fetchone()["Estado"]
    if state == "ready":
        stable[("ready", key)] = code
        if control.get("Prioridade"):
            c.execute("UPDATE tabLabDemanda SET Prioridade=0 WHERE Ano=%s AND Os=%s AND Revisao=%s AND Geracao=%s",
                      (*key, generation))
        return
    if state == "closed":
        if control.get("Prioridade"):
            fleet.request_revision(c, year, order, revision, True)
        return
    if state == "running":
        c.execute("""UPDATE tabAnaliseLabPreparacao SET Estado='pending',Reserva=NULL
            WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado='running' AND Proxima<=NOW(6)""", ident)
    if state != "pending" or capacity(root).level(reserve) == 3:
        return
    try:
        catalog = fleet.schedule(c, root, year, order, code, original, inventory, revision,
                                 control.get("Prioridade") or (3 if revision > 1 else 2), generation)
    except ValueError:
        c.execute("""UPDATE tabAnaliseLabPreparacao SET Estado='error',Erro=%s
            WHERE Ano=%s AND Os=%s AND Evento=%s""", ("Falha na preparação distribuída.", *ident))
        return
    if catalog and list_original_pdfs(original) == inventory:
        if movement and (_selected_event(c, year, order) or (None,))[0] != movement:
            return
        token = queue.reserve(c, *ident)
        if token:
            queue.finish(c, *ident, token, catalog=catalog)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--os", action="append", default=[], metavar="ANO:NUMERO",
                        help="OS incluída na execução controlada")
    parser.add_argument("--descobrir", action="store_true", help="Inclui andamentos operacionais recentes")
    parser.add_argument("--observar", action="store_true", help="Registra os eventos detectados sem incluir tarefas")
    parser.add_argument("--originais-sinteticos", type=Path)
    parser.add_argument("--limpeza", action="store_true", help="Ativa a exclusão de derivados catalogados")
    parser.add_argument("--reserva-gib", type=int, default=2)
    parser.add_argument("--destinatario-teste", type=int, metavar="PONTO",
                        help="Entrega avisos de DEV somente ao ponto sintético indicado")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    environment = "development" if config_manager.is_development() else "production"
    if args.destinatario_teste is not None and (
        environment != "development" or args.destinatario_teste < 1
    ):
        parser.error("O destinatário de teste precisa ser um ponto positivo em DEV.")
    root = archive_root(environment)
    if environment == "development":
        if db.host not in {"localhost", "127.0.0.1", "::1"} or args.originais_sinteticos is None or args.descobrir:
            parser.error("DEV exige MySQL local, OS sintéticas explícitas e uma pasta de originais sintéticos.")
        candidate = args.originais_sinteticos.absolute()
        if candidate.drive.upper() != "D:":
            parser.error("Em DEV os originais sintéticos devem estar em D:.")
        args.originais_sinteticos = _within(Path(candidate.anchor), *candidate.parts[1:])
        if args.originais_sinteticos == root or args.originais_sinteticos.is_relative_to(root):
            parser.error("Os originais precisam ficar fora do armazenamento derivado.")
    selected = [tuple(map(int, value.split(":"))) for value in args.os]
    if not selected and not args.descobrir:
        parser.error("Informe --os ou --descobrir.")
    if args.observar and args.limpeza:
        parser.error("A observação não pode habilitar a exclusão.")
    if args.reserva_gib < 1:
        parser.error("A reserva mínima precisa ser de pelo menos 1 GiB.")
    reserve = args.reserva_gib * 1024 ** 3
    stable = {}
    lock = f"sagra-analise-lab-{environment}"
    with db.cursor() as cursor:
        cursor.execute("SELECT GET_LOCK(%s, 0) AS acquired", (lock,))
        if cursor.fetchone()["acquired"] != 1:
            raise SystemExit("Já existe um worker da Análise Lab neste ambiente.")
        try:
            queue.ensure_queue_schema(cursor)
            if fleet.enabled():
                import os
                if not os.getenv("SAGRA_LAB_SOURCE_ROOT"):
                    parser.error("Defina SAGRA_LAB_SOURCE_ROOT com a raiz de leitura dos originais.")
                fleet.migrate(cursor)
            next_capacity = 0.0
            next_discovery = 0.0
            next_cleanup = 0.0
            discovered = []
            while True:
                if not args.observar and time.monotonic() >= next_capacity:
                    try:
                        _update_capacity(
                            cursor, root, environment, reserve,
                            test_recipient=(str(args.destinatario_teste)
                                            if args.destinatario_teste is not None else None),
                        )
                    except Exception:
                        logger.exception("Falha ao medir o volume ou enviar o aviso de capacidade.")
                    next_capacity = time.monotonic() + 300
                if args.descobrir and time.monotonic() >= next_discovery:
                    discovered = queue.discover_orders(cursor)
                    next_discovery = time.monotonic() + 20
                if fleet.enabled() and not args.observar:
                    fleet.expire(cursor)
                    if os.getenv("SAGRA_LAB_AUTO_ENROLL") == "1":
                        try:
                            fleet.enroll_workers(cursor, root)
                        except OSError:
                            logger.exception("Falha ao consultar cadastros de workers")
                    if time.monotonic() >= next_cleanup:
                        try:
                            fleet.clean_incoming(cursor, root)
                        except (OSError, ValueError):
                            logger.exception("Falha ao verificar as transferências antigas")
                        next_cleanup = time.monotonic() + 3600
                    cursor.execute("SELECT * FROM tabLabDemanda WHERE Prioridade>0 ORDER BY Prioridade DESC")
                    for demand in cursor.fetchall():
                        pair = demand["Ano"], demand["Os"]
                        if not args.descobrir and pair not in selected:
                            continue
                        try:
                            _run_os(cursor, root, *pair, args.originais_sinteticos, stable,
                                    cleanup=False, reserve=reserve, demand=demand)
                        except (ValueError, OSError):
                            logger.exception("Falha na demanda da OS %s", pair)
                for ano, os_id in dict.fromkeys([*selected, *discovered]):
                    try:
                        if fleet.enabled() and not args.observar:
                            throttle = ("next", ano, os_id)
                            if stable.get(throttle, 0) > time.monotonic():
                                continue
                            stable[throttle] = time.monotonic() + 5
                        if args.observar:
                            event = _selected_event(cursor, ano, os_id)
                            if stable.get((ano, os_id)) != event:
                                logger.info("OS %s/%s evento observado: %s", os_id, ano, event)
                                stable[(ano, os_id)] = event
                        else:
                            _run_os(cursor, root, ano, os_id, args.originais_sinteticos, stable, cleanup=args.limpeza, reserve=reserve)
                    except (ValueError, OSError):
                        logger.exception("Falha ao verificar a OS %s/%s. A próxima OS será verificada.", os_id, ano)
                if args.once:
                    break
                time.sleep(5)
        finally:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))


if __name__ == "__main__":
    main()
