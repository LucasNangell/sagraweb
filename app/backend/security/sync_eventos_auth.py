"""Autorização do endpoint de eventos enviados pelos clients Access (modSagraSync).

Os clients não têm sessão nem MASTER_IP: autenticam por um token fixo no cabeçalho
``X-Sagra-Cliente`` e só são aceitos vindos da rede interna. Token vazio = endpoint desligado.
"""
from __future__ import annotations

import hmac
import ipaddress
import logging
import os

from starlette.requests import Request

logger = logging.getLogger(__name__)

SYNC_EVENTOS_PATH = "/api/sync/eventos"
_HEADER = "x-sagra-cliente"
_ENV_TOKEN = "SAGRA_SYNC_CLIENTE_TOKEN"


def _normalize(path: str) -> str:
    norm = (path or "").rstrip("/") or "/"
    if norm.startswith("/sagra/api/"):
        return norm[len("/sagra"):]
    return norm


def is_sync_eventos_path(path: str, method: str) -> bool:
    return method.upper() == "POST" and _normalize(path) == SYNC_EVENTOS_PATH


def token_configurado() -> str:
    return (os.getenv(_ENV_TOKEN) or "").strip()


def ip_rede_interna(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    return addr.is_private or addr.is_loopback


def is_sync_eventos_authorized(request: Request, client_ip: str) -> bool:
    configurado = token_configurado()
    if not configurado:
        logger.warning("%s não configurado: /api/sync/eventos recusado.", _ENV_TOKEN)
        return False
    informado = (request.headers.get(_HEADER) or "").strip()
    if not informado or not hmac.compare_digest(configurado, informado):
        return False
    return ip_rede_interna(client_ip)
