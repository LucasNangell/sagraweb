"""Permissões exclusivas da página de configurações e de suas abas."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request
    from security.session_auth import SessionData

PAGE_PERMISSION = "sb_admin_configuracoes"
CONFIG_TABS = (
    "analise", "email", "gerencia", "cotas_graf", "papelaria", "variaveis",
    "redes_sociais", "credenciais_depol", "caixas", "sistema", "custos",
    "orcamento", "paineis_setor", "sincronizacao", "desenvolvimento",
)
CONFIG_PERMISSION_KEYS = (PAGE_PERMISSION, *(f"cfg_{tab}" for tab in CONFIG_TABS))


def normalize_path(path: str) -> str:
    path = path.rstrip("/")
    return path[len("/sagra"):] if path.startswith("/sagra/") else path


def configuration_api_tabs(path: str, method: str = "GET") -> tuple[str, ...]:
    """Abas que podem executar a operação; tupla vazia mantém a ACL da rota."""
    path = normalize_path(path)
    prefixes = (
        ("/api/admin/system/pre-analise-checks", "analise"),
        ("/api/admin/system/email-", "email"),
        ("/api/admin/system/gerencia-settings", "gerencia"),
        ("/api/admin/system/cotas-graf", "cotas_graf"),
        ("/api/admin/system/papelaria-", "papelaria"),
        ("/api/admin/system/prova-web/box-models", "caixas"),
        ("/api/admin/system/dev-features", "desenvolvimento"),
        ("/api/admin/system/catalog", "sistema"),
        ("/api/admin/system/maquinas", "sistema"),
        ("/api/admin/system/solicitantes", "sistema"),
        ("/api/admin/system/support-settings", "sistema"),
        ("/api/admin/system/custos", "custos"),
        ("/api/admin/system/orcamento", "orcamento"),
        ("/api/admin/system/sync", "sincronizacao"),
        ("/api/admin/setor-painel-defaults", "paineis_setor"),
        ("/api/credenciais-depol/admin/", "credenciais_depol"),
    )
    for prefix, tab in prefixes:
        if path.startswith(prefix):
            # O editor de modelos consulta produtos e etapas do catálogo.
            if method == "GET" and path.startswith("/api/admin/system/catalog/produto"):
                return (tab, "papelaria")
            return (tab,)
    if path.startswith("/api/email/config") and method != "GET":
        return ("email",)
    if path.startswith("/api/papelaria/admin/variaveis"):
        return ("variaveis", "papelaria") if method == "GET" else ("variaveis",)
    if path.startswith("/api/papelaria/admin/redes"):
        return ("redes_sociais", "papelaria") if method == "GET" else ("redes_sociais",)
    if path.startswith("/api/papelaria/admin/") or path == "/api/papelaria/modelos/importar-planilha":
        return ("papelaria",)
    return ()


def has_configuration_access(perms: dict | None, *tabs: str) -> bool:
    return bool(
        perms and perms.get(PAGE_PERMISSION)
        and (not tabs or any(perms.get(f"cfg_{tab}") for tab in tabs))
    )


def require_configuration_access(request: Request, session: SessionData, *tabs: str) -> SessionData:
    from fastapi import HTTPException
    from security.api_auth import is_master_client
    from security.user_permissions import resolve_effective_permissions
    from routers.ip_admin_routes import get_client_permissions

    if is_master_client(request):
        return session
    perms = resolve_effective_permissions(
        request, session, path="/admin/configuracoes", method="GET",
        get_client_permissions=get_client_permissions,
    )
    if not has_configuration_access(perms, *tabs):
        raise HTTPException(403, "Sem permissão para esta seção de configurações.")
    return session
