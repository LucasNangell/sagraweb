"""
Análise Lab — laboratório técnico de inspeção com marcas em mm.

Isolado da Prova WEB e da página /analise. Requer sb_analise.
"""
from __future__ import annotations

import json
import hashlib
import logging
import os
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from services import analise_lab_biblioteca_service as lab_biblioteca
from services import analise_lab_service as lab
from services import analise_lab_items_service as lab_items
from services import analise_lab_providencias_service as lab_prov
from services import analise_lab_report_service as lab_report
from services import analise_lab_sources_service as lab_src
from services.analise_lab_job_service import (
    cancel_analise_lab_render,
    enqueue_analise_lab_render,
    write_dirty_pages,
)
from services.prova_web_crop_service import build_pdf_crop_meta
from services import analise_lab_fleet as fleet
from services.prova_web_render_service import (
    LAB_PASTA_RENDER,
    delete_web_render_dir,
    resolve_os_relative_pdf,
    resolve_rendered_page_path,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["analise-lab"])

_MAX_LISTED_FILES = 500


def _perms(request: Request) -> dict:
    return getattr(request.state, "sagra_permissions", None) or {}


def _require_analise(request: Request) -> None:
    if not _perms(request).get("sb_analise"):
        raise HTTPException(status_code=403, detail="Permissão Análise necessária.")


def _require_editable_item(ano: int, os_id: int, session: dict[str, Any], item_id: int) -> dict[str, Any]:
    item = lab_items.get_item(item_id)
    if not item or int(item["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    from routers.analise_routes import _filter_items_for_analise_version
    if not _filter_items_for_analise_version([item], session.get("versaoLabel"), ano, os_id, versao_field="versaoLabel", include_unversioned=True):
        raise HTTPException(status_code=409, detail="Problema de versão anterior é somente leitura. Replique para editar.")
    return item


def _session_ponto(request: Request) -> Optional[int]:
    session = getattr(request.state, "sagra_session", None)
    ponto = getattr(session, "ponto", None)
    try:
        return int(ponto) if ponto is not None else None
    except (TypeError, ValueError):
        return None


def _os_folder(ano: int, os_id: int) -> Optional[str]:
    from routers.os_routes import _get_os_folder_path

    return _get_os_folder_path(ano, os_id)


def _require_os_folder(ano: int, os_id: int) -> str:
    folder = _os_folder(ano, os_id)
    if not folder or not os.path.isdir(folder):
        raise HTTPException(
            status_code=404, detail="Pasta da OS não encontrada na rede."
        )
    return folder


def _os_info(ano: int, os_id: int) -> dict[str, Any]:
    from database import db
    from formato_dimensions import resolve_formato_dimensions

    rows = db.execute_query(
        """
        SELECT d.Titulo AS titulo, d.TipoPublicacaoLink AS produto,
               d.FormatoLink AS formato, p.NomeUsuario AS solicitante
        FROM tabProtocolos p
        LEFT JOIN tabDetalhesServico d
          ON p.NroProtocolo = d.NroProtocoloLinkDet
         AND p.AnoProtocolo = d.AnoProtocoloLinkDet
        WHERE p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s
        LIMIT 1
        """,
        {"nro": os_id, "ano": ano},
    )
    empty = {
        "titulo": "",
        "produto": "",
        "solicitante": "",
        "formato": None,
        "formatoAlturaMm": None,
        "formatoLarguraMm": None,
    }
    if not rows:
        return empty
    row = rows[0]
    formato = (row.get("formato") or "").strip() or None
    dims = resolve_formato_dimensions(formato) if formato else None
    return {
        "titulo": (row.get("titulo") or "").strip(),
        "produto": (row.get("produto") or "").strip(),
        "solicitante": (row.get("solicitante") or "").strip(),
        "formato": formato,
        "formatoAlturaMm": float(dims[0]) if dims else None,
        "formatoLarguraMm": float(dims[1]) if dims else None,
    }


def _resolve_original_folder(ano: int, os_id: int, versao_label: str) -> str:
    from routers.analise_routes import (
        _get_os_folder_path,
        _resolve_original_folder_path,
    )

    target = _get_os_folder_path(ano, os_id)
    if not target or not os.path.isdir(target):
        raise HTTPException(status_code=404, detail="Pasta da OS não encontrada.")
    try:
        return _resolve_original_folder_path(target, versao_label, os_id=os_id, ano=ano)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _rel_path_under_os(os_folder: str, full_path: str) -> str:
    real_os = os.path.realpath(os_folder)
    real_full = os.path.realpath(full_path)
    if not real_os.endswith(os.sep):
        real_os = real_os + os.sep
    if not real_full.startswith(real_os):
        raise ValueError("Arquivo fora da pasta da OS.")
    rel = os.path.relpath(real_full, real_os).replace("\\", "/")
    return rel


class AnaliseLabFonteIn(BaseModel):
    path: str = Field(..., min_length=1, max_length=512)
    componente: Literal["Capa", "Miolo", "Arq. Único"]
    ordem: int = Field(0, ge=0, le=500)


class AnaliseLabSave(BaseModel):
    automatico: bool = False
    versao_anterior: Optional[str] = None
    crop_versao_anterior: Optional[int] = None
    versao_label: str = Field(..., min_length=1, max_length=128)
    modo: Literal["unico", "capa_miolo"] = "unico"
    arquivo_unico: Optional[str] = Field(None, max_length=512)
    arquivo_capa: Optional[str] = Field(None, max_length=512)
    arquivo_miolo: Optional[str] = Field(None, max_length=512)
    fontes: Optional[list[AnaliseLabFonteIn]] = None
    crop_json: Optional[dict[str, Any]] = None
    folhear_modo: Optional[Literal["flipbook", "folhas"]] = None


class AnaliseLabCropPatch(BaseModel):
    crop: Optional[dict[str, Any]] = None
    scope: Optional[Literal["page", "file", "component", "all", "miolo_central"]] = None
    path: Optional[str] = Field(None, max_length=512)
    source_page: Optional[int] = Field(None, ge=1)
    source_sequence: Optional[int] = Field(None, ge=1)
    componente: Optional[str] = Field(None, max_length=24)
    capa: Optional[dict[str, Any]] = None
    revisao_esperada: Optional[int] = Field(None, ge=1)
    remover: bool = False


class AnaliseLabActivatePrepared(BaseModel):
    evento: str = Field(min_length=1, max_length=100)
    arquivo: str = Field(min_length=1, max_length=490)


class AnaliseLabMarkCreate(BaseModel):
    pagina: int = 0
    tipo: str = Field(..., min_length=1, max_length=32)
    geometria: dict[str, Any]
    rotulo: Optional[str] = Field(None, max_length=120)
    cor: str = Field("red", max_length=32)
    espelhar: bool = False
    pagina_origem: int = 0
    paginas: Optional[str] = Field(None, max_length=255)
    item_id: Optional[int] = None


class AnaliseLabMarkUpdate(BaseModel):
    pagina: Optional[int] = None
    geometria: Optional[dict[str, Any]] = None
    rotulo: Optional[str] = Field(None, max_length=120)
    cor: Optional[str] = Field(None, max_length=32)
    espelhar: Optional[bool] = None
    pagina_origem: Optional[int] = None
    paginas: Optional[str] = Field(None, max_length=255)
    item_id: Optional[int] = None


class AnaliseLabItemCreate(BaseModel):
    id_problema: Optional[int] = None
    titulo: Optional[str] = Field(None, max_length=255)
    html_snapshot: Optional[str] = None
    escopo: Literal["pagina", "paginas", "arquivo"] = "pagina"
    pagina: int = 0
    paginas: Optional[str] = Field(None, max_length=255)
    componente: Optional[str] = Field(None, max_length=24)
    versao_label: Optional[str] = Field(None, max_length=128)
    obs: Optional[str] = None
    confirm_split: bool = False


class AnaliseLabItemUpdate(BaseModel):
    titulo: Optional[str] = Field(None, max_length=255)
    html_snapshot: Optional[str] = None
    obs: Optional[str] = None
    componente: Optional[str] = Field(None, max_length=24)
    escopo: Optional[Literal["pagina", "paginas", "arquivo"]] = None
    pagina: Optional[int] = None
    paginas: Optional[str] = Field(None, max_length=255)
    resolucao_obrigatoria: Optional[bool] = None
    ordem: Optional[int] = None
    corrigido_sefoc: Optional[bool] = None
    obs_correcao_sefoc: Optional[str] = None


class AnaliseLabProvidenciaIn(BaseModel):
    id: Optional[int] = None
    texto: str = ""
    tipo: str = "livre"
    ordem: int = 0
    selecionada: bool = True
    origem: Optional[str] = None


class AnaliseLabProvidenciasReplace(BaseModel):
    providencias: list[AnaliseLabProvidenciaIn] = Field(default_factory=list)


class AnaliseLabItemSave(BaseModel):
    item: AnaliseLabItemUpdate
    providencias: list[AnaliseLabProvidenciaIn] = Field(default_factory=list)
    revisao_esperada: Optional[int] = Field(None, ge=1)


class AnaliseLabItemRegister(AnaliseLabItemCreate):
    resolucao_obrigatoria: bool = False
    providencias: list[AnaliseLabProvidenciaIn] = Field(default_factory=list)
    chave_operacao: Optional[str] = Field(None, min_length=36, max_length=36, pattern=r"^[0-9a-fA-F-]{36}$")


class AnaliseLabItemReplicar(BaseModel):
    item_ids: list[int] = Field(min_length=1)
    copiar_marcas: bool = False


class AnaliseLabItemReordenar(BaseModel):
    ordem: list[int] = Field(min_length=1)


class AnaliseLabConcluir(BaseModel):
    versao: Optional[str] = None
    usuario: Optional[str] = None


@router.get("/os/{ano}/{os_id}/analise-lab")
def get_analise_lab(ano: int, os_id: int, request: Request):
    _require_analise(request)
    from services.analise_lab_queue import read_catalog

    session = lab.get_session(ano, os_id)
    prepared = bool(session and (session.get("cropJson") or {}).get("preparedEvent"))
    available = read_catalog(ano, os_id) if not session else []
    ready_source = prepared or any(row["Estado"] == "ready" for row in available)
    folder = None if ready_source else _os_folder(ano, os_id)
    marks = lab.list_marks(session["id"]) if session else []
    itens = lab_items.list_items(session["id"]) if session else []
    from services.analise_file_reviews import load_file_reviews
    header = lab.db.execute_query("SELECT ID FROM tabAnalises WHERE OS=%s AND Ano=%s LIMIT 1", (os_id, ano))
    return {
        "ano": ano,
        "os": os_id,
        "session": session,
        "marks": marks,
        "itens": itens,
        "revisoesArquivos": load_file_reviews(header[0]["ID"]) if header else [],
        "osFolderFound": ready_source or bool(folder and os.path.isdir(folder)),
        **_os_info(ano, os_id),
    }


@router.get("/os/{ano}/{os_id}/analise-lab/preparacao")
def list_prepared_analise_lab(ano: int, os_id: int, request: Request):
    _require_analise(request)
    from services.analise_lab_queue import read_catalog

    return {"revisoes": read_catalog(ano, os_id)}


@router.get("/os/{ano}/{os_id}/analise-lab/fila")
def fleet_progress(ano: int, os_id: int, request: Request, revisoes: str):
    _require_analise(request)
    if not fleet.enabled():
        raise HTTPException(409, "Fila distribuída desativada.")
    numbers = revisoes.split(",")
    if len(numbers) > 120 or any(not n.isdecimal() or len(n) > 9 for n in numbers):
        raise HTTPException(422, "Revisões inválidas.")
    return fleet.progress(lab.db, ano, os_id, {int(n) for n in numbers})


@router.post("/os/{ano}/{os_id}/analise-lab/preparacao/ativar")
def activate_prepared_analise_lab(ano: int, os_id: int, body: AnaliseLabActivatePrepared, request: Request):
    _require_analise(request)
    if lab.get_session(ano, os_id):
        raise HTTPException(status_code=409, detail="Já existe uma análise vinculada a esta OS.")
    from services.analise_lab_queue import read_catalog

    for row in read_catalog(ano, os_id):
        catalog = row["Catalogo"]
        if row["Estado"] != "ready" or row["Evento"] != body.evento or not catalog:
            continue
        for source in catalog["files"]:
            if source["path"] != body.arquivo:
                continue
            source_path = source.get("sourcePath") or source["path"]
            settings = lab_src.identity_lab_crop_json("unico")
            settings.update({"visualCrop": True, "preparedEvent": body.evento})
            try:
                session = lab.upsert_session(
                    ano, os_id, versao_label=f"v{catalog['revision']}", modo="unico",
                    arquivo_unico=source_path, arquivo_capa=None, arquivo_miolo=None, crop_json=settings,
                    ponto=_session_ponto(request), fontes=[{"path": source_path, "componente": "Arq. Único", "ordem": 0}],
                    initial_render_status=lab.RENDER_READY, create_only=True,
                )
            except Exception as exc:
                from pymysql.err import IntegrityError

                if isinstance(exc, (IntegrityError, FileExistsError)):
                    raise HTTPException(status_code=409, detail="A análise já foi vinculada em outra operação.") from exc
                raise
            lab_items.import_classic_items(session["id"], ano, os_id)
            return {"ok": True, "session": session}
    raise HTTPException(status_code=404, detail="Revisão preparada indisponível.")


@router.get("/os/{ano}/{os_id}/analise-lab/preparacao/{key}/{kind}/{page}.png")
def read_prepared_analise_lab_page(
    ano: int, os_id: int, key: str, kind: Literal["masters", "previews", "thumbnails"],
    page: int, request: Request,
):
    _require_analise(request)
    from config_manager import config_manager
    from services.analise_lab_archive import archive_root, os_path
    from services.analise_lab_queue import read_catalog

    if len(key) != 64 or any(char not in "0123456789abcdef" for char in key) or page < 1:
        raise HTTPException(status_code=404, detail="Página preparada não encontrada.")
    exposed = any(
        source["key"] == key and any(item["page"] == page for item in source["pages"])
        for row in read_catalog(ano, os_id) if row["Estado"] in ("ready", "pending")
        for source in (row["Catalogo"] or {}).get("files", [])
    )
    if not exposed:
        raise HTTPException(status_code=404, detail="Página preparada não encontrada.")
    try:
        environment = "development" if config_manager.is_development() else "production"
        image = os_path(archive_root(environment), ano, os_id, kind, key, f"{page}.png")
        if not image.is_file():
            raise FileNotFoundError()
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Página preparada indisponível.") from exc
    return FileResponse(image, media_type="image/png", headers={"Cache-Control": "private, no-cache"})


@router.get("/os/{ano}/{os_id}/analise-lab/files")
def list_analise_lab_files(
    ano: int,
    os_id: int,
    request: Request,
    versao: str = Query(..., min_length=1, max_length=128),
    contar_paginas: bool = False,
):
    _require_analise(request)
    os_folder = _require_os_folder(ano, os_id)
    original = _resolve_original_folder(ano, os_id, versao)
    files: list[dict[str, Any]] = []
    truncated = False
    for root, dirs, names in os.walk(original):
        dirs.sort()
        for name in sorted(names):
            if not name.lower().endswith(".pdf"):
                continue
            full = os.path.join(root, name)
            try:
                rel = _rel_path_under_os(os_folder, full)
                stat = os.stat(full)
                pages = None
                if contar_paginas:
                    import fitz
                    try:
                        with fitz.open(resolve_os_relative_pdf(os_folder, rel)) as pdf:
                            pages = pdf.page_count if pdf.is_pdf and not pdf.needs_pass else 0
                    except (OSError, ValueError, RuntimeError):
                        pages = 0
                files.append(
                    {
                        "path": rel,
                        "pages": pages,
                        "name": name,
                        "dir": os.path.dirname(rel).replace("\\", "/"),
                        "size": stat.st_size,
                        "modifiedAt": datetime.fromtimestamp(
                            stat.st_mtime, tz=timezone.utc
                        ).isoformat(),
                    }
                )
            except (OSError, ValueError):
                continue
            if len(files) >= _MAX_LISTED_FILES:
                truncated = True
                break
        if truncated:
            break
    return {
        "ano": ano,
        "os": os_id,
        "versao": versao,
        "files": files,
        "truncated": truncated,
    }


@router.get("/os/{ano}/{os_id}/analise-lab/pdf")
def get_analise_lab_source_pdf(
    ano: int,
    os_id: int,
    request: Request,
    path: str = Query(..., min_length=1, max_length=512),
):
    """Serve um PDF da pasta da OS para preview (pdf.js) no assistente de crop."""
    _require_analise(request)
    folder = _require_os_folder(ano, os_id)
    try:
        full = resolve_os_relative_pdf(folder, path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        full,
        media_type="application/pdf",
        filename=os.path.basename(full),
        content_disposition_type="inline",
    )


@router.get("/os/{ano}/{os_id}/analise-lab/crop-meta")
def get_analise_lab_crop_meta(
    ano: int,
    os_id: int,
    request: Request,
    path: str = Query(..., min_length=1, max_length=512),
    detect_marks: bool = Query(False),
    inspection: bool = False,
):
    """Metadados de página + sugestão de crop (TrimBox → BleedBox → 0)."""
    _require_analise(request)
    folder = _require_os_folder(ano, os_id)
    try:
        full = resolve_os_relative_pdf(folder, path)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        if inspection:
            from services.analise_lab_preprocess import inspection_pdf_meta
            return {"pages": inspection_pdf_meta(full)}
        meta = build_pdf_crop_meta(full, detect_marks=detect_marks)
    except Exception as exc:
        logger.error("Análise Lab crop-meta falhou (%s/%s): %s", os_id, ano, exc)
        raise HTTPException(
            status_code=500, detail="Falha ao ler metadados do PDF."
        ) from exc
    return {"ano": ano, "os": os_id, "path": path.replace("\\", "/"), **meta}


@router.put("/os/{ano}/{os_id}/analise-lab")
@router.post("/os/{ano}/{os_id}/analise-lab/salvar")
def save_analise_lab(ano: int, os_id: int, body: AnaliseLabSave, request: Request):
    _require_analise(request)

    def _validated(relative: Optional[str], label: str) -> str:
        raw = (relative or "").strip()
        if not raw:
            raise HTTPException(
                status_code=400, detail=f"Selecione o arquivo de {label}."
            )
        try:
            resolve_os_relative_pdf(folder, raw)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return raw.replace("\\", "/")

    try:
        if body.fontes:
            fontes = lab_src.normalize_fontes(
                [item.model_dump() for item in body.fontes],
                modo=body.modo,
            )
        else:
            fontes = lab_src.fontes_from_legacy(
                modo=body.modo,
                arquivo_unico=body.arquivo_unico,
                arquivo_capa=body.arquivo_capa,
                arquivo_miolo=body.arquivo_miolo,
            )
        lab_src.validate_fontes_for_modo(fontes, body.modo)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    arquivo_unico, arquivo_capa, arquivo_miolo = lab_src.derive_legacy_paths(
        fontes, body.modo
    )

    crop_json = body.crop_json if isinstance(body.crop_json, dict) else None
    if crop_json is not None:
        try:
            crop_json = json.loads(json.dumps(crop_json, ensure_ascii=False))
            for reserved in ("preparedEvent", "preparedExtraEvents", "preparedKey", "visualCrop"):
                crop_json.pop(reserved, None)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="crop_json inválido.") from exc
    else:
        crop_json = lab_src.identity_lab_crop_json(body.modo)

    existing = lab.get_session(ano, os_id)
    if body.automatico and (
        (existing or {}).get("versaoLabel") != body.versao_anterior
        or (existing or {}).get("cropVersao") != body.crop_versao_anterior
        or (existing and lab.is_render_in_flight(existing))
    ):
        raise HTTPException(status_code=409, detail="A montagem mudou. Atualize a análise antes de continuar.")
    from services.analise_lab_queue import read_catalog
    from services.analise_lab_visual_crop import assemble_prepared_catalog, select_prepared_sources

    rows = read_catalog(ano, os_id)
    if fleet.enabled():
        seen = set()
        latest = []
        for row in rows:
            revision = row.get("Versao") or (row.get("Catalogo") or {}).get("revision")
            if revision not in seen:
                latest.append(row)
                seen.add(revision)
        rows = latest
    selection = select_prepared_sources(rows, body.versao_label, fontes)
    if selection:
        prepared, events = selection
        candidate = {**crop_json, "visualCrop": True, "preparedEvent": events[0]}
        if len(events) > 1:
            candidate["preparedExtraEvents"] = events[1:]
        try:
            assemble_prepared_catalog(prepared, {"modo": body.modo, "fontes": fontes, "cropJson": candidate})
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        session = lab.upsert_session(
            ano, os_id, versao_label=body.versao_label.strip(), modo=body.modo,
            arquivo_unico=arquivo_unico, arquivo_capa=arquivo_capa, arquivo_miolo=arquivo_miolo,
            crop_json=candidate, ponto=_session_ponto(request), fontes=fontes,
            folhear_modo=body.folhear_modo, initial_render_status=lab.RENDER_READY,
        )
        lab_items.import_classic_items(session["id"], ano, os_id)
        return {"ok": True, "session": session, "renderStatus": lab.RENDER_READY, "needsClientRender": False}

    folder = _require_os_folder(ano, os_id)
    for fonte in fontes:
        _validated(fonte["path"], fonte["componente"].lower())
    if fleet.enabled():
        from pathlib import Path
        from services.portal_pt_uploads import registered_revisions

        versions = fleet.original_versions(Path(folder), registered_revisions(os_id, ano))
        targets = {f["path"].replace(chr(92), "/").split("/")[0] for f in fontes}
        revisions = [v for v, n in versions.items() if n in targets]
        if len(revisions) != len(targets):
            raise HTTPException(422, "Não foi possível identificar a pasta Original.")
        with lab.db.cursor() as c:
            for revision in revisions:
                fleet.request_revision(c, ano, os_id, revision)
        return {"ok": True, "queued": revisions}
    if existing:
        cancel_analise_lab_render(ano, os_id)
        try:
            delete_web_render_dir(folder, LAB_PASTA_RENDER)
        except Exception as exc:
            logger.warning(
                "Análise Lab: falha ao limpar pasta (%s/%s): %s", os_id, ano, exc
            )

    session = lab.upsert_session(
        ano,
        os_id,
        versao_label=body.versao_label.strip(),
        modo=body.modo,
        arquivo_unico=arquivo_unico,
        arquivo_capa=arquivo_capa,
        arquivo_miolo=arquivo_miolo,
        crop_json=crop_json,
        ponto=_session_ponto(request),
        folhear_modo=body.folhear_modo,
        fontes=fontes,
    )
    session = lab.get_session(ano, os_id)
    if session:
        try:
            lab_items.import_classic_items(session["id"], ano, os_id)
        except Exception as exc:
            logger.warning(
                "Análise Lab: falha ao importar itens clássicos no save (%s/%s): %s",
                os_id,
                ano,
                exc,
            )
    return {
        "ok": True,
        "session": session,
        "renderStatus": (session or {}).get("renderStatus"),
        "needsClientRender": True,
        "partial": False,
        "dirtyPages": [],
    }


@router.patch("/os/{ano}/{os_id}/analise-lab/crop")
@router.post("/os/{ano}/{os_id}/analise-lab/crop/atualizar")
def patch_analise_lab_crop(
    ano: int, os_id: int, body: AnaliseLabCropPatch, request: Request
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if lab.is_render_in_flight(session):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "A geração já está em andamento.",
                "renderStatus": session.get("renderStatus"),
            },
        )
    if body.crop is None and body.capa is None and not body.remover:
        raise HTTPException(status_code=400, detail="Informe crop ou configuração de capa.")
    if (body.remover and (body.scope is None or body.crop is not None or body.capa is not None)) or (
        not body.remover and (body.crop is None) != (body.scope is None)
    ):
        raise HTTPException(
            status_code=400, detail="Informe crop e escopo juntos."
        )

    crop_json = session.get("cropJson")
    if not isinstance(crop_json, dict):
        crop_json = lab_src.identity_lab_crop_json(session.get("modo") or "unico")
    fontes = lab_src.fontes_from_session(session)
    capa_before = (
        dict(crop_json["capa"]) if isinstance(crop_json.get("capa"), dict) else {}
    )

    try:
        if body.remover:
            crop_json = lab_src.remove_crop_scope(
                crop_json, scope=body.scope, path=body.path, source_page=body.source_page, componente=body.componente,
            )
        elif body.crop is not None and body.scope is not None:
            crop_json = lab_src.apply_crop_scope(
                crop_json,
                scope=body.scope,
                crop=body.crop,
                path=body.path,
                source_page=body.source_page,
                sequence_page=body.source_sequence,
                componente=body.componente,
                fontes=fontes,
            )
        if body.capa is not None:
            crop_json = lab_src.merge_capa_config(crop_json, body.capa)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    capa_after = (
        dict(crop_json["capa"]) if isinstance(crop_json.get("capa"), dict) else {}
    )
    # Layout/sheets mudam a montagem do livro → full. Lombada/orelhas/mm → parcial.
    layout_changed = bool(body.capa is not None) and lab_src.capa_layout_changed(
        capa_before, capa_after
    )
    mm_geometry_changed = bool(
        body.capa is not None
    ) and lab_src.capa_mm_geometry_changed(capa_before, capa_after)

    from_preparation = bool(crop_json.get("preparedEvent"))
    folder = None if from_preparation else _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    visual = bool(crop_json.get("visualCrop")) or os.getenv("SAGRA_ANALISE_LAB_CROP_VISUAL") == "1"
    if visual and (from_preparation or not (layout_changed or mm_geometry_changed)):
        from services.analise_lab_visual_crop import project_pages
        from services.analise_lab_render_engine_facade import get_master_meta, load_master_index
        from services.prova_web_render_service import ensure_web_render_dir

        cached = (
            _prepared_manifest(ano, os_id, {**session, "cropJson": crop_json})
            if from_preparation else lab_src.load_ready_lab_manifest(folder, pasta)
        )
        if not lab.is_render_ready(session) or not cached or cached.get("partial"):
            raise HTTPException(status_code=409, detail="A montagem preparada não está disponível.")
        page_map = None if from_preparation else lab_src.load_page_map(folder, pasta)
        pages = lab_src.enrich_manifest_pages(
            cached.get("pages") or [], page_map, modo=session.get("modo") or "unico", crop_json=crop_json,
        )
        if not pages:
            raise HTTPException(status_code=409, detail="O manifesto não contém páginas preparadas.")
        if body.scope in {"page", "file"} and not any(
            lab_src.normalize_rel_path(page.get("sourcePath") or "") == lab_src.normalize_rel_path(body.path or "")
            and (body.scope == "file" or page.get("sourcePage") == body.source_page)
            for page in pages if not page.get("blank")
        ):
            raise HTTPException(status_code=400, detail="O alvo do crop não pertence à montagem atual.")
        try:
            if not from_preparation:
                project_pages(pages, crop_json)
            if not from_preparation:
                cache_dir = ensure_web_render_dir(folder, pasta)
                index = load_master_index(cache_dir)
                for page in pages:
                    if not page.get("blank") and not get_master_meta(cache_dir, page["sourcePath"], page["sourcePage"], index=index):
                        raise HTTPException(status_code=409, detail=f"Mestra indisponível para a página {page['page']}.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        crop_json["visualCrop"] = True
        expected = body.revisao_esperada or session["cropVersao"]
        if expected != session["cropVersao"]:
            raise HTTPException(status_code=409, detail="O crop mudou. Atualize antes de aplicar.")

        def persist(cursor):
            cursor.execute("SELECT VersaoLabel, CropVersao, RenderStatus, CropJson, Modo, FontesJson FROM tabAnaliseLabSessao WHERE ID = %s FOR UPDATE", (session["id"],))
            row = cursor.fetchone()
            if (
                not row or row["CropVersao"] != expected or row["VersaoLabel"] != session["versaoLabel"]
                or row["RenderStatus"] != lab.RENDER_READY or row["Modo"] != session["modo"]
                or (lab._parse_json_array(row["FontesJson"]) or []) != (session.get("fontes") or [])
            ):
                raise HTTPException(status_code=409, detail="O crop ou a montagem mudou. Atualize antes de aplicar.")
            previous = json.loads(row["CropJson"]) if isinstance(row["CropJson"], str) else row["CropJson"]
            if previous != crop_json:
                updated_settings = json.dumps(crop_json, ensure_ascii=False)
                point = _session_ponto(request)
                cursor.execute(
                    """
                    INSERT INTO tabAnaliseLabCropHistorico
                        (SessaoID, CropVersao, VersaoLabel, ConfigAnterior, ConfigNova, PontoRegistro)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (session["id"], expected + 1, row["VersaoLabel"],
                     json.dumps(previous, ensure_ascii=False) if previous is not None else None,
                     updated_settings, point),
                )
                cursor.execute(
                    "UPDATE tabAnaliseLabSessao SET CropJson = %s, CropVersao = CropVersao + 1, PontoRegistro = %s WHERE ID = %s",
                    (updated_settings, point, session["id"]),
                )

        lab_items.db.execute_transaction([persist])
        return {"ok": True, "needsClientRender": False, "session": lab.get_session(ano, os_id)}
    crop_json.pop("visualCrop", None)
    cancel_analise_lab_render(ano, os_id)

    dirty_pages: Optional[list[int]] = None
    partial = False
    scope = body.scope
    componente = body.componente
    do_full = bool(layout_changed) or scope == "all"
    if scope is None and body.capa is not None and not layout_changed:
        # Só crop/mm/lombada/orelha da capa (sem mudança de montagem).
        scope = "component"
        if not componente:
            componente = "Capa"
        do_full = False

    if not do_full and scope in ("page", "file", "component", "miolo_central"):
        cached = lab_src.load_ready_lab_manifest(folder, pasta)
        page_map = lab_src.load_page_map(folder, pasta)
        if not page_map and cached:
            try:
                page_map = lab_src.build_source_page_map(fontes, folder)
            except Exception as exc:
                logger.warning(
                    "Análise Lab: falha ao montar pageMap no crop (%s/%s): %s",
                    os_id,
                    ano,
                    exc,
                )
                page_map = None
        if cached and isinstance(cached.get("pages"), list) and page_map:
            dirty_set = lab_src.resolve_dirty_lab_pages(
                scope=scope,
                path=body.path,
                source_page=body.source_page,
                componente=componente,
                fontes=fontes,
                page_map=page_map,
                crop_json=crop_json,
                modo=session.get("modo") or "unico",
                manifest_pages=list(cached.get("pages") or []),
                sequence_page=body.source_sequence,
            )
            # Incluir capas se crop mm ou lombada/orelha mudaram.
            capa_crop_changed = False
            if body.capa is not None and isinstance(body.capa.get("crop"), dict):
                from services.prova_web_crop_service import normalize_crop_sides

                before_c = normalize_crop_sides(capa_before.get("crop"))
                after_c = normalize_crop_sides(body.capa.get("crop"))
                capa_crop_changed = before_c != after_c
            if (
                (capa_crop_changed or mm_geometry_changed)
                and not layout_changed
                and scope != "component"
            ):
                capa_dirty = lab_src.resolve_dirty_lab_pages(
                    scope="component",
                    path=None,
                    source_page=None,
                    componente="Capa",
                    fontes=fontes,
                    page_map=page_map,
                    crop_json=crop_json,
                    modo=session.get("modo") or "unico",
                    manifest_pages=list(cached.get("pages") or []),
                )
                if capa_dirty:
                    dirty_set = (dirty_set or set()) | capa_dirty
            if dirty_set:
                dirty_pages = sorted(dirty_set)
                partial = True
                # Não apaga PNGs aqui: o job substitui via tmp+rename.
                try:
                    write_dirty_pages(folder, pasta, dirty_pages)
                except Exception as exc:
                    logger.warning(
                        "Análise Lab: falha ao gravar dirty pages (%s/%s): %s",
                        os_id,
                        ano,
                        exc,
                    )
                    partial = False
                    dirty_pages = None
            else:
                logger.info(
                    "Análise Lab: dirty set vazio no crop seletivo (%s/%s scope=%s); "
                    "caindo para regen completa",
                    os_id,
                    ano,
                    scope,
                )

    if not partial:
        try:
            delete_web_render_dir(folder, LAB_PASTA_RENDER)
        except Exception as exc:
            logger.warning(
                "Análise Lab: falha ao limpar pasta no crop (%s/%s): %s", os_id, ano, exc
            )

    session = lab.update_session_crop(
        ano,
        os_id,
        crop_json=crop_json,
        ponto=_session_ponto(request),
    )
    session = lab.get_session(ano, os_id)
    return {
        "ok": True,
        "session": session,
        "renderStatus": (session or {}).get("renderStatus"),
        "partial": partial,
        "dirtyPages": dirty_pages or [],
        "needsClientRender": True,
    }


class AnaliseLabRenderCommit(BaseModel):
    token: str
    engine: Literal["local", "server"] = "local"


class AnaliseLabRenderProgressBody(BaseModel):
    token: str
    done: int = 0
    total: int = 0


def _build_lab_client_plan(
    *,
    ano: int,
    os_id: int,
    session: dict[str, Any],
    folder: str,
) -> dict[str, Any]:
    import secrets

    from services.prova_web_render_service import (
        ensure_web_render_dir,
        render_scale,
        resolve_web_render_dir,
    )

    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    cache_dir = ensure_web_render_dir(folder, pasta)
    dirty = []
    try:
        from services.analise_lab_job_service import _load_dirty_pages

        dirty = _load_dirty_pages(folder, pasta)
    except Exception:
        dirty = []
    token = secrets.token_hex(16)
    if dirty:
        page_map = lab_src.load_page_map(folder, pasta)
        manifest = lab_src.load_ready_lab_manifest(folder, pasta) or {}
        enriched = lab_src.enrich_manifest_pages(
            list(manifest.get("pages") or []),
            page_map,
            modo=session.get("modo") or "unico",
            crop_json=session.get("cropJson")
            if isinstance(session.get("cropJson"), dict)
            else None,
        )
        by_n = {int(p["page"]): p for p in enriched if p.get("page") is not None}
        try:
            scale = float(manifest.get("renderScale") or 0) or render_scale(
                len(enriched) or None
            )
        except (TypeError, ValueError):
            scale = render_scale(len(enriched) or None)
        pages_plan: list[dict[str, Any]] = []
        capa_mm = lab_src._capa_mm_fields(
            session.get("cropJson")
            if isinstance(session.get("cropJson"), dict)
            else None
        )
        is_spread = lab_src._capa_is_spread(
            session.get("cropJson")
            if isinstance(session.get("cropJson"), dict)
            else None
        )
        for number in dirty:
            info = by_n.get(int(number))
            if not info or info.get("blank"):
                continue
            src_path = str(info.get("sourcePath") or "")
            src_page = int(info.get("sourcePage") or 0)
            if not src_path or src_page < 1:
                continue
            role = str(info.get("role") or "page")
            crop = lab_src.resolve_page_crop(
                session.get("cropJson")
                if isinstance(session.get("cropJson"), dict)
                else None,
                path=src_path,
                source_page=src_page,
                componente=str(info.get("componente") or "Arq. Único"),
                sequence_page=info.get("sourceSequence"),
            )
            spread_side = (
                lab_src._spread_side_for_role(role) if is_spread else None
            )
            orelha = 0.0
            lombada = 0.0
            if spread_side == "left":
                orelha = capa_mm["orelhaEsquerdaMm"]
                lombada = capa_mm["lombadaMm"]
            elif spread_side == "right":
                orelha = capa_mm["orelhaDireitaMm"]
                lombada = capa_mm["lombadaMm"]
            pages_plan.append(
                {
                    "number": int(number),
                    "page": int(number),
                    "role": role,
                    "path": src_path,
                    "absPath": resolve_os_relative_pdf(folder, src_path),
                    "sourcePage": src_page,
                    "sourceSequence": info.get("sourceSequence"),
                    "componente": info.get("componente"),
                    "crop": crop,
                    "spreadSide": spread_side,
                    "lombadaMm": lombada,
                    "orelhaMm": orelha,
                }
            )
        return {
            "token": token,
            "kind": "image-crop",
            "partial": True,
            "mode": session.get("modo") or "unico",
            "scale": scale,
            "cacheDir": resolve_web_render_dir(folder, pasta),
            "pages": pages_plan,
            "total": len(pages_plan),
            "ano": ano,
            "osId": os_id,
        }

    specs = lab_src.build_lab_book_page_specs(session, folder)
    scale = render_scale(len(specs) or None)
    pages_plan = []
    for idx, spec in enumerate(specs):
        pages_plan.append(
            {
                "number": idx + 1,
                "page": idx + 1,
                **spec,
            }
        )
    try:
        lab_src.write_page_map(
            folder,
            pasta,
            lab_src.build_source_page_map(lab_src.fontes_from_session(session), folder),
        )
    except Exception:
        logger.warning(
            "Análise Lab: falha ao gravar pageMap no prepare (%s/%s)",
            os_id,
            ano,
            exc_info=True,
        )
    return {
        "token": token,
        "kind": "pdf-raster",
        "partial": False,
        "mode": session.get("modo") or "unico",
        "scale": scale,
        "cacheDir": cache_dir,
        "pages": pages_plan,
        "total": len(pages_plan),
        "ano": ano,
        "osId": os_id,
    }


@router.post("/os/{ano}/{os_id}/analise-lab/render/prepare")
def prepare_analise_lab_render(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if lab.is_render_in_flight(session) and (
        isinstance(session.get("renderProgress"), dict)
        and session["renderProgress"].get("engine") == "server"
        and session.get("renderStatus") == lab.RENDER_RUNNING
    ):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "A geração já está em andamento no servidor.",
                "renderStatus": session.get("renderStatus"),
            },
        )
    folder = _require_os_folder(ano, os_id)
    plan = _build_lab_client_plan(
        ano=ano, os_id=os_id, session=session, folder=folder
    )
    lab.set_render_client_meta(
        ano,
        os_id,
        token=plan["token"],
        engine="pending",
        kind=plan["kind"],
        partial=bool(plan.get("partial")),
        mark_running=True,
    )
    return {"ok": True, "plan": plan, "session": lab.get_session(ano, os_id)}


@router.post("/os/{ano}/{os_id}/analise-lab/render/progress")
def progress_analise_lab_render(
    ano: int, os_id: int, body: AnaliseLabRenderProgressBody, request: Request
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    meta = session.get("renderProgress") if isinstance(session.get("renderProgress"), dict) else {}
    if str(meta.get("token") or "") != body.token:
        raise HTTPException(status_code=409, detail="Token de render inválido.")
    lab.update_render_progress(ano, os_id, done=body.done, total=body.total)
    return {"ok": True}


@router.post("/os/{ano}/{os_id}/analise-lab/render/commit")
def commit_analise_lab_render(
    ano: int, os_id: int, body: AnaliseLabRenderCommit, request: Request
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    meta = session.get("renderProgress") if isinstance(session.get("renderProgress"), dict) else {}
    if str(meta.get("token") or "") != body.token:
        raise HTTPException(status_code=409, detail="Token de render inválido.")
    folder = _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    manifest = lab_src.load_ready_lab_manifest(folder, pasta)
    if not manifest or not isinstance(manifest.get("pages"), list) or not manifest["pages"]:
        raise HTTPException(status_code=409, detail="Manifesto incompleto para commit.")
    if manifest.get("partial"):
        raise HTTPException(status_code=409, detail="Render ainda parcial.")
    try:
        from services.analise_lab_job_service import _clear_dirty_pages

        _clear_dirty_pages(folder, pasta)
    except Exception:
        pass
    lab.finalize_render(
        ano,
        os_id,
        render_status=lab.RENDER_READY,
        clear_error=True,
        clear_progress=True,
    )
    return {"ok": True, "session": lab.get_session(ano, os_id)}


@router.post("/os/{ano}/{os_id}/analise-lab/render/fallback")
def fallback_analise_lab_render(ano: int, os_id: int, request: Request):
    _require_analise(request)
    if fleet.enabled():
        raise HTTPException(409, "Selecione as fontes para preparar na fila distribuída.")
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if (session.get("cropJson") or {}).get("preparedEvent"):
        raise HTTPException(status_code=409, detail="A preparação é feita pelo serviço da Análise Lab.")
    lab.mark_render_pending(ano, os_id)
    try:
        enqueue_analise_lab_render(ano, os_id)
    except Exception as exc:
        logger.error(
            "Análise Lab: falha no fallback servidor (%s/%s): %s", os_id, ano, exc
        )
        raise HTTPException(
            status_code=500, detail="Falha ao iniciar a geração no servidor."
        ) from exc
    return {
        "ok": True,
        "session": lab.get_session(ano, os_id),
        "execution": "server",
    }


@router.post("/os/{ano}/{os_id}/analise-lab/reprocessar")
def reprocess_analise_lab(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if (session.get("cropJson") or {}).get("preparedEvent"):
        raise HTTPException(status_code=409, detail="A preparação é feita pelo serviço da Análise Lab.")
    if lab.is_render_in_flight(session):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "A geração já está em andamento.",
                "renderStatus": session.get("renderStatus"),
            },
        )
    folder = _os_folder(ano, os_id)
    if folder and os.path.isdir(folder):
        try:
            delete_web_render_dir(folder, LAB_PASTA_RENDER)
        except Exception as exc:
            logger.warning(
                "Análise Lab: falha ao limpar no reprocessar (%s/%s): %s",
                os_id,
                ano,
                exc,
            )
    lab.mark_render_pending(ano, os_id)
    session = lab.get_session(ano, os_id)
    return {
        "ok": True,
        "session": session,
        "renderStatus": (session or {}).get("renderStatus"),
        "needsClientRender": True,
        "partial": False,
        "dirtyPages": [],
    }


@router.delete("/os/{ano}/{os_id}/analise-lab")
def delete_analise_lab(ano: int, os_id: int, request: Request):
    _require_analise(request)
    cancel_analise_lab_render(ano, os_id)
    folder = _os_folder(ano, os_id)
    if folder and os.path.isdir(folder):
        try:
            delete_web_render_dir(folder, LAB_PASTA_RENDER)
        except Exception as exc:
            logger.warning(
                "Análise Lab: falha ao apagar pasta (%s/%s): %s", os_id, ano, exc
            )
    deleted = lab.delete_session(ano, os_id)
    return {"ok": True, "deleted": deleted}


def _enrich_lab_manifest(
    ano: int, os_id: int, session: dict[str, Any], cached: dict[str, Any]
) -> dict[str, Any]:
    folder = _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    page_map = lab_src.load_page_map(folder, pasta)
    pages = lab_src.enrich_manifest_pages(
        list(cached.get("pages") or []),
        page_map,
        modo=session.get("modo") or "unico",
        crop_json=session.get("cropJson")
        if isinstance(session.get("cropJson"), dict)
        else None,
    )
    warnings = list((page_map or {}).get("warnings") or [])
    if (session.get("cropJson") or {}).get("visualCrop"):
        from services.analise_lab_visual_crop import project_pages

        try:
            pages = project_pages(pages, session["cropJson"])
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {**cached, "pages": pages, "labWarnings": warnings}


def _prepared_manifest(ano: int, os_id: int, session: dict[str, Any]) -> dict[str, Any]:
    from services.analise_lab_queue import read_ready_catalog
    from services.analise_lab_visual_crop import assemble_prepared_catalog

    settings = session.get("cropJson") or {}
    event = settings.get("preparedEvent")
    catalog = read_ready_catalog(ano, os_id, event) if event else None
    if not catalog:
        raise HTTPException(status_code=409, detail="A geração vinculada está indisponível ou foi encerrada.")
    for extra_event in settings.get("preparedExtraEvents", []):
        extra = read_ready_catalog(ano, os_id, extra_event)
        if not extra:
            raise HTTPException(status_code=409, detail="A revisão anterior vinculada está indisponível.")
        catalog = {**catalog, "files": [*extra["files"], *catalog["files"]]}
    try:
        pages = assemble_prepared_catalog(catalog, session)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"mode": session.get("modo"), "pages": pages,
            "pageCount": len(pages), "cacheKey": event, "partial": False}


def _require_ready_manifest(ano: int, os_id: int, session: dict[str, Any]) -> dict[str, Any]:
    if (session.get("cropJson") or {}).get("preparedEvent"):
        return _prepared_manifest(ano, os_id, session)
    if lab.is_render_in_flight(session):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "O laboratório ainda está gerando as páginas.",
                "renderStatus": session.get("renderStatus"),
                "renderProgress": session.get("renderProgress"),
            },
        )
    if session.get("renderStatus") == lab.RENDER_ERROR:
        raise HTTPException(
            status_code=409,
            detail={
                "message": session.get("renderError")
                or "Falha ao gerar as páginas do laboratório.",
                "renderStatus": lab.RENDER_ERROR,
            },
        )
    if not lab.is_render_ready(session):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "O laboratório ainda não está pronto.",
                "renderStatus": session.get("renderStatus"),
            },
        )

    folder = _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    cached = lab_src.load_ready_lab_manifest(folder, pasta)
    if cached and not cached.get("partial"):
        return _enrich_lab_manifest(ano, os_id, session, cached)
    if fleet.enabled():
        raise HTTPException(409, "Selecione os arquivos para gerar as páginas na fila de análise.")
    lab.mark_render_pending(ano, os_id)
    enqueue_analise_lab_render(ano, os_id)
    raise HTTPException(
        status_code=409,
        detail={
            "message": "Arquivos indisponíveis; regeneração iniciada.",
            "renderStatus": lab.RENDER_PENDING,
        },
    )


def _load_manifest_allow_partial(
    ano: int, os_id: int, session: dict[str, Any]
) -> dict[str, Any]:
    """Manifesto ready ou parcial durante geração."""
    if (session.get("cropJson") or {}).get("preparedEvent"):
        return _prepared_manifest(ano, os_id, session)
    folder = _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    cached = lab_src.load_ready_lab_manifest(folder, pasta)
    if cached and (lab.is_render_ready(session) or cached.get("pages")):
        enriched = _enrich_lab_manifest(ano, os_id, session, cached)
        return {
            **enriched,
            "partial": bool(cached.get("partial")) or lab.is_render_in_flight(session),
            "renderStatus": session.get("renderStatus"),
            "renderProgress": session.get("renderProgress"),
        }
    if lab.is_render_in_flight(session):
        raise HTTPException(
            status_code=409,
            detail={
                "message": "O laboratório ainda está gerando as páginas.",
                "renderStatus": session.get("renderStatus"),
                "renderProgress": session.get("renderProgress"),
            },
        )
    return _require_ready_manifest(ano, os_id, session)


@router.get("/os/{ano}/{os_id}/analise-lab/manifest")
def get_analise_lab_manifest(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    manifest = _load_manifest_allow_partial(ano, os_id, session)
    base = f"/api/os/{ano}/{os_id}/analise-lab/pages"
    pages = [
        {**page, "url": f"{base}/{page['page']}.png"}
        for page in manifest.get("pages", [])
    ]
    return {**manifest, "pages": pages, "session": session}


def _resolve_lab_page_or_master(
    *,
    ano: int,
    os_id: int,
    session: dict[str, Any],
    folder: str,
    pasta: str,
    page: int,
    view: str,
) -> str:
    """Caminho da PNG cropada ou da mestra (tamanho original)."""
    if view != "original":
        return resolve_rendered_page_path(folder, pasta, page)

    from services.analise_lab_render_engine_facade import (
        ensure_master,
        get_master_meta,
        master_path,
    )
    from services.prova_web_render_service import (
        ensure_web_render_dir,
        render_scale,
    )

    manifest = lab_src.load_ready_lab_manifest(folder, pasta)
    page_map = lab_src.load_page_map(folder, pasta)
    if not manifest or not isinstance(manifest.get("pages"), list):
        raise FileNotFoundError("Manifesto indisponível.")
    enriched = lab_src.enrich_manifest_pages(
        list(manifest["pages"]),
        page_map,
        modo=session.get("modo") or "unico",
        crop_json=session.get("cropJson")
        if isinstance(session.get("cropJson"), dict)
        else None,
    )
    info = next((p for p in enriched if int(p.get("page") or 0) == page), None)
    if not info or info.get("blank"):
        raise FileNotFoundError("Página não encontrada.")
    src_path = info.get("sourcePath")
    src_page = info.get("sourcePage")
    if not src_path or not src_page:
        raise FileNotFoundError("Página sem mapeamento de origem.")
    cache_dir = ensure_web_render_dir(folder, pasta)
    meta = get_master_meta(cache_dir, str(src_path), int(src_page))
    if not meta:
        if (session.get("cropJson") or {}).get("visualCrop"):
            raise FileNotFoundError("A página não possui uma mestra disponível.")
        stored = manifest.get("renderScale")
        try:
            scale = float(stored) if stored is not None else 0.0
        except (TypeError, ValueError):
            scale = 0.0
        if scale <= 0:
            scale = render_scale(len(enriched) or None)
        abs_pdf = resolve_os_relative_pdf(folder, str(src_path))
        meta = ensure_master(
            cache_dir=cache_dir,
            abs_pdf=abs_pdf,
            rel_path=str(src_path),
            source_page=int(src_page),
            scale=float(scale),
        )
    return master_path(cache_dir, meta)


@router.get("/os/{ano}/{os_id}/analise-lab/pages/{page}.png")
def get_analise_lab_page(
    ano: int,
    os_id: int,
    page: int,
    request: Request,
    view: str = Query(default="cropped"),
):
    _require_analise(request)
    if page < 1:
        raise HTTPException(status_code=400, detail="Página inválida.")
    view_norm = (view or "cropped").strip().lower()
    if view_norm not in ("cropped", "original"):
        raise HTTPException(status_code=400, detail="view inválida.")
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if (session.get("cropJson") or {}).get("preparedEvent"):
        manifest = _prepared_manifest(ano, os_id, session)
        entry = next((p for p in manifest["pages"] if p["page"] == page and not p.get("blank")), None)
        if not entry:
            raise HTTPException(status_code=404, detail="Página preparada não encontrada.")
        return read_prepared_analise_lab_page(
            ano, os_id, entry["preparedKey"], "masters" if view_norm == "original" else "previews",
            entry["sourcePage"], request,
        )
    folder = _require_os_folder(ano, os_id)
    pasta = session.get("pastaRender") or LAB_PASTA_RENDER
    try:
        path = _resolve_lab_page_or_master(
            ano=ano,
            os_id=os_id,
            session=session,
            folder=folder,
            pasta=pasta,
            page=page,
            view=view_norm,
        )
    except FileNotFoundError as exc:
        if lab.is_render_in_flight(session) and view_norm == "cropped":
            raise HTTPException(
                status_code=404,
                detail="Página ainda não gerada.",
            ) from exc
        if view_norm == "cropped":
            _require_ready_manifest(ano, os_id, session)
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(
        path=path,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=0, must-revalidate"},
    )


@router.get("/os/{ano}/{os_id}/analise-lab/marcas")
def list_marcas(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    return {"marks": lab.list_marks(session["id"])}


@router.post("/os/{ano}/{os_id}/analise-lab/marcas")
def create_marca(
    ano: int, os_id: int, body: AnaliseLabMarkCreate, request: Request
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if body.item_id is not None:
        _require_editable_item(ano, os_id, session, body.item_id)
    try:
        mark = lab.add_mark(
            session["id"],
            pagina=body.pagina,
            tipo=body.tipo,
            geometria=body.geometria,
            rotulo=body.rotulo,
            cor=body.cor,
            ponto=_session_ponto(request),
            espelhar=body.espelhar,
            pagina_origem=body.pagina_origem,
            paginas=body.paginas,
            item_id=body.item_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "mark": mark}


@router.patch("/os/{ano}/{os_id}/analise-lab/marcas/{mark_id}")
@router.post("/os/{ano}/{os_id}/analise-lab/marcas/{mark_id}/atualizar")
def patch_marca(
    ano: int,
    os_id: int,
    mark_id: int,
    body: AnaliseLabMarkUpdate,
    request: Request,
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    current = lab.get_mark(mark_id)
    if not current or int(current["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Marca não encontrada.")
    if current.get("itemId") is not None:
        _require_editable_item(ano, os_id, session, int(current["itemId"]))
    if body.item_id is not None:
        _require_editable_item(ano, os_id, session, body.item_id)
    try:
        clear_item = "item_id" in body.model_fields_set and body.item_id is None
        mark = lab.update_mark(
            mark_id,
            pagina=body.pagina,
            geometria=body.geometria,
            rotulo=body.rotulo,
            cor=body.cor,
            espelhar=body.espelhar,
            pagina_origem=body.pagina_origem,
            paginas=body.paginas,
            item_id=body.item_id,
            clear_item=clear_item,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "mark": mark}


@router.delete("/os/{ano}/{os_id}/analise-lab/marcas/{mark_id}")
@router.post("/os/{ano}/{os_id}/analise-lab/marcas/{mark_id}/excluir")
def remove_marca(ano: int, os_id: int, mark_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    current = lab.get_mark(mark_id)
    if not current or int(current["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Marca não encontrada.")
    if current.get("itemId") is not None:
        _require_editable_item(ano, os_id, session, int(current["itemId"]))
    lab.delete_mark(mark_id)
    return {"ok": True}


class AnaliseLabBibliotecaProvidenciaIn(BaseModel):
    texto: str = Field("", max_length=4000)
    tipo: str = "cliente_corrige"
    selecionada_padrao: bool = True


class AnaliseLabBibliotecaProblemaIn(BaseModel):
    titulo: str = Field(..., max_length=255)
    categoria_id: Optional[int] = None
    descricao: Optional[str] = None
    observacoes: Optional[str] = None
    nota_interna: Optional[str] = None
    resolucao_obrigatoria_padrao: bool = False
    providencias: list[AnaliseLabBibliotecaProvidenciaIn] = Field(default_factory=list)


def _origem_problema_lab(problema_id: Optional[int]) -> Optional[int]:
    if not problema_id:
        return None
    problema = lab_biblioteca.get_problema(int(problema_id))
    if not problema:
        raise ValueError("Problema da biblioteca não encontrado.")
    return problema.get("origemProblemaPadraoId")


@router.get("/analise-lab/biblioteca")
def list_biblioteca(request: Request, incluir_inativos: bool = Query(False)):
    _require_analise(request)
    return {"problemas": lab_biblioteca.list_problemas(incluir_inativos), "categorias": lab_biblioteca.list_categorias()}


def _salvar_biblioteca(problema_id: Optional[int], body: AnaliseLabBibliotecaProblemaIn) -> dict[str, Any]:
    try:
        return {"ok": True, "problema": lab_biblioteca.salvar_problema(problema_id, body.model_dump())}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/analise-lab/biblioteca")
def create_biblioteca(body: AnaliseLabBibliotecaProblemaIn, request: Request):
    _require_analise(request)
    return _salvar_biblioteca(None, body)


@router.put("/analise-lab/biblioteca/{problema_id}")
@router.post("/analise-lab/biblioteca/{problema_id}/atualizar")
def update_biblioteca(problema_id: int, body: AnaliseLabBibliotecaProblemaIn, request: Request):
    _require_analise(request)
    return _salvar_biblioteca(problema_id, body)


@router.delete("/analise-lab/biblioteca/{problema_id}")
@router.post("/analise-lab/biblioteca/{problema_id}/excluir")
def deactivate_biblioteca(problema_id: int, request: Request):
    _require_analise(request)
    try:
        lab_biblioteca.desativar_problema(problema_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.get("/os/{ano}/{os_id}/analise-lab/itens")
def list_itens(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    return {"itens": lab_items.list_items(session["id"])}


@router.post("/os/{ano}/{os_id}/analise-lab/itens/registrar")
def register_item_atomic(ano: int, os_id: int, body: AnaliseLabItemRegister, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if body.versao_label:
        from routers.analise_routes import _filter_items_for_analise_version
        if not _filter_items_for_analise_version([{"versaoLabel": body.versao_label}], session.get("versaoLabel"), ano, os_id, versao_field="versaoLabel"):
            raise HTTPException(status_code=409, detail="A versão informada não é a versão atual.")
    titulo = (body.titulo or "").strip()[:255]
    if not titulo:
        raise HTTPException(status_code=400, detail="Título obrigatório.")
    try:
        escopo, pagina, paginas = lab_items._normalize_scope(escopo=body.escopo, pagina=body.pagina, paginas=body.paginas)
        if escopo == "arquivo" and session.get("modo") == "capa_miolo":
            manifest = _require_ready_manifest(ano, os_id, session)
            nums = [int(p["page"]) for p in manifest.get("pages", []) if p.get("page")]
            groups = lab_items.componente_for_pages(session, manifest, nums)
        else:
            comp = (body.componente or "Arq. Único").strip()
            if comp not in lab_items.COMPONENTES:
                raise ValueError("Componente inválido.")
            groups = {comp: []}
        if not groups:
            raise ValueError("Nenhum componente encontrado para o arquivo.")
        if len(groups) > 1 and not body.confirm_split:
            return {"ok": True, "items": [], "needsConfirm": True, "splitPreview": {comp: lab.format_page_spec(pages) if pages else "arquivo" for comp, pages in groups.items()}}
        ids = []
        payload = body.model_dump(exclude={"chave_operacao", "confirm_split"})
        content_hash = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
        def create(cursor):
            cursor.execute("SELECT ID, VersaoLabel, Modo FROM tabAnaliseLabSessao WHERE ID = %s FOR UPDATE", (session["id"],))
            locked_session = cursor.fetchone()
            if not locked_session:
                raise ValueError("Sessão não encontrada.")
            if (locked_session.get("VersaoLabel") or "") != (session.get("versaoLabel") or "") or (locked_session.get("Modo") or "unico") != (session.get("modo") or "unico"):
                raise HTTPException(status_code=409, detail="A sessão mudou. Atualize a análise antes de salvar.")
            if body.chave_operacao:
                cursor.execute("SELECT ConteudoHash, ItensJson FROM tabAnaliseLabRegistroOperacao WHERE SessaoID = %s AND Chave = %s", (session["id"], body.chave_operacao))
                previous = cursor.fetchone()
                if previous:
                    if previous["ConteudoHash"] != content_hash:
                        raise HTTPException(status_code=409, detail="A chave de operação já foi usada com outros dados.")
                    saved_ids = previous["ItensJson"]
                    ids.extend(json.loads(saved_ids) if isinstance(saved_ids, str) else saved_ids)
                    return
            id_padrao = None
            if body.id_problema:
                # id_problema é da biblioteca do Lab; ID_ProblemaPadrao guarda a origem na Análise.
                cursor.execute("SELECT OrigemProblemaPadraoID FROM tabAnaliseLabProblema WHERE ID = %s", (body.id_problema,))
                origem = cursor.fetchone()
                if not origem:
                    raise ValueError("Problema da biblioteca não encontrado.")
                id_padrao = origem["OrigemProblemaPadraoID"]
            cursor.execute("SELECT COALESCE(MAX(Ordem), 0) AS ordem FROM tabAnaliseLabItem WHERE SessaoID = %s", (session["id"],))
            ordem = int(cursor.fetchone()["ordem"])
            for comp in groups:
                ordem += 1
                cursor.execute("INSERT INTO tabAnaliseLabItem (SessaoID, ID_ProblemaPadrao, ID_ProblemaLab, Titulo, HtmlSnapshot, Obs, Componente, Escopo, Pagina, Paginas, VersaoLabel, Ordem, ResolucaoObrigatoria, PontoRegistro) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", (session["id"], id_padrao, body.id_problema, titulo, body.html_snapshot or "", (body.obs or "").strip() or None, comp, escopo, pagina, paginas, session.get("versaoLabel") or "", ordem, int(body.resolucao_obrigatoria), _session_ponto(request)))
                item_id = int(cursor.lastrowid)
                lab_prov.replace_for_item(item_id, [p.model_dump() for p in body.providencias], cursor=cursor)
                ids.append(item_id)
            if body.chave_operacao:
                cursor.execute("INSERT INTO tabAnaliseLabRegistroOperacao (SessaoID, Chave, ConteudoHash, ItensJson) VALUES (%s, %s, %s, %s)", (session["id"], body.chave_operacao, content_hash, json.dumps(ids)))
        lab_items.db.execute_transaction([create])
        return {"ok": True, "items": [item for i in ids if (item := lab_items.get_item(i)) is not None], "needsConfirm": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/os/{ano}/{os_id}/analise-lab/itens")
def create_item(ano: int, os_id: int, body: AnaliseLabItemCreate, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    if body.versao_label:
        from routers.analise_routes import _filter_items_for_analise_version
        if not _filter_items_for_analise_version([{"versaoLabel": body.versao_label}], session.get("versaoLabel"), ano, os_id, versao_field="versaoLabel"):
            raise HTTPException(status_code=409, detail="A versão informada não é a versão atual.")
    try:
        if body.id_problema and body.html_snapshot is None:
            try:
                manifest = _require_ready_manifest(ano, os_id, session)
            except HTTPException:
                manifest = {"pages": []}
            result = lab_items.register_from_library(
                session["id"],
                id_problema=int(body.id_problema),
                escopo=body.escopo,
                pagina=body.pagina,
                paginas=body.paginas,
                versao_label=body.versao_label or session.get("versaoLabel") or "",
                ponto=_session_ponto(request),
                manifest=manifest,
                confirm_split=body.confirm_split,
            )
            return {"ok": True, **result}

        componente = (body.componente or "").strip()
        if not componente:
            try:
                manifest = _require_ready_manifest(ano, os_id, session)
            except HTTPException:
                manifest = {"pages": []}
            page_list = (
                lab.parse_page_spec(body.paginas)
                if body.paginas
                else ([body.pagina] if body.pagina else [])
            )
            grouped = lab_items.componente_for_pages(session, manifest, page_list)
            componente = next(iter(grouped.keys()), "Arq. Único")
        item = lab_items.add_item(
            session["id"],
            titulo=body.titulo or "Problema técnico",
            html_snapshot=body.html_snapshot or "",
            componente=componente,
            escopo=body.escopo,
            pagina=body.pagina,
            paginas=body.paginas,
            versao_label=body.versao_label or session.get("versaoLabel") or "",
            id_problema_padrao=_origem_problema_lab(body.id_problema),
            id_problema_lab=int(body.id_problema) if body.id_problema else None,
            obs=body.obs,
            ponto=_session_ponto(request),
            resolucao_obrigatoria=False,
        )
        return {"ok": True, "items": [item], "needsConfirm": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/os/{ano}/{os_id}/analise-lab/itens/{item_id}")
@router.post("/os/{ano}/{os_id}/analise-lab/itens/{item_id}/atualizar")
def patch_item(
    ano: int,
    os_id: int,
    item_id: int,
    body: AnaliseLabItemUpdate,
    request: Request,
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    current = lab_items.get_item(item_id)
    if not current or int(current["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    _require_editable_item(ano, os_id, session, item_id)
    try:
        item = lab_items.update_item(
            item_id,
            titulo=body.titulo,
            html_snapshot=body.html_snapshot,
            obs=body.obs,
            clear_obs="obs" in body.model_fields_set and body.obs is None,
            componente=body.componente,
            escopo=body.escopo,
            pagina=body.pagina,
            paginas=body.paginas,
            resolucao_obrigatoria=body.resolucao_obrigatoria,
            ordem=body.ordem,
            corrigido_sefoc=body.corrigido_sefoc,
            obs_correcao_sefoc=body.obs_correcao_sefoc,
            clear_obs_correcao="obs_correcao_sefoc" in body.model_fields_set and body.obs_correcao_sefoc is None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    # Reanexa providências após update
    refreshed = lab_items.get_item(item_id)
    return {"ok": True, "item": refreshed or item}


@router.post("/os/{ano}/{os_id}/analise-lab/itens/{item_id}/salvar")
def save_item_with_providencias(ano: int, os_id: int, item_id: int, body: AnaliseLabItemSave, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    _require_editable_item(ano, os_id, session, item_id)
    item = body.item
    def save(cursor):
        cursor.execute("SELECT ID, VersaoLabel FROM tabAnaliseLabSessao WHERE ID = %s FOR UPDATE", (session["id"],))
        locked_session = cursor.fetchone()
        if not locked_session or (locked_session.get("VersaoLabel") or "") != (session.get("versaoLabel") or ""):
            raise HTTPException(status_code=409, detail="A sessão mudou. Atualize a análise antes de salvar.")
        cursor.execute("SELECT SessaoID, VersaoLabel, EdicaoVersao FROM tabAnaliseLabItem WHERE ID = %s FOR UPDATE", (item_id,))
        locked = cursor.fetchone()
        if not locked or int(locked["SessaoID"]) != int(session["id"]):
            raise ValueError("Item não encontrado.")
        if body.revisao_esperada is not None and int(locked["EdicaoVersao"]) != body.revisao_esperada:
            raise HTTPException(status_code=409, detail="Outro usuário atualizou este problema. Seu rascunho foi preservado.")
        from routers.analise_routes import _filter_items_for_analise_version
        if not _filter_items_for_analise_version([{"versaoLabel": locked.get("VersaoLabel")}], session.get("versaoLabel"), ano, os_id, versao_field="versaoLabel", include_unversioned=True, cursor=cursor):
            raise ValueError("Problema de versão anterior é somente leitura.")
        lab_items.update_item(item_id, titulo=item.titulo, html_snapshot=item.html_snapshot, obs=item.obs,
            clear_obs="obs" in item.model_fields_set and item.obs is None,
            componente=item.componente, escopo=item.escopo, pagina=item.pagina, paginas=item.paginas,
            resolucao_obrigatoria=item.resolucao_obrigatoria, ordem=item.ordem,
            corrigido_sefoc=item.corrigido_sefoc, obs_correcao_sefoc=item.obs_correcao_sefoc,
            clear_obs_correcao="obs_correcao_sefoc" in item.model_fields_set and item.obs_correcao_sefoc is None,
            cursor=cursor)
        lab_prov.replace_for_item(item_id, [p.model_dump() for p in body.providencias], cursor=cursor)
    try:
        lab_items.db.execute_transaction([save])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "item": lab_items.get_item(item_id)}


@router.put("/os/{ano}/{os_id}/analise-lab/itens/{item_id}/providencias")
@router.post("/os/{ano}/{os_id}/analise-lab/itens/{item_id}/providencias/salvar")
def put_item_providencias(
    ano: int,
    os_id: int,
    item_id: int,
    body: AnaliseLabProvidenciasReplace,
    request: Request,
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    current = lab_items.get_item(item_id)
    if not current or int(current["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    _require_editable_item(ano, os_id, session, item_id)
    try:
        rows = lab_prov.replace_for_item(
            item_id,
            [p.model_dump() for p in body.providencias],
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    item = lab_items.get_item(item_id)
    return {"ok": True, "providencias": rows, "item": item}


@router.post("/os/{ano}/{os_id}/analise-lab/itens/replicar")
def replicar_itens(
    ano: int,
    os_id: int,
    body: AnaliseLabItemReplicar,
    request: Request,
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    try:
        items = lab_items.replicate_items(
            session["id"],
            body.item_ids,
            versao_label=session.get("versaoLabel") or "",
            copiar_marcas=body.copiar_marcas,
            ponto=_session_ponto(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "items": items}


@router.post("/os/{ano}/{os_id}/analise-lab/itens/reordenar")
def reordenar_itens(
    ano: int,
    os_id: int,
    body: AnaliseLabItemReordenar,
    request: Request,
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    for item_id in body.ordem:
        _require_editable_item(ano, os_id, session, item_id)
    from routers.analise_routes import _filter_items_for_analise_version
    eligible = _filter_items_for_analise_version(lab_items.list_items(session["id"]), session.get("versaoLabel"), ano, os_id, versao_field="versaoLabel", include_unversioned=True)
    items = lab_items.reorder_items(session["id"], body.ordem, editable_ids={int(item["id"]) for item in eligible})
    return {"ok": True, "itens": items}


@router.delete("/os/{ano}/{os_id}/analise-lab/itens/{item_id}")
@router.post("/os/{ano}/{os_id}/analise-lab/itens/{item_id}/excluir")
def remove_item(ano: int, os_id: int, item_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    current = lab_items.get_item(item_id)
    if not current or int(current["sessaoId"]) != int(session["id"]):
        raise HTTPException(status_code=404, detail="Item não encontrado.")
    _require_editable_item(ano, os_id, session, item_id)
    lab_items.delete_item(item_id)
    return {"ok": True}


@router.get("/os/{ano}/{os_id}/analise-lab/relatorio")
def get_relatorio(ano: int, os_id: int, request: Request):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    html = lab_report.build_lab_consolidated_html(ano, os_id, session)
    return {"html": html}


@router.post("/os/{ano}/{os_id}/analise-lab/concluir")
def concluir_lab(
    ano: int, os_id: int, body: AnaliseLabConcluir, request: Request
):
    _require_analise(request)
    session = lab.get_session(ano, os_id)
    if not session:
        raise HTTPException(status_code=404, detail="Sessão do laboratório não encontrada.")
    usuario = body.usuario or ""
    if not usuario:
        sess = getattr(request.state, "sagra_session", None)
        usuario = str(getattr(sess, "ponto", "") or "")
    try:
        result = lab_report.conclude(
            ano,
            os_id,
            session,
            versao=body.versao,
            usuario=usuario,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return result
