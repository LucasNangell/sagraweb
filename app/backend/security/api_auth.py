"""

Autenticação/autorização da API — Fase B (sessão HttpOnly) + RBAC por IP.

As APIs internas exigem uma sessão válida e aplicam as permissões do usuário.

"""

from __future__ import annotations



import logging

import os
import re

from typing import Optional, Set, Tuple



from fastapi import HTTPException, Request
from starlette.requests import HTTPConnection

from starlette.middleware.base import BaseHTTPMiddleware

from starlette.responses import JSONResponse



from security.session_auth import (
    SESSION_ERROR_INVALID,
    SESSION_ERROR_IP_MISMATCH,
    get_session_from_request,
)



logger = logging.getLogger(__name__)



# Rotas públicas (sem sessão)

_PUBLIC_GET_EXACT: Set[str] = {

    "/health",

    "/api/app-version",

    "/api/config/public",

    "/api/auth/me",

    "/api/auth/activate/check",

    "/api/auth/reset-password/check",

    "/api/auth/cliente/activate/check",

    "/api/permissions/painel-scope",

    "/api/push/vapid-public-key",
    # Letreiro: versões antigas do widget consultam a fila de comandos removida;
    # a rota responde sempre sem trabalho e não acessa o banco.
    "/api/letreiro/jobs/pending",
    # Situação do dispositivo: a rota valida o token do próprio widget.
    "/api/letreiro/dispositivos/status",


    "/openapi.json",

    "/docs",

    "/redoc",

}

_PUBLIC_POST_EXACT: Set[str] = {
    "/api/auth/activate/check",
    "/api/auth/reset-password/check",

    "/api/access-request",

    "/api/auth/session",

    "/api/auth/login",

    "/api/auth/activate",

    "/api/auth/password-email",
    "/api/auth/forgot-password",

    "/api/auth/reset-password",

    "/api/auth/logout",

    "/api/users/identify",

    "/api/auth/cliente/login",

    "/api/auth/cliente/activate",

    "/api/auth/cliente/logout",
    # Pedido de token do Letreiro: a rota exige rede interna e o cliente do widget.
    "/api/letreiro/dispositivos/registro",

}



_PUBLIC_PREFIXES: Tuple[str, ...] = (

    "/api/client/",

    # Abertura de chamado de manutenção pelo QR Code da máquina (sem login/IP).
    "/api/manutencao/publico/",

    # App Android da Manutenção: autenticado pelo token do aparelho em cada rota.
    "/api/manutencao/app/",

)

# Portal do cliente: GET com token na query (validado no handler da rota)
_CLIENT_ANALYSIS_GET_RE = re.compile(r"^/api/analise/client/\d+/\d+$")
_CLIENT_INDICATION_GET_RE = re.compile(
    r"^/api/analise/item/\d+/indication/[^/]+\.(png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
_USER_NAME_LOOKUP_RE = re.compile(r"^/api/auth/user-name/\d+$")



# Apenas MASTER / servidor local (+ sessão válida)

_ADMIN_PREFIXES: Tuple[str, ...] = (

    "/api/admin/",

    "/api/sync/",

)

_ADMIN_EXACT: Set[str] = {

    "/api/connected-ips",

}





def resolve_client_ip(request: HTTPConnection) -> str:
    """Endereço ASGI, já resolvido pelo Uvicorn para proxies confiáveis."""
    from ipaddress import IPv6Address, ip_address

    try:
        addr = ip_address(request.client.host if request.client else "")
    except ValueError:
        return "unknown"
    if isinstance(addr, IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(addr)


def is_privileged_ip(ip: str) -> bool:
    """MASTER, servidor local e loopback são terminais administrativos."""
    master, local = _get_allowed_ips_config()
    from config_manager import config_manager

    server_host = str(config_manager.get("server_host") or local)
    if ip in {master, local, server_host, "127.0.0.1", "::1"}:
        return True
    return _is_development_mode() and ip == os.getenv("SAGRA_DEV_CLIENT_IP", "").strip()


def is_privileged_request(request: Request) -> bool:
    from security.public_access import is_local_login_request

    client_ip = resolve_client_ip(request)
    return is_local_login_request(request, client_ip) and is_privileged_ip(client_ip)


def _get_allowed_ips_config():

    from config_manager import config_manager



    allowed = config_manager.get("allowed_ips") or {}

    master = allowed.get("master") or config_manager.get("allowed_ips.master") or "10.120.2.11"

    local = allowed.get("local_network") or config_manager.get("allowed_ips.local_network") or "10.1.1.73"

    return str(master), str(local)





def is_master_client(request: Request) -> bool:
    if is_privileged_request(request):
        return True
    from security.remote_master import is_remote_master_request

    return is_remote_master_request(request)





def require_master_ip(request: Request) -> None:

    if not is_master_client(request):

        logger.warning(

            "Acesso admin negado para IP %s em %s",

            resolve_client_ip(request),

            request.url.path,

        )

        raise HTTPException(

            status_code=403,

            detail="Acesso restrito ao terminal administrativo (MASTER_IP).",

        )





def _is_public_api(path: str, method: str) -> bool:

    if path in _PUBLIC_GET_EXACT and method == "GET":

        return True

    if path in _PUBLIC_POST_EXACT and method == "POST":

        return True

    if method == "GET" and _CLIENT_ANALYSIS_GET_RE.match(path):

        return True

    if method == "GET" and _CLIENT_INDICATION_GET_RE.match(path):

        return True

    if method == "GET" and _USER_NAME_LOOKUP_RE.match(path):

        return True

    return any(path.startswith(prefix) for prefix in _PUBLIC_PREFIXES)





def _is_admin_api(path: str) -> bool:

    # Configurações delegáveis são autorizadas por página + aba após resolver a ACL.
    from configuracoes_permissions import configuration_api_tabs
    if configuration_api_tabs(path):
        return False

    # Config remota dos painéis OS: gate por ponto 918713 no handler, não MASTER_IP.
    if path == "/api/admin/painel" or path.startswith("/api/admin/painel/"):

        return False

    if path in _ADMIN_EXACT:

        return True

    return any(path.startswith(prefix) for prefix in _ADMIN_PREFIXES)





def _is_development_mode() -> bool:

    try:

        from config_manager import config_manager

        return config_manager.is_development()

    except Exception:

        return os.getenv("ENV", "").lower() in ("development", "dev", "local")





def _forbidden(detail: str, code: str | None = None) -> JSONResponse:

    content: dict = {"detail": detail}
    if code:
        content["code"] = code
    return JSONResponse(status_code=403, content=content)


LETREIRO_DEVICE_INVALID = "letreiro_dispositivo_invalido"
LETREIRO_DEVICE_PENDING = "letreiro_dispositivo_pendente"


async def _dispatch_letreiro_device(request: Request, call_next, api_path: str, method: str, token: str):
    """Requisição autenticada pelo token por instalação do Letreiro."""
    import time

    from security.letreiro_devices import STATUS_PENDING, find_device, touch_device
    from security.letreiro_service import (
        AUTH_MODE_LETREIRO,
        is_letreiro_api_route,
        is_letreiro_widget_route,
        letreiro_service_permissions,
        letreiro_service_pontos,
    )
    from security.public_access import is_local_login_request
    from security.session_auth import SessionData

    client_ip = resolve_client_ip(request)
    if not is_local_login_request(request, client_ip):
        logger.warning("Letreiro: token de dispositivo fora da rede interna ip=%s path=%s", client_ip, api_path)
        return _forbidden("O token do Letreiro só vale na rede interna.", LETREIRO_DEVICE_INVALID)
    if not (is_letreiro_api_route(api_path, method) or is_letreiro_widget_route(api_path, method)):
        return _forbidden("O token do Letreiro não dá acesso a esta função.")
    device = find_device(token)
    if device is None or not device.approved:
        pending = device is not None and device.status == STATUS_PENDING
        return JSONResponse(
            status_code=401,
            content={
                "detail": "Dispositivo do Letreiro aguardando aprovação."
                if pending
                else "Dispositivo do Letreiro não reconhecido ou revogado.",
                "code": LETREIRO_DEVICE_PENDING if pending else LETREIRO_DEVICE_INVALID,
            },
        )
    pontos = sorted(letreiro_service_pontos())
    request.state.sagra_session = SessionData(
        ponto=pontos[0] if pontos else 0,
        nome="Letreiro",
        ip=client_ip,
        iat=int(time.time()),
        auth_mode=AUTH_MODE_LETREIRO,
    )
    request.state.sagra_permissions = letreiro_service_permissions(client_ip)
    request.state.letreiro_device = device
    touch_device(device, client_ip)
    return await call_next(request)


def _maybe_refresh_session(response, session) -> None:
    """Renovação deslizante do cookie de sessão (ver session_auth)."""
    from security.session_auth import refresh_session_cookie, session_needs_refresh

    try:
        if session_needs_refresh(session):
            refresh_session_cookie(response, session)
    except Exception:
        logger.exception("Falha ao renovar cookie de sessão")


def _normalize_api_middleware_path(path: str) -> str:
    """Remove prefixo /sagra quando a requisição chega direto ao Uvicorn unificado."""
    norm = (path or "").rstrip("/") or "/"
    if norm == "/sagra/api":
        return "/api"
    if norm.startswith("/sagra/api/"):
        return norm[len("/sagra") :]
    return norm


def _is_websocket_upgrade_path(path: str) -> bool:
    norm = _normalize_api_middleware_path(path).rstrip("/") or "/"
    return norm in ("/ws", "/api/ws")


class APIAccessMiddleware(BaseHTTPMiddleware):

    """

    1) Exige cookie de sessão válido (Fase B).

    2) Valida IP da sessão contra ip_permissions (sem fail-open).

    3) Rotas admin exigem MASTER_IP.

    """



    async def dispatch(self, request: Request, call_next):

        path = request.url.path.rstrip("/") or "/"
        api_path = _normalize_api_middleware_path(path)

        method = request.method.upper()

        # WebSocket — autenticação no handler (realtime.py); não bypassar totalmente
        if _is_websocket_upgrade_path(path):
            return await call_next(request)

        # Notify — autenticação dedicada (secret / IP legado / MASTER+sessão)
        if api_path == "/api/realtime/notify" and method == "POST":
            from security.notify_auth import is_notify_authorized

            if is_notify_authorized(request):
                return await call_next(request)
            logger.warning(
                "Notify negado: ip=%s path=%s",
                resolve_client_ip(request),
                path,
            )
            return _forbidden("Notificação não autorizada.")

        # A rota valida a chave individual e a reserva dentro da transação.
        if api_path == "/api/analise-worker/exchange" and method == "POST":
            return await call_next(request)

        # Worker Papelaria Corel — secret dedicado (sem sessão humana)
        from security.papelaria_worker_auth import (
            is_papelaria_worker_authorized,
            is_papelaria_worker_path,
        )

        if is_papelaria_worker_path(api_path, method):
            if is_papelaria_worker_authorized(request):
                return await call_next(request)
            logger.warning(
                "Worker papelaria negado: ip=%s path=%s",
                resolve_client_ip(request),
                path,
            )
            return JSONResponse(
                status_code=401,
                content={"detail": "Worker não autorizado."},
            )

        # Clients Access (modSagraSync) — token X-Sagra-Cliente + rede interna, antes das regras de /api/sync/*
        from security.sync_eventos_auth import (
            is_sync_eventos_authorized,
            is_sync_eventos_path,
        )

        if is_sync_eventos_path(api_path, method):
            client_ip = resolve_client_ip(request)
            if is_sync_eventos_authorized(request, client_ip):
                return await call_next(request)
            logger.warning("Eventos sync negados: ip=%s path=%s", client_ip, path)
            return JSONResponse(
                status_code=401,
                content={"detail": "Cliente de sync não autorizado."},
            )

        if not api_path.startswith("/api/"):
            return await call_next(request)



        if _is_public_api(api_path, method):

            return await call_next(request)



        from security.letreiro_devices import DEVICE_TOKEN_HEADER

        device_token = request.headers.get(DEVICE_TOKEN_HEADER)
        if device_token is not None:
            return await _dispatch_letreiro_device(request, call_next, api_path, method, device_token)

        from security.painel_access import (
            allow_painel_anonymous_api,
        )
        from security.session_auth import (
            get_cliente_session_from_request,
            is_cliente_session,
        )

        from routers.ip_admin_routes import get_client_permissions

        session = get_session_from_request(request)
        client_ip = resolve_client_ip(request)

        if api_path.startswith("/api/cliente/"):
            cliente_session = get_cliente_session_from_request(request)
            if not is_cliente_session(cliente_session):
                return _forbidden("Sessão de cliente ausente ou inválida.")
            request.state.sagra_session = cliente_session
            request.state.sagra_permissions = {}
            return await call_next(request)

        if session is None:
            if allow_painel_anonymous_api(
                api_path,
                method,
                client_ip=client_ip,
                get_client_permissions=get_client_permissions,
            ):
                request.state.sagra_permissions = get_client_permissions(client_ip)
                return await call_next(request)
            logger.warning("API 403: sessão ausente path=%s", path)
            # #region agent log
            try:
                import json as _json, time as _time
                from pathlib import Path as _Path
                _log = _Path(__file__).resolve().parents[3] / "debug-68f609.log"
                _log.open("a", encoding="utf-8").write(
                    _json.dumps(
                        {
                            "sessionId": "68f609",
                            "hypothesisId": "B",
                            "location": "api_auth.py:session_absent",
                            "message": "API 403 sessão ausente",
                            "data": {
                                "path": path,
                                "api_path": api_path,
                                "method": method,
                                "client_ip": client_ip,
                            },
                            "timestamp": int(_time.time() * 1000),
                        }
                    )
                    + "\n"
                )
            except Exception:
                pass
            # #endregion
            return _forbidden(
                "Sessão ausente ou expirada. Faça login novamente.",
                SESSION_ERROR_INVALID,
            )

        from security.public_access import (
            AUTH_MODE_LOCAL,
            AUTH_MODE_LOCAL_PASSWORD,
            AUTH_MODE_PASSWORD,
            staff_session_matches_origin,
        )

        from security.letreiro_service import (
            AUTH_MODE_LETREIRO,
            is_letreiro_admin_ponto,
            is_letreiro_api_route,
            is_letreiro_session,
            is_letreiro_widget_route,
            letreiro_service_permissions,
        )

        if not staff_session_matches_origin(request, session, client_ip):
            if session.auth_mode in (AUTH_MODE_LOCAL, AUTH_MODE_LETREIRO) and session.ip != client_ip:
                return _forbidden(
                    "O endereço IP do computador mudou. Faça login novamente.",
                    SESSION_ERROR_IP_MISMATCH,
                )
            return _forbidden(
                "Sessão inválida para este acesso. Faça login novamente.",
                SESSION_ERROR_INVALID,
            )

        if api_path.startswith("/api/sync/"):

            try:

                from config_manager import config_manager

                if not config_manager.is_sync_andamentos_enabled():

                    return JSONResponse(

                        status_code=503,

                        content={

                            "detail": "Sync andamentos desabilitado. Sistema em modo MYSQL_ONLY."

                        },

                    )

            except Exception:

                pass



        from security.user_permissions import (
            has_any_user_permission,
            resolve_effective_permissions,
            staff_account_is_active,
        )

        if api_path == "/api/letreiro" or api_path.startswith("/api/letreiro/"):
            # A sessão de serviço do widget alcança só as rotas do próprio widget.
            # O restante é administração e exige a conta humana do administrador.
            widget_call = is_letreiro_session(session) and is_letreiro_widget_route(api_path, method)
            staff_modes = (AUTH_MODE_LOCAL, AUTH_MODE_LOCAL_PASSWORD, AUTH_MODE_PASSWORD)
            if not widget_call and (
                session.auth_mode not in staff_modes or not is_letreiro_admin_ponto(session.ponto)
            ):
                return _forbidden("Acesso restrito ao administrador do letreiro.")

        if is_letreiro_session(session):
            if not (is_letreiro_api_route(api_path, method) or is_letreiro_widget_route(api_path, method)):
                logger.warning("API 403: sessão do Letreiro fora do escopo ip=%s path=%s", client_ip, path)
                return _forbidden("A sessão do Letreiro não dá acesso a esta função.")
            if not staff_account_is_active(session.ponto):
                return _forbidden("Sessão inválida ou conta desativada.", SESSION_ERROR_INVALID)
            request.state.sagra_session = session
            request.state.sagra_permissions = letreiro_service_permissions(client_ip)
            response = await call_next(request)
            _maybe_refresh_session(response, session)
            return response

        perms = resolve_effective_permissions(request, session)

        if perms is None:
            logger.warning(
                "API 403: sem permissão ponto=%s ip=%s path=%s",
                session.ponto,
                session.ip,
                path,
            )
            return _forbidden("Sessão inválida ou conta desativada.", SESSION_ERROR_INVALID)

        request.state.sagra_session = session
        request.state.sagra_permissions = perms

        if _is_admin_api(api_path):

            if not is_master_client(request):

                logger.warning("API admin bloqueada: IP=%s path=%s", client_ip, path)

                return _forbidden("Acesso administrativo restrito ao MASTER_IP.")

            response = await call_next(request)
            _maybe_refresh_session(response, session)
            return response



        if api_path != "/api/permissions" and not has_any_user_permission(perms):
            return _forbidden("Sua conta não tem permissões de acesso ao sistema.")

        from configuracoes_permissions import configuration_api_tabs, has_configuration_access
        config_tabs = configuration_api_tabs(api_path, method)
        if config_tabs and not is_master_client(request) and not has_configuration_access(perms, *config_tabs):
            return _forbidden("Sem permissão para esta seção de configurações.")

        response = await call_next(request)
        _maybe_refresh_session(response, session)
        return response


