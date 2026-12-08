"""Localiza o destinatário e envia links de senha para contas internas."""
from __future__ import annotations

from datetime import datetime, timedelta
import hmac
import logging
import re
import time

from fastapi import HTTPException
from pymysql.err import IntegrityError

from database import db
from security.password_auth import generate_activation_token
from security.session_auth import _sign
from services.activation_email_service import send_activation_email
from services.password_reset_email_service import send_password_reset_email
from services.proof_gal_lookup_service import lookup_gal_contacts_for_ponto

logger = logging.getLogger(__name__)

CONTACT_ADMIN = (
    "Não foi possível localizar um e-mail para este ponto. Entre em contato com "
    "João Lucas, na Sefoc, pelo ramal 6-2734."
)


def _normalize_email(value: str | None) -> str | None:
    email = (value or "").strip().lower()
    if len(email) <= 255 and email.isascii() and re.fullmatch(r"[^\s@<>]+@[a-z0-9.-]+\.[a-z]{2,63}", email):
        return email
    return None


def _directory_email(ponto: int) -> str | None:
    alias = f"p_{ponto}"
    matches = set()
    for entry in lookup_gal_contacts_for_ponto(str(ponto), strict_tls=True):
        email = _normalize_email(entry.get("email"))
        if not email or not email.endswith("@camara.leg.br"):
            continue
        if entry.get("mailbox_type") not in ("Mailbox", "", None):
            continue
        identifiers = {email.split("@", 1)[0], entry.get("alias", "")}
        if entry.get("mailbox_type") == "Mailbox" and not entry.get("alias"):
            identifiers.add(entry.get("mailbox_name", ""))
        if alias in {str(identifier).casefold() for identifier in identifiers}:
            matches.add(email)
    return matches.pop() if len(matches) == 1 else None


def _resolve_account_email(ponto: int) -> tuple[dict, str]:
    rows = db.execute_query(
        """
        SELECT Nome, Email, EmailVerified, ActivationToken, ActivationExpires,
               PasswordResetToken, PasswordResetExpires
        FROM tabUsuarios WHERE Ponto = %s AND AuthAtivo = 1
        """,
        (ponto,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail=CONTACT_ADMIN)
    account = rows[0]
    email = _normalize_email(account.get("Email"))
    if not email and not account.get("Email"):
        email = _directory_email(ponto)
    if not email or db.execute_query("SELECT 1 FROM tabUsuarios WHERE Email = %s AND Ponto <> %s", (email, ponto)):
        raise HTTPException(status_code=404, detail=CONTACT_ADMIN)
    return account, email


def _email_confirmation_signature(ponto: int, email: str, expires: int) -> str:
    return _sign(f"password-email:{ponto}:{expires}:{email}")


def preview_password_email(ponto: int, *, reveal_address: bool) -> dict[str, str]:
    _, email = _resolve_account_email(ponto)
    expires = int(time.time()) + 600
    confirmation = f"{expires}.{_email_confirmation_signature(ponto, email, expires)}"
    name, domain = email.split("@", 1)
    return {"email": email if reveal_address else f"{name[0]}***@{domain}", "confirmation": confirmation}


def request_password_email(ponto: int, confirmation: str, *, external: bool) -> None:
    expires_text, signature = confirmation.split(".", 1)
    expires = int(expires_text)
    if expires <= time.time():
        raise HTTPException(status_code=409, detail="A confirmação expirou. Consulte o ponto novamente.")

    account, email = _resolve_account_email(ponto)
    if not hmac.compare_digest(signature, _email_confirmation_signature(ponto, email, expires)):
        raise HTTPException(status_code=409, detail="Consulte o ponto novamente para confirmar o envio.")

    verified = bool(account["EmailVerified"])
    token_column, expires_column, lifetime, send_email = (
        ("PasswordResetToken", "PasswordResetExpires", 1, send_password_reset_email)
        if verified else ("ActivationToken", "ActivationExpires", 48, send_activation_email)
    )
    now = datetime.now()
    valid_until = now + timedelta(hours=lifetime)
    cooldown = valid_until - timedelta(minutes=2)
    token = generate_activation_token()
    try:
        with db.cursor() as cursor:
            cursor.execute(
                f"""
                UPDATE tabUsuarios SET Email = %s, {token_column} = %s, {expires_column} = %s
                WHERE Ponto = %s AND AuthAtivo = 1 AND EmailVerified = %s AND Email <=> %s
                  AND {token_column} <=> %s
                  AND ({expires_column} IS NULL OR {expires_column} < %s)
                """,
                (email, token, valid_until, ponto, int(verified), account.get("Email"), account.get(token_column), cooldown),
            )
            if not cursor.rowcount:
                raise HTTPException(status_code=409, detail="Aguarde alguns minutos ou consulte o ponto novamente.")
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail=CONTACT_ADMIN) from exc

    try:
        send_email(
            to_email=email, nome=str(account["Nome"] or ""), token=token, strict=True, external=external,
        )
    except Exception as exc:
        db.execute_query(
            f"""
            UPDATE tabUsuarios SET Email = %s, {token_column} = %s, {expires_column} = %s
            WHERE Ponto = %s AND {token_column} = %s AND Email = %s
            """,
            (account.get("Email"), account.get(token_column), account.get(expires_column), ponto, token, email),
        )
        logger.warning("Falha no envio de link de senha para ponto=%s (%s)", ponto, type(exc).__name__)
        raise HTTPException(status_code=503, detail="O e-mail não pôde ser enviado. Tente novamente mais tarde.") from exc
