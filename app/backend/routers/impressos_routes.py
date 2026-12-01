"""Impressos do Access: Guia SECOG/SEDIR, Checklist e Bonecas (Ficha/RS).

``GET /api/reports/impressos/{tipo}?os=2026-1932&os=2026-1933``
(a Guia aceita ainda ``encaminhado_por`` e ``para``). Cada tipo exige a própria
permissão da categoria "Impressos".
"""

from __future__ import annotations

import html
import logging
from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from security.session_auth import SessionData, require_session
from services.impressos_service import TIPOS, ImpressoError, gerar_impresso, parse_lista_os

router = APIRouter()
logger = logging.getLogger(__name__)


def _erro(status: int, mensagem: str) -> HTMLResponse:
    # <h1 data-sagra-erro> é reconhecido pelo visualizador (RequisicaoFichaViewer).
    return HTMLResponse(
        content=(
            '<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8"></head>'
            f'<body><h1 data-sagra-erro="1">{html.escape(mensagem)}</h1></body></html>'
        ),
        status_code=status,
    )


@router.get("/reports/impressos/{tipo}")
def gerar_impresso_endpoint(
    tipo: str,
    request: Request,
    os: List[str] = Query(default=[]),
    encaminhado_por: Optional[str] = Query(default=None, max_length=120),
    para: Optional[str] = Query(default=None, max_length=120),
    _session: SessionData = Depends(require_session),
):
    info = TIPOS.get(tipo)
    if info is None:
        return _erro(404, "Impresso não encontrado.")
    perms = getattr(request.state, "sagra_permissions", None) or {}
    if not perms.get(info.permissao):
        return _erro(403, f"Sem permissão para imprimir: {info.titulo}.")
    try:
        pares = parse_lista_os(os)
        conteudo = gerar_impresso(
            tipo,
            pares,
            encaminhado_por=encaminhado_por or "",
            para=para or "",
        )
    except ImpressoError as exc:
        return _erro(exc.status_code, exc.detail)
    except Exception:
        logger.exception("Erro gerando impresso %s os=%s", tipo, os)
        return _erro(500, "Erro interno ao gerar o impresso.")
    return HTMLResponse(content=conteudo)
