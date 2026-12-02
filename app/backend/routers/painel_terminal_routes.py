"""Chave de terminal de painel: emissão/renovação (pública) e aprovação (admin)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from security.api_auth import resolve_client_ip
from security.painel_config_admin import require_painel_config_admin_ponto
from security.session_auth import SessionData, _session_cookie_secure, require_session
from services import painel_remote_config_service as remote_svc
from services import painel_terminal_service as svc

logger = logging.getLogger(__name__)

router = APIRouter(tags=["painel-terminal"])


class TerminalChaveBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    client_id: str = Field(alias="clientId")


class AprovarPedidoBody(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    codigo: str
    descricao: str = ""
    liberar_tablet: bool = Field(default=False, alias="liberarTablet")


def _require_admin(session: SessionData = Depends(require_session)) -> SessionData:
    require_painel_config_admin_ponto(session.ponto)
    return session


def _apply_cookies(response: JSONResponse, result: svc.TerminalResult) -> None:
    secure = _session_cookie_secure()
    if result.set_key:
        response.set_cookie(
            key=svc.KEY_COOKIE_NAME,
            value=result.set_key,
            max_age=svc.KEY_COOKIE_MAX_AGE,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
    elif result.clear_key:
        response.delete_cookie(key=svc.KEY_COOKIE_NAME, path="/")
    if result.set_pedido:
        response.set_cookie(
            key=svc.PEDIDO_COOKIE_NAME,
            value=result.set_pedido,
            max_age=svc.PEDIDO_COOKIE_MAX_AGE,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
        )
    elif result.clear_pedido:
        response.delete_cookie(key=svc.PEDIDO_COOKIE_NAME, path="/")


@router.post("/api/painel-terminal/chave")
def post_terminal_chave(body: TerminalChaveBody, request: Request):
    """Valida, renova ou entrega a chave do terminal; abre pedido quando não há."""
    client_id = remote_svc.normalize_client_id(body.client_id)
    if not client_id:
        raise HTTPException(status_code=400, detail="clientId inválido.")
    ip = resolve_client_ip(request)
    try:
        result = svc.ensure_terminal(
            client_id=client_id,
            ip=ip,
            user_agent=request.headers.get("user-agent") or "",
            key_secret=request.cookies.get(svc.KEY_COOKIE_NAME),
            pedido_secret=request.cookies.get(svc.PEDIDO_COOKIE_NAME),
        )
    except Exception:
        logger.exception("Falha ao validar chave de terminal (ip=%s)", ip)
        raise HTTPException(status_code=503, detail="Chave do terminal indisponível.")
    svc.apply_side_effects(result)
    response = JSONResponse(result.to_public(), headers={"Cache-Control": "no-store"})
    _apply_cookies(response, result)
    return response


@router.get("/api/admin/painel/terminais")
def get_terminais(_session: SessionData = Depends(_require_admin)):
    return svc.list_admin_overview()


@router.post("/api/admin/painel/terminais/pedidos/{pedido_id}/aprovar")
def post_aprovar_pedido(
    pedido_id: int,
    body: AprovarPedidoBody,
    session: SessionData = Depends(_require_admin),
):
    try:
        result = svc.approve_pedido(
            pedido_id,
            codigo=body.codigo,
            admin_ponto=str(session.ponto),
            descricao=body.descricao,
            liberar_tablet=body.liberar_tablet,
        )
    except svc.TerminalAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok", **result}


@router.post("/api/admin/painel/terminais/pedidos/{pedido_id}/rejeitar")
def post_rejeitar_pedido(
    pedido_id: int,
    session: SessionData = Depends(_require_admin),
):
    try:
        svc.reject_pedido(pedido_id, admin_ponto=str(session.ponto))
    except svc.TerminalAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"status": "ok"}


@router.post("/api/admin/painel/terminais/{chave_id}/revogar")
def post_revogar_terminal(
    chave_id: int,
    session: SessionData = Depends(_require_admin),
):
    svc.revoke_terminal(chave_id, admin_ponto=str(session.ponto))
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Lançamento de andamento pelo terminal sem login (/painel/setor-moderno)
# ---------------------------------------------------------------------------
# Regras iguais às do painel tablet, mas aplicadas no servidor: o terminal não
# tem sessão, então quem lança é o operador identificado (rosto ou ponto) e o
# token de identificação fica preso a esta chave de terminal e a esta OS.

TERMINAL_FROZEN_SITUACOES = frozenset({"entregue", "cancelada", "cancelado"})
TERMINAL_DESKTOP_ONLY_SITUACOES = frozenset({
    "cancelada", "cancelado", "gravação pendente", "gravacao pendente",
})

_RATE_WINDOW_SEC = 60.0
_RATE_LIMITS = {"ponto": 10, "face": 30, "andamento": 20, "resumo": 60, "consulta": 60}
_rate_hits: dict[tuple[str, int], list[float]] = {}
_rate_lock = threading.Lock()


def _check_terminal_rate(kind: str, key_id: int) -> None:
    limit = _RATE_LIMITS[kind]
    now = time.monotonic()
    with _rate_lock:
        hits = [t for t in _rate_hits.get((kind, key_id), []) if now - t < _RATE_WINDOW_SEC]
        if len(hits) >= limit:
            _rate_hits[(kind, key_id)] = hits
            raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde um minuto.")
        hits.append(now)
        _rate_hits[(kind, key_id)] = hits
        if len(_rate_hits) > 2000:
            stale = [k for k, v in _rate_hits.items() if not v or now - v[-1] >= _RATE_WINDOW_SEC]
            for k in stale:
                _rate_hits.pop(k, None)


def _require_terminal(request: Request) -> svc.TerminalLaunchContext:
    try:
        return svc.resolve_terminal_for_launch(
            key_secret=request.cookies.get(svc.KEY_COOKIE_NAME),
            ip=resolve_client_ip(request),
        )
    except svc.TerminalAccessError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


def _no_store(body: dict) -> JSONResponse:
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


def _norm_label(value: str) -> str:
    return " ".join(str(value or "").split()).casefold()


class TerminalPontoVerifyBody(BaseModel):
    ponto: int
    os_ano: int
    os_id: int


@router.post("/api/painel-terminal/face/verify")
async def terminal_face_verify(
    request: Request,
    file: UploadFile = File(...),
    os_ano: int = Form(...),
    os_id: int = Form(...),
):
    """Reconhece o operador pelo rosto (cadastro de rosto não é feito pelo terminal)."""
    from fastapi.concurrency import run_in_threadpool

    from services import face_identity_service as face_svc

    terminal = await run_in_threadpool(_require_terminal, request)
    _check_terminal_rate("face", terminal.key_id)
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Imagem vazia.")
    if len(data) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Imagem muito grande (máx. 8MB).")
    match = await run_in_threadpool(face_svc.match_face, data)
    token = face_svc.create_face_token(
        ponto=match.ponto,
        nome=match.nome,
        os_ano=os_ano,
        os_id=os_id,
        tablet_ponto=0,
        terminal_id=terminal.key_id,
    )
    return _no_store({
        "ponto": match.ponto,
        "nome": match.nome,
        "score": round(match.score, 4),
        "face_token": token,
    })


@router.post("/api/painel-terminal/ponto/verify")
def terminal_ponto_verify(body: TerminalPontoVerifyBody, request: Request):
    """Identifica o operador pelo ponto digitado (usuário já cadastrado e ativo)."""
    from database import db
    from services import face_identity_service as face_svc

    terminal = _require_terminal(request)
    _check_terminal_rate("ponto", terminal.key_id)
    ponto = int(body.ponto)
    if ponto <= 0 or ponto > 99_999_999:
        raise HTTPException(status_code=400, detail="Ponto inválido.")
    rows = db.execute_query(
        """
        SELECT Ponto, COALESCE(Nome, '') AS Nome, COALESCE(AuthAtivo, 1) AS AuthAtivo
        FROM tabUsuarios
        WHERE Ponto = %s
        LIMIT 1
        """,
        (ponto,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Ponto não encontrado.")
    if not bool(rows[0].get("AuthAtivo", 1)):
        raise HTTPException(status_code=403, detail="Usuário inativo.")
    nome = str(rows[0].get("Nome") or f"Ponto {ponto}")
    token = face_svc.create_face_token(
        ponto=ponto,
        nome=nome,
        os_ano=body.os_ano,
        os_id=body.os_id,
        tablet_ponto=0,
        terminal_id=terminal.key_id,
    )
    return _no_store({"ponto": ponto, "nome": nome, "face_token": token})


# Só os campos que o resumo do modal exibe (TabletOsSummary), nada além.
TERMINAL_RESUMO_FIELDS = (
    "Titulo", "TipoPublicacaoLink", "MaquinaLink", "Pags", "FrenteVerso",
    "FormatoLink", "ModelosArq", "Tiragem", "Cores", "CoresDescricao",
    "PapelLink", "PapelDescricao", "DescAcabamento",
    "DataEntrada", "ProcessoSolicit", "CSnro",
    "CategoriaLink", "NomeUsuario", "SiglaOrgao", "RamalUsuario",
    "GabSalaUsuario", "OrgInteressado", "ContatoTrab",
    "EntregPrazoLink", "EntregData", "EntregPeriodo", "EntregaFormaLink",
    "ResponsavelGrafLink",
)


@router.post("/api/painel-terminal/os/{ano}/{id}/resumo")
def terminal_os_resumo(ano: int, id: int, request: Request):
    """Resumo da OS para o modal de lançamento (POST: rota pública só para o terminal)."""
    from fastapi.encoders import jsonable_encoder

    from routers import os_routes

    terminal = _require_terminal(request)
    _check_terminal_rate("resumo", terminal.key_id)
    details = os_routes.get_os_details(ano, id)
    raw = details.model_dump() if hasattr(details, "model_dump") else dict(details)
    body = {field: raw.get(field) for field in TERMINAL_RESUMO_FIELDS}
    return _no_store(jsonable_encoder(body))


@router.post("/api/painel-terminal/os/{ano}/{id}/consulta")
def terminal_os_consulta(ano: int, id: int, request: Request):
    """Detalhes para o terminal de consulta autorizado neste dispositivo."""
    from fastapi.encoders import jsonable_encoder
    from routers import os_routes
    from routers.ip_admin_routes import get_client_permissions
    from security.painel_access import has_painel_setor_access

    ip = resolve_client_ip(request)
    try:
        terminal = svc.resolve_terminal_for_launch(
            key_secret=request.cookies.get(svc.KEY_COOKIE_NAME), ip=ip, require_tablet=False,
        )
    except svc.TerminalAccessError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    if not has_painel_setor_access(get_client_permissions(ip) or {}):
        raise HTTPException(status_code=403, detail="Painel de setor não autorizado.")
    saved = remote_svc.fetch_config(terminal.client_id) or {}
    payload = saved.get("payload")
    config = payload.get("terminalConsulta") if isinstance(payload, dict) else None
    if not isinstance(config, dict) or config.get("enabled") is not True:
        raise HTTPException(status_code=403, detail="Terminal de consulta desativado.")
    _check_terminal_rate("consulta", terminal.key_id)
    details = os_routes.get_os_details(ano, id)
    return _no_store(jsonable_encoder(details.model_dump()))


class TerminalAndamentoBody(BaseModel):
    situacao: str = Field(min_length=1, max_length=120)
    setor: str = Field(min_length=1, max_length=120)
    obs: str = Field(default="", max_length=4000)
    face_token: str = Field(min_length=10, max_length=4096)
    confirm_main_os_target: bool = False
    protocolo_entrega: Optional[dict] = None


# Botões fixos do modal do tablet (apps/web/.../dashboard-tablet/constants.ts):
# sempre aceitos, mesmo que ainda não existam em tabAndamento.
_TABLET_PRIMARY_ANDAMENTOS = ("Recebido", "Em Execução", "Saída p/", "Entregue")
_TABLET_DEFAULT_SETORES = (
    "SEFOC", "SIELT", "SEPAC", "SEIMP", "SEGEP", "Expedição", "Correspondência", "Gravação",
)


def _allowed_labels(kind: str) -> dict[str, str]:
    from fastapi import Response

    from routers import auxiliar_routes

    if kind == "situacao":
        labels = [r.Situacao for r in auxiliar_routes.get_situacoes(Response())]
        labels += list(_TABLET_PRIMARY_ANDAMENTOS)
    else:
        labels = [r.Setor for r in auxiliar_routes.get_setores(Response())]
        labels += list(_TABLET_DEFAULT_SETORES)
    allowed: dict[str, str] = {}
    for label in labels:
        if label:
            allowed.setdefault(_norm_label(label), label)
    return allowed


@router.post("/api/painel-terminal/os/{ano}/{id}/andamento")
def terminal_add_andamento(ano: int, id: int, body: TerminalAndamentoBody, request: Request):
    from routers import os_routes
    from services import face_identity_service as face_svc
    from services.email_auto_receive_service import fetch_ultimo_andamento_situacao

    terminal = _require_terminal(request)
    _check_terminal_rate("andamento", terminal.key_id)

    situacao_norm = _norm_label(body.situacao)
    if situacao_norm in TERMINAL_DESKTOP_ONLY_SITUACOES:
        raise HTTPException(
            status_code=400, detail="Esta situação só pode ser lançada no SAGRA (desktop).",
        )
    situacao = _allowed_labels("situacao").get(situacao_norm)
    setor = _allowed_labels("setor").get(_norm_label(body.setor))
    if not situacao:
        raise HTTPException(status_code=400, detail="Situação inválida.")
    if not setor:
        raise HTTPException(status_code=400, detail="Setor inválido.")

    ultima = fetch_ultimo_andamento_situacao(id, ano)
    if ultima and _norm_label(ultima) in TERMINAL_FROZEN_SITUACOES:
        raise HTTPException(
            status_code=409, detail=f"OS {ultima.lower()}: não aceita andamento pelo painel.",
        )

    # Consome o token aqui (preso a este terminal e a esta OS); o operador
    # identificado vira o autor do andamento.
    payload = face_svc.verify_face_token(
        body.face_token,
        os_ano=ano,
        os_id=id,
        consume=True,
        terminal_id=terminal.key_id,
    )
    ponto = int(payload["ponto"])
    nome = str(payload.get("nome") or "")

    protocolo = None
    if body.protocolo_entrega is not None:
        protocolo = os_routes.ProtocoloEntregaPayload.model_validate(body.protocolo_entrega)
        protocolo.entregue_por = str(ponto)

    item = os_routes.HistoryItem(
        situacao=situacao,
        setor=setor,
        obs=body.obs or "",
        usuario=str(ponto),
        confirm_main_os_target=bool(body.confirm_main_os_target),
        protocolo_entrega=protocolo,
    )
    # Sessão sintética só para o lock de edição: enforce_interactive_lock lê
    # request.state.sagra_session antes do cookie de sessão.
    request.state.sagra_session = SessionData(
        ponto=ponto, nome=nome, ip=terminal.ip, iat=int(time.time()),
        auth_mode="painel_terminal",
    )
    result = os_routes.add_os_history(ano, id, item, request)
    try:
        svc.log_terminal_event(
            terminal.key_id,
            "andamento_lancado",
            f"OS {id}/{ano}: {situacao} -> {setor}",
            ip=terminal.ip,
            por=str(ponto),
        )
    except Exception as exc:  # o andamento já foi gravado
        logger.warning("Falha ao registrar evento do terminal %s: %s", terminal.key_id, exc)
    return result
