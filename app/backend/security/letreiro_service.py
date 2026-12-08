"""
Conta de serviço do Letreiro (widget WPF de mesa).

O Letreiro é um sistema independente: cada instalação faz login com o ponto de
serviço configurado (padrão ``654321`` / ``usr_sefoc``), sem senha, em qualquer
computador da rede interna. Como esse ponto não tem vínculo com os IPs das
máquinas, o login local comum exigiria senha e o Letreiro ficaria refazendo o
login a cada ciclo.

Para isso o login vira uma sessão ``letreiro``:
- só para os pontos listados em ``SAGRA_LETREIRO_SERVICE_PONTOS``;
- só quando quem chama é o cliente do Letreiro (User-Agent ``SAGRA-Letreiro/``);
- só na rede interna (mesma fronteira do login local);
- a sessão vale apenas no IP em que foi criada e apenas nas rotas de leitura
  que o Letreiro usa (fila, busca de OS, auxiliares, e-mails vinculados).
"""
from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from starlette.requests import HTTPConnection

    from security.session_auth import SessionData

AUTH_MODE_LETREIRO = "letreiro"
LETREIRO_USER_AGENT_PREFIX = "SAGRA-Letreiro/"
_SERVICE_PONTOS_ENV = "SAGRA_LETREIRO_SERVICE_PONTOS"
_DEFAULT_SERVICE_PONTOS = "654321"

_LETREIRO_GET_PREFIXES = (
    "/api/os/search",
    "/api/pcp/queue",
    "/api/aux/setores",
    "/api/aux/andamentos",
    "/api/aux/situacoes",
    "/api/email/inbox-os",
)
_LETREIRO_OS_READ_RE = re.compile(r"^/api/os/\d{1,4}/\d{1,9}/(?:details|path)$")


def letreiro_service_pontos() -> frozenset[int]:
    raw = os.getenv(_SERVICE_PONTOS_ENV)
    if raw is None:
        raw = _DEFAULT_SERVICE_PONTOS
    pontos: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            pontos.add(int(part))
    return frozenset(pontos)


def is_letreiro_service_ponto(ponto: Optional[int]) -> bool:
    return ponto is not None and int(ponto) in letreiro_service_pontos()


def is_letreiro_client(request: "HTTPConnection") -> bool:
    agent = request.headers.get("user-agent") or ""
    return agent.startswith(LETREIRO_USER_AGENT_PREFIX)


def is_letreiro_service_login(request: "HTTPConnection", ponto: int) -> bool:
    return is_letreiro_service_ponto(ponto) and is_letreiro_client(request)


def is_letreiro_session(session: Optional["SessionData"]) -> bool:
    return (
        session is not None
        and session.auth_mode == AUTH_MODE_LETREIRO
        and is_letreiro_service_ponto(session.ponto)
    )


def is_letreiro_api_route(api_path: str, method: str) -> bool:
    norm = (api_path or "").rstrip("/") or "/"
    if norm.startswith("/api/letreiro/") or norm == "/api/letreiro":
        return True
    if (method or "GET").upper() != "GET":
        return False
    if norm in ("/api/auth/me", "/api/permissions"):
        return True
    if any(norm == p or norm.startswith(p + "/") for p in _LETREIRO_GET_PREFIXES):
        return True
    return bool(_LETREIRO_OS_READ_RE.match(norm))


def letreiro_service_permissions(client_ip: str) -> dict:
    """Somente leitura dos painéis — nada de ações sobre OS ou telas do sistema."""
    from painel_permissions import enrich_permissions
    from security.painel_access import build_painel_only_permissions

    perms = build_painel_only_permissions(client_ip)
    perms["sb_dashboard_setor"] = True
    perms["sb_dashboard_global"] = True
    return enrich_permissions(perms)
