"""Presença em memória dos painéis OS abertos (heartbeat HTTP).

O painel manda `POST /api/painel/hello` periodicamente; aqui fica quem deu
sinal de vida recente. Serve para listar no admin os painéis que não mantêm
WebSocket (ex.: acesso pela internet atrás de proxy que não repassa Upgrade).

Cada aba de painel tem o próprio clientId (slot por aba), então dois painéis
no mesmo computador aparecem separados.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

# Painel some da lista se ficar este tempo sem hello (aba em segundo plano
# tem timers limitados a ~1/min pelo navegador).
PRESENCE_TTL_SECONDS = 150.0
# Grava LastSeen no MySQL no máximo a cada N s por painel (o resto é memória).
PERSIST_INTERVAL_SECONDS = 300.0
_MAX_ENTRIES = 2000

_lock = threading.Lock()
_entries: Dict[str, Dict[str, Any]] = {}


def _prune(now: float) -> None:
    stale = [
        cid
        for cid, entry in _entries.items()
        if now - float(entry.get("seen") or 0) > PRESENCE_TTL_SECONDS
    ]
    for cid in stale:
        _entries.pop(cid, None)
    if len(_entries) > _MAX_ENTRIES:
        ordered = sorted(_entries.items(), key=lambda item: item[1].get("seen") or 0)
        for cid, _entry in ordered[: len(_entries) - _MAX_ENTRIES]:
            _entries.pop(cid, None)


def record(
    client_id: str,
    *,
    route: str = "",
    sector: str = "",
    ip: str = "",
    slot: int = 1,
    now: Optional[float] = None,
) -> bool:
    """Registra o hello. Retorna True quando vale gravar no MySQL."""
    ts = time.time() if now is None else now
    with _lock:
        _prune(ts)
        prev = _entries.get(client_id)
        changed = (
            prev is None
            or prev.get("route") != route
            or prev.get("sector") != sector
            or prev.get("ip") != ip
        )
        last_persist = float(prev.get("persisted") or 0) if prev else 0.0
        persist = changed or ts - last_persist >= PERSIST_INTERVAL_SECONDS
        _entries[client_id] = {
            "clientId": client_id,
            "route": route,
            "sector": sector,
            "ip": ip,
            "slot": slot,
            "seen": ts,
            "persisted": ts if persist else last_persist,
        }
        return persist


def remove(client_id: str) -> None:
    with _lock:
        _entries.pop(client_id, None)


def list_recent(now: Optional[float] = None) -> List[Dict[str, Any]]:
    ts = time.time() if now is None else now
    with _lock:
        _prune(ts)
        return [dict(entry) for entry in _entries.values()]


def clear() -> None:
    with _lock:
        _entries.clear()
