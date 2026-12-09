"""Envio de e-mail de ativação de conta via EWS (Exchange)."""
from __future__ import annotations

import logging
import os
from ipaddress import ip_address
from urllib.parse import urlparse

from config_manager import config_manager

logger = logging.getLogger(__name__)

# Base padrão para links em e-mails e portais (intranet)
DEFAULT_PUBLIC_WEB_BASE = "http://cgrafsysvm"


def _is_non_public_web_base(base: str) -> bool:
    """True quando a base é apenas dev local (substituída pelo DEFAULT_PUBLIC_WEB_BASE)."""
    try:
        host = (urlparse(base).hostname or "").strip().lower()
    except Exception:
        return True
    if not host:
        return True
    if host in ("localhost", "127.0.0.1") or host.endswith(".local"):
        return True
    try:
        addr = ip_address(host)
        return addr.is_loopback
    except ValueError:
        return False


def resolve_link_web_base() -> str:
    """URL base para links em e-mails e portais — sempre intranet (cgrafsysvm)."""
    explicit = (
        os.getenv("SAGRA_PUBLIC_WEB_BASE", "").strip()
        or os.getenv("SAGRA_PUBLIC_DOMAIN", "").strip()
    )
    if explicit:
        return explicit.rstrip("/")
    stored = (config_manager.get("public_web_base") or "").strip()
    if stored and not _is_non_public_web_base(stored):
        return stored.rstrip("/")
    return DEFAULT_PUBLIC_WEB_BASE


def _activation_from_mailbox() -> str:
    """Remetente para ativação/recuperação: config admin > SAGRA_ACTIVATION_FROM.

    EWS_USERNAME é credencial NTLM, não endereço de envio — não usar como From.
    """
    from services.email_template_service import get_global_send_mailboxes

    activation = (get_global_send_mailboxes().get("activation") or "").strip()
    if activation:
        return activation
    return (os.getenv("SAGRA_ACTIVATION_FROM") or "").strip()


def password_link_web_base(*, external: bool = False) -> str:
    if external:
        return "https://cgrafsysvm.camara.leg.br/sagra"
    base = resolve_link_web_base()
    if base == DEFAULT_PUBLIC_WEB_BASE:
        base = "https://cgrafsysvm.redecamara.camara.gov.br"
    elif base.startswith("http://") and not config_manager.is_development():
        base = f"https://{base[len('http://'):]}"
    if config_manager.uses_nginx_api_path() and not base.endswith("/sagra"):
        return f"{base}/sagra"
    return base


def build_activation_link(token: str, *, external: bool = False) -> str:
    return f"{password_link_web_base(external=external)}/login/activate#token={token}"


def send_activation_email(
    *, to_email: str, nome: str, token: str, strict: bool = False, external: bool = False,
) -> None:
    from services.email_template_service import (
        get_rendered_html,
        get_rendered_subject,
    )

    link = build_activation_link(token, external=external)
    variables = {"nome": nome, "link": link}
    from services.email_template_service import get_settings_path, get_template_effective

    eff = get_template_effective("activation")
    subject = get_rendered_subject("activation", variables)
    html_body = get_rendered_html("activation", variables)
    logger.info(
        "Ativação: template custom=%s config=%s assunto_len=%s html_len=%s",
        eff.get("use_custom"),
        get_settings_path(),
        len(subject),
        len(html_body),
    )

    try:
        from services.ews_service import EWSService
        from services.email_config_service import DEFAULT_EWS_URL, DEFAULT_VERIFY_SSL

        ews_url = os.getenv("EWS_URL", DEFAULT_EWS_URL)
        verify_ssl = os.getenv("EWS_VERIFY_SSL", str(DEFAULT_VERIFY_SSL)).lower() in (
            "1",
            "true",
            "yes",
        )
        if strict and urlparse(ews_url).scheme != "https":
            raise ValueError("Envio de link de senha exige EWS com HTTPS")
        service = EWSService(ews_url=ews_url, verify_ssl=strict or verify_ssl, allow_redirects=not strict)
        from_mailbox = _activation_from_mailbox() or None
        service.send_email(
            to=[to_email],
            subject=subject,
            html_body=html_body,
            from_mailbox=from_mailbox,
            require_delivery_confirmation=strict,
            envio_context={"tipo": "ativacao"},
        )
        logger.info("E-mail de ativação enviado")
    except Exception as exc:
        logger.error("Falha ao enviar e-mail de ativação (%s)", type(exc).__name__)
        if not strict and config_manager.is_development():
            return
        raise
