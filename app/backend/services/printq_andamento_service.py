"""Andamento único de gravação, mantido pelo monitor PrintQ (sem depender da SPA)."""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import unicodedata
from collections import defaultdict

from routers.andamento_helpers import format_ponto
from routers.os_audit_service import log_andamento_added, log_andamento_updated
from services.andamento_operacional import (
    MIRROR_EXCLUDE_CLAUSE,
    insert_andamento_as_ultimo,
    next_cod_status_for_os,
)
from services.andamento_reorder import apply_andamento_reorder

logger = logging.getLogger(__name__)
BRASILIA = dt.timezone(dt.timedelta(hours=-3))
TRACKING_KEY = "sagra_gravacao_os"
PROGRESS_KEY = "sagra_gravacao_progress"
SITUACAO = "Em Execução"
SETOR = "Gravação"


def ponto_for_time(now: dt.datetime) -> str | None:
    """`now` sem timezone é UTC, assim como os timestamps do monitor."""
    local = now.replace(tzinfo=dt.timezone.utc) if now.tzinfo is None else now
    hour = local.astimezone(BRASILIA).hour
    return "881100" if 5 <= hour < 14 else "882184" if hour >= 14 else None


def _norm(value) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(value or ""))
                   if not unicodedata.combining(c)).strip().casefold()


def filename_os_candidates(name: str | None) -> set[tuple[int, int]]:
    # O protocolo explícito prevalece sobre números de versão, formato, caderno
    # etc.: "2026_OS 01234-v2" não pertence à OS 2.
    explicit = re.findall(r"(?<!\d)(20\d{2})[ _-]*(?:OS|SP)[ _-]*(\d+)(?!\d)", name or "", re.I)
    if explicit:
        return {(int(nro), int(ano)) for ano, nro in explicit if 0 < int(nro) <= 99999}
    numbers = [int(value) for value in re.findall(r"\d+", name or "")]
    return {(nro, year) for i, year in enumerate(numbers) if 2000 <= year <= 2099
            for j, nro in enumerate(numbers) if i != j and 0 < nro <= 99999}


def restore_tracking(ticket: dict, previous: dict) -> None:
    """Preserva o vínculo do monitor ao reler XMLs que não têm esse metadado."""
    raw = previous.get("data_json")
    old = json.loads(raw) if raw else {}
    for key in (TRACKING_KEY, PROGRESS_KEY):
        if old.get(key):
            ticket[key] = old[key]


def _filename_refs(cursor, name: str | None) -> set[tuple[int, int]]:
    refs = filename_os_candidates(name)
    if len(refs) <= 1:
        return refs
    # Sem um identificador inequívoco, não transforma número de caderno/formato
    # em outra OS por acidente. Só aceita o nome se existir uma OS candidata.
    pairs = sorted(refs)
    placeholders = ",".join(["(%s,%s)"] * len(pairs))
    cursor.execute(f"""SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos
        WHERE (NroProtocolo, AnoProtocolo) IN ({placeholders})""",
        tuple(value for pair in pairs for value in pair))
    existing = {(int(row["NroProtocolo"]), int(row["AnoProtocolo"])) for row in cursor.fetchall()}
    return existing if len(existing) == 1 else set()


def _is_partial_seimp(row: dict) -> bool:
    return (_norm(row.get("SituacaoLink")).startswith("saida parcial")
            and _norm(row.get("SetorLink")) == "seimp" and row.get("operacional", True))


def _upsert_history(cursor, nro: int, ano: int, printed: int, total: int,
                    ponto: str, now: dt.datetime) -> dict | None:
    # Trava a OS para serializar a criação do andamento, inclusive após restart.
    cursor.execute("SELECT NroProtocolo FROM tabProtocolos WHERE NroProtocolo=%s AND AnoProtocolo=%s FOR UPDATE", (nro, ano))
    if not cursor.fetchone():
        return None
    cursor.execute(f"""
        SELECT a.CodStatus, a.SituacaoLink, a.SetorLink, a.`Data`,
               a.`Observaçao`, a.Ponto, a.UltimoStatus,
               ({MIRROR_EXCLUDE_CLAUSE}) AS operacional
        FROM tabAndamento a
        WHERE a.NroProtocoloLink=%s AND a.AnoProtocoloLink=%s
        ORDER BY a.CodStatus FOR UPDATE
    """, (nro, ano))
    history = list(cursor.fetchall() or [])
    existing = next((row for row in history if row.get("operacional", True)
                     and _norm(row.get("SituacaoLink")) == "em execucao"
                     and _norm(row.get("SetorLink")) == "gravacao"), None)
    partial = next((row for row in history if _is_partial_seimp(row)), None)
    obs = f"Gravando chapas {printed}/{total}"
    formatted_ponto = format_ponto(ponto)
    local_now = (now.replace(tzinfo=dt.timezone.utc) if now.tzinfo is None else now).astimezone(BRASILIA).replace(tzinfo=None)
    needs_reorder = existing is not None and partial is not None and history.index(existing) > history.index(partial)
    if existing:
        cod = str(existing["CodStatus"])
        if existing.get("Observaçao") == obs and not needs_reorder:
            return {"nro": nro, "ano": ano, "cods": [], "action": None}
        cursor.execute("""
            UPDATE tabAndamento SET `Observaçao`=%s, Ponto=%s
            WHERE CodStatus=%s AND NroProtocoloLink=%s AND AnoProtocoloLink=%s
        """, (obs, formatted_ponto, cod, nro, ano))
        log_andamento_updated(cursor, nro=nro, ano=ano, cod_status=cod, old_row=existing,
                              situacao=existing["SituacaoLink"], setor=SETOR, obs=obs,
                              ponto=formatted_ponto, origem="PRINTQ_MONITOR")
        action = "history_updated"
    else:
        cod = next_cod_status_for_os(cursor, nro, ano)
        if partial:
            # Não substitui a saída parcial nem os andamentos posteriores.
            cursor.execute("""
                INSERT INTO tabAndamento
                    (CodStatus, NroProtocoloLink, AnoProtocoloLink, SituacaoLink,
                     SetorLink, `Data`, UltimoStatus, `Observaçao`, Ponto)
                VALUES (%s,%s,%s,%s,%s,%s,0,%s,%s)
            """, (cod, nro, ano, SITUACAO, SETOR, local_now, obs, formatted_ponto))
        else:
            insert_andamento_as_ultimo(cursor, cod_status=cod, nro=nro, ano=ano,
                                      situacao=SITUACAO, setor=SETOR, obs=obs, ponto=formatted_ponto)
        log_andamento_added(cursor, nro=nro, ano=ano, cod_status=cod, situacao=SITUACAO,
                            setor=SETOR, obs=obs, ponto=formatted_ponto, origem="PRINTQ_MONITOR")
        action = "history_added"
        needs_reorder = partial is not None

    sync_codes = {cod}
    if needs_reorder:
        # A ordem do sistema é CodStatus, não Data. Reutiliza o remapeamento de
        # referências de Sub OS, gravação externa e gravação pendente.
        ordered = [str(row["CodStatus"]) for row in history if str(row["CodStatus"]) != cod]
        if partial.get("Data") is not None:
            cursor.execute("""UPDATE tabAndamento SET `Data`=%s
                WHERE CodStatus=%s AND NroProtocoloLink=%s AND AnoProtocoloLink=%s""",
                (partial["Data"] - dt.timedelta(seconds=1), cod, nro, ano))
        ordered.insert(ordered.index(str(partial["CodStatus"])), cod)
        mapping = apply_andamento_reorder(cursor, nro, ano, ordered)
        sync_codes.update(new for old, new in mapping.items() if old != new)
        action = "history_reordered"
    return {"nro": nro, "ano": ano, "cods": sorted(sync_codes), "action": action}


def sync_andamentos_cursor(cursor, entries: list, now: dt.datetime) -> list[dict]:
    ponto = ponto_for_time(now)
    if ponto is None:
        return []
    groups = defaultdict(list)
    for _key, ticket, in_queue in entries:
        tracked = {tuple(pair) for pair in ticket.get(TRACKING_KEY, [])}
        if not in_queue and not tracked:
            continue  # Não lança retroativamente todo o XML de gravados.
        name_refs = _filename_refs(cursor, ticket.get("name"))
        path_refs = [(path, _filename_refs(cursor, path.get("name"))) for path in ticket["paths"]]
        refs = name_refs | tracked | set().union(*(refs for _, refs in path_refs))
        for pair in refs:
            paths = ticket["paths"] if pair in name_refs else [path for path, refs in path_refs if pair in refs]
            groups[pair].append((ticket, paths, pair in tracked, in_queue))
    changes = []
    for (nro, ano), items in sorted(groups.items()):
        printing = any(in_queue and ((ticket.get("status") or "").casefold() == "printing"
                       or any((path.get("status") or "").casefold() == "printing" for path in paths))
                       for ticket, paths, _, in_queue in items)
        tracked = any(was_tracked for _, _, was_tracked, _ in items)
        if not printing and not tracked:
            continue
        progress_key = f"{nro}/{ano}"
        if not printing and tracked and all(
            ticket.get(PROGRESS_KEY, {}).get(progress_key) == [
                sum((path.get("status") or "").casefold() == "printed" for path in paths), len(paths)]
            for ticket, paths, _, _ in items
        ):
            continue  # Trabalhos concluídos não voltam a consultar/gravar o histórico.
        paths = [path for _, paths, _, _ in items for path in paths]
        if not paths:
            continue
        printed = sum((path.get("status") or "").casefold() == "printed" for path in paths)
        change = _upsert_history(cursor, nro, ano, printed, len(paths), ponto, now)
        # Só acompanha uma OS válida, mesmo quando não há alteração neste ciclo.
        if change and change["cods"]:
            changes.append(change)
        if change is not None or tracked:
            for ticket, paths, _, _ in items:
                refs = ticket.setdefault(TRACKING_KEY, [])
                if [nro, ano] not in refs:
                    refs.append([nro, ano])
                ticket.setdefault(PROGRESS_KEY, {})[progress_key] = [
                    sum((path.get("status") or "").casefold() == "printed" for path in paths), len(paths)]
    return changes


def publish_changes(changes: list[dict]) -> None:
    """Executado somente após commit; replica MDB e avisa a API por POST."""
    if not changes:
        return
    import requests
    from config_manager import config_manager
    from routers.mdb_writer import dispatch_mdb_sync, sync_andamento_from_mysql_to_mdb
    from security.notify_auth import notify_request_headers
    from services.os_andamento_post_change_service import after_andamento_changed

    for change in changes:
        nro, ano = change["nro"], change["ano"]
        for cod in change["cods"]:
            dispatch_mdb_sync("printq_andamento", lambda cod=cod, nro=nro, ano=ano:
                              sync_andamento_from_mysql_to_mdb(cod, nro, ano, operation="update"),
                              cod_status=cod, nro=nro, ano=ano)
        # Não informa Gravação como setor atual: uma saída parcial pode ser a última.
        state = after_andamento_changed(nro, ano, change["action"], source="printq_monitor", notify=False)
        payload = {"type": "system_update", "id": nro, "ano": ano,
                   "action": change["action"], "origem": "printq_monitor",
                   "setor": state.get("setor"), "situacao": state.get("situacao")}
        try:
            response = requests.post(f"{config_manager.get_api_internal_base()}/realtime/notify",
                                     json=payload, headers=notify_request_headers(), timeout=3)
            response.raise_for_status()
        except Exception:
            logger.warning("Falha ao notificar API sobre gravação OS %s/%s", nro, ano, exc_info=True)
