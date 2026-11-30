"""POST /api/sync/eventos — eventos de alteração enviados pelos clients Access (modSagraSync).

A autenticação (token ``X-Sagra-Cliente`` + rede interna) é feita no APIAccessMiddleware, antes das
regras de ``/api/sync/*``; por isso esta rota fica num router próprio, sempre registrado, e
funciona mesmo com SYNC_ANDAMENTOS_ENABLED=false.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from security.api_auth import resolve_client_ip
from services import sync_eventos_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(tags=["sync-eventos"])


class LoteEventos(BaseModel):
    cliente: dict[str, Any] | None = None
    # Itens sem esquema: cada evento é validado no serviço e, se inválido, só ele é descartado.
    eventos: list[Any] = Field(default_factory=list, max_length=svc.LOTE_MAX)


@router.post("/sync/eventos")
def receber_eventos(lote: LoteEventos, request: Request) -> dict:
    ip = resolve_client_ip(request)
    try:
        return {"ok": True, **svc.gravar_eventos(lote.eventos, lote.cliente, ip)}
    except Exception:
        logger.exception("sync_eventos: falha ao gravar lote de %s", ip)
        # 503 = o client mantém o lote na fila e reenvia depois
        raise HTTPException(status_code=503, detail="Falha ao gravar eventos; reenviar depois.")
