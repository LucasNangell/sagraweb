"""

Autenticação/autorização da API — Fase B (sessão HttpOnly) + RBAC por IP.

Sem fail-open: sem sessão válida ou IP não cadastrado → HTTP 403.

"""

from __future__ import annotations



import ipaddress
import logging

import os
import re

from typing import Optional, Set, Tuple



from fastapi import HTTPException, Request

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
    "/api/letreiro/config",
    "/api/letreiro/jobs/pending",
    "/api/letreiro/settings",
    "/api/letreiro/painel-presets",
    "/api/letreiro/sounds",


    "/openapi.json",

    "/docs",

    "/redoc",

}

_PUBLIC_POST_EXACT: Set[str] = {

    "/api/access-request",

    "/api/auth/session",

    "/api/auth/login",

    "/api/auth/activate",

    "/api/auth/forgot-password",

    "/api/auth/reset-password",

    "/api/auth/logout",

    "/api/users/identify",

    "/api/auth/cliente/login",

    "/api/auth/cliente/activate",

    "/api/auth/cliente/logout",
    "/api/letreiro/heartbeat",

}

_LETREIRO_JOB_RESULT_RE = re.compile(r"^/api/letreiro/jobs/\d+/result$")
_LETREIRO_SOUND_FILE_RE = re.compile(r"^/api/letreiro/sounds/[A-Za-z0-9_-]+$")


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





# Faixas de borda publicadas pela Cloudflare (https://www.cloudflare.com/ips/).
# CF-Connecting-IP só vale quando o salto imediatamente anterior aos proxies
# confiáveis for um destes endereços (ou um conector configurado).
_CLOUDFLARE_EDGE_NETWORKS: Tuple[str, ...] = (
    "173.245.48.0/20",
    "103.21.244.0/22",
    "103.22.200.0/22",
    "103.31.4.0/22",
    "141.101.64.0/18",
    "108.162.192.0/18",
    "190.93.240.0/20",
    "188.114.96.0/20",
    "197.234.240.0/22",
    "198.41.128.0/17",
    "162.158.0.0/15",
    "104.16.0.0/13",
    "104.24.0.0/14",
    "172.64.0.0/13",
    "131.0.72.0/22",
    "2400:cb00::/32",
    "2606:4700::/32",
    "2803:f800::/32",
    "2405:b500::/32",
    "2405:8100::/32",
    "2a06:98c0::/29",
    "2c0f:f248::/32",
)

_IpNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def _parse_ip(value: str) -> Optional[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    raw = (value or "").strip().strip('"').strip()
    if raw.startswith("[") and "]" in raw:
        raw = raw[1 : raw.index("]")]
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _normalize_ip(value: str) -> str:
    ip = _parse_ip(value)
    return str(ip) if ip is not None else (value or "").strip()


def _split_ip_list(raw) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        items = raw.replace(";", ",").split(",")
    elif isinstance(raw, (list, tuple, set, frozenset)):
        items = [str(item) for item in raw]
    else:
        items = [str(raw)]
    return [item.strip() for item in items if item and item.strip()]


def _build_networks(entries) -> list[_IpNetwork]:
    networks: list[_IpNetwork] = []
    for entry in entries:
        try:
            networks.append(ipaddress.ip_network(entry.strip(), strict=False))
        except ValueError:
            logger.warning("Proxy confiável ignorado (endereço inválido): %r", entry)
    return networks


def _ip_in_networks(value: str, networks: list[_IpNetwork]) -> bool:
    ip = _parse_ip(value)
    if ip is None:
        return False
    return any(ip.version == net.version and ip in net for net in networks)


def _trusted_proxy_entries() -> list[str]:
    """
    Proxies cujo X-Forwarded-For/X-Real-IP é aceito: loopback (Nginx local) e o
    próprio servidor (salto IIS/porta 443 em 10.1.1.73), mais `trusted_proxies`
    em config.json ou SAGRA_TRUSTED_PROXIES (ex.: PC que roda o zrok).

    MASTER não entra aqui: é cliente, não proxy.
    """
    from config_manager import config_manager

    _master, local = _get_allowed_ips_config()
    server_host = str(config_manager.get("server_host") or local or "10.1.1.73")
    entries = ["127.0.0.1", "::1", local, server_host, "10.1.1.73"]
    entries.extend(_split_ip_list(config_manager.get("trusted_proxies")))
    entries.extend(_split_ip_list(os.getenv("SAGRA_TRUSTED_PROXIES", "")))
    return entries


def _trusted_proxy_networks() -> list[_IpNetwork]:
    return _build_networks(_trusted_proxy_entries())


def _cloudflare_proxy_networks() -> list[_IpNetwork]:
    """Bordas Cloudflare + conectores de túnel configurados (`cloudflare_proxies` / SAGRA_CLOUDFLARE_PROXIES)."""
    from config_manager import config_manager

    entries = list(_CLOUDFLARE_EDGE_NETWORKS)
    entries.extend(_split_ip_list(config_manager.get("cloudflare_proxies")))
    entries.extend(_split_ip_list(os.getenv("SAGRA_CLOUDFLARE_PROXIES", "")))
    return _build_networks(entries)


def _forwarded_chain(request: Request) -> list[str]:
    """Saltos do X-Forwarded-For na ordem recebida (cliente … último proxy)."""
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    return [part.strip() for part in xff.split(",") if part.strip()] if xff else []


def _ips_from_forwarded_headers(request: Request) -> list[str]:
    """Todos os IPs dos cabeçalhos de encaminhamento (XFF + X-Real-IP), sem validação.

    Somente diagnóstico/log: são valores controláveis pelo cliente. Para decisões
    de acesso use `resolve_client_ip`.
    """
    found: list[str] = []
    for ip in _forwarded_chain(request):
        if ip not in found:
            found.append(ip)
    x_real = (request.headers.get("x-real-ip") or "").strip()
    if x_real and x_real not in found:
        found.append(x_real)
    return found


def resolve_client_ip(request: Request) -> str:
    """
    IP do cliente resistente a cabeçalhos forjados.

    - Peer que não é proxy confiável: o próprio peer (cabeçalhos ignorados).
      Em produção o Uvicorn (--proxy-headers, forwarded-allow-ips=127.0.0.1,10.1.1.73)
      já entrega aqui o IP real que o Nginx anexou.
    - Peer confiável (Nginx local etc.): percorre o X-Forwarded-For da direita
      para a esquerda e usa o primeiro salto que não é proxy confiável.
    - CF-Connecting-IP só quando esse salto for borda Cloudflare / conector do túnel.
    """
    peer_raw = request.client.host if request.client else ""
    if not peer_raw:
        return "unknown"
    peer = _normalize_ip(peer_raw)

    trusted = _trusted_proxy_networks()
    if not _ip_in_networks(peer, trusted):
        hop = peer
    else:
        chain = _forwarded_chain(request)
        if not chain:
            x_real = (request.headers.get("x-real-ip") or "").strip()
            if x_real:
                chain = [x_real]
        hop = peer
        for candidate in reversed(chain):
            hop = _normalize_ip(candidate)
            if not _ip_in_networks(hop, trusted):
                break
        # Todos confiáveis: `hop` termina no salto mais à esquerda (o próprio servidor).

    if _ip_in_networks(hop, _cloudflare_proxy_networks()):
        cf_ip = _parse_ip((request.headers.get("cf-connecting-ip") or "").split(",")[0])
        if cf_ip is not None:
            return str(cf_ip)

    return hop


def _privileged_ips() -> set[str]:
    from config_manager import config_manager

    master, local = _get_allowed_ips_config()
    server_host = str(config_manager.get("server_host") or local or "10.1.1.73")
    return {
        _normalize_ip(ip)
        for ip in (master, local, server_host, "127.0.0.1", "::1", "10.1.1.73", "10.120.2.11")
    }


def is_privileged_ip(ip: str) -> bool:
    """MASTER (10.120.2.11), servidor local e loopback — acesso total."""
    if not ip or ip == "unknown":
        return False
    ip = _normalize_ip(ip)
    if ip in _privileged_ips():
        return True
    if _is_development_mode():
        dev_ip = os.getenv("SAGRA_DEV_CLIENT_IP", "").strip()
        if dev_ip and ip == dev_ip:
            return True
    return False


def is_privileged_request(request: Request) -> bool:
    """True se o IP resolvido do cliente for MASTER/servidor.

    Usa só `resolve_client_ip`: o peer de um proxy confiável não conta (senão todo
    cliente atrás do Nginx seria 127.0.0.1) e cabeçalhos de peer não confiável
    nunca são considerados.
    """
    return is_privileged_ip(resolve_client_ip(request))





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

    if method == "POST" and _LETREIRO_JOB_RESULT_RE.match(path):

        return True

    if method == "GET" and _LETREIRO_SOUND_FILE_RE.match(path):

        return True

    return any(path.startswith(prefix) for prefix in _PUBLIC_PREFIXES)





def _is_admin_api(path: str) -> bool:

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

        if not api_path.startswith("/api/"):
            return await call_next(request)



        if _is_public_api(api_path, method):

            return await call_next(request)



        from security.painel_access import (
            allow_painel_anonymous_api,
            resolve_permissions_for_api,
            should_skip_session_ip_binding,
        )
        from security.session_auth import (
            get_cliente_session_from_request,
            get_session_from_request,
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

        from security.public_access import should_use_user_permissions

        use_user_perms = should_use_user_permissions(request, session)

        # Produção: IP da sessão deve coincidir (exceto painel e login password via internet)
        if (
            not _is_development_mode()
            and not use_user_perms
            and session.ip != client_ip
            and not should_skip_session_ip_binding(api_path, method)
        ):
            logger.warning(
                "API 403: IP da sessão (%s) != IP atual (%s) path=%s",
                session.ip,
                client_ip,
                path,
            )
            # #region agent log
            try:
                import json as _json, time as _time
                from pathlib import Path as _Path
                _log = _Path(__file__).resolve().parents[3] / "debug-68f609.log"
                _log.open("a", encoding="utf-8").write(
                    _json.dumps(
                        {
                            "sessionId": "68f609",
                            "hypothesisId": "A",
                            "location": "api_auth.py:ip_mismatch",
                            "message": "API 403 IP divergente",
                            "data": {
                                "path": path,
                                "api_path": api_path,
                                "method": method,
                                "session_ip": session.ip,
                                "client_ip": client_ip,
                                "auth_mode": session.auth_mode,
                                "skip_ip": should_skip_session_ip_binding(
                                    api_path, method
                                ),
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
                "Sessão inválida para este terminal (o endereço IP do computador mudou). "
                "Faça login novamente.",
                SESSION_ERROR_IP_MISMATCH,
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



        if _is_admin_api(api_path):

            if not is_master_client(request):

                logger.warning("API admin bloqueada: IP=%s path=%s", client_ip, path)

                return _forbidden("Acesso administrativo restrito ao MASTER_IP.")

            response = await call_next(request)
            _maybe_refresh_session(response, session)
            return response



        from security.user_permissions import resolve_effective_permissions

        perms = resolve_effective_permissions(
            request,
            session,
            path=api_path,
            method=method,
            get_client_permissions=get_client_permissions,
        )

        if perms is None:
            logger.warning(
                "API 403: sem permissão ponto=%s ip=%s path=%s",
                session.ponto,
                session.ip,
                path,
            )
            return _forbidden("Acesso não autorizado para esta API.")

        request.state.sagra_session = session
        request.state.sagra_permissions = perms

        response = await call_next(request)
        _maybe_refresh_session(response, session)
        return response


