"""Heartbeat, configuração remota (filtros e aparência), grupos, sons e dispositivos do letreiro WPF.

O Letreiro é só um widget que exibe os cards de notificação. A administração altera
filtros e aparência; não há envio de comandos nem captura de tela.

Autorização (ver ``security/api_auth.py``):
- rotas do widget (heartbeat, config, presets, sons): sessão de serviço do Letreiro,
  token aprovado do dispositivo ou o administrador;
- demais rotas: sessão da conta humana do administrador (``SAGRA_LETREIRO_ADMIN_PONTOS``).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from database import DatabaseConnectionError, db
from security import letreiro_devices
from services import letreiro_sounds_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/letreiro", tags=["letreiro"])

ONLINE_SECONDS = 120
# Intervalo devolvido às versões antigas do widget que ainda consultam a fila removida.
LEGACY_JOB_POLL_SEC = 120

# Campos que a administração pode alterar remotamente: só filtros e aparência.
# Conexão (URL da API, TLS, ponto, senha) e posição da janela ficam sempre locais.
_REMOTE_TOP_KEYS = {"pollintervalsec": "pollIntervalSec", "window": "window", "board": "board"}
_REMOTE_WINDOW_KEYS = {
    key.lower(): key
    for key in (
        "width",
        "opacity",
        "speedPxPerSec",
        "transparentBg",
        "notificationsEnabled",
        "notificationWidth",
        "notificationHeight",
        "notificationTitleFontSize",
        "notificationSituationFontSize",
        "notificationPadX",
        "notificationTextGap",
        "notificationOffsetRight",
        "notificationOffsetBottom",
        "notificationAnimation",
        "notificationSound",
        "notificationVisual",
        "tickerHtml",
        "tickerCardModel",
    )
}
_REMOTE_BOARD_KEYS = {key.lower(): key for key in ("sector", "columnCount", "columns", "showOs", "showSp")}
_REMOTE_COLUMN_KEYS = {
    key.lower(): key
    for key in (
        "id",
        "title",
        "statuses",
        "sector",
        "source",
        "hideWhenEmpty",
        "notify",
        "ponto",
        "observacao",
        "animation",
        "sound",
    )
}
MAX_REMOTE_COLUMNS = 24
MAX_REMOTE_PAYLOAD_BYTES = 256 * 1024


def normalize_windows_sam(windows_user: str | None) -> str:
    raw = (windows_user or "").strip()
    if not raw:
        return ""
    parts = raw.replace("/", "\\").split("\\")
    return parts[-1].strip().lower()


def _clip(value: str | None, size: int) -> str:
    return (value or "").strip()[:size]


def _parse_payload(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


def _as_datetime(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def _pick(source: Any, allowed: dict[str, str]) -> dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    out: dict[str, Any] = {}
    for key, value in source.items():
        canonical = allowed.get(str(key).lower())
        if canonical is not None:
            out[canonical] = value
    return out


def sanitize_remote_config(payload: Any) -> dict[str, Any]:
    """Mantém só filtros e aparência; descarta conexão, credenciais e campos desconhecidos."""
    top = _pick(payload, _REMOTE_TOP_KEYS)
    clean: dict[str, Any] = {}
    if "pollIntervalSec" in top:
        try:
            clean["pollIntervalSec"] = max(5, min(120, int(top["pollIntervalSec"])))
        except (TypeError, ValueError):
            pass
    window = _pick(top.get("window"), _REMOTE_WINDOW_KEYS)
    if window:
        clean["window"] = window
    board = _pick(top.get("board"), _REMOTE_BOARD_KEYS)
    if "columns" in board:
        columns = board["columns"] if isinstance(board["columns"], list) else []
        board["columns"] = [_pick(col, _REMOTE_COLUMN_KEYS) for col in columns[:MAX_REMOTE_COLUMNS]]
    if board:
        clean["board"] = board
    return clean


def current_admin(request: Request) -> str:
    """Conta do administrador autenticada pelo middleware (sessão SAGRA, nunca cabeçalho)."""
    from security.letreiro_service import AUTH_MODE_LETREIRO, is_letreiro_admin_ponto

    session = getattr(request.state, "sagra_session", None)
    ponto = getattr(session, "ponto", None)
    if session is None or getattr(session, "auth_mode", "") == AUTH_MODE_LETREIRO or not is_letreiro_admin_ponto(ponto):
        raise HTTPException(status_code=403, detail="Acesso restrito ao administrador do letreiro.")
    return f"p_{ponto}"


def _request_device(request: Request) -> Optional[letreiro_devices.LetreiroDevice]:
    device = getattr(request.state, "letreiro_device", None)
    return device if isinstance(device, letreiro_devices.LetreiroDevice) else None


def _widget_identity(request: Request, host: str | None, user: str | None) -> tuple[str, str]:
    """Com token de dispositivo, a identidade vem do registro aprovado e não do cliente."""
    device = _request_device(request)
    if device is not None:
        return _clip(device.host_name, 128), _clip(device.windows_user, 128)
    return _clip(host, 128), _clip(user, 128)


def _lookup_instance(host: str | None, user: str | None) -> Optional[tuple[str, str]]:
    host_name = _clip(host, 128)
    sam = normalize_windows_sam(user)
    if not host_name or not sam:
        return None
    rows = db.execute_query(
        """
        SELECT HostName, WindowsUser
        FROM tabLetreiroInstancia
        WHERE HostName = %s
        """,
        (host_name,),
    )
    for row in rows or []:
        stored_host = (row.get("HostName") or "").strip()
        stored_user = (row.get("WindowsUser") or "").strip()
        if normalize_windows_sam(stored_user) == sam:
            return stored_host or host_name, stored_user
    return None


class HeartbeatBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    host_name: str = Field(default="", alias="hostName")
    windows_user: str = Field(default="", alias="windowsUser")
    version: str = ""
    ponto: str = ""


class LetreiroConfigPut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    windows_user: str = Field(default="", alias="windowsUser")
    host_name: Optional[str] = Field(default=None, alias="hostName")
    target_user: Optional[str] = Field(default=None, alias="targetUser")
    apply_to_all: bool = Field(default=False, alias="applyToAll")
    payload: dict[str, Any]


class StationMember(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    host_name: str = Field(default="", alias="hostName")
    windows_user: str = Field(default="", alias="windowsUser")


class InstanceProfilePut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    windows_user: str = Field(default="", alias="windowsUser")
    host_name: str = Field(alias="hostName")
    target_user: str = Field(alias="targetUser")
    nome: str = ""
    setor: str = ""
    by_user: bool = Field(default=False, alias="byUser")


class LetreiroGroupBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    windows_user: str = Field(default="", alias="windowsUser")
    name: str
    members: list[StationMember] = Field(default_factory=list)


class DeviceRegisterBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    host_name: str = Field(alias="hostName")
    windows_user: str = Field(alias="windowsUser")
    version: str = ""


class DeviceDecisionBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    ids: list[int] = Field(default_factory=list)


def _validate_name(name: str | None) -> str:
    cleaned = _clip(name, 128)
    if not cleaned:
        raise HTTPException(status_code=400, detail="Nome é obrigatório.")
    return cleaned


def _is_duplicate_name(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "duplicate" in message or "uk_letreiro_grupo_nome" in message


def _row_int(row: dict[str, Any], key: str) -> Optional[int]:
    value = row.get(key)
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _insert_returning_id(sql: str, params: tuple[Any, ...]) -> int:
    def op(cursor):
        cursor.execute(sql, params)
        return int(cursor.lastrowid or 0)

    inserted = db.execute_transaction([op])[0]
    if not inserted:
        raise HTTPException(status_code=500, detail="Falha ao gravar o registro.")
    return inserted


def _normalize_members(members: list[StationMember] | None) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[tuple[str, str]] = []
    for item in members or []:
        host_name = _clip(item.host_name, 128)
        windows_user = _clip(item.windows_user, 128)
        if not host_name and not windows_user:
            continue
        if windows_user and not normalize_windows_sam(windows_user):
            raise HTTPException(status_code=400, detail="Usuário do grupo inválido.")
        key = (host_name.lower(), normalize_windows_sam(windows_user))
        if key in seen:
            continue
        seen.add(key)
        out.append((host_name, windows_user))
    return out


def _serialize_group(row: dict[str, Any], members: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "id": _row_int(row, "Id"),
        "name": row.get("Nome") or "",
        "members": members,
        "createdBy": row.get("CreatedBy") or "",
        "updatedBy": row.get("UpdatedBy") or "",
        "createdAt": row.get("CreatedAt"),
        "updatedAt": row.get("UpdatedAt"),
    }


def _load_group(group_id: int) -> dict[str, Any]:
    rows = db.execute_query(
        """
        SELECT Id, Nome, CreatedBy, UpdatedBy, CreatedAt, UpdatedAt
        FROM tabLetreiroGrupo
        WHERE Id = %s
        LIMIT 1
        """,
        (group_id,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Grupo não encontrado.")
    return rows[0]


def _list_group_members(group_id: int) -> list[dict[str, str]]:
    rows = db.execute_query(
        """
        SELECT HostName, WindowsUser
        FROM tabLetreiroGrupoMembro
        WHERE GrupoId = %s
        ORDER BY HostName, WindowsUser
        """,
        (group_id,),
    )
    return [
        {
            "hostName": row.get("HostName") or "",
            "windowsUser": row.get("WindowsUser") or "",
        }
        for row in rows or []
    ]


def _replace_group_members(group_id: int, members: list[tuple[str, str]]) -> None:
    def op(cursor):
        cursor.execute("DELETE FROM tabLetreiroGrupoMembro WHERE GrupoId = %s", (group_id,))
        for host, user in members:
            cursor.execute(
                """
                INSERT INTO tabLetreiroGrupoMembro (GrupoId, HostName, WindowsUser)
                VALUES (%s, %s, %s)
                """,
                (group_id, host, user),
            )

    db.execute_transaction([op])


# ---------------------------------------------------------------------------
# Rotas do widget
# ---------------------------------------------------------------------------


@router.post("/heartbeat")
def post_heartbeat(body: HeartbeatBody, request: Request):
    host, user = _widget_identity(request, body.host_name, body.windows_user)
    if not host or not user:
        raise HTTPException(status_code=400, detail="hostName e windowsUser são obrigatórios.")
    version = _clip(body.version, 32)
    ponto = _clip(body.ponto, 32)
    found = _lookup_instance(host, user)
    if found:
        stored_host, stored_user = found
        db.execute_query(
            """
            UPDATE tabLetreiroInstancia
            SET Version = %s, Ponto = %s, LastSeen = NOW()
            WHERE HostName = %s AND WindowsUser = %s
            """,
            (version, ponto, stored_host, stored_user),
        )
        return {"status": "ok"}
    db.execute_query(
        """
        INSERT INTO tabLetreiroInstancia (HostName, WindowsUser, Version, Ponto, LastSeen)
        VALUES (%s, %s, %s, %s, NOW())
        """,
        (host, user, version, ponto),
    )
    return {"status": "ok"}


def _list_painel_presets() -> list[dict[str, Any]]:
    from services import painel_remote_config_service as painel_svc

    return painel_svc.list_presets()


@router.get("/painel-presets")
def list_painel_presets():
    try:
        return {"presets": _list_painel_presets()}
    except Exception as exc:
        logger.warning("Presets do painel indisponíveis: %s", exc)
        return {"presets": []}


@router.get("/config")
def get_config(
    request: Request,
    host: Optional[str] = Query(default=None),
    user: Optional[str] = Query(default=None),
):
    host_name, windows_user = _widget_identity(request, host, user)
    if not host_name or not windows_user:
        raise HTTPException(status_code=400, detail="host e user são obrigatórios.")
    rows = db.execute_query(
        """
        SELECT Payload, UpdatedAt, UpdatedBy
        FROM tabLetreiroConfig
        WHERE HostName = %s AND WindowsUser = %s
        LIMIT 1
        """,
        (host_name, windows_user),
    )
    if not rows:
        return {"payload": None}
    try:
        payload = _parse_payload(rows[0].get("Payload"))
    except Exception as exc:
        logger.warning("Payload letreiro inválido %s/%s: %s", host_name, windows_user, exc)
        raise HTTPException(status_code=500, detail="Config remota inválida.") from exc
    return {
        "payload": sanitize_remote_config(payload),
        "updatedAt": rows[0].get("UpdatedAt"),
        "updatedBy": rows[0].get("UpdatedBy") or "",
    }


@router.get("/jobs/pending")
def pending_job():
    """Compatibilidade: a execução remota de comandos foi removida do Letreiro."""
    return {"job": None, "pollIntervalSec": LEGACY_JOB_POLL_SEC}


@router.get("/sounds")
def list_sounds():
    return {"sounds": letreiro_sounds_service.list_sounds()}


@router.get("/sounds/{sound_id}")
def get_sound(sound_id: str):
    path = letreiro_sounds_service.resolve_file(sound_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Som não encontrado.")
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=f"{sound_id}.mp3",
        content_disposition_type="inline",
    )


# ---------------------------------------------------------------------------
# Dispositivos (token por instalação)
# ---------------------------------------------------------------------------


@router.post("/dispositivos/registro")
def register_device(body: DeviceRegisterBody, request: Request):
    from security.api_auth import resolve_client_ip
    from security.letreiro_service import is_letreiro_client
    from security.public_access import is_local_login_request

    client_ip = resolve_client_ip(request)
    if not is_local_login_request(request, client_ip) or not is_letreiro_client(request):
        raise HTTPException(status_code=403, detail="Registro do Letreiro disponível só na rede interna.")
    try:
        device, token = letreiro_devices.register_device(
            body.host_name, body.windows_user, body.version, client_ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except letreiro_devices.DeviceRegistrationLimit as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"id": device.id, "token": token, "status": device.status}


@router.get("/dispositivos/status")
def device_status(
    x_letreiro_device_token: Optional[str] = Header(default=None, alias=letreiro_devices.DEVICE_TOKEN_HEADER),
):
    device = letreiro_devices.find_device(x_letreiro_device_token)
    if device is None:
        return {"status": "desconhecido"}
    return {"status": device.status}


@router.get("/dispositivos")
def list_devices(_actor: str = Depends(current_admin)):
    return {
        "devices": letreiro_devices.list_devices(),
        "approvalMode": letreiro_devices.approval_mode(),
        "legacyLogin": letreiro_devices.legacy_login_enabled(),
    }


@router.post("/dispositivos/aprovar")
def approve_devices(body: DeviceDecisionBody, actor: str = Depends(current_admin)):
    changed = letreiro_devices.set_device_status(body.ids, letreiro_devices.STATUS_APPROVED, actor)
    return {"status": "ok", "updated": changed}


@router.post("/dispositivos/revogar")
def revoke_devices(body: DeviceDecisionBody, actor: str = Depends(current_admin)):
    changed = letreiro_devices.set_device_status(body.ids, letreiro_devices.STATUS_REVOKED, actor)
    return {"status": "ok", "updated": changed}


# ---------------------------------------------------------------------------
# Administração
# ---------------------------------------------------------------------------


@router.get("/instances")
def list_instances(_actor: str = Depends(current_admin)):
    rows = db.execute_query(
        """
        SELECT i.HostName, i.WindowsUser, i.Nome, i.Setor, i.Version, i.Ponto, i.LastSeen,
               c.HostName AS ConfigHost
        FROM tabLetreiroInstancia i
        LEFT JOIN tabLetreiroConfig c
          ON c.HostName = i.HostName AND c.WindowsUser = i.WindowsUser
        ORDER BY i.LastSeen DESC
        """
    )
    now = datetime.now()
    items = []
    user_profiles: dict[str, tuple[str, str]] = {}
    for row in rows or []:
        sam = normalize_windows_sam(row.get("WindowsUser"))
        nome = row.get("Nome") or ""
        setor = row.get("Setor") or ""
        if sam and sam not in user_profiles and (nome or setor):
            user_profiles[sam] = (nome, setor)
    for row in rows or []:
        seen = _as_datetime(row.get("LastSeen"))
        online = bool(seen and (now - seen) <= timedelta(seconds=ONLINE_SECONDS))
        nome, setor = user_profiles.get(normalize_windows_sam(row.get("WindowsUser")), ("", ""))
        items.append(
            {
                "hostName": row.get("HostName") or "",
                "windowsUser": row.get("WindowsUser") or "",
                "nome": nome,
                "setor": setor,
                "version": row.get("Version") or "",
                "ponto": row.get("Ponto") or "",
                "lastSeen": row.get("LastSeen"),
                "online": online,
                "hasConfig": bool(row.get("ConfigHost")),
            }
        )
    return {"instances": items}


def _save_instance_profile(body: InstanceProfilePut) -> dict[str, str]:
    host = _clip(body.host_name, 128)
    target = _clip(body.target_user, 128)
    if not host or not target:
        raise HTTPException(status_code=400, detail="hostName e targetUser são obrigatórios.")
    rows = db.execute_query(
        """
        SELECT HostName FROM tabLetreiroInstancia
        WHERE HostName = %s AND WindowsUser = %s
        LIMIT 1
        """,
        (host, target),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Instância não encontrada.")
    if body.by_user:
        sam = normalize_windows_sam(target)
        if not sam:
            raise HTTPException(status_code=400, detail="Usuário inválido.")
        instances = db.execute_query("SELECT HostName, WindowsUser FROM tabLetreiroInstancia")
        targets = [
            (row.get("HostName"), row.get("WindowsUser"))
            for row in instances or []
            if normalize_windows_sam(row.get("WindowsUser")) == sam
        ]

        def update_user_profiles(cursor):
            for target_host, target_user in targets:
                cursor.execute(
                    "UPDATE tabLetreiroInstancia SET Nome = %s, Setor = %s WHERE HostName = %s AND WindowsUser = %s",
                    (_clip(body.nome, 128), _clip(body.setor, 128), target_host, target_user),
                )

        db.execute_transaction([update_user_profiles])
        return {"status": "ok"}
    db.execute_query(
        """
        UPDATE tabLetreiroInstancia
        SET Nome = %s, Setor = %s
        WHERE HostName = %s AND WindowsUser = %s
        """,
        (_clip(body.nome, 128), _clip(body.setor, 128), host, target),
    )
    return {"status": "ok"}


@router.put("/instances")
def put_instance_profile(body: InstanceProfilePut, _actor: str = Depends(current_admin)):
    return _save_instance_profile(body)


@router.post("/instances/update")
def post_instance_profile(body: InstanceProfilePut, _actor: str = Depends(current_admin)):
    return _save_instance_profile(body)


def _upsert_config(host: str, user: str, payload_json: str, updated_by: str) -> None:
    db.execute_query(
        """
        INSERT INTO tabLetreiroConfig (HostName, WindowsUser, Payload, UpdatedAt, UpdatedBy)
        VALUES (%s, %s, %s, NOW(), %s)
        ON DUPLICATE KEY UPDATE
            Payload = VALUES(Payload),
            UpdatedAt = NOW(),
            UpdatedBy = VALUES(UpdatedBy)
        """,
        (host, user, payload_json, updated_by),
    )


def _save_config(body: LetreiroConfigPut, actor: str) -> dict[str, Any]:
    try:
        payload_json = json.dumps(sanitize_remote_config(body.payload))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Payload inválido.") from exc
    if len(payload_json.encode("utf-8")) > MAX_REMOTE_PAYLOAD_BYTES:
        raise HTTPException(status_code=400, detail="Configuração grande demais.")

    if body.apply_to_all:
        rows = db.execute_query("SELECT HostName, WindowsUser FROM tabLetreiroInstancia")
        if not rows:
            raise HTTPException(status_code=400, detail="Nenhuma instância conhecida.")
        for row in rows:
            _upsert_config(
                _clip(row.get("HostName"), 128),
                _clip(row.get("WindowsUser"), 128),
                payload_json,
                actor,
            )
        return {"status": "ok", "updated": len(rows)}

    host = _clip(body.host_name, 128)
    target = _clip(body.target_user, 128)
    if not host or not target:
        raise HTTPException(status_code=400, detail="hostName e targetUser são obrigatórios.")
    _upsert_config(host, target, payload_json, actor)
    return {"status": "ok", "updated": 1}


@router.put("/config")
def put_config(body: LetreiroConfigPut, actor: str = Depends(current_admin)):
    return _save_config(body, actor)


@router.post("/config/update")
def post_config(body: LetreiroConfigPut, actor: str = Depends(current_admin)):
    return _save_config(body, actor)


@router.get("/groups")
def list_groups(_actor: str = Depends(current_admin)):
    rows = db.execute_query(
        """
        SELECT Id, Nome, CreatedBy, UpdatedBy, CreatedAt, UpdatedAt
        FROM tabLetreiroGrupo
        ORDER BY Nome
        """
    )
    groups = [
        _serialize_group(row, _list_group_members(_row_int(row, "Id") or 0))
        for row in rows or []
    ]
    return {"groups": groups, "identityGroups": True}


@router.post("/groups")
def create_group(body: LetreiroGroupBody, actor: str = Depends(current_admin)):
    nome = _validate_name(body.name)
    members = _normalize_members(body.members)
    try:
        group_id = _insert_returning_id(
            """
            INSERT INTO tabLetreiroGrupo
                (Nome, CreatedBy, UpdatedBy, CreatedAt, UpdatedAt)
            VALUES (%s, %s, %s, NOW(), NOW())
            """,
            (nome, actor, actor),
        )
    except DatabaseConnectionError as exc:
        if _is_duplicate_name(exc):
            raise HTTPException(status_code=409, detail="Já existe um grupo com esse nome.") from exc
        raise
    _replace_group_members(group_id, members)
    return {"status": "ok", "id": group_id}


def _update_group(group_id: int, body: LetreiroGroupBody, actor: str) -> dict[str, str]:
    _load_group(group_id)
    nome = _validate_name(body.name)
    members = _normalize_members(body.members)
    try:
        db.execute_query(
            """
            UPDATE tabLetreiroGrupo
            SET Nome = %s, UpdatedBy = %s, UpdatedAt = NOW()
            WHERE Id = %s
            """,
            (nome, actor, group_id),
        )
    except DatabaseConnectionError as exc:
        if _is_duplicate_name(exc):
            raise HTTPException(status_code=409, detail="Já existe um grupo com esse nome.") from exc
        raise
    _replace_group_members(group_id, members)
    return {"status": "ok"}


@router.put("/groups/{group_id}")
def update_group(group_id: int, body: LetreiroGroupBody, actor: str = Depends(current_admin)):
    return _update_group(group_id, body, actor)


@router.post("/groups/{group_id}/update")
def post_update_group(group_id: int, body: LetreiroGroupBody, actor: str = Depends(current_admin)):
    return _update_group(group_id, body, actor)


def _delete_group(group_id: int) -> dict[str, str]:
    _load_group(group_id)
    db.execute_query("DELETE FROM tabLetreiroGrupo WHERE Id = %s", (group_id,))
    return {"status": "ok"}


@router.delete("/groups/{group_id}")
def delete_group(group_id: int, _actor: str = Depends(current_admin)):
    return _delete_group(group_id)


@router.post("/groups/{group_id}/delete")
def post_delete_group(group_id: int, _actor: str = Depends(current_admin)):
    return _delete_group(group_id)


class LetreiroSoundUploadJson(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    filename: str = Field(default="som.mp3")
    content_base64: str = Field(alias="contentBase64")
    windows_user: Optional[str] = Field(default=None, alias="windowsUser")


def _decode_sound_base64(raw: str) -> bytes:
    import base64
    import binascii

    text = (raw or "").strip()
    if "," in text and text.lower().startswith("data:"):
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Base64 inválido.") from exc


@router.post("/sounds")
def upload_sound_json(body: LetreiroSoundUploadJson, _actor: str = Depends(current_admin)):
    """Upload via JSON/base64 — funciona pelo proxy AdminHost (sem multipart)."""
    content = _decode_sound_base64(body.content_base64)
    try:
        row = letreiro_sounds_service.save_upload(body.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "sound": row}


@router.post("/sounds/multipart")
async def upload_sound_multipart(file: UploadFile = File(...), _actor: str = Depends(current_admin)):
    content = await file.read()
    try:
        row = letreiro_sounds_service.save_upload(file.filename, content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "sound": row}


def _delete_sound(sound_id: str) -> dict[str, str]:
    if not letreiro_sounds_service.delete_sound(sound_id):
        raise HTTPException(status_code=404, detail="Som não encontrado.")
    return {"status": "ok"}


@router.delete("/sounds/{sound_id}")
def delete_sound(sound_id: str, _actor: str = Depends(current_admin)):
    return _delete_sound(sound_id)


@router.post("/sounds/{sound_id}/delete")
def post_delete_sound(sound_id: str, _actor: str = Depends(current_admin)):
    return _delete_sound(sound_id)
