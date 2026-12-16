"""Andamento único de gravação, mantido pelo monitor PrintQ (sem depender da SPA)."""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import unicodedata
from collections import defaultdict

from routers.andamento_helpers import format_ponto
from routers.os_audit_service import log_andamento_added
from services.andamento_operacional import (
    MIRROR_EXCLUDE_CLAUSE,
    insert_andamento_as_ultimo,
    next_cod_status_for_os,
)
from services.andamento_reorder import apply_andamento_reorder

logger = logging.getLogger(__name__)
BRASILIA = dt.timezone(dt.timedelta(hours=-3))
TRACKING_KEY = "sagra_gravacao_os"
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
    if old.get(TRACKING_KEY):
        ticket[TRACKING_KEY] = old[TRACKING_KEY]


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


def _ensure_history(cursor, nro: int, ano: int, ponto: str, now: dt.datetime) -> dict | None:
    # Trava a OS para serializar a criação do andamento, inclusive após restart.
    cursor.execute("SELECT NroProtocolo FROM tabProtocolos WHERE NroProtocolo=%s AND AnoProtocolo=%s FOR UPDATE", (nro, ano))
    if not cursor.fetchone():
        return None
    cursor.execute(f"""
        SELECT a.CodStatus, a.SituacaoLink, a.SetorLink, a.`Data`,
               ({MIRROR_EXCLUDE_CLAUSE}) AS operacional
        FROM tabAndamento a
        WHERE a.NroProtocoloLink=%s AND a.AnoProtocoloLink=%s
        ORDER BY a.CodStatus FOR UPDATE
    """, (nro, ano))
    history = list(cursor.fetchall() or [])
    existing = next((row for row in history if row.get("operacional", True)
                     and _norm(row.get("SituacaoLink")) == "em execucao"
                     and _norm(row.get("SetorLink")) == "gravacao"), None)
    if existing:
        return {"nro": nro, "ano": ano, "cods": [], "action": None}
    partial = next((row for row in history if _is_partial_seimp(row)), None)
    obs = "Gravando chapas"
    formatted_ponto = format_ponto(ponto)
    local_now = (now.replace(tzinfo=dt.timezone.utc) if now.tzinfo is None else now).astimezone(BRASILIA).replace(tzinfo=None)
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

    sync_codes = {cod}
    if partial:
        # A ordem do sistema é CodStatus, não Data. Reutiliza o remapeamento de
        # referências de Sub OS, gravação externa e gravação pendente.
        ordered = [str(row["CodStatus"]) for row in history]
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
        if not in_queue or not ticket["paths"]:
            continue
        printing = (ticket.get("status") or "").casefold() == "printing"
        active_paths = [path for path in ticket["paths"]
                        if printing or (path.get("status") or "").casefold() == "printing"]
        if not active_paths:
            continue
        refs = _filename_refs(cursor, ticket.get("name"))
        for path in active_paths:
            refs.update(_filename_refs(cursor, path.get("name")))
        for nro, ano in refs:
            if [nro, ano] not in ticket.get(TRACKING_KEY, []):
                groups[nro, ano].append(ticket)

    changes = []
    for (nro, ano), tickets in sorted(groups.items()):
        change = _ensure_history(cursor, nro, ano, ponto, now)
        if change is None:
            continue
        if change["cods"]:
            changes.append(change)
        for ticket in tickets:
            ticket.setdefault(TRACKING_KEY, []).append([nro, ano])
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
