"""
Modos de autenticação e fronteira entre acesso público e rede interna.
"""
from __future__ import annotations

from ipaddress import ip_address, ip_network
from typing import TYPE_CHECKING, Optional

from security.cloudflare_access import is_trusted_public_host
from security.session_auth import SessionData, get_session_from_request

if TYPE_CHECKING:
    from starlette.requests import HTTPConnection, Request

AUTH_MODE_LOCAL = "local"
AUTH_MODE_LOCAL_PASSWORD = "local_password"
AUTH_MODE_PASSWORD = "password"
_LOCAL_NETWORKS = tuple(map(ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
)))


def is_public_internet_request(request: "HTTPConnection") -> bool:
    return is_trusted_public_host(request)


def is_local_login_request(request: "HTTPConnection", client_ip: str) -> bool:
    if request.headers.get("cf-connecting-ip") or is_public_internet_request(request):
        return False
    try:
        addr = ip_address(client_ip)
    except ValueError:
        return False
    return addr.is_loopback or any(addr in network for network in _LOCAL_NETWORKS)


def is_password_session(session: Optional[SessionData]) -> bool:
    return session is not None and session.auth_mode == AUTH_MODE_PASSWORD


def get_password_session(request: "Request") -> Optional[SessionData]:
    session = get_session_from_request(request)
    if is_password_session(session):
        return session
    return None


def staff_session_matches_origin(request: "HTTPConnection", session: SessionData, client_ip: str) -> bool:
    if is_password_session(session):
        return is_public_internet_request(request)
    if not is_local_login_request(request, client_ip):
        return False
    if session.auth_mode == AUTH_MODE_LOCAL_PASSWORD:
        return True
    from security.letreiro_service import is_letreiro_session

    if is_letreiro_session(session):
        return session.ip == client_ip
    if session.auth_mode == AUTH_MODE_LOCAL and session.ip == client_ip:
        from services.user_registered_ips_service import user_ip_is_registered

        return user_ip_is_registered(session.ponto, client_ip)
    return False
