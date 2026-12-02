"""Chave de terminal de painel (TV sem login).

O terminal recebe uma chave aleatória emitida pelo servidor (cookie httpOnly) e
vinculada a uma linha de ``ip_permissions``. A chave é emitida:

- automaticamente, quando o IP já está cadastrado com acesso a painel e a flag
  ``PAINEL_TERMINAL_AUTO_EMISSAO`` está ligada;
- por aprovação do admin, nos demais casos: o terminal mostra um código curto e
  só quem fez o pedido (cookie do pedido) recebe a chave depois da aprovação.

Quando o IP do terminal muda e a chave é válida, a linha de ``ip_permissions``
passa para o IP novo (com regras contra conflito, rede externa, excesso de
trocas e clonagem da chave). No banco fica só o hash SHA-256 de cada segredo.
"""
from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Optional, Protocol

logger = logging.getLogger(__name__)

KEY_COOKIE_NAME = "sagra_painel_terminal"
PEDIDO_COOKIE_NAME = "sagra_painel_terminal_pedido"
KEY_COOKIE_MAX_AGE = 400 * 24 * 3600
PEDIDO_COOKIE_MAX_AGE = 24 * 3600

KEY_IDLE_DAYS = 90
PEDIDO_TTL = timedelta(hours=24)
ROTATION_GRACE = timedelta(seconds=120)
MAX_KEYS_PER_IP_ROW = 2
MAX_MIGRATIONS_24H = 3
MAX_PENDING_PER_IP = 3
MAX_PENDING_TOTAL = 200

AUTO_EMISSAO_ENV = "PAINEL_TERMINAL_AUTO_EMISSAO"
REDES_INTERNAS_ENV = "PAINEL_TERMINAL_REDES_INTERNAS"
DEFAULT_REDES_INTERNAS = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"

# Sem caracteres ambíguos (0/O, 1/I/L).
_CODIGO_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

STATUS_ATIVA = "ativa"
STATUS_PENDENTE = "pendente"
STATUS_NEGADA = "negada"
STATUS_REVOGADA = "revogada"


class TerminalRepo(Protocol):
    def find_key_by_hash(self, key_hash: str) -> Optional[dict]: ...
    def find_key_by_prev_hash(self, key_hash: str) -> Optional[dict]: ...
    def insert_key(self, **values: Any) -> int: ...
    def touch_key(self, key_id: int, ip: str, now: datetime) -> None: ...
    def rotate_key(self, key_id: int, new_hash: str, old_hash: str, ip: str, now: datetime) -> None: ...
    def revoke_key(self, key_id: int, motivo: str, now: datetime) -> None: ...
    def count_active_keys_for_row(self, ip_permission_id: int) -> int: ...
    def count_events(self, key_id: int, tipo: str, since: datetime) -> int: ...
    def add_event(self, **values: Any) -> None: ...
    def get_ip_row(self, row_id: int) -> Optional[dict]: ...
    def find_ip_row_exact(self, ip: str) -> Optional[dict]: ...
    def update_ip_row_ip(self, row_id: int, new_ip: str) -> None: ...
    def create_painel_ip_row(self, ip: str, descricao: str, liberar_tablet: bool) -> int: ...
    def find_pedido_by_hash(self, pedido_hash: str) -> Optional[dict]: ...
    def get_pedido(self, pedido_id: int) -> Optional[dict]: ...
    def insert_pedido(self, **values: Any) -> int: ...
    def count_pending_for_ip(self, ip: str, now: datetime) -> int: ...
    def count_pending_total(self, now: datetime) -> int: ...
    def update_pedido(self, pedido_id: int, **values: Any) -> None: ...
    def list_pending(self, now: datetime) -> list[dict]: ...
    def list_active_keys(self) -> list[dict]: ...
    def list_recent_events(self, limit: int) -> list[dict]: ...


@dataclass
class TerminalResult:
    status: str
    set_key: Optional[str] = None
    set_pedido: Optional[str] = None
    clear_key: bool = False
    clear_pedido: bool = False
    codigo: Optional[str] = None
    motivo: str = ""
    aviso: str = ""
    ip_migrado: Optional[tuple[str, str]] = None
    key_id: Optional[int] = None
    invalidate_ips: list[str] = field(default_factory=list)
    # Terminal pode lançar andamento: chave ativa, IP igual ao cadastro e
    # permissão sb_dashboard_tablet no cadastro do IP.
    pode_lancar: bool = False

    def to_public(self) -> dict:
        body: dict[str, Any] = {"status": self.status}
        if self.status == STATUS_ATIVA:
            body["podeLancar"] = bool(self.pode_lancar)
        if self.codigo:
            body["codigo"] = self.codigo
        if self.motivo:
            body["motivo"] = self.motivo
        if self.aviso:
            body["aviso"] = self.aviso
        if self.ip_migrado:
            body["ipMigrado"] = {"de": self.ip_migrado[0], "para": self.ip_migrado[1]}
        return body


# ---------------------------------------------------------------------------
# Utilidades puras
# ---------------------------------------------------------------------------

def _truthy(value: str) -> bool:
    return value.strip().lower() in ("1", "true", "yes", "on", "sim")


def auto_emissao_enabled() -> bool:
    return _truthy(os.getenv(AUTO_EMISSAO_ENV, "false"))


def internal_networks() -> list[ipaddress._BaseNetwork]:
    raw = os.getenv(REDES_INTERNAS_ENV, "").strip() or DEFAULT_REDES_INTERNAS
    nets: list[ipaddress._BaseNetwork] = []
    for part in raw.split(","):
        text = part.strip()
        if not text:
            continue
        try:
            nets.append(ipaddress.ip_network(text, strict=False))
        except ValueError:
            logger.warning("Rede interna inválida em %s: %s", REDES_INTERNAS_ENV, text)
    return nets


def is_internal_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return False
    return any(addr in net for net in internal_networks())


def hash_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def new_codigo() -> str:
    chars = "".join(secrets.choice(_CODIGO_ALPHABET) for _ in range(6))
    return f"{chars[:3]}-{chars[3:]}"


def normalize_codigo(value: Any) -> str:
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def clip(value: Any, size: int) -> str:
    return str(value or "").strip()[:size]


def is_wildcard_ip_pattern(ip_pattern: str) -> bool:
    return "%" in (ip_pattern or "") or "*" in (ip_pattern or "")


def ip_matches_row(ip: str, registered_ip: str) -> bool:
    """IP igual ao cadastro, ou dentro do padrão (``%``/``*``) do cadastro."""
    registered_ip = str(registered_ip or "")
    if not is_wildcard_ip_pattern(registered_ip):
        return registered_ip == ip
    import re

    parts = re.split(r"[%*]", registered_ip)
    pattern = ".*".join(re.escape(part) for part in parts)
    return bool(re.fullmatch(pattern, ip or ""))


def row_pode_lancar(row: Optional[dict], ip: str) -> bool:
    if not row or not bool(row.get("ativo", 1)):
        return False
    return bool(row.get("sb_dashboard_tablet")) and ip_matches_row(ip, str(row.get("ip") or ""))


def ip_row_has_painel_access(row: dict) -> bool:
    from painel_permissions import enrich_permissions, parse_painel_setores_raw
    from security.painel_access import has_any_painel_access

    perms = enrich_permissions(
        {
            "sb_dashboard_setor": bool(row.get("sb_dashboard_setor")),
            "sb_dashboard_global": bool(row.get("sb_dashboard_global")),
            "sb_dashboard_tablet": bool(row.get("sb_dashboard_tablet")),
            "painel_setores": parse_painel_setores_raw(row.get("painel_setores")),
        }
    )
    return has_any_painel_access(perms)


def _key_is_idle(row: dict, now: datetime) -> bool:
    last = row.get("UltimoUsoEm")
    if not isinstance(last, datetime):
        return False
    return last < now - timedelta(days=KEY_IDLE_DAYS)


def _pedido_expired(row: dict, now: datetime) -> bool:
    exp = row.get("ExpiraEm")
    return isinstance(exp, datetime) and exp < now


# ---------------------------------------------------------------------------
# Fluxo do terminal
# ---------------------------------------------------------------------------

def ensure_terminal(
    *,
    client_id: str,
    ip: str,
    user_agent: str,
    key_secret: Optional[str],
    pedido_secret: Optional[str],
    repo: Optional[TerminalRepo] = None,
    now: Optional[datetime] = None,
    auto_emissao: Optional[bool] = None,
) -> TerminalResult:
    """Valida/renova a chave do terminal, entrega chave aprovada ou abre pedido."""
    repo = repo or MySqlTerminalRepo()
    now = now or datetime.now()
    auto = auto_emissao_enabled() if auto_emissao is None else auto_emissao
    user_agent = clip(user_agent, 255)

    clear_key = False
    if key_secret:
        result = _check_existing_key(
            key_secret=key_secret, ip=ip, repo=repo, now=now
        )
        if result is not None:
            return result
        clear_key = True

    result = _check_pedido(
        pedido_secret=pedido_secret, client_id=client_id, ip=ip,
        user_agent=user_agent, repo=repo, now=now,
    )
    if result is not None:
        result.clear_key = result.clear_key or (clear_key and not result.set_key)
        return result
    clear_pedido = bool(pedido_secret)

    if auto:
        result = _try_auto_emissao(
            client_id=client_id, ip=ip, user_agent=user_agent, repo=repo, now=now
        )
        if result is not None:
            result.clear_pedido = clear_pedido
            return result

    result = _open_pedido(
        client_id=client_id, ip=ip, user_agent=user_agent, repo=repo, now=now
    )
    result.clear_key = clear_key
    if not result.set_pedido:
        result.clear_pedido = clear_pedido
    return result


def _check_existing_key(
    *, key_secret: str, ip: str, repo: TerminalRepo, now: datetime
) -> Optional[TerminalResult]:
    """Retorna resultado final, ou None quando a chave não serve (seguir fluxo)."""
    key_hash = hash_secret(key_secret)
    row = repo.find_key_by_hash(key_hash)
    if row is None:
        prev = repo.find_key_by_prev_hash(key_hash)
        if prev is not None and prev.get("Status") == STATUS_ATIVA:
            rotated_at = prev.get("RotatedAt")
            same_ip = str(prev.get("IpAtual") or "") == ip
            in_grace = isinstance(rotated_at, datetime) and now - rotated_at <= ROTATION_GRACE
            if same_ip and in_grace:
                # Corrida entre duas requisições da mesma aba durante a troca:
                # a primeira resposta já gravou a chave nova no navegador.
                prev_row = repo.get_ip_row(int(prev["IpPermissionId"]))
                return TerminalResult(
                    status=STATUS_ATIVA, key_id=int(prev["Id"]),
                    pode_lancar=row_pode_lancar(prev_row, ip),
                )
            repo.revoke_key(int(prev["Id"]), "clone_detectado", now)
            repo.add_event(
                chave_id=int(prev["Id"]), tipo="clone_detectado",
                ip_anterior=str(prev.get("IpAtual") or ""), ip_novo=ip,
                detalhe="Chave antiga reapresentada após a troca.",
            )
            return TerminalResult(
                status=STATUS_REVOGADA, motivo="clone_detectado", clear_key=True,
            )
        return None

    key_id = int(row["Id"])
    if row.get("Status") != STATUS_ATIVA:
        return None
    if _key_is_idle(row, now):
        repo.revoke_key(key_id, "expirada", now)
        repo.add_event(chave_id=key_id, tipo="expirada", ip_novo=ip)
        return None

    ip_row = repo.get_ip_row(int(row["IpPermissionId"]))
    if ip_row is None or not bool(ip_row.get("ativo", 1)):
        repo.revoke_key(key_id, "cadastro_ip_removido", now)
        repo.add_event(chave_id=key_id, tipo="cadastro_ip_removido", ip_novo=ip)
        return None

    registered_ip = str(ip_row.get("ip") or "")
    if ip_matches_row(ip, registered_ip):
        repo.touch_key(key_id, ip, now)
        return TerminalResult(
            status=STATUS_ATIVA, key_id=key_id, pode_lancar=row_pode_lancar(ip_row, ip),
        )

    return _handle_ip_change(
        row=row, ip_row=ip_row, registered_ip=registered_ip, ip=ip,
        key_hash=key_hash, repo=repo, now=now,
    )


def _handle_ip_change(
    *, row: dict, ip_row: dict, registered_ip: str, ip: str,
    key_hash: str, repo: TerminalRepo, now: datetime,
) -> TerminalResult:
    key_id = int(row["Id"])

    def keep(aviso: str, tipo: str, detalhe: str = "") -> TerminalResult:
        repo.add_event(
            chave_id=key_id, tipo=tipo, ip_anterior=registered_ip, ip_novo=ip,
            detalhe=detalhe,
        )
        repo.touch_key(key_id, ip, now)
        return TerminalResult(status=STATUS_ATIVA, key_id=key_id, aviso=aviso)

    if is_wildcard_ip_pattern(registered_ip):
        return keep("ip_padrao_nao_migra", "ip_fora_do_padrao",
                    "Cadastro por faixa de IP não é migrado automaticamente.")
    if not is_internal_ip(ip):
        return keep("ip_externo", "ip_externo",
                    "IP fora da rede interna; cadastro mantido.")
    recent = repo.count_events(key_id, "ip_migrado", now - timedelta(hours=24))
    if recent >= MAX_MIGRATIONS_24H:
        return keep("limite_migracoes", "migracao_bloqueada",
                    "Limite de trocas de IP em 24h atingido; revisar no admin.")
    other = repo.find_ip_row_exact(ip)
    if other is not None and int(other["id"]) != int(ip_row["id"]):
        return keep("conflito_ip", "conflito_ip",
                    f"IP já pertence ao cadastro #{other['id']}; nada sobrescrito.")

    repo.update_ip_row_ip(int(ip_row["id"]), ip)
    secret = new_secret()
    repo.rotate_key(key_id, hash_secret(secret), key_hash, ip, now)
    repo.add_event(chave_id=key_id, tipo="ip_migrado", ip_anterior=registered_ip, ip_novo=ip)
    logger.info("Terminal de painel #%s: IP %s -> %s", key_id, registered_ip, ip)
    migrated_row = dict(ip_row, ip=ip)
    return TerminalResult(
        status=STATUS_ATIVA, key_id=key_id, set_key=secret,
        ip_migrado=(registered_ip, ip), invalidate_ips=[registered_ip, ip],
        pode_lancar=row_pode_lancar(migrated_row, ip),
    )


def _check_pedido(
    *, pedido_secret: Optional[str], client_id: str, ip: str,
    user_agent: str, repo: TerminalRepo, now: datetime,
) -> Optional[TerminalResult]:
    if not pedido_secret:
        return None
    pedido = repo.find_pedido_by_hash(hash_secret(pedido_secret))
    if pedido is None:
        return None
    pedido_id = int(pedido["Id"])
    status = str(pedido.get("Status") or "")

    if status == "aprovado" and pedido.get("IpPermissionId"):
        secret = new_secret()
        key_id = repo.insert_key(
            client_id=client_id or str(pedido.get("ClientId") or ""),
            key_hash=hash_secret(secret),
            ip_permission_id=int(pedido["IpPermissionId"]),
            ip=ip, user_agent=user_agent, origem="aprovacao",
            aprovado_por=str(pedido.get("AprovadoPor") or ""), now=now,
        )
        repo.update_pedido(pedido_id, status="entregue", chave_id=key_id)
        repo.add_event(
            chave_id=key_id, pedido_id=pedido_id, tipo="chave_emitida",
            ip_novo=ip, detalhe="Aprovação do admin.",
            por=str(pedido.get("AprovadoPor") or ""),
        )
        approved_row = repo.get_ip_row(int(pedido["IpPermissionId"]))
        return TerminalResult(
            status=STATUS_ATIVA, key_id=key_id, set_key=secret, clear_pedido=True,
            invalidate_ips=[ip], pode_lancar=row_pode_lancar(approved_row, ip),
        )
    if status == STATUS_PENDENTE and not _pedido_expired(pedido, now):
        return TerminalResult(status=STATUS_PENDENTE, codigo=str(pedido.get("Codigo") or ""))
    if status == STATUS_PENDENTE:
        repo.update_pedido(pedido_id, status="expirado")
        return None
    if status == "rejeitado":
        return TerminalResult(status=STATUS_NEGADA, motivo="rejeitado", clear_pedido=True)
    return None


def _try_auto_emissao(
    *, client_id: str, ip: str, user_agent: str, repo: TerminalRepo, now: datetime
) -> Optional[TerminalResult]:
    ip_row = repo.find_ip_row_exact(ip)
    if ip_row is None or not bool(ip_row.get("ativo", 1)):
        return None
    if not ip_row_has_painel_access(ip_row):
        return None
    row_id = int(ip_row["id"])
    if repo.count_active_keys_for_row(row_id) >= MAX_KEYS_PER_IP_ROW:
        return None
    secret = new_secret()
    key_id = repo.insert_key(
        client_id=client_id, key_hash=hash_secret(secret), ip_permission_id=row_id,
        ip=ip, user_agent=user_agent, origem="auto_ip", aprovado_por="", now=now,
    )
    repo.add_event(chave_id=key_id, tipo="chave_emitida", ip_novo=ip,
                   detalhe="Emissão automática pelo IP cadastrado.")
    return TerminalResult(
        status=STATUS_ATIVA, key_id=key_id, set_key=secret,
        pode_lancar=row_pode_lancar(ip_row, ip),
    )


def _open_pedido(
    *, client_id: str, ip: str, user_agent: str, repo: TerminalRepo, now: datetime
) -> TerminalResult:
    if not client_id:
        return TerminalResult(status=STATUS_NEGADA, motivo="client_id_invalido")
    if repo.count_pending_for_ip(ip, now) >= MAX_PENDING_PER_IP:
        return TerminalResult(status=STATUS_NEGADA, motivo="limite_pedidos")
    if repo.count_pending_total(now) >= MAX_PENDING_TOTAL:
        return TerminalResult(status=STATUS_NEGADA, motivo="limite_pedidos")
    secret = new_secret()
    codigo = new_codigo()
    pedido_id = repo.insert_pedido(
        client_id=client_id, pedido_hash=hash_secret(secret), codigo=codigo,
        ip=ip, user_agent=user_agent, expira_em=now + PEDIDO_TTL, now=now,
    )
    repo.add_event(pedido_id=pedido_id, tipo="pedido_aberto", ip_novo=ip)
    return TerminalResult(status=STATUS_PENDENTE, set_pedido=secret, codigo=codigo)


# ---------------------------------------------------------------------------
# Lançamento de andamento pelo terminal
# ---------------------------------------------------------------------------

class TerminalAccessError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


@dataclass
class TerminalLaunchContext:
    key_id: int
    ip_permission_id: int
    ip: str
    client_id: str


def resolve_terminal_for_launch(
    *,
    key_secret: Optional[str],
    ip: str,
    repo: Optional[TerminalRepo] = None,
    now: Optional[datetime] = None,
    require_tablet: bool = True,
) -> TerminalLaunchContext:
    """Terminal apto a identificar operador e lançar andamento, ou erro 403.

    Não migra IP nem emite chave (isso é só em ``POST /painel-terminal/chave``):
    exige chave ativa, IP igual ao cadastro e ``sb_dashboard_tablet`` no cadastro.
    """
    repo = repo or MySqlTerminalRepo()
    now = now or datetime.now()
    if not key_secret:
        raise TerminalAccessError(403, "Terminal sem chave. Recarregue o painel.")
    row = repo.find_key_by_hash(hash_secret(key_secret))
    if row is None or row.get("Status") != STATUS_ATIVA or _key_is_idle(row, now):
        raise TerminalAccessError(403, "Chave do terminal inválida ou revogada. Recarregue o painel.")
    ip_row = repo.get_ip_row(int(row["IpPermissionId"]))
    if ip_row is None or not bool(ip_row.get("ativo", 1)):
        raise TerminalAccessError(403, "Cadastro do terminal removido ou inativo.")
    if not ip_matches_row(ip, str(ip_row.get("ip") or "")):
        raise TerminalAccessError(403, "IP do terminal diferente do cadastro. Recarregue o painel.")
    if require_tablet and not bool(ip_row.get("sb_dashboard_tablet")):
        raise TerminalAccessError(403, "Lançamento de andamento não liberado para este terminal.")
    repo.touch_key(int(row["Id"]), ip, now)
    return TerminalLaunchContext(
        key_id=int(row["Id"]),
        ip_permission_id=int(ip_row["id"]),
        ip=ip,
        client_id=str(row.get("ClientId") or ""),
    )


def log_terminal_event(key_id: int, tipo: str, detalhe: str = "", *, ip: str = "",
                       por: str = "", repo: Optional[TerminalRepo] = None) -> None:
    repo = repo or MySqlTerminalRepo()
    repo.add_event(chave_id=key_id, tipo=tipo, ip_novo=ip, detalhe=detalhe, por=por)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

class TerminalAdminError(ValueError):
    pass


def approve_pedido(
    pedido_id: int,
    *,
    codigo: str,
    admin_ponto: str,
    descricao: str = "",
    liberar_tablet: bool = False,
    repo: Optional[TerminalRepo] = None,
    now: Optional[datetime] = None,
) -> dict:
    repo = repo or MySqlTerminalRepo()
    now = now or datetime.now()
    pedido = repo.get_pedido(pedido_id)
    if pedido is None:
        raise TerminalAdminError("Pedido não encontrado.")
    if pedido.get("Status") != STATUS_PENDENTE or _pedido_expired(pedido, now):
        raise TerminalAdminError("Pedido não está mais pendente.")
    if normalize_codigo(codigo) != normalize_codigo(pedido.get("Codigo")):
        raise TerminalAdminError("Código não confere com o exibido no terminal.")

    ip = str(pedido.get("Ip") or "")
    ip_row = repo.find_ip_row_exact(ip)
    criado = False
    if ip_row is not None:
        if not bool(ip_row.get("ativo", 1)):
            raise TerminalAdminError(
                "O IP deste terminal está cadastrado mas inativo. Reative-o em Controle de Acesso."
            )
        row_id = int(ip_row["id"])
    else:
        nome = clip(descricao, 200) or f"Painel {clip(pedido.get('ClientId'), 12)}"
        row_id = repo.create_painel_ip_row(ip, nome, liberar_tablet)
        criado = True

    repo.update_pedido(
        pedido_id, status="aprovado", ip_permission_id=row_id,
        aprovado_por=clip(admin_ponto, 32),
    )
    repo.add_event(
        pedido_id=pedido_id, tipo="pedido_aprovado", ip_novo=ip,
        detalhe=("Cadastro de IP criado." if criado else f"Vinculado ao cadastro #{row_id}."),
        por=clip(admin_ponto, 32),
    )
    _invalidate_ip_cache([ip])
    return {"pedidoId": pedido_id, "ipPermissionId": row_id, "cadastroCriado": criado}


def reject_pedido(
    pedido_id: int, *, admin_ponto: str,
    repo: Optional[TerminalRepo] = None, now: Optional[datetime] = None,
) -> None:
    repo = repo or MySqlTerminalRepo()
    pedido = repo.get_pedido(pedido_id)
    if pedido is None or pedido.get("Status") != STATUS_PENDENTE:
        raise TerminalAdminError("Pedido não está pendente.")
    repo.update_pedido(pedido_id, status="rejeitado", aprovado_por=clip(admin_ponto, 32))
    repo.add_event(pedido_id=pedido_id, tipo="pedido_rejeitado", por=clip(admin_ponto, 32))


def revoke_terminal(
    key_id: int, *, admin_ponto: str,
    repo: Optional[TerminalRepo] = None, now: Optional[datetime] = None,
) -> None:
    repo = repo or MySqlTerminalRepo()
    now = now or datetime.now()
    repo.revoke_key(key_id, "revogada_admin", now)
    repo.add_event(chave_id=key_id, tipo="revogada_admin", por=clip(admin_ponto, 32))


def list_admin_overview(
    *, repo: Optional[TerminalRepo] = None, now: Optional[datetime] = None
) -> dict:
    repo = repo or MySqlTerminalRepo()
    now = now or datetime.now()
    return {
        "autoEmissao": auto_emissao_enabled(),
        "pedidos": [_public_pedido(row) for row in repo.list_pending(now)],
        "terminais": [_public_key(row) for row in repo.list_active_keys()],
        "eventos": [_public_event(row) for row in repo.list_recent_events(50)],
    }


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    return str(value) if value else None


def _public_pedido(row: dict) -> dict:
    return {
        "id": int(row["Id"]),
        "clientId": str(row.get("ClientId") or ""),
        "codigo": str(row.get("Codigo") or ""),
        "ip": str(row.get("Ip") or ""),
        "userAgent": str(row.get("UserAgent") or ""),
        "ipCadastrado": bool(row.get("IpCadastrado")),
        "criadoEm": _iso(row.get("CriadoEm")),
        "expiraEm": _iso(row.get("ExpiraEm")),
    }


def _public_key(row: dict) -> dict:
    return {
        "id": int(row["Id"]),
        "clientId": str(row.get("ClientId") or ""),
        "ip": str(row.get("IpCadastro") or row.get("IpAtual") or ""),
        "ipAtual": str(row.get("IpAtual") or ""),
        "descricao": str(row.get("Descricao") or ""),
        "origem": str(row.get("Origem") or ""),
        "aprovadoPor": str(row.get("AprovadoPor") or ""),
        "userAgent": str(row.get("UserAgent") or ""),
        "criadaEm": _iso(row.get("CriadaEm")),
        "ultimoUsoEm": _iso(row.get("UltimoUsoEm")),
    }


def _public_event(row: dict) -> dict:
    return {
        "id": int(row["Id"]),
        "chaveId": row.get("ChaveId"),
        "pedidoId": row.get("PedidoId"),
        "tipo": str(row.get("Tipo") or ""),
        "ipAnterior": str(row.get("IpAnterior") or ""),
        "ipNovo": str(row.get("IpNovo") or ""),
        "detalhe": str(row.get("Detalhe") or ""),
        "por": str(row.get("Por") or ""),
        "criadoEm": _iso(row.get("CriadoEm")),
    }


def _invalidate_ip_cache(ips: list[str]) -> None:
    """Limpa o cache de 30s de ``get_client_permissions`` para os IPs dados."""
    try:
        from routers.ip_admin_routes import get_client_permissions
    except Exception:  # pragma: no cover - import circular em testes isolados
        return
    cache = getattr(get_client_permissions, "_cache", None)
    if not isinstance(cache, dict):
        return
    for ip in ips:
        if ip:
            cache.pop(ip, None)


def apply_side_effects(result: TerminalResult) -> None:
    if result.invalidate_ips:
        _invalidate_ip_cache(result.invalidate_ips)


# ---------------------------------------------------------------------------
# Repositório MySQL
# ---------------------------------------------------------------------------

_IP_ROW_COLUMNS = (
    "id, ip, ativo, descricao, sb_dashboard_setor, sb_dashboard_global, "
    "sb_dashboard_tablet, painel_setores"
)


class MySqlTerminalRepo:
    def __init__(self, database: Any = None):
        if database is None:
            from database import db as database
        self.db = database

    # chaves
    def find_key_by_hash(self, key_hash: str) -> Optional[dict]:
        rows = self.db.execute_query(
            "SELECT * FROM tabPainelTerminalChave WHERE KeyHash = %s LIMIT 1", (key_hash,)
        )
        return rows[0] if rows else None

    def find_key_by_prev_hash(self, key_hash: str) -> Optional[dict]:
        rows = self.db.execute_query(
            "SELECT * FROM tabPainelTerminalChave WHERE PrevKeyHash = %s LIMIT 1", (key_hash,)
        )
        return rows[0] if rows else None

    def insert_key(self, **v: Any) -> int:
        with self.db.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tabPainelTerminalChave
                    (ClientId, KeyHash, IpPermissionId, IpAtual, UserAgent, Origem,
                     AprovadoPor, Status, CriadaEm, UltimoUsoEm)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'ativa', %s, %s)
                """,
                (
                    clip(v["client_id"], 64), v["key_hash"], int(v["ip_permission_id"]),
                    clip(v["ip"], 45), clip(v["user_agent"], 255), clip(v["origem"], 16),
                    clip(v.get("aprovado_por"), 32), v["now"], v["now"],
                ),
            )
            return int(cursor.lastrowid)

    def touch_key(self, key_id: int, ip: str, now: datetime) -> None:
        self.db.execute_query(
            "UPDATE tabPainelTerminalChave SET UltimoUsoEm = %s, IpAtual = %s WHERE Id = %s",
            (now, clip(ip, 45), key_id),
        )

    def rotate_key(self, key_id: int, new_hash: str, old_hash: str, ip: str, now: datetime) -> None:
        self.db.execute_query(
            """
            UPDATE tabPainelTerminalChave
            SET KeyHash = %s, PrevKeyHash = %s, RotatedAt = %s, UltimoUsoEm = %s, IpAtual = %s
            WHERE Id = %s
            """,
            (new_hash, old_hash, now, now, clip(ip, 45), key_id),
        )

    def revoke_key(self, key_id: int, motivo: str, now: datetime) -> None:
        self.db.execute_query(
            """
            UPDATE tabPainelTerminalChave
            SET Status = 'revogada', Motivo = %s, RevogadaEm = %s
            WHERE Id = %s AND Status = 'ativa'
            """,
            (clip(motivo, 64), now, key_id),
        )

    def count_active_keys_for_row(self, ip_permission_id: int) -> int:
        rows = self.db.execute_query(
            "SELECT COUNT(*) AS n FROM tabPainelTerminalChave WHERE IpPermissionId = %s AND Status = 'ativa'",
            (ip_permission_id,),
        )
        return int(rows[0]["n"]) if rows else 0

    def count_events(self, key_id: int, tipo: str, since: datetime) -> int:
        rows = self.db.execute_query(
            "SELECT COUNT(*) AS n FROM tabPainelTerminalEvento WHERE ChaveId = %s AND Tipo = %s AND CriadoEm >= %s",
            (key_id, tipo, since),
        )
        return int(rows[0]["n"]) if rows else 0

    def add_event(self, **v: Any) -> None:
        try:
            self.db.execute_query(
                """
                INSERT INTO tabPainelTerminalEvento
                    (ChaveId, PedidoId, Tipo, IpAnterior, IpNovo, Detalhe, Por)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    v.get("chave_id"), v.get("pedido_id"), clip(v.get("tipo"), 32),
                    clip(v.get("ip_anterior"), 45), clip(v.get("ip_novo"), 45),
                    clip(v.get("detalhe"), 255), clip(v.get("por"), 32),
                ),
            )
        except Exception as exc:
            logger.warning("Falha ao registrar evento de terminal de painel: %s", exc)

    # ip_permissions
    def get_ip_row(self, row_id: int) -> Optional[dict]:
        rows = self.db.execute_query(
            f"SELECT {_IP_ROW_COLUMNS} FROM ip_permissions WHERE id = %s LIMIT 1", (row_id,)
        )
        return rows[0] if rows else None

    def find_ip_row_exact(self, ip: str) -> Optional[dict]:
        rows = self.db.execute_query(
            f"SELECT {_IP_ROW_COLUMNS} FROM ip_permissions WHERE ip = %s LIMIT 1", (ip,)
        )
        return rows[0] if rows else None

    def update_ip_row_ip(self, row_id: int, new_ip: str) -> None:
        self.db.execute_query(
            "UPDATE ip_permissions SET ip = %s WHERE id = %s", (clip(new_ip, 45), row_id)
        )

    def create_painel_ip_row(self, ip: str, descricao: str, liberar_tablet: bool) -> int:
        """Cadastro mínimo: só painel setor (e tablet, se pedido); o resto desligado."""
        with self.db.cursor() as cursor:
            cursor.execute(
                """
                SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'ip_permissions'
                """
            )
            columns = [
                str(r["COLUMN_NAME"]) for r in cursor.fetchall()
                if str(r["COLUMN_NAME"]).startswith(("ctx_", "sb_"))
            ]
            values: dict[str, int] = {col: 0 for col in columns}
            if "sb_dashboard_setor" in values:
                values["sb_dashboard_setor"] = 1
            if liberar_tablet and "sb_dashboard_tablet" in values:
                values["sb_dashboard_tablet"] = 1
            names = ["ip", "descricao", "grupo", "ativo", *values.keys()]
            params: list[Any] = [clip(ip, 45), clip(descricao, 255), "Painéis", 1, *values.values()]
            placeholders = ", ".join(["%s"] * len(names))
            cursor.execute(
                f"INSERT INTO ip_permissions ({', '.join(names)}) VALUES ({placeholders})",
                params,
            )
            return int(cursor.lastrowid)

    # pedidos
    def find_pedido_by_hash(self, pedido_hash: str) -> Optional[dict]:
        rows = self.db.execute_query(
            "SELECT * FROM tabPainelTerminalPedido WHERE PedidoHash = %s LIMIT 1", (pedido_hash,)
        )
        return rows[0] if rows else None

    def get_pedido(self, pedido_id: int) -> Optional[dict]:
        rows = self.db.execute_query(
            "SELECT * FROM tabPainelTerminalPedido WHERE Id = %s LIMIT 1", (pedido_id,)
        )
        return rows[0] if rows else None

    def insert_pedido(self, **v: Any) -> int:
        with self.db.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO tabPainelTerminalPedido
                    (ClientId, PedidoHash, Codigo, Ip, UserAgent, Status, CriadoEm, ExpiraEm)
                VALUES (%s, %s, %s, %s, %s, 'pendente', %s, %s)
                """,
                (
                    clip(v["client_id"], 64), v["pedido_hash"], v["codigo"],
                    clip(v["ip"], 45), clip(v["user_agent"], 255), v["now"], v["expira_em"],
                ),
            )
            return int(cursor.lastrowid)

    def count_pending_for_ip(self, ip: str, now: datetime) -> int:
        rows = self.db.execute_query(
            "SELECT COUNT(*) AS n FROM tabPainelTerminalPedido WHERE Ip = %s AND Status = 'pendente' AND ExpiraEm >= %s",
            (ip, now),
        )
        return int(rows[0]["n"]) if rows else 0

    def count_pending_total(self, now: datetime) -> int:
        rows = self.db.execute_query(
            "SELECT COUNT(*) AS n FROM tabPainelTerminalPedido WHERE Status = 'pendente' AND ExpiraEm >= %s",
            (now,),
        )
        return int(rows[0]["n"]) if rows else 0

    _PEDIDO_COLUMNS = {
        "status": "Status",
        "ip_permission_id": "IpPermissionId",
        "chave_id": "ChaveId",
        "aprovado_por": "AprovadoPor",
    }

    def update_pedido(self, pedido_id: int, **v: Any) -> None:
        sets = []
        params: list[Any] = []
        for key, value in v.items():
            column = self._PEDIDO_COLUMNS.get(key)
            if column is None:
                raise ValueError(f"Coluna de pedido desconhecida: {key}")
            sets.append(f"{column} = %s")
            params.append(value)
        if not sets:
            return
        params.append(pedido_id)
        self.db.execute_query(
            f"UPDATE tabPainelTerminalPedido SET {', '.join(sets)} WHERE Id = %s", tuple(params)
        )

    def list_pending(self, now: datetime) -> list[dict]:
        rows = list(self.db.execute_query(
            """
            SELECT * FROM tabPainelTerminalPedido
            WHERE Status = 'pendente' AND ExpiraEm >= %s
            ORDER BY CriadoEm DESC
            LIMIT 200
            """,
            (now,),
        ) or [])
        # Sem JOIN por texto: ip_permissions pode ter outra collation (MySQL 9).
        ips = sorted({str(r.get("Ip") or "") for r in rows if r.get("Ip")})
        registered: set[str] = set()
        if ips:
            placeholders = ", ".join(["%s"] * len(ips))
            found = self.db.execute_query(
                f"SELECT ip FROM ip_permissions WHERE ip IN ({placeholders})", tuple(ips)
            ) or []
            registered = {str(r.get("ip") or "") for r in found}
        for row in rows:
            row["IpCadastrado"] = str(row.get("Ip") or "") in registered
        return rows

    def list_active_keys(self) -> list[dict]:
        return list(self.db.execute_query(
            """
            SELECT k.*, ip.ip AS IpCadastro, ip.descricao AS Descricao
            FROM tabPainelTerminalChave k
            LEFT JOIN ip_permissions ip ON ip.id = k.IpPermissionId
            WHERE k.Status = 'ativa'
            ORDER BY k.UltimoUsoEm DESC
            LIMIT 500
            """
        ) or [])

    def list_recent_events(self, limit: int) -> list[dict]:
        return list(self.db.execute_query(
            "SELECT * FROM tabPainelTerminalEvento ORDER BY CriadoEm DESC, Id DESC LIMIT %s",
            (int(limit),),
        ) or [])
