"""
Permissões RBAC por ponto para os usuários do SAGRA.
"""
from __future__ import annotations

import logging
from typing import Any, Optional, TYPE_CHECKING

from database import db
from configuracoes_permissions import CONFIG_PERMISSION_KEYS
from painel_permissions import (
    LEGACY_DASHBOARD_SETOR_KEY,
    PAINEL_SETORES_KEY,
    enrich_permissions,
    parse_painel_setores_raw,
    serialize_painel_setores,
)

if TYPE_CHECKING:
    from starlette.requests import Request

    from security.session_auth import SessionData

logger = logging.getLogger(__name__)

_PERMISSION_BOOL_KEYS = (
    "ctx_nova_os",
    "ctx_duplicar_os",
    "ctx_editar_os",
    "ctx_vincular_os",
    "ctx_abrir_pasta",
    "ctx_mover_pastas",
    "ctx_imprimir_ficha",
    "ctx_imprimir_separador",
    "ctx_imprimir_guia",
    "ctx_imprimir_checklist",
    "ctx_imprimir_boneca_ficha",
    "ctx_imprimir_boneca_rs",
    "ctx_excluir_os",
    "ctx_detalhes_os",
    "ctx_prova_web",
    "ctx_comparar_versoes",
    "ctx_orcamento",
    "sb_inicio",
    "sb_gerencia",
    "sb_email",
    "sb_analise",
    "sb_papelaria",
    "sb_usuario",
    "sb_configuracoes",
    "sb_relatorio",
    "sb_dashboard_setor",
    "sb_dashboard_global",
    "sb_admin_ips",
    "sb_pcp",
    "sb_usuarios",
    "sb_active_computers",
    "sb_gravacao",
    "sb_cotas_graf",
    "sb_gravacao_externa",
    "sb_gravacao_pendente",
    "sb_gravacao_externa_operador",
    "sb_gravacao_pendente_excluir",
    "sb_gravacao_externa_entrega",
    "sb_gravacao_externa_lancar",
    "sb_estoque",
    "sb_estoque_gerente",
    "sb_lombada",
    "sb_dashboard_tablet",
    "sb_credenciais_depol",
    "sb_manipular_imagem",
    "sb_manutencao_gerencia",
    "sb_manutencao_operador",
    *CONFIG_PERMISSION_KEYS,
    "sb_reiniciar_sistema",
)


def _row_to_permissions(row: dict[str, Any], ponto: int) -> dict:
    perms: dict[str, Any] = {"ip": f"user:{ponto}"}
    for key in _PERMISSION_BOOL_KEYS:
        perms[key] = bool(row.get(key, 0))
    perms[PAINEL_SETORES_KEY] = parse_painel_setores_raw(row.get(PAINEL_SETORES_KEY))
    return enrich_permissions(perms)


def is_user_permissions_customized(row: dict[str, Any]) -> bool:
    """True quando há pelo menos uma flag/setor liberado (não só INSERT vazio ou timestamp)."""
    for key in _PERMISSION_BOOL_KEYS:
        if bool(row.get(key, 0)):
            return True
    if parse_painel_setores_raw(row.get(PAINEL_SETORES_KEY)):
        return True
    if bool(row.get(LEGACY_DASHBOARD_SETOR_KEY, 0)):
        return True
    return False


def has_any_user_permission(permissions: dict[str, Any]) -> bool:
    return any(permissions.get(key) for key in _PERMISSION_BOOL_KEYS) or bool(
        permissions.get(PAINEL_SETORES_KEY)
    )


def get_user_permissions_row(ponto: int) -> Optional[dict[str, Any]]:
    rows = db.execute_query(
        "SELECT * FROM user_permissions WHERE Ponto = %s",
        (ponto,),
    )
    return rows[0] if rows else None


def get_user_permissions_raw(ponto: int) -> Optional[dict[str, Any]]:
    """Permissões cadastradas em user_permissions (admin / overlay), sem exigir e-mail."""
    row = get_user_permissions_row(ponto)
    if row is None:
        return None
    return _row_to_permissions(row, ponto)


def get_user_permissions(ponto: int) -> Optional[dict]:
    """Permissões do usuário com login internet; None se inativo ou e-mail não verificado."""
    rows = db.execute_query(
        """
        SELECT u.Ponto, u.AuthAtivo, u.EmailVerified, up.*
        FROM tabUsuarios u
        LEFT JOIN user_permissions up ON up.Ponto = u.Ponto
        WHERE u.Ponto = %s
        """,
        (ponto,),
    )
    if not rows:
        return None
    row = rows[0]
    if not row.get("AuthAtivo", 1):
        return None
    if not row.get("EmailVerified"):
        return None
    up_row = get_user_permissions_row(ponto)
    if up_row is None:
        return None
    return _row_to_permissions(up_row, ponto)


def staff_account_is_active(ponto: int, *, require_verified_email: bool = False) -> bool:
    rows = db.execute_query(
        "SELECT AuthAtivo, EmailVerified FROM tabUsuarios WHERE Ponto = %s",
        (ponto,),
    )
    return bool(
        rows
        and rows[0].get("AuthAtivo")
        and (not require_verified_email or rows[0].get("EmailVerified"))
    )


def resolve_effective_permissions_core(
    ponto: int,
    session_ip: str,
    *,
    via_internet: bool,
    trace: Optional[dict[str, Any]] = None,
) -> Optional[dict]:
    """Aplica a ACL do usuário para sessões staff e para a prévia administrativa."""
    from security.remote_master import is_remote_master_ponto

    if not staff_account_is_active(ponto, require_verified_email=via_internet):
        if trace is not None:
            trace["mode"] = "conta_inativa"
        return None

    if via_internet and is_remote_master_ponto(ponto):
        from routers.ip_admin_routes import _full_access_permissions

        if trace is not None:
            trace["mode"] = "master_remoto"
        return _full_access_permissions(session_ip)

    row = get_user_permissions_row(ponto)
    permissions = _row_to_permissions(row or {}, ponto)
    permissions["ip"] = session_ip
    if trace is not None:
        has_permissions = bool(row and is_user_permissions_customized(row))
        if via_internet:
            trace["mode"] = "internet_usuario" if has_permissions else "internet_sem_permissoes"
        else:
            trace["mode"] = "local_usuario" if has_permissions else "local_sem_permissoes"
    return permissions


def resolve_effective_permissions(
    request: "Request",
    session: "SessionData",
) -> Optional[dict]:
    from security.public_access import is_password_session

    current = getattr(request.state, "sagra_permissions", None)
    if isinstance(current, dict) and getattr(request.state, "sagra_session", None) == session:
        return current.copy()
    return resolve_effective_permissions_core(
        session.ponto,
        session.ip,
        via_internet=is_password_session(session),
    )


def upsert_user_permissions(ponto: int, data: dict[str, Any]) -> None:
    """Cria ou atualiza permissões do usuário (bool + painel_setores JSON)."""
    bool_data = {
        k: bool(v)
        for k, v in data.items()
        if k in _PERMISSION_BOOL_KEYS and v is not None
    }
    painel_setores = data.get(PAINEL_SETORES_KEY)
    has_painel_json = painel_setores is not None

    cols = list(bool_data.keys())
    if not cols and not has_painel_json:
        db.execute_query(
            "INSERT IGNORE INTO user_permissions (Ponto) VALUES (%s)",
            (ponto,),
        )
        return

    if not cols:
        db.execute_query(
            "INSERT IGNORE INTO user_permissions (Ponto) VALUES (%s)",
            (ponto,),
        )

    if cols:
        placeholders = ", ".join(f"{c}=%s" for c in cols)
        values = [1 if bool_data[c] else 0 for c in cols]
        db.execute_query(
            f"""
            INSERT INTO user_permissions (Ponto, {", ".join(cols)})
            VALUES (%s, {", ".join("%s" for _ in cols)})
            ON DUPLICATE KEY UPDATE {placeholders}
            """,
            tuple([ponto, *values, *values]),
        )

    if has_painel_json:
        setores_list = (
            painel_setores
            if isinstance(painel_setores, list)
            else parse_painel_setores_raw(painel_setores)
        )
        legacy = bool(data.get(LEGACY_DASHBOARD_SETOR_KEY, bool(setores_list)))
        db.execute_query(
            f"""
            INSERT INTO user_permissions (Ponto, {PAINEL_SETORES_KEY}, {LEGACY_DASHBOARD_SETOR_KEY})
            VALUES (%s, %s, %s)
            ON DUPLICATE KEY UPDATE
                {PAINEL_SETORES_KEY} = VALUES({PAINEL_SETORES_KEY}),
                {LEGACY_DASHBOARD_SETOR_KEY} = VALUES({LEGACY_DASHBOARD_SETOR_KEY})
            """,
            (ponto, serialize_painel_setores(setores_list), 1 if legacy else 0),
        )
