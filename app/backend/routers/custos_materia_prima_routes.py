"""Aba Custos › Matéria-prima: preços dos insumos e vínculos papel/acabamento → insumo.

Gravações só por POST (regra api-write-post). Acesso: página de configurações + aba
``custos`` (prefixo ``/api/admin/system/custos`` em ``configuracoes_permissions``).
Nada aqui escreve no MDB/Access.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from routers.admin_system_routes import OrcamentoInsumoRequest, require_admin_config_access
from security.session_auth import SessionData

logger = logging.getLogger(__name__)

router = APIRouter(tags=["custos-materia-prima"])

_BASE = "/api/admin/system/custos/materia-prima"


def _svc():
    from services import orcamento_vinculos_service

    return orcamento_vinculos_service


def _adm():
    from services import orcamento_admin_service

    return orcamento_admin_service


def _ponto(session: SessionData) -> Optional[str]:
    ponto = getattr(session, "ponto", None)
    return str(ponto) if ponto is not None else None


def _run(fn, *, not_found: str, contexto: str):
    try:
        return fn()
    except KeyError:
        raise HTTPException(status_code=404, detail=not_found) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Custos/matéria-prima: erro ao %s", contexto)
        raise HTTPException(status_code=500, detail=f"Erro ao {contexto}.") from exc


class VinculoPapelRequest(BaseModel):
    papel_rotulo: str = Field(..., min_length=1, max_length=255)
    insumo_id: int = Field(..., ge=1)
    cod_papel: Optional[int] = None
    origem: str = Field("manual", max_length=16)


class VinculoPapelLoteRequest(BaseModel):
    itens: list[VinculoPapelRequest] = Field(default_factory=list, max_length=500)


class VinculoAcabamentoRequest(BaseModel):
    catalog_id: int = Field(..., ge=1)
    variacao_id: Optional[int] = Field(None, ge=0)
    insumo_id: int = Field(..., ge=1)
    regra: str = Field(..., min_length=1, max_length=24)
    fator: float = Field(1, ge=0)
    tecnologia: str = Field("qualquer", max_length=16)
    ativo: bool = True


# ------------------------------------------------------------------ metadados


@router.get(f"{_BASE}/meta")
def materia_prima_meta(_session: SessionData = Depends(require_admin_config_access)):
    return _svc().metadados()


# ------------------------------------------------------------------ insumos


@router.get(f"{_BASE}/insumos")
def list_insumos(
    include_inactive: bool = True,
    _session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"items": _adm().list_insumos(include_inactive=include_inactive)},
        not_found="Insumo não encontrado.",
        contexto="listar insumos",
    )


@router.post(f"{_BASE}/insumos")
def create_insumo(
    body: OrcamentoInsumoRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"item": _adm().upsert_insumo(**body.model_dump(), ponto=_ponto(session))},
        not_found="Insumo não encontrado.",
        contexto="criar insumo",
    )


@router.post(f"{_BASE}/insumos/{{insumo_id}}")
def update_insumo(
    insumo_id: int,
    body: OrcamentoInsumoRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {
            "item": _adm().upsert_insumo(
                insumo_id=insumo_id, **body.model_dump(), ponto=_ponto(session)
            )
        },
        not_found="Insumo não encontrado.",
        contexto="atualizar insumo",
    )


@router.post(f"{_BASE}/insumos/{{insumo_id}}/ativar")
def ativar_insumo(insumo_id: int, session: SessionData = Depends(require_admin_config_access)):
    return _run(
        lambda: {"item": _adm().set_insumo_ativo(insumo_id, True, ponto=_ponto(session))},
        not_found="Insumo não encontrado.",
        contexto="ativar insumo",
    )


@router.post(f"{_BASE}/insumos/{{insumo_id}}/desativar")
def desativar_insumo(insumo_id: int, session: SessionData = Depends(require_admin_config_access)):
    return _run(
        lambda: {"item": _adm().set_insumo_ativo(insumo_id, False, ponto=_ponto(session))},
        not_found="Insumo não encontrado.",
        contexto="desativar insumo",
    )


# ------------------------------------------------------------------ papel


@router.get(f"{_BASE}/papeis")
def list_papeis(_session: SessionData = Depends(require_admin_config_access)):
    return _run(
        lambda: {"items": _svc().list_papeis_status()},
        not_found="Papel não encontrado.",
        contexto="listar papéis",
    )


@router.get(f"{_BASE}/papeis/em-uso")
def list_papeis_em_uso(
    desde_ano: Optional[int] = Query(None, ge=1990, le=2100),
    limite: int = Query(300, ge=1, le=1000),
    _session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"items": _svc().list_papeis_em_uso(desde_ano=desde_ano, limite=limite)},
        not_found="Papel não encontrado.",
        contexto="listar papéis em uso",
    )


@router.post(f"{_BASE}/papeis/vinculos")
def salvar_vinculo_papel(
    body: VinculoPapelRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"item": _svc().salvar_vinculo_papel(**body.model_dump(), ponto=_ponto(session))},
        not_found="Vínculo de papel não encontrado.",
        contexto="salvar vínculo de papel",
    )


@router.post(f"{_BASE}/papeis/vinculos/lote")
def salvar_vinculos_papel_lote(
    body: VinculoPapelLoteRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {
            "items": _svc().salvar_vinculos_papel_lote(
                [i.model_dump() for i in body.itens], ponto=_ponto(session)
            )
        },
        not_found="Vínculo de papel não encontrado.",
        contexto="salvar vínculos de papel",
    )


@router.post(f"{_BASE}/papeis/vinculos/{{vinculo_id}}/excluir")
def excluir_vinculo_papel(
    vinculo_id: int,
    _session: SessionData = Depends(require_admin_config_access),
):
    def _do():
        _svc().excluir_vinculo_papel(vinculo_id)
        return {"ok": True}

    return _run(_do, not_found="Vínculo de papel não encontrado.", contexto="excluir vínculo de papel")


# ------------------------------------------------------------------ acabamento


@router.get(f"{_BASE}/acabamentos")
def list_acabamentos(_session: SessionData = Depends(require_admin_config_access)):
    return _run(
        lambda: {"items": _svc().list_acabamentos_status()},
        not_found="Acabamento não encontrado.",
        contexto="listar acabamentos",
    )


@router.post(f"{_BASE}/acabamentos/vinculos")
def criar_vinculo_acabamento(
    body: VinculoAcabamentoRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"item": _svc().salvar_vinculo_acabamento(**body.model_dump(), ponto=_ponto(session))},
        not_found="Vínculo de acabamento não encontrado.",
        contexto="criar vínculo de acabamento",
    )


@router.post(f"{_BASE}/acabamentos/vinculos/{{vinculo_id}}")
def atualizar_vinculo_acabamento(
    vinculo_id: int,
    body: VinculoAcabamentoRequest,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {
            "item": _svc().salvar_vinculo_acabamento(
                vinculo_id=vinculo_id, **body.model_dump(), ponto=_ponto(session)
            )
        },
        not_found="Vínculo de acabamento não encontrado.",
        contexto="atualizar vínculo de acabamento",
    )


@router.post(f"{_BASE}/acabamentos/vinculos/{{vinculo_id}}/ativar")
def ativar_vinculo_acabamento(
    vinculo_id: int,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"item": _svc().set_vinculo_acabamento_ativo(vinculo_id, True, ponto=_ponto(session))},
        not_found="Vínculo de acabamento não encontrado.",
        contexto="ativar vínculo de acabamento",
    )


@router.post(f"{_BASE}/acabamentos/vinculos/{{vinculo_id}}/desativar")
def desativar_vinculo_acabamento(
    vinculo_id: int,
    session: SessionData = Depends(require_admin_config_access),
):
    return _run(
        lambda: {"item": _svc().set_vinculo_acabamento_ativo(vinculo_id, False, ponto=_ponto(session))},
        not_found="Vínculo de acabamento não encontrado.",
        contexto="desativar vínculo de acabamento",
    )


@router.post(f"{_BASE}/acabamentos/vinculos/{{vinculo_id}}/excluir")
def excluir_vinculo_acabamento(
    vinculo_id: int,
    _session: SessionData = Depends(require_admin_config_access),
):
    def _do():
        _svc().excluir_vinculo_acabamento(vinculo_id)
        return {"ok": True}

    return _run(
        _do, not_found="Vínculo de acabamento não encontrado.", contexto="excluir vínculo de acabamento"
    )
