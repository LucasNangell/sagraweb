"""
Rotas para gerenciamento de usuários (Ponto + Nome)
"""
import logging

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import datetime

from database import db
from schemas.common import MessageResponse
from routers.auth_routes import create_local_session
from services.user_registered_ips_service import attach_ips_to_users

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])

class UserIdentifyRequest(BaseModel):
    ponto: str
    nome: str
    password: Optional[str] = Field(None, max_length=128)

class UserResponse(BaseModel):
    ponto: int
    nome: Optional[str]
    ultimo_acesso: Optional[datetime]
    ip_ultimo_acesso: Optional[str]
    online: bool = False

@router.post("/api/users/identify", response_model=MessageResponse)
def identify_user(req: UserIdentifyRequest, request: Request, response: Response):
    """
    Identifica o usuário e cria cookie de sessão (compatível com UI legada).
    Preferir POST /api/auth/session na nova UI React.
    """
    try:
        ponto_clean = int("".join(filter(str.isdigit, req.ponto)))
        create_local_session(request, response, ponto_clean, req.password)
        return MessageResponse(status="success", message="Usuário identificado")

    except ValueError:
        raise HTTPException(status_code=400, detail="Ponto inválido")

@router.get("/api/users/{ponto:int}")
def get_user(ponto: int, request: Request):
    """
    Retorna informações do usuário.
    Útil para saber se já tem nome cadastrado.
    """
    session = getattr(request.state, "sagra_session", None)
    permissions = getattr(request.state, "sagra_permissions", {})
    if getattr(session, "ponto", None) != ponto and not (permissions.get("sb_usuarios") or permissions.get("sb_admin_ips")):
        raise HTTPException(status_code=403, detail="Sem permissão para consultar este usuário.")
    try:
        # ponto já é int devido à tipagem na rota
        ponto_clean = ponto
        
        rows = db.execute_query("SELECT Ponto, Nome, UltimoAcesso, IPUltimoAcesso FROM tabUsuarios WHERE Ponto = %s", (ponto_clean,))
        
        if rows:
            return rows[0]
        else:
            return {"Ponto": ponto_clean, "Nome": None} # Usuário não encontrado/sem cadastro
            
    except ValueError:
        raise HTTPException(status_code=400, detail="Ponto inválido")
    except Exception as e:
        logger.error(f"Erro ao buscar usuário: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/api/users")
def list_users(request: Request):
    """
    Lista usuários para área administrativa.
    """
    permissions = getattr(request.state, "sagra_permissions", {})
    if not (permissions.get("sb_usuarios") or permissions.get("sb_admin_ips")):
        raise HTTPException(status_code=403, detail="Sem permissão para consultar o cadastro de usuários.")
    try:
        # Busca usuários do banco
        users_db = db.execute_query(
            """
            SELECT Ponto, Nome, Setor, Fornecedor, UltimoAcesso, IPUltimoAcesso,
                   Email, EmailVerified, AuthAtivo,
                   (Email IS NOT NULL OR PasswordHash IS NOT NULL
                    OR ActivationToken IS NOT NULL OR EmailVerified = 1) AS ContaInternet
            FROM tabUsuarios ORDER BY UltimoAcesso DESC LIMIT 100
            """
        )

        return attach_ips_to_users(users_db)
        
    except Exception as e:
        logger.error(f"Erro listando usuários: {e}")
        return []
