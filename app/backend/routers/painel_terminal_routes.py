"""Chave de terminal de painel: emissão/renovação (pública) e aprovação (admin)."""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from security.api_auth import resolve_client_ip
from security.painel_config_admin import require_painel_config_admin_ponto
from security.session_auth import SessionData, _session_cookie_secure, require_session
from services import painel_remote_config_service as remote_svc
from services import painel_terminal_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(tags=["painel-terminal"])


class TerminalChaveBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    client_id: str = Field(alias="clientId")


class AprovarPedidoBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    codigo: str
    descricao: str = ""
    liberar_tablet: bool = Field(default=False, alias="liberarTablet")


def _require_admin(session: SessionData = Depends(require_session)) -> SessionData:
    require_painel_config_admin_ponto(session.ponto)
    return session


def _apply_cookies(response: JSONResponse, result: svc.TerminalResult) -> None:
    secure = _session_cookie_secure()
    if result.set_key:
        response.set_cookie(
            key=svc.KEY_COOKIE_NAME,
            value=result.set_key,
            max_age=svc.KEY_COOKIE_MAX_AGE,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
    elif result.clear_key:
        response.delete_cookie(key=svc.KEY_COOKIE_NAME, path="/")
    if result.set_pedido:
        response.set_cookie(
            key=svc.PEDIDO_COOKIE_NAME,
            value=result.set_pedido,
            max_age=svc.PEDIDO_COOKIE_MAX_AGE,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
    elif result.clear_pedido:
        response.delete_cookie(key=svc.PEDIDO_COOKIE_NAME, path="/")


@router.post("/api/painel-terminal/chave")
def post_terminal_chave(body: TerminalChaveBody, request: Request):
    """Valida, renova ou entrega a chave do terminal; abre pedido quando não há."""
    client_id = remote_svc.normalize_client_id(body.client_id)
    if not client_id:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    ip = resolve_client_ip(request)
    try:
        result = svc.ensure_terminal(
            client_id=client_id,
            ip=ip,
            user_agent=request.headers.get("user-agent") or "",
            key_secret=request.cookies.get(svc.KEY_COOKIE_NAME),
            pedido_secret=request.cookies.get(svc.PEDIDO_COOKIE_NAME),
        )
    except Exception:
        logger.exception("Falha ao validar chave de terminal (ip=%s)", ip)
        raise HTTPException(status_code=503, detail="Chave do terminal indisponível.")
    svc.apply_side_effects(result)
    response = JSONResponse(result.to_public(), headers={"Cache-Control": "no-store"})
    _apply_cookies(response, result)
    return response


@router.get("/api/admin/painel/terminais")
def get_terminais(_session: SessionData = Depends(_require_admin)):
    return svc.list_admin_overview()


@router.post("/api/admin/painel/terminais/pedidos/{pedido_id}/aprovar")
def post_aprovar_pedido(
    pedido_id: int,
    body: AprovarPedidoBody,
    session: SessionData = Depends(_require_admin),
):
    try:
        result = svc.approve_pedido(
            pedido_id,
            codigo=body.codigo,
            admin_ponto=str(session.ponto),
            descricao=body.descricao,
            liberar_tablet=body.liberar_tablet,
        )
    except svc.TerminalAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", **result}


@router.post("/api/admin/painel/terminais/pedidos/{pedido_id}/rejeitar")
def post_rejeitar_pedido(
    pedido_id: int,
    session: SessionData = Depends(_require_admin),
):
    try:
        svc.reject_pedido(pedido_id, admin_ponto=str(session.ponto))
    except svc.TerminalAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok"}


@router.post("/api/admin/painel/terminais/{chave_id}/revogar")
def post_revogar_terminal(
    chave_id: int,
    session: SessionData = Depends(_require_admin),
):
    svc.revoke_terminal(chave_id, admin_ponto=str(session.ponto))
    return {"status": "ok"}
