"""
Consulta e manutenção de IPs cadastrados por usuário.
"""
from __future__ import annotations

from ipaddress import IPv6Address, ip_address
from typing import Any

from database import db
from fastapi import HTTPException
from security.password_auth import verify_password

def normalize_ip(value: str) -> str:
    text = (value or "").strip()
    try:
        addr = ip_address(text)
    except ValueError:
        return text
    if isinstance(addr, IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return str(addr)


def is_valid_ip(value: str) -> bool:
    ip = normalize_ip(value)
    if not ip or len(ip) > 45 or "%" in ip:
        return False
    try:
        ip_address(ip)
    except ValueError:
        return False
    return True


def get_user_registered_ips(ponto: int) -> list[str]:
    rows = db.execute_query(
        """
        SELECT ip FROM user_registered_ips
        WHERE Ponto = %s
        ORDER BY ip ASC
        """,
        (ponto,),
    )
    return [str(row["ip"]).strip() for row in rows if row.get("ip")]


def list_user_ips_detail(ponto: int) -> list[dict[str, Any]]:
    rows = db.execute_query(
        """
        SELECT id, ip, descricao
        FROM user_registered_ips
        WHERE Ponto = %s
        ORDER BY ip ASC
        """,
        (ponto,),
    )
    return [
        {
            "id": int(row["id"]),
            "ip": str(row["ip"]).strip(),
            "descricao": (row.get("descricao") or "").strip() or None,
        }
        for row in rows
    ]


def user_ip_is_registered(ponto: int, client_ip: str) -> bool:
    ip = normalize_ip(client_ip)
    if not is_valid_ip(ip):
        return False
    return any(normalize_ip(registered_ip) == ip for registered_ip in get_user_registered_ips(ponto))


def local_login_requires_password(ponto: int, client_ip: str) -> bool:
    """Apenas um vínculo explícito entre o ponto e o IP dispensa senha."""
    return not user_ip_is_registered(ponto, client_ip)


def authenticate_local_user(
    ponto: int,
    client_ip: str,
    password: str | None,
    *,
    letreiro_service: bool = False,
) -> tuple[str, str]:
    from security.letreiro_service import AUTH_MODE_LETREIRO
    from security.public_access import AUTH_MODE_LOCAL, AUTH_MODE_LOCAL_PASSWORD

    rows = db.execute_query(
        """
        SELECT Nome, PasswordHash, AuthAtivo
        FROM tabUsuarios
        WHERE Ponto = %s
        """,
        (ponto,),
    )
    if not rows or not rows[0].get("AuthAtivo", 1):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    user = rows[0]
    name = str(user.get("Nome") or "").strip()
    if letreiro_service:
        # Conta de serviço do Letreiro: vale em qualquer IP interno, com acesso
        # restrito às rotas do Letreiro (ver security/letreiro_service.py).
        return name, AUTH_MODE_LETREIRO
    if not password and not local_login_requires_password(ponto, client_ip):
        return name, AUTH_MODE_LOCAL
    if not password:
        raise HTTPException(status_code=401, detail="Senha obrigatória para acesso deste IP.")
    if not verify_password(password, str(user.get("PasswordHash") or "")):
        raise HTTPException(status_code=401, detail="Usuário ou senha inválidos.")
    return name, AUTH_MODE_LOCAL_PASSWORD


def set_user_ips(ponto: int, ips: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in ips:
        ip = normalize_ip(raw)
        if not ip:
            continue
        if not is_valid_ip(ip):
            raise ValueError(f"IP inválido: {raw}")
        if ip in seen:
            continue
        seen.add(ip)
        cleaned.append(ip)

    db.execute_query("DELETE FROM user_registered_ips WHERE Ponto = %s", (ponto,))
    for ip in cleaned:
        db.execute_query(
            """
            INSERT INTO user_registered_ips (Ponto, ip)
            VALUES (%s, %s)
            """,
            (ponto, ip),
        )
    return cleaned


def attach_ips_to_users(users: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not users:
        return users
    pontos = [int(u["Ponto"]) for u in users if u.get("Ponto") is not None]
    if not pontos:
        return users

    placeholders = ", ".join(["%s"] * len(pontos))
    rows = db.execute_query(
        f"""
        SELECT Ponto, ip
        FROM user_registered_ips
        WHERE Ponto IN ({placeholders})
        ORDER BY Ponto ASC, ip ASC
        """,
        tuple(pontos),
    )
    by_ponto: dict[int, list[str]] = {}
    for row in rows:
        ponto = int(row["Ponto"])
        by_ponto.setdefault(ponto, []).append(str(row["ip"]).strip())

    enriched: list[dict[str, Any]] = []
    for user in users:
        item = dict(user)
        ponto = int(user["Ponto"])
        item["IpsCadastrados"] = by_ponto.get(ponto, [])
        enriched.append(item)
    return enriched
