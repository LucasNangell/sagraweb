"""
Rotas de autenticação Fase B — sessão HttpOnly + login por e-mail (cgraf.online).
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

from fastapi import APIRouter, HTTPException, Request, Response

from database import db
from schemas.auth import (
    ActivateAccountRequest,
    ForgotPasswordRequest,
    PasswordEmailLookupRequest,
    PasswordLoginRequest,
    PasswordTokenCheckRequest,
    ResetPasswordRequest,
    SessionCreateRequest,
    SessionCreateResponse,
    SessionLogoutResponse,
    SessionUserResponse,
)
from security.api_auth import resolve_client_ip
from security.letreiro_service import is_letreiro_service_login
from security.password_auth import hash_password, verify_password
from services.user_registered_ips_service import (
    authenticate_local_user,
    local_login_requires_password,
)
from security.public_access import (
    AUTH_MODE_PASSWORD,
    is_local_login_request,
    is_password_session,
    is_public_internet_request,
    staff_session_matches_origin,
)
from security.user_permissions import staff_account_is_active
from routers.setor_painel_routes import fetch_user_fornecedor, fetch_user_setor
from security.session_auth import (
    SessionData,
    clear_session_cookie,
    get_session_from_request,
    refresh_session_cookie,
    session_needs_refresh,
    set_session_cookie,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["auth"])


def _record_user_access(ponto: int, client_ip: str) -> None:
    db.execute_query(
        """
        UPDATE tabUsuarios SET UltimoAcesso = NOW(), IPUltimoAcesso = %s
        WHERE Ponto = %s AND AuthAtivo = 1
        """,
        (client_ip, ponto),
    )


def create_local_session(request: Request, response: Response, ponto: int, password: str | None) -> SessionData:
    client_ip = resolve_client_ip(request)
    if not is_local_login_request(request, client_ip):
        raise HTTPException(status_code=403, detail="Use o login com e-mail ou ponto e senha.")

    nome, auth_mode = authenticate_local_user(
        ponto,
        client_ip,
        password,
        letreiro_service=is_letreiro_service_login(request, ponto),
    )
    _record_user_access(ponto, client_ip)
    session = SessionData(ponto=ponto, nome=nome, ip=client_ip, iat=int(time.time()), auth_mode=auth_mode)
    set_session_cookie(response, session)
    logger.info("Sessão local criada: ponto=%s modo=%s", ponto, auth_mode)
    return session


def _session_user(session: SessionData) -> SessionUserResponse:
    return SessionUserResponse(
        ponto=session.ponto,
        nome=session.nome,
        ip=session.ip,
        auth_mode=session.auth_mode,
        setor=fetch_user_setor(session.ponto),
        fornecedor=fetch_user_fornecedor(session.ponto),
    )


@router.post(
    "/api/auth/session",
    response_model=SessionCreateResponse,
    summary="Criar sessão (cookie HttpOnly) — rede local",
)
async def create_session(
    request: Request,
    response: Response,
    body: SessionCreateRequest,
) -> SessionCreateResponse:
    session = create_local_session(request, response, body.ponto, body.password)
    return SessionCreateResponse(user=_session_user(session))


def _lookup_password_user(login: str) -> list:
    """Busca usuário por e-mail ou ponto (apenas dígitos)."""
    raw = login.strip()
    if "@" in raw:
        return db.execute_query(
            """
            SELECT Ponto, Nome, PasswordHash, EmailVerified, AuthAtivo, Email
            FROM tabUsuarios
            WHERE Email = %s
            """,
            (raw.lower(),),
        )
    digits = "".join(c for c in raw if c.isdigit())
    if not digits:
        return []
    return db.execute_query(
        """
        SELECT Ponto, Nome, PasswordHash, EmailVerified, AuthAtivo, Email
        FROM tabUsuarios
        WHERE Ponto = %s
        """,
        (int(digits),),
    )


@router.post(
    "/api/auth/login",
    response_model=SessionCreateResponse,
    summary="Login com e-mail/ponto e senha (cgraf.online)",
)
async def login_password(
    request: Request,
    response: Response,
    body: PasswordLoginRequest,
) -> SessionCreateResponse:
    if not is_public_internet_request(request):
        raise HTTPException(
            status_code=403,
            detail="Login por e-mail/ponto disponível apenas via internet pública.",
        )

    rows = _lookup_password_user(body.login)
    if not rows:
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")

    row = rows[0]
    if not row.get("AuthAtivo", 1):
        raise HTTPException(status_code=403, detail="Conta desativada.")
    if not row.get("EmailVerified"):
        raise HTTPException(
            status_code=403,
            detail="Conta não ativada. Verifique seu e-mail de ativação.",
        )
    stored_hash = row.get("PasswordHash") or ""
    if not verify_password(body.password, stored_hash):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")

    client_ip = resolve_client_ip(request)
    ponto = int(row["Ponto"])
    nome = str(row.get("Nome") or "")

    _record_user_access(ponto, client_ip)

    session = SessionData(
        ponto=ponto,
        nome=nome,
        ip=client_ip,
        iat=int(time.time()),
        auth_mode=AUTH_MODE_PASSWORD,
    )
    set_session_cookie(response, session)
    logger.info("Sessão password criada: ponto=%s", ponto)

    return SessionCreateResponse(
        user=_session_user(session),
    )


@router.get(
    "/api/auth/activate/check",
    include_in_schema=False,
)
async def check_activation_token(token: str):
    token = token.strip()
    rows = db.execute_query(
        """
        SELECT Ponto, Nome, Email, ActivationExpires, EmailVerified, AuthAtivo
        FROM tabUsuarios
        WHERE ActivationToken = %s
        """,
        (token,),
    )
    if rows:
        row = rows[0]
        if not row.get("AuthAtivo"):
            raise HTTPException(status_code=403, detail="Conta indisponível para ativação.")
        if row.get("EmailVerified"):
            return {
                "valid": True,
                "already_active": True,
                "nome": row.get("Nome"),
                "account_type": "interno",
            }
        expires = row.get("ActivationExpires")
        if expires and isinstance(expires, datetime) and expires < datetime.now():
            raise HTTPException(status_code=410, detail="Token expirado.")
        return {
            "valid": True,
            "already_active": False,
            "nome": row.get("Nome"),
            "email": row.get("Email"),
            "account_type": "interno",
        }

    cliente_rows = db.execute_query(
        """
        SELECT Nome, Email, Gabinete, ActivationExpires, EmailVerified
        FROM tabClienteGabinete
        WHERE ActivationToken = %s
        """,
        (token,),
    )
    if cliente_rows:
        row = cliente_rows[0]
        if row.get("EmailVerified"):
            return {
                "valid": True,
                "already_active": True,
                "nome": row.get("Nome"),
                "account_type": "cliente",
                "redirect": "/cliente/login",
            }
        expires = row.get("ActivationExpires")
        if expires and isinstance(expires, datetime) and expires < datetime.now():
            raise HTTPException(status_code=410, detail="Token expirado.")
        return {
            "valid": True,
            "already_active": False,
            "nome": row.get("Nome"),
            "email": row.get("Email"),
            "gabinete": row.get("Gabinete"),
            "account_type": "cliente",
            "redirect": "/cliente/login/activate",
        }

    raise HTTPException(status_code=404, detail="Token inválido ou expirado.")


@router.post("/api/auth/activate/check", summary="Validar token de ativação")
async def check_activation_token_body(body: PasswordTokenCheckRequest):
    return await check_activation_token(body.token)


@router.post(
    "/api/auth/activate",
    summary="Ativar conta e definir senha",
)
async def activate_account(body: ActivateAccountRequest):
    token = body.token.strip()
    rows = db.execute_query(
        """
        SELECT Ponto, ActivationExpires, EmailVerified, AuthAtivo
        FROM tabUsuarios
        WHERE ActivationToken = %s
        """,
        (token,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Token inválido ou expirado.")
    row = rows[0]
    if not row.get("AuthAtivo"):
        raise HTTPException(status_code=403, detail="Conta indisponível para ativação.")
    if row.get("EmailVerified"):
        raise HTTPException(status_code=400, detail="Conta já ativada.")
    expires = row.get("ActivationExpires")
    if expires and isinstance(expires, datetime) and expires < datetime.now():
        raise HTTPException(status_code=410, detail="Token expirado.")

    ponto = int(row["Ponto"])
    pwd_hash = hash_password(body.password)
    with db.cursor() as cursor:
        cursor.execute(
            """
            UPDATE tabUsuarios
            SET PasswordHash = %s, EmailVerified = 1, ActivationToken = NULL, ActivationExpires = NULL
            WHERE Ponto = %s AND ActivationToken = %s AND ActivationExpires >= NOW()
              AND EmailVerified = 0 AND AuthAtivo = 1
            """,
            (pwd_hash, ponto, token),
        )
        if not cursor.rowcount:
            raise HTTPException(status_code=410, detail="Link já utilizado ou expirado.")
    return {"status": "ok", "message": "Conta ativada. Faça login com seu e-mail e senha."}


@router.post("/api/auth/password-email", summary="Localizar o e-mail da conta pelo ponto")
def lookup_password_email(request: Request, body: PasswordEmailLookupRequest):
    from services.account_password_service import preview_password_email

    reveal = is_local_login_request(request, resolve_client_ip(request))
    return preview_password_email(body.ponto, reveal_address=reveal)


@router.post("/api/auth/forgot-password", summary="Enviar link de senha ao e-mail confirmado")
def forgot_password(request: Request, body: ForgotPasswordRequest):
    from services.account_password_service import request_password_email

    request_password_email(body.ponto, body.confirmation, external=is_public_internet_request(request))
    return {"status": "ok", "message": "Confira seu e-mail para definir ou redefinir sua senha."}


@router.get(
    "/api/auth/reset-password/check",
    include_in_schema=False,
)
async def check_reset_password_token(token: str):
    rows = db.execute_query(
        """
        SELECT Ponto, Nome, Email, PasswordResetExpires, EmailVerified, AuthAtivo
        FROM tabUsuarios
        WHERE PasswordResetToken = %s
        """,
        (token.strip(),),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Token inválido ou expirado.")
    row = rows[0]
    if not row.get("EmailVerified") or not row.get("AuthAtivo", 1):
        raise HTTPException(status_code=403, detail="Conta indisponível para redefinição.")
    expires = row.get("PasswordResetExpires")
    if expires and isinstance(expires, datetime) and expires < datetime.now():
        raise HTTPException(status_code=410, detail="Token expirado.")
    return {
        "valid": True,
        "nome": row.get("Nome"),
        "email": row.get("Email"),
    }


@router.post("/api/auth/reset-password/check", summary="Validar token de recuperação de senha")
async def check_reset_password_token_body(body: PasswordTokenCheckRequest):
    return await check_reset_password_token(body.token)


@router.post(
    "/api/auth/reset-password",
    summary="Redefinir senha com token de recuperação",
)
async def reset_password(body: ResetPasswordRequest):
    token = body.token.strip()
    rows = db.execute_query(
        """
        SELECT Ponto, PasswordResetExpires, EmailVerified, AuthAtivo
        FROM tabUsuarios
        WHERE PasswordResetToken = %s
        """,
        (token,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Token inválido ou expirado.")
    row = rows[0]
    if not row.get("EmailVerified") or not row.get("AuthAtivo", 1):
        raise HTTPException(status_code=403, detail="Conta indisponível para redefinição.")
    expires = row.get("PasswordResetExpires")
    if expires and isinstance(expires, datetime) and expires < datetime.now():
        raise HTTPException(status_code=410, detail="Token expirado.")

    ponto = int(row["Ponto"])
    pwd_hash = hash_password(body.password)
    with db.cursor() as cursor:
        cursor.execute(
            """
            UPDATE tabUsuarios
            SET PasswordHash = %s, PasswordResetToken = NULL, PasswordResetExpires = NULL
            WHERE Ponto = %s AND PasswordResetToken = %s AND PasswordResetExpires >= NOW()
              AND EmailVerified = 1 AND AuthAtivo = 1
            """,
            (pwd_hash, ponto, token),
        )
        if not cursor.rowcount:
            raise HTTPException(status_code=410, detail="Link já utilizado ou expirado.")
    return {"status": "ok", "message": "Senha redefinida. Faça login com sua nova senha."}


@router.post(
    "/api/auth/logout",
    response_model=SessionLogoutResponse,
    summary="Encerrar sessão",
)
async def logout_session(response: Response) -> SessionLogoutResponse:
    clear_session_cookie(response)
    return SessionLogoutResponse()


@router.get(
    "/api/auth/user-name/{ponto}",
    summary="Consultar nome cadastrado por ponto (tela de login local)",
)
async def get_user_name_for_login(ponto: int, request: Request) -> dict:
    """Confirma a identificação sem senha apenas para o ponto vinculado ao terminal."""
    client_ip = resolve_client_ip(request)
    if not is_local_login_request(request, client_ip):
        raise HTTPException(
            status_code=403,
            detail="Consulta de nome por ponto disponível apenas na rede local.",
        )

    if local_login_requires_password(ponto, client_ip):
        return {"nome": None, "requires_password": True}
    rows = db.execute_query(
        "SELECT Nome FROM tabUsuarios WHERE Ponto = %s AND AuthAtivo = 1",
        (ponto,),
    )
    nome = None
    if rows and rows[0].get("Nome"):
        cleaned = str(rows[0]["Nome"]).strip()
        if cleaned:
            nome = cleaned
    return {"nome": nome, "requires_password": not bool(rows)}


@router.get(
    "/api/auth/me",
    response_model=SessionUserResponse,
    summary="Usuário da sessão atual",
)
async def get_current_session(
    request: Request, response: Response
) -> SessionUserResponse:
    """Rota pública no middleware: sem cookie → 401 (SPA redireciona ao login).

    Também funciona como heartbeat do SPA: renova o cookie (sliding) e informa
    se o IP atual ainda corresponde ao IP da sessão.
    """
    session = get_session_from_request(request)
    if (
        session is None
        or not staff_session_matches_origin(request, session, resolve_client_ip(request))
        or not staff_account_is_active(session.ponto, require_verified_email=is_password_session(session))
    ):
        raise HTTPException(status_code=401, detail="Não autenticado.")
    if session_needs_refresh(session):
        refresh_session_cookie(response, session)
    return _session_user(session)
