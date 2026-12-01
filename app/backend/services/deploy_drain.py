"""Dreno da API para publicação sem queda (troca de release com Nginx apontando para a ponte).

- ``DeployDrainMiddleware`` (ASGI puro, o mais externo): conta requisições HTTP em
  andamento e atende as rotas locais de deploy antes de qualquer outro middleware.
- ``GET /health/deploy``: estado (draining, em andamento, fila MDB, liderança).
- ``POST /health/deploy/drain?timeout=600&inflight_timeout=120``: solta os
  agendadores, espera as requisições em andamento terminarem e a fila de
  gravação no Access esvaziar.

As rotas só respondem a chamadas diretas em 127.0.0.1 (sem cabeçalhos de proxy);
pelo Nginx/Cloudflare devolvem 404. Nada aqui levanta exceção para o usuário.
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any
from urllib.parse import parse_qs

from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

DEPLOY_STATUS_PATH = "/health/deploy"
DEPLOY_DRAIN_PATH = "/health/deploy/drain"
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
_PROXY_HEADERS = frozenset({b"x-forwarded-for", b"x-real-ip"})

_state: dict[str, Any] = {"inflight": 0, "draining": False, "drain_started_at": None}


def inflight_requests() -> int:
    return int(_state["inflight"])


def is_draining() -> bool:
    return bool(_state["draining"])


def reset_deploy_drain_for_tests() -> None:
    _state.update(inflight=0, draining=False, drain_started_at=None)


def _is_direct_loopback(scope) -> bool:
    try:
        for name, _value in scope.get("headers") or []:
            if name.lower() in _PROXY_HEADERS:
                return False
        client = scope.get("client")
        host = client[0] if client else ""
        return host in _LOOPBACK_HOSTS
    except Exception:
        return False


def _query_float(scope, name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        raw = parse_qs((scope.get("query_string") or b"").decode("latin-1")).get(name)
        value = float(raw[0]) if raw else default
    except Exception:
        value = default
    return max(minimum, min(maximum, value))


def _mdb_pending() -> int:
    try:
        from routers.mdb_writer import mdb_sync_pending

        return mdb_sync_pending()
    except Exception:
        return 0


def _scheduler_snapshot() -> dict[str, Any]:
    try:
        from services.scheduler_leader import scheduler_leader_snapshot

        return scheduler_leader_snapshot()
    except Exception as exc:
        return {"error": str(exc)[:200]}


def deploy_status() -> dict[str, Any]:
    release = None
    try:
        from config_manager import read_release_info

        info = read_release_info() or {}
        release = info.get("release")
    except Exception:
        pass
    return {
        "status": "ok",
        "pid": os.getpid(),
        "release": release,
        "draining": is_draining(),
        "inflight": inflight_requests(),
        "mdb_pending": _mdb_pending(),
        "scheduler": _scheduler_snapshot(),
    }


async def _wait_inflight_zero(timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while inflight_requests() > 0:
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.25)
    return True


async def drain(timeout: float, inflight_timeout: float) -> dict[str, Any]:
    """Para de liderar os agendadores e espera HTTP em andamento + fila MDB."""
    started = time.monotonic()
    if not _state["draining"]:
        _state["draining"] = True
        _state["drain_started_at"] = time.time()
        logger.info("[DEPLOY DRAIN] pid=%s iniciando dreno", os.getpid())
    try:
        from services.scheduler_leader import release_scheduler_leadership

        await asyncio.to_thread(release_scheduler_leadership)
    except Exception as exc:
        logger.warning("[DEPLOY DRAIN] falha ao liberar agendadores: %s", exc)

    inflight_ok = await _wait_inflight_zero(inflight_timeout)
    mdb_ok = True
    try:
        from routers.mdb_writer import wait_mdb_sync_drained

        mdb_ok = await asyncio.to_thread(wait_mdb_sync_drained, timeout)
    except Exception as exc:
        logger.warning("[DEPLOY DRAIN] falha ao esperar fila MDB: %s", exc)
        mdb_ok = _mdb_pending() <= 0
    # Requisição longa pode ter terminado enfileirando MDB depois da 1a espera.
    if inflight_ok and inflight_requests() > 0:
        inflight_ok = await _wait_inflight_zero(min(30.0, inflight_timeout))
    result = {
        "ok": bool(inflight_ok and mdb_ok),
        "inflight_ok": bool(inflight_ok),
        "mdb_ok": bool(mdb_ok),
        "waited_seconds": round(time.monotonic() - started, 1),
        **deploy_status(),
    }
    logger.info(
        "[DEPLOY DRAIN] pid=%s fim ok=%s inflight=%s mdb_pending=%s em %.1fs",
        os.getpid(),
        result["ok"],
        result["inflight"],
        result["mdb_pending"],
        result["waited_seconds"],
    )
    return result


async def _handle_deploy_route(scope, receive, send) -> None:
    path = scope.get("path") or ""
    method = (scope.get("method") or "GET").upper()
    if not _is_direct_loopback(scope):
        response = JSONResponse({"detail": "Not Found"}, status_code=404)
    elif path == DEPLOY_STATUS_PATH and method in ("GET", "HEAD"):
        response = JSONResponse(deploy_status())
    elif path == DEPLOY_DRAIN_PATH and method == "POST":
        try:
            payload = await drain(
                _query_float(scope, "timeout", 600.0, 0.0, 1800.0),
                _query_float(scope, "inflight_timeout", 120.0, 0.0, 900.0),
            )
            response = JSONResponse(payload)
        except Exception as exc:  # pragma: no cover - defensivo
            logger.error("[DEPLOY DRAIN] erro: %s", exc, exc_info=True)
            response = JSONResponse({"ok": False, "error": str(exc)[:300]}, status_code=500)
    else:
        response = JSONResponse({"detail": "Method Not Allowed"}, status_code=405)
    await response(scope, receive, send)


class DeployDrainMiddleware:
    """ASGI puro: conta HTTP em andamento (WebSocket fora) e atende /health/deploy*."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path") or ""
        if path in (DEPLOY_STATUS_PATH, DEPLOY_DRAIN_PATH):
            await _handle_deploy_route(scope, receive, send)
            return
        _state["inflight"] += 1
        try:
            await self.app(scope, receive, send)
        finally:
            _state["inflight"] = max(0, _state["inflight"] - 1)
