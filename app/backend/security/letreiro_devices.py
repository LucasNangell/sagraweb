"""
Credencial por instalação do Letreiro (widget WPF de mesa).

Cada instalação pede um token próprio em ``POST /api/letreiro/dispositivos/registro``
(rede interna e cliente do Letreiro). O servidor guarda apenas o SHA-256 do token.
O token só vale depois que o administrador aprova o dispositivo e pode ser revogado
individualmente. Com o token aprovado o widget lê a fila, envia heartbeat e baixa a
própria configuração. O host e o usuário vêm do registro do dispositivo, e não do
corpo da requisição.

Variáveis de ambiente:
- ``SAGRA_LETREIRO_DEVICE_APPROVAL``: ``manual`` (padrão) ou ``auto``. Com ``auto``
  o dispositivo já nasce aprovado (somente rede interna).
- ``SAGRA_LETREIRO_LEGACY_LOGIN``: ``1`` (padrão) mantém o login antigo da conta de
  serviço sem senha para instalações ainda sem token aprovado; ``0`` desliga.
"""
from __future__ import annotations

import hashlib
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)

DEVICE_TOKEN_HEADER = "X-Letreiro-Device-Token"
STATUS_PENDING = "pendente"
STATUS_APPROVED = "aprovado"
STATUS_REVOKED = "revogado"
DEVICE_STATUSES = frozenset({STATUS_PENDING, STATUS_APPROVED, STATUS_REVOKED})

_APPROVAL_ENV = "SAGRA_LETREIRO_DEVICE_APPROVAL"
_LEGACY_LOGIN_ENV = "SAGRA_LETREIRO_LEGACY_LOGIN"

MAX_PENDING_DEVICES = 500
PENDING_TTL_DAYS = 7
TOKEN_MIN_LEN = 32
TOKEN_MAX_LEN = 128
_CACHE_TTL_SEC = 30.0
_TOUCH_INTERVAL_SEC = 60.0

_cache_lock = threading.Lock()
_cache: dict[str, tuple[float, Optional["LetreiroDevice"]]] = {}
_last_touch: dict[int, float] = {}


@dataclass(frozen=True)
class LetreiroDevice:
    id: int
    host_name: str
    windows_user: str
    status: str

    @property
    def approved(self) -> bool:
        return self.status == STATUS_APPROVED


class DeviceRegistrationLimit(Exception):
    """Fila de dispositivos pendentes cheia."""


def _env_flag(name: str, default: bool) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw not in {"0", "false", "no", "nao", "não", "off"}


def approval_mode() -> str:
    raw = (os.getenv(_APPROVAL_ENV) or "").strip().lower()
    return "auto" if raw == "auto" else "manual"


def legacy_login_enabled() -> bool:
    return _env_flag(_LEGACY_LOGIN_ENV, True)


def hash_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(48)


def token_shape_ok(token: Optional[str]) -> bool:
    raw = (token or "").strip()
    return TOKEN_MIN_LEN <= len(raw) <= TOKEN_MAX_LEN and all(
        ch.isalnum() or ch in "-_" for ch in raw
    )


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()
        _last_touch.clear()


def _db():
    from database import db

    return db


def _row_to_device(row: dict[str, Any]) -> LetreiroDevice:
    return LetreiroDevice(
        id=int(row.get("Id") or 0),
        host_name=str(row.get("HostName") or ""),
        windows_user=str(row.get("WindowsUser") or ""),
        status=str(row.get("Status") or ""),
    )


def find_device(token: Optional[str]) -> Optional[LetreiroDevice]:
    """Busca o dispositivo pelo token (com cache curto). Não filtra por status."""
    if not token_shape_ok(token):
        return None
    digest = hash_token(token.strip())
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(digest)
        if hit and now - hit[0] < _CACHE_TTL_SEC:
            return hit[1]
    rows = _db().execute_query(
        """
        SELECT Id, HostName, WindowsUser, Status
        FROM tabLetreiroDispositivo
        WHERE TokenHash = %s
        LIMIT 1
        """,
        (digest,),
    )
    device = _row_to_device(rows[0]) if rows else None
    with _cache_lock:
        _cache[digest] = (now, device)
    return device


def touch_device(device: LetreiroDevice, client_ip: str) -> None:
    now = time.monotonic()
    with _cache_lock:
        last = _last_touch.get(device.id, 0.0)
        if now - last < _TOUCH_INTERVAL_SEC:
            return
        _last_touch[device.id] = now
    try:
        _db().execute_query(
            "UPDATE tabLetreiroDispositivo SET LastSeen = NOW(), LastIp = %s WHERE Id = %s",
            ((client_ip or "")[:64], device.id),
        )
    except Exception as exc:  # pragma: no cover - telemetria não pode derrubar a leitura
        logger.warning("Letreiro: falha ao registrar acesso do dispositivo %s: %s", device.id, exc)


def register_device(host_name: str, windows_user: str, version: str, client_ip: str) -> tuple[LetreiroDevice, str]:
    host = (host_name or "").strip()[:128]
    user = (windows_user or "").strip()[:128]
    if not host or not user:
        raise ValueError("hostName e windowsUser são obrigatórios.")
    db = _db()
    db.execute_query(
        """
        DELETE FROM tabLetreiroDispositivo
        WHERE Status = %s AND CreatedAt < (NOW() - INTERVAL %s DAY)
        """,
        (STATUS_PENDING, PENDING_TTL_DAYS),
    )
    # Um novo pedido do mesmo computador/usuário substitui o pedido pendente anterior.
    db.execute_query(
        "DELETE FROM tabLetreiroDispositivo WHERE Status = %s AND HostName = %s AND WindowsUser = %s",
        (STATUS_PENDING, host, user),
    )
    rows = db.execute_query(
        "SELECT COUNT(*) AS Total FROM tabLetreiroDispositivo WHERE Status = %s",
        (STATUS_PENDING,),
    )
    pending = int((rows or [{}])[0].get("Total") or 0)
    if pending >= MAX_PENDING_DEVICES:
        raise DeviceRegistrationLimit("Muitos dispositivos aguardando aprovação.")
    status = STATUS_APPROVED if approval_mode() == "auto" else STATUS_PENDING
    token = new_token()
    digest = hash_token(token)

    def op(cursor):
        cursor.execute(
            """
            INSERT INTO tabLetreiroDispositivo
                (HostName, WindowsUser, TokenHash, Status, Version, CreatedAt, CreatedIp,
                 DecidedAt, DecidedBy)
            VALUES (%s, %s, %s, %s, %s, NOW(), %s, %s, %s)
            """,
            (
                host,
                user,
                digest,
                status,
                (version or "").strip()[:32],
                (client_ip or "")[:64],
                None if status == STATUS_PENDING else time.strftime("%Y-%m-%d %H:%M:%S"),
                "" if status == STATUS_PENDING else "auto",
            ),
        )
        return int(cursor.lastrowid or 0)

    device_id = db.execute_transaction([op])[0]
    logger.info("Letreiro: dispositivo registrado id=%s host=%s user=%s status=%s ip=%s",
                device_id, host, user, status, client_ip)
    return LetreiroDevice(id=device_id, host_name=host, windows_user=user, status=status), token


def list_devices() -> list[dict[str, Any]]:
    rows = _db().execute_query(
        """
        SELECT Id, HostName, WindowsUser, Status, Version, CreatedAt, CreatedIp,
               DecidedAt, DecidedBy, LastSeen, LastIp
        FROM tabLetreiroDispositivo
        ORDER BY FIELD(Status, 'pendente', 'aprovado', 'revogado'), CreatedAt DESC
        LIMIT 1000
        """
    )
    return [
        {
            "id": int(row.get("Id") or 0),
            "hostName": row.get("HostName") or "",
            "windowsUser": row.get("WindowsUser") or "",
            "status": row.get("Status") or "",
            "version": row.get("Version") or "",
            "createdAt": row.get("CreatedAt"),
            "createdIp": row.get("CreatedIp") or "",
            "decidedAt": row.get("DecidedAt"),
            "decidedBy": row.get("DecidedBy") or "",
            "lastSeen": row.get("LastSeen"),
            "lastIp": row.get("LastIp") or "",
        }
        for row in rows or []
    ]


def set_device_status(device_ids: list[int], status: str, actor: str) -> int:
    if status not in (STATUS_APPROVED, STATUS_REVOKED):
        raise ValueError("Situação inválida.")
    ids = sorted({int(i) for i in device_ids if int(i) > 0})
    if not ids:
        return 0
    placeholders = ", ".join(["%s"] * len(ids))
    # Um dispositivo revogado não volta a ser aprovado: a instalação precisa pedir um token novo.
    allowed_from = (STATUS_PENDING,) if status == STATUS_APPROVED else (STATUS_PENDING, STATUS_APPROVED)
    from_placeholders = ", ".join(["%s"] * len(allowed_from))

    def op(cursor):
        cursor.execute(
            f"""
            UPDATE tabLetreiroDispositivo
            SET Status = %s, DecidedAt = NOW(), DecidedBy = %s
            WHERE Id IN ({placeholders}) AND Status IN ({from_placeholders})
            """,
            (status, (actor or "")[:128], *ids, *allowed_from),
        )
        return int(cursor.rowcount or 0)

    changed = _db().execute_transaction([op])[0]
    clear_cache()
    logger.info("Letreiro: %s dispositivo(s) -> %s por %s", changed, status, actor)
    return changed
