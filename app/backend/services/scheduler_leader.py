"""Liderança dos agendadores da API (um único processo roda os ciclos periódicos).

Durante a publicação sem queda existem por alguns minutos duas instâncias da API
(a "ponte" na porta 8051 e o serviço SAGRA-Api na 8050). Os ciclos periódicos
(reconciliação de OS materializada, recebimento e envio automático de e-mail) não
podem rodar nas duas ao mesmo tempo — e-mail seria enviado em dobro.

O líder é quem segura o lock nomeado do MySQL ``GET_LOCK('sagra_api_schedulers')``
numa conexão dedicada. O lock some sozinho se o processo morrer (a conexão cai).
No dreno do deploy, ``release_scheduler_leadership()`` solta o lock e o processo
não volta a concorrer.

Tolerância a falhas (nunca trava a API nem mostra erro ao usuário):
- se o lock não puder ser consultado por mais de ``_FAIL_OPEN_AFTER_SECONDS`` sem
  ninguém mais segurá-lo, o processo passa a agir como líder (comportamento antigo);
- ``SAGRA_SCHEDULER_LEADER_DISABLED=1`` desliga a eleição (sempre líder);
- ``SAGRA_SCHEDULERS_DISABLED=1`` (instância "ponte" do deploy) nunca roda os ciclos.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

LOCK_NAME = "sagra_api_schedulers"
_RETRY_SECONDS = 5.0
_FAIL_OPEN_AFTER_SECONDS = 120.0

_lock = threading.Lock()
_wake = threading.Event()
_state: dict[str, Any] = {
    "started": False,
    "leader": False,
    "released": False,
    "fail_open": False,
    "conn": None,
    "errors_since": None,
    "last_error": None,
    "last_other_holder_at": None,
    "acquired_at": None,
}


def _disabled() -> bool:
    return (os.getenv("SAGRA_SCHEDULER_LEADER_DISABLED") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _schedulers_disabled() -> bool:
    return (os.getenv("SAGRA_SCHEDULERS_DISABLED") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _connect():
    import pymysql

    from database import db

    cfg = dict(db.pool.db_config)
    cfg["autocommit"] = True
    cfg["connect_timeout"] = min(int(cfg.get("connect_timeout") or 5), 5)
    cfg["read_timeout"] = 10
    cfg["write_timeout"] = 10
    cfg.pop("cursorclass", None)
    return pymysql.connect(**cfg)


def _close_conn() -> None:
    conn = _state.get("conn")
    _state["conn"] = None
    if conn is None:
        return
    try:
        conn.close()
    except Exception:
        pass


def _release_lock_on_conn() -> None:
    conn = _state.get("conn")
    if conn is None:
        return
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))
            cur.fetchall()
    except Exception:
        pass


def _note_error(exc: BaseException) -> None:
    now = time.monotonic()
    if _state["errors_since"] is None:
        _state["errors_since"] = now
    _state["last_error"] = f"{type(exc).__name__}: {exc}"
    other_recent = (
        _state["last_other_holder_at"] is not None
        and now - _state["last_other_holder_at"] < _FAIL_OPEN_AFTER_SECONDS
    )
    if (
        not _state["fail_open"]
        and not other_recent
        and now - _state["errors_since"] >= _FAIL_OPEN_AFTER_SECONDS
    ):
        _state["fail_open"] = True
        logger.warning(
            "[SCHEDULER LEADER] lock indisponível há %.0fs (%s); agindo como líder",
            now - _state["errors_since"],
            _state["last_error"],
        )


def _attempt() -> None:
    """Uma rodada de eleição: confirma o lock (se líder) ou tenta pegá-lo."""
    with _lock:
        if _state["released"]:
            return
        try:
            if _state["conn"] is None:
                _state["conn"] = _connect()
            conn = _state["conn"]
            with conn.cursor() as cur:
                if _state["leader"]:
                    cur.execute("SELECT IS_USED_LOCK(%s) = CONNECTION_ID()", (LOCK_NAME,))
                    row = cur.fetchone()
                    still = bool(row and row[0])
                    if not still:
                        _state["leader"] = False
                        logger.warning("[SCHEDULER LEADER] lock perdido; tentando de novo")
                if not _state["leader"]:
                    cur.execute("SELECT GET_LOCK(%s, 0)", (LOCK_NAME,))
                    row = cur.fetchone()
                    got = bool(row and row[0] == 1)
                    if got:
                        _state["leader"] = True
                        _state["acquired_at"] = time.time()
                        logger.info("[SCHEDULER LEADER] pid=%s assumiu os agendadores", os.getpid())
                    else:
                        _state["last_other_holder_at"] = time.monotonic()
            _state["errors_since"] = None
            _state["last_error"] = None
            if _state["fail_open"]:
                _state["fail_open"] = False
                logger.info("[SCHEDULER LEADER] lock voltou a responder; saindo do modo tolerante")
        except Exception as exc:
            _state["leader"] = False
            _close_conn()
            _note_error(exc)


def _loop() -> None:
    while True:
        _wake.wait(_RETRY_SECONDS)
        _wake.clear()
        if _state["released"]:
            return
        _attempt()


def start_scheduler_leader_election() -> None:
    """Primeira tentativa síncrona (os ciclos começam sabendo se são líderes) + thread."""
    with _lock:
        if _state["started"]:
            return
        _state["started"] = True
    if _schedulers_disabled():
        logger.info("[SCHEDULER LEADER] agendadores desligados nesta instância (ponte de deploy)")
        return
    if _disabled():
        logger.info("[SCHEDULER LEADER] eleição desligada (SAGRA_SCHEDULER_LEADER_DISABLED)")
        return
    try:
        _attempt()
        threading.Thread(target=_loop, name="scheduler-leader", daemon=True).start()
    except Exception as exc:
        logger.warning("[SCHEDULER LEADER] não iniciou a eleição: %s", exc)
        with _lock:
            _state["fail_open"] = True


def is_scheduler_leader() -> bool:
    """True quando este processo deve rodar os ciclos periódicos. Nunca levanta exceção."""
    try:
        if _state["released"] or _schedulers_disabled():
            return False
        if not _state["started"] or _disabled():
            return True
        return bool(_state["leader"] or _state["fail_open"])
    except Exception:
        return True


def release_scheduler_leadership() -> None:
    """Dreno do deploy: solta o lock e não concorre mais (até reiniciar o processo)."""
    with _lock:
        _state["released"] = True
        _state["fail_open"] = False
        if _state["leader"]:
            logger.info("[SCHEDULER LEADER] pid=%s liberou os agendadores (dreno)", os.getpid())
        _release_lock_on_conn()
        _state["leader"] = False
        _close_conn()
    _wake.set()


def scheduler_leader_snapshot() -> dict[str, Any]:
    return {
        "leader": is_scheduler_leader(),
        "lock_held": bool(_state["leader"]),
        "released": bool(_state["released"]),
        "fail_open": bool(_state["fail_open"]),
        "last_error": _state["last_error"],
    }


def reset_scheduler_leader_for_tests() -> None:
    with _lock:
        _close_conn()
        _state.update(
            started=False,
            leader=False,
            released=False,
            fail_open=False,
            errors_since=None,
            last_error=None,
            last_other_holder_at=None,
            acquired_at=None,
        )
    _wake.clear()
