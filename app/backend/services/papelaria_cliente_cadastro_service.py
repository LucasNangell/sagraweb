"""
Cadastro do cliente na Papelaria.

O que o operador corrige em «Informações do cliente» (e-mail, gabinete,
contato do assessor…) fica gravado por cliente e vence, nas próximas SPs dele,
os dados da OS e da Câmara. Campo apagado volta ao preenchimento automático.

O cliente é identificado pelo nome da OS (``Titular`` ou ``NomeUsuario``), nunca
pelo campo editado: o operador pode estar corrigindo justamente o nome.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from typing import Any, Optional

from database import db

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS tabPapelariaClienteCampos (
    Cliente VARCHAR(160) NOT NULL,
    Chave VARCHAR(64) NOT NULL,
    Valor TEXT NOT NULL,
    Ponto VARCHAR(20) NOT NULL DEFAULT '',
    AtualizadoEm TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (Cliente, Chave)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_FONTES_DA_OS = ("os_", "data_")
_tabela_ok = False


def _ensure_tabela() -> None:
    global _tabela_ok
    if not _tabela_ok:
        db.execute_query(_DDL)
        _tabela_ok = True


def chave_cliente(row: dict[str, Any]) -> Optional[str]:
    """Cliente da OS: nome sem acentos, em maiúsculas (None sem nome)."""
    nome = str(row.get("Titular") or row.get("NomeUsuario") or "")
    nome = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode()
    nome = re.sub(r"\s+", " ", nome).strip().upper()
    return nome[:160] or None


def _chaves_do_cliente() -> set[str]:
    """Variáveis que são dado do cliente: sem fonte ou vindas do deputado/gabinete."""
    from services import papelaria_variaveis_service as variaveis_svc

    return {
        chave
        for chave, v in variaveis_svc.mapa().items()
        if not str(v.get("fonte") or "").startswith(_FONTES_DA_OS)
    }


def carregar(cliente: Optional[str]) -> dict[str, str]:
    if not cliente:
        return {}
    try:
        _ensure_tabela()
        rows = db.execute_query(
            "SELECT Chave, Valor FROM tabPapelariaClienteCampos WHERE Cliente = %(c)s",
            {"c": cliente},
        ) or []
        return {str(r["Chave"]): str(r.get("Valor") or "") for r in rows}
    except Exception as exc:  # cadastro indisponível não derruba o formulário
        logger.warning("Cadastro do cliente %s indisponível: %s", cliente, exc)
        return {}


def salvar(cliente: str, campos: dict[str, Any], ponto: str = "") -> dict[str, str]:
    """Grava os campos do cliente (vazio remove a correção); os demais são ignorados."""
    # Campos da SP (produto, número da OS, data…) ficam fora do cadastro.
    permitidas = _chaves_do_cliente()
    _ensure_tabela()
    ops: list[Any] = []
    for chave, valor in campos.items():
        if chave not in permitidas:
            continue
        valor = str(valor or "").strip()
        if valor:
            ops.append((
                """
                INSERT INTO tabPapelariaClienteCampos (Cliente, Chave, Valor, Ponto)
                VALUES (%(c)s, %(k)s, %(v)s, %(p)s)
                ON DUPLICATE KEY UPDATE Valor = VALUES(Valor), Ponto = VALUES(Ponto)
                """,
                {"c": cliente, "k": chave, "v": valor, "p": str(ponto or "")[:20]},
            ))
        else:
            ops.append((
                "DELETE FROM tabPapelariaClienteCampos WHERE Cliente = %(c)s AND Chave = %(k)s",
                {"c": cliente, "k": chave},
            ))
    if ops:
        db.execute_transaction(ops)
    return carregar(cliente)
