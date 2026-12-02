"""Hello, config remota e lista ao vivo dos painéis OS."""
from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from security.api_auth import resolve_client_ip
from security.painel_config_admin import require_painel_config_admin_ponto
from security.session_auth import SessionData, require_session
from services import painel_presence
from services import painel_remote_config_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(tags=["painel-remoto"])


class PainelHelloBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    client_id: str = Field(alias="clientId")
    route: str = ""
    sector: str = ""
    # Aba/janela do painel no mesmo navegador (1 = primeira).
    slot: int = Field(default=1, ge=1, le=99)


class PainelByeBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    client_id: str = Field(alias="clientId")


class PainelInstancePut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    nome: Optional[str] = None
    setor: Optional[str] = None
    descricao: Optional[str] = None


class PainelConfigPut(BaseModel):
    payload: Any


class PainelSelfConfigBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    client_id: str = Field(alias="clientId")
    payload: Any


# Config gravada pelo ⚙ do próprio painel: limita tamanho e frequência.
_SELF_CONFIG_MAX_BYTES = 256 * 1024
_SELF_CONFIG_PER_MINUTE = 12
_self_config_lock = threading.Lock()
_self_config_hits: dict[str, list[float]] = {}


def _self_config_rate_ok(client_id: str, now: Optional[float] = None) -> bool:
    ts = time.time() if now is None else now
    with _self_config_lock:
        hits = [t for t in _self_config_hits.get(client_id, []) if ts - t < 60.0]
        if len(hits) >= _SELF_CONFIG_PER_MINUTE:
            _self_config_hits[client_id] = hits
            return False
        hits.append(ts)
        _self_config_hits[client_id] = hits
        if len(_self_config_hits) > 5000:
            _self_config_hits.clear()
        return True


class PainelPresetBody(BaseModel):
    nome: str
    payload: Any


def _require_admin(session: SessionData = Depends(require_session)) -> SessionData:
    require_painel_config_admin_ponto(session.ponto)
    return session


@router.post("/api/painel/hello")
def post_hello(body: PainelHelloBody, request: Request):
    client_id = svc.normalize_client_id(body.client_id)
    if not client_id:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    ip = resolve_client_ip(request)
    route = svc.normalize_route(body.route)
    sector = svc.clip(body.sector, 128)
    # Heartbeat do painel: presença em memória a cada hello; MySQL só quando
    # muda algo ou a cada PERSIST_INTERVAL_SECONDS.
    if painel_presence.record(
        client_id, route=route, sector=sector, ip=ip, slot=body.slot
    ):
        svc.upsert_instance(
            client_id,
            ip=ip,
            route=route,
            setor=sector,
        )
    return {"status": "ok", "clientId": client_id}


@router.post("/api/painel/bye")
def post_bye(body: PainelByeBody):
    """Aba do painel fechada: tira da lista do admin na hora."""
    client_id = svc.normalize_client_id(body.client_id)
    if client_id:
        painel_presence.remove(client_id)
    return {"status": "ok"}


def _merge_live_instances() -> list[dict]:
    """Painéis abertos: WebSocket ativo + hello HTTP recente (um por clientId)."""
    from routers.realtime import manager

    merged: dict[str, dict] = {}
    for item in painel_presence.list_recent():
        merged[item["clientId"]] = {
            "clientId": item["clientId"],
            "route": item.get("route") or "",
            "sector": item.get("sector") or "",
            "ip": item.get("ip") or "",
            "slot": int(item.get("slot") or 1),
            "via": "http",
            "seen": item.get("seen"),
        }
    for item in manager.get_painel_instances():
        cid = item["clientId"]
        prev = merged.get(cid) or {}
        merged[cid] = {
            "clientId": cid,
            "route": item.get("route") or prev.get("route") or "",
            "sector": item.get("sector") or prev.get("sector") or "",
            # IP do hello HTTP já vem resolvido pelo proxy.
            "ip": prev.get("ip") or item.get("ip") or "",
            "slot": int(prev.get("slot") or item.get("slot") or 1),
            "via": "ws",
            "seen": prev.get("seen"),
        }
    return list(merged.values())


@router.get("/api/painel/config")
def get_config(clientId: str = Query(..., min_length=8, max_length=64)):
    client_id = svc.normalize_client_id(clientId)
    if not client_id:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    row = svc.fetch_config(client_id)
    if row is None:
        return {"payload": None, "updatedAt": None, "updatedBy": ""}
    return row


@router.post("/api/painel/config")
def post_self_config(body: PainelSelfConfigBody, request: Request):
    """⚙ do painel: grava a config deste dispositivo (clientId) no servidor.

    Mesma config que o admin edita em Painéis OS; assim o poll de config do
    painel não desfaz o que foi salvo no próprio painel.
    """
    client_id = svc.normalize_client_id(body.client_id)
    if not client_id:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    if not isinstance(body.payload, dict) or not str(body.payload.get("sector") or "").strip():
        raise HTTPException(status_code=400, detail="Payload inválido.")
    if len(json.dumps(body.payload, ensure_ascii=False)) > _SELF_CONFIG_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Configuração grande demais.")
    if not _self_config_rate_ok(client_id):
        raise HTTPException(status_code=429, detail="Muitas gravações. Aguarde um minuto.")
    session = getattr(request.state, "sagra_session", None)
    ponto = getattr(session, "ponto", None)
    actor = f"painel:{ponto}" if ponto else f"painel@{resolve_client_ip(request)}"
    saved = svc.upsert_config(client_id, body.payload, actor)
    sector = str(body.payload.get("sector") or "")
    svc.upsert_instance(client_id, setor=sector)
    # Janelas espelho do admin e o próprio painel em outras conexões.
    svc.push_config_update(client_id, payload=saved.get("payload"), sector=sector or None)
    return {"status": "ok", **saved}


@router.get("/api/admin/painel/instances")
def list_instances(_session: SessionData = Depends(_require_admin)):
    live = _merge_live_instances()
    stored = svc.fetch_instances_map([item["clientId"] for item in live])
    result = []
    for item in live:
        cid = item["clientId"]
        meta = stored.get(cid) or {}
        result.append(
            {
                "clientId": cid,
                "online": True,
                "nome": meta.get("nome") or "",
                "setor": meta.get("setor") or item.get("sector") or "",
                "descricao": meta.get("descricao") or "",
                # IP da conexão ao vivo (muda fora da rede interna).
                "ip": item.get("ip") or meta.get("ip") or "",
                "route": item.get("route") or meta.get("route") or "",
                "slot": item.get("slot") or 1,
                "via": item.get("via") or "ws",
                "lastSeen": meta.get("lastSeen"),
            }
        )
    result.sort(
        key=lambda row: (
            (row.get("nome") or row.get("ip") or row["clientId"]).lower(),
            row.get("slot") or 1,
        )
    )
    return {"instances": result}


@router.put("/api/admin/painel/instances/{client_id}")
@router.post("/api/admin/painel/instances/{client_id}/atualizar")
def put_instance(
    client_id: str,
    body: PainelInstancePut,
    session: SessionData = Depends(_require_admin),
):
    cid = svc.normalize_client_id(client_id)
    if not cid:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    try:
        row = svc.update_instance_profile(
            cid,
            nome=body.nome,
            setor=body.setor,
            descricao=body.descricao,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if body.setor is not None:
        setor = svc.clip(body.setor, 128)
        merged = svc.merge_config_sector(cid, setor, str(session.ponto))
        if merged and merged.get("payload") is not None:
            svc.push_config_update(cid, payload=merged["payload"], sector=setor)
        else:
            svc.push_config_update(cid, sector=setor)
    return {"status": "ok", "instance": row}


@router.put("/api/admin/painel/config/{client_id}")
@router.post("/api/admin/painel/config/{client_id}/atualizar")
def put_config(
    client_id: str,
    body: PainelConfigPut,
    session: SessionData = Depends(_require_admin),
):
    cid = svc.normalize_client_id(client_id)
    if not cid:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    if body.payload is None or not isinstance(body.payload, dict):
        raise HTTPException(status_code=400, detail="Payload inválido.")
    saved = svc.upsert_config(cid, body.payload, str(session.ponto))
    sector = ""
    if isinstance(saved.get("payload"), dict):
        sector = str(saved["payload"].get("sector") or "")
        svc.upsert_instance(cid, setor=sector)
    svc.push_config_update(cid, payload=saved.get("payload"), sector=sector or None)
    return {"status": "ok", **saved}


@router.get("/api/admin/painel/presets")
def list_presets(_session: SessionData = Depends(_require_admin)):
    return {"presets": svc.list_presets()}


@router.post("/api/admin/painel/presets")
def post_preset(
    body: PainelPresetBody,
    session: SessionData = Depends(_require_admin),
):
    try:
        row = svc.create_preset(body.nome, body.payload, str(session.ponto))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", "preset": row}


@router.delete("/api/admin/painel/presets/{preset_id}")
def remove_preset(
    preset_id: int,
    _session: SessionData = Depends(_require_admin),
):
    if not svc.delete_preset(preset_id):
        raise HTTPException(status_code=400, detail="Preset inválido.")
    return {"status": "ok"}
