"""Servir frontend estático (SPA React ou HTML legado)."""
from __future__ import annotations

import logging
from pathlib import Path

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

logger = logging.getLogger(__name__)

_BLOCKED_STATIC_SUFFIXES = {
    ".sql", ".json", ".env", ".yaml", ".yml", ".pkl", ".log", ".py", ".md", ".bat", ".spec",
}

_SW_NO_CACHE = "no-cache, no-store, must-revalidate"
_HASHED_ASSET_CACHE = "public, max-age=31536000, immutable"


def strip_spa_base_prefix(path: str) -> str:
    """Vite dist fica na raiz; o browser pede /sagra/assets/... quando BASE=/sagra/."""
    norm = (path or "").replace("\\", "/").lstrip("/")
    lower = norm.lower()
    if lower == "sagra":
        return ""
    if lower.startswith("sagra/"):
        return norm[len("sagra/") :]
    return norm


def is_service_worker_script_path(path: str) -> bool:
    """sw.js, push-sw.js e workbox-*.js devem sempre revalidar no browser."""
    name = Path(path.replace("\\", "/")).name.lower()
    return name in {"sw.js", "push-sw.js"} or (
        name.startswith("workbox-") and name.endswith(".js")
    )


def is_hashed_vite_asset_path(path: str) -> bool:
    """Assets Vite em assets/ são fingerprinted (name-hash.ext) e podem ser imutáveis."""
    norm = strip_spa_base_prefix(path).replace("\\", "/").lstrip("/").lower()
    if not norm.startswith("assets/"):
        return False
    name = Path(norm).name
    # Arquivo com extensão; Vite não coloca index.html/sw aqui.
    if not name or name in {"index.html", "sw.js", "push-sw.js"}:
        return False
    return "." in name


def apply_sw_cache_headers(path: str, response) -> None:
    if not is_service_worker_script_path(path):
        return
    try:
        response.headers["Cache-Control"] = _SW_NO_CACHE
    except Exception:
        pass


def apply_hashed_asset_cache_headers(path: str, response) -> None:
    """Cache longo + immutable para assets hashed; não sobrescreve SW no-cache."""
    if is_service_worker_script_path(path):
        return
    if not is_hashed_vite_asset_path(path):
        return
    if getattr(response, "status_code", 200) != 200:
        return
    try:
        response.headers["Cache-Control"] = _HASHED_ASSET_CACHE
    except Exception:
        pass


def resolve_frontend_dir(project_root: Path) -> Path | None:
    """Prioriza SPA (index.html na raiz); senão legado em app/frontend."""
    candidates = (
        project_root / "app" / "frontend",
        project_root / "app" / "frontend" / "legacy",
    )
    for directory in candidates:
        if (directory / "index.html").is_file():
            return directory
    if candidates[0].is_dir():
        return candidates[0]
    return None


ASSETS_ARCHIVE_DIRNAME = "frontend_assets_archive"


def resolve_assets_archive_dir(project_root: Path) -> Path | None:
    """Arquivo morto de assets de releases anteriores (shared/frontend_assets_archive).

    Quem abriu o sistema antes da troca de release ainda pede os chunks antigos
    (lazy import). Sem eles o React mostra erro de carregamento. O deploy copia os
    assets da release ativa para cá antes de trocar; aqui só lemos.
    ``SAGRA_ASSETS_ARCHIVE_DIR`` sobrepõe o caminho.
    """
    import os

    try:
        override = (os.getenv("SAGRA_ASSETS_ARCHIVE_DIR") or "").strip()
        if override:
            path = Path(override)
            return path if path.is_dir() else None
        root = Path(project_root)
        # releases/<nome> -> ../../shared ; current (sem resolver junction) -> ../shared
        for shared in (root.parent.parent / "shared", root.parent / "shared"):
            candidate = shared / ASSETS_ARCHIVE_DIRNAME
            if candidate.is_dir():
                return candidate
    except Exception:
        return None
    return None


def resolve_legacy_portal_dir(project_root: Path) -> Path | None:
    """Pasta com client_pt.html (legado), usada quando o frontend ativo é SPA."""
    legacy = project_root / "app" / "frontend" / "legacy"
    if (legacy / "client_pt.html").is_file():
        return legacy
    direct = project_root / "app" / "frontend"
    if (direct / "client_pt.html").is_file():
        return direct
    return None


def is_legacy_dashboard_static_path(norm: str) -> bool:
    """Painéis HTML legados (dashboard_setor/global) em app/frontend/legacy/."""
    return norm in (
        "dashboard_setor.html",
        "dashboard_setor.css",
        "dashboard_setor.js",
        "dashboard_global.html",
        "dashboard_global.css",
        "dashboard_global.js",
        "config_painel_global.json",
    )


def is_portal_static_path(norm: str) -> bool:
    """Arquivos do portal cliente servidos a partir de legacy/."""
    if is_legacy_dashboard_static_path(norm):
        return True
    if norm in ("client_pt.html", "client_proof.html", "styles.css"):
        return True
    return norm.startswith(("js/", "lib/"))


def is_spa_frontend(frontend_dir: Path) -> bool:
    """Detecta build Vite/React (pasta assets/ ou div#root no index)."""
    index = frontend_dir / "index.html"
    if not index.is_file():
        return False
    if (frontend_dir / "assets").is_dir():
        return True
    text = index.read_text(encoding="utf-8", errors="ignore")
    return 'id="root"' in text or "id='root'" in text


_BLOCKED_PATH_SEGMENTS = frozenset({
    "venv",
    "config",
    "data",
    "legacy_or_unused",
})

_BLOCKED_PATH_PREFIXES = (
    "app/backend",
    "app/services",
)


def is_blocked_static_path(path: str) -> bool:
    """Bloqueia diretórios sensíveis, sem casar o nome do arquivo.

    Um chunk Vite como ``useDashboardSetorData-*.js`` contém ``data`` no nome
    e precisa ser servido. Só o segmento de pasta ``data/`` (ou ``config/``)
    continua bloqueado.
    """
    norm = (path or "").replace("\\", "/").lstrip("/").lower()
    if not norm:
        return False
    segments = [part for part in norm.split("/") if part]
    if any(part in _BLOCKED_PATH_SEGMENTS for part in segments):
        return True
    return any(
        norm == prefix or norm.startswith(f"{prefix}/")
        for prefix in _BLOCKED_PATH_PREFIXES
    )


class SafeStaticFiles(StaticFiles):
    async def __call__(self, scope, receive, send):
        # Mount "/" recebe scopes WebSocket quando a rota exata não casa (ex.: /api/ws/).
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                from starlette.websockets import WebSocket

                ws = WebSocket(scope, receive, send)
                await ws.close(code=1000)
            return
        await super().__call__(scope, receive, send)

    async def get_response(self, path: str, scope):
        norm = path.replace("\\", "/").lstrip("/").lower()
        if is_blocked_static_path(norm):
            raise HTTPException(status_code=404, detail="Not found")
        if Path(norm).suffix.lower() in _BLOCKED_STATIC_SUFFIXES:
            raise HTTPException(status_code=404, detail="Not found")
        response = await super().get_response(path, scope)
        apply_sw_cache_headers(norm, response)
        apply_hashed_asset_cache_headers(norm, response)
        return response


class SpaStaticFiles(SafeStaticFiles):
    """Arquivos estáticos com fallback para index.html (rotas do React Router)."""

    def __init__(
        self,
        *args,
        legacy_directory: str | None = None,
        archive_directory: str | None = None,
        **kwargs,
    ):
        self._legacy_directory = Path(legacy_directory) if legacy_directory else None
        self._legacy_static: SafeStaticFiles | None = None
        self._archive_directory = Path(archive_directory) if archive_directory else None
        self._archive_static: SafeStaticFiles | None = None
        super().__init__(*args, **kwargs)

    def _archive_files(self) -> SafeStaticFiles | None:
        if not self._archive_directory or not self._archive_directory.is_dir():
            return None
        if self._archive_static is None:
            self._archive_static = SafeStaticFiles(directory=str(self._archive_directory))
        return self._archive_static

    async def _try_archive(self, norm: str, scope):
        """Chunk de release anterior (assets/...) que não existe mais na release ativa."""
        try:
            if not norm.lower().startswith("assets/"):
                return None
            archive = self._archive_files()
            if not archive:
                return None
            response = await archive.get_response(norm, scope)
            if getattr(response, "status_code", 200) != 200:
                return None
            return response
        except Exception:
            return None

    def _legacy_files(self) -> SafeStaticFiles | None:
        if not self._legacy_directory or not self._legacy_directory.is_dir():
            return None
        if self._legacy_static is None:
            self._legacy_static = SafeStaticFiles(
                directory=str(self._legacy_directory),
                html=True,
            )
        return self._legacy_static

    def _finalize_static_response(self, norm: str, response):
        apply_sw_cache_headers(norm, response)
        apply_hashed_asset_cache_headers(norm, response)
        return response

    async def _try_legacy(self, norm: str, scope):
        if not norm or not is_portal_static_path(norm):
            return None
        legacy = self._legacy_files()
        if not legacy:
            return None
        try:
            return await legacy.get_response(norm, scope)
        except HTTPException as exc:
            if exc.status_code == 404:
                return None
            raise

    async def get_response(self, path: str, scope):
        lookup = strip_spa_base_prefix(path)
        norm = lookup.replace("\\", "/").lstrip("/")
        legacy_resp = await self._try_legacy(norm, scope)
        if legacy_resp is not None:
            return self._finalize_static_response(norm, legacy_resp)

        try:
            response = await super().get_response(lookup or "index.html", scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            legacy_resp = await self._try_legacy(norm, scope)
            if legacy_resp is not None:
                return self._finalize_static_response(norm, legacy_resp)
            archived = await self._try_archive(norm, scope)
            if archived is not None:
                return self._finalize_static_response(norm, archived)
            if norm and "." in Path(norm).name:
                raise
            return await super().get_response("index.html", scope)

        if getattr(response, "status_code", None) == 404:
            legacy_resp = await self._try_legacy(norm, scope)
            if legacy_resp is not None:
                return self._finalize_static_response(norm, legacy_resp)
            archived = await self._try_archive(norm, scope)
            if archived is not None:
                return self._finalize_static_response(norm, archived)
            if norm and "." in Path(norm).name:
                return response
            return await super().get_response("index.html", scope)
        return self._finalize_static_response(norm, response)
