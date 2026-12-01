"""Cadastro de solicitantes (Deputados, Órgãos e Mesa) — admin / Cadastros do sistema."""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from routers.admin_system_routes import require_admin_config_access
from security.session_auth import SessionData
from services import solicitantes_cadastro_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin-solicitantes"])

_BASE = "/api/admin/system/solicitantes"


class SolicitanteCriarRequest(BaseModel):
    valores: Dict[str, Optional[str]] = Field(default_factory=dict)
    substituir_cod: Optional[str] = None
    motivo_substituido: Optional[str] = None


class SolicitanteAtualizarRequest(BaseModel):
    valores: Dict[str, Optional[str]] = Field(default_factory=dict)


class SolicitanteInativarRequest(BaseModel):
    motivo: str = ""


class SolicitanteAtivarRequest(BaseModel):
    substituir_cod: Optional[str] = None
    motivo_substituido: Optional[str] = None


def _executar(acao: str, fn: Callable[[], Any], session: Optional[SessionData] = None) -> Any:
    try:
        resultado = fn()
    except svc.SolicitanteErro as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except svc.MdbIndisponivelErro as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Solicitantes: erro em %s", acao)
        raise HTTPException(
            status_code=500, detail="Não foi possível concluir a operação no cadastro."
        ) from exc
    if session is not None:
        logger.info("Solicitantes: %s por ponto=%s → %s", acao, session.ponto, resultado)
    return resultado


@router.get(f"{_BASE}/meta")
def solicitantes_meta(_session: SessionData = Depends(require_admin_config_access)):
    return {
        "categorias": svc.categorias_meta(),
        "motivos": svc.listar_motivos(),
        "mdb_ligado": svc.mdb_ligado(),
    }


@router.get(f"{_BASE}/{{categoria}}")
def listar_solicitantes(
    categoria: str, _session: SessionData = Depends(require_admin_config_access)
):
    return _executar(f"listar {categoria}", lambda: svc.listar(categoria))


@router.post(f"{_BASE}/{{categoria}}")
def criar_solicitante(
    categoria: str,
    body: SolicitanteCriarRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _executar(
        f"criar {categoria}",
        lambda: svc.criar(
            categoria,
            body.valores,
            substituir_cod=body.substituir_cod,
            motivo_substituido=body.motivo_substituido,
        ),
        session,
    )


@router.put(f"{_BASE}/{{categoria}}/{{cod}}")
def atualizar_solicitante(
    categoria: str,
    cod: str,
    body: SolicitanteAtualizarRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _executar(
        f"editar {categoria} {cod}", lambda: svc.atualizar(categoria, cod, body.valores), session
    )


@router.post(f"{_BASE}/{{categoria}}/{{cod}}/codigo-rs")
def gerar_codigo_rs(
    categoria: str, cod: str, session: SessionData = Depends(require_admin_config_access)
):
    return _executar(
        f"gerar RS {categoria} {cod}", lambda: svc.gerar_codigo_rs(categoria, cod), session
    )


@router.post(f"{_BASE}/{{categoria}}/{{cod}}/inativar")
def inativar_solicitante(
    categoria: str,
    cod: str,
    body: SolicitanteInativarRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _executar(
        f"inativar {categoria} {cod}", lambda: svc.inativar(categoria, cod, body.motivo), session
    )


@router.post(f"{_BASE}/{{categoria}}/{{cod}}/ativar")
def ativar_solicitante(
    categoria: str,
    cod: str,
    body: SolicitanteAtivarRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _executar(
        f"ativar {categoria} {cod}",
        lambda: svc.ativar(
            categoria,
            cod,
            substituir_cod=body.substituir_cod,
            motivo_substituido=body.motivo_substituido,
        ),
        session,
    )


@router.delete(f"{_BASE}/{{categoria}}/{{cod}}")
def excluir_solicitante(
    categoria: str, cod: str, session: SessionData = Depends(require_admin_config_access)
):
    return _executar(f"excluir {categoria} {cod}", lambda: svc.excluir(categoria, cod), session)
