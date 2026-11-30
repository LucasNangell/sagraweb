"""Recebe os eventos de alteração enviados pelos clients Access e grava em ``sync_eventos``.

Contrato: docs/INVENTARIO_PONTOS_SYNC_CLIENT_MDB.md, seção 2.4. O lote é aceito inteiro: eventos
inválidos são descartados e registrados no log (o client não tem como corrigi-los, e devolvê-los
faria o lote ser reenviado para sempre). Reenvio do mesmo ``guid`` não duplica.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any, Iterable

logger = logging.getLogger(__name__)

BANCOS = frozenset({"OS_Atual", "Papelaria"})
# Grafias que os clients já usaram em SAGRA_BANCO (ex.: o client da Papelaria saiu com
# "Papelaria_Atual"). Comparação sem caixa, espaço, "_" ou "-".
_BANCO_ALIASES = {
    "osatual": "OS_Atual",
    "papelaria": "Papelaria",
    "papelariaatual": "Papelaria",
}
TABELAS = frozenset({"tabProtocolos", "tabAndamento", "tabDetalhesServico"})
OPERACOES = frozenset({"I", "U", "D", "O"})
LOTE_MAX = 500

_GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_NRO_ANO_RE = re.compile(r"^\d{1,6}/\d{4}$")
_CODSTATUS_RE = re.compile(r"^\d{5,12}-\d{1,4}$")

_INSERT_SQL = (
    "INSERT INTO sync_eventos (guid, origem, banco, tabela, operacao, chave, rotina, "
    "alterado_em_cliente, usuario, maquina, versao_cliente, ip_origem) "
    "VALUES (%s, 'cliente_mdb', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
    "ON DUPLICATE KEY UPDATE id = id"
)


def _texto(valor: Any, limite: int) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip()
    return texto[:limite] if texto else None


def _data(valor: Any) -> datetime | None:
    texto = _texto(valor, 32)
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto)
    except ValueError:
        return None


def normalizar_banco(valor: str | None) -> str:
    texto = (valor or "").strip()
    if texto in BANCOS:
        return texto
    compacto = re.sub(r"[\s_\-]+", "", texto).casefold()
    return _BANCO_ALIASES.get(compacto, texto)


def chave_valida(tabela: str, operacao: str, chave: str) -> bool:
    if operacao == "O" or tabela != "tabAndamento":
        return bool(_NRO_ANO_RE.match(chave))
    return bool(_CODSTATUS_RE.match(chave))


def validar_evento(ev: Any, cliente: dict) -> tuple[tuple | None, str | None]:
    """Devolve (linha para o INSERT, None) ou (None, motivo do descarte)."""
    if not isinstance(ev, dict):
        return None, "evento não é objeto"
    guid = _texto(ev.get("guid"), 36) or ""
    if not _GUID_RE.match(guid):
        return None, "guid inválido"
    banco = normalizar_banco(_texto(ev.get("banco"), 20) or _texto(cliente.get("banco"), 20) or "")
    if banco not in BANCOS:
        return None, f"banco inválido: {banco!r}"
    tabela = _texto(ev.get("tabela"), 40) or ""
    if tabela not in TABELAS:
        return None, f"tabela inválida: {tabela!r}"
    operacao = (_texto(ev.get("operacao"), 1) or "").upper()
    if operacao not in OPERACOES:
        return None, f"operação inválida: {operacao!r}"
    chave = _texto(ev.get("chave"), 40) or ""
    if not chave_valida(tabela, operacao, chave):
        return None, f"chave inválida para {tabela}/{operacao}: {chave!r}"
    linha = (
        guid.lower(),
        banco,
        tabela,
        operacao,
        chave,
        _texto(ev.get("rotina"), 60),
        _data(ev.get("alterado_em")),
        _texto(ev.get("usuario"), 64) or _texto(cliente.get("usuario"), 64),
        _texto(ev.get("maquina"), 64) or _texto(cliente.get("maquina"), 64),
        _texto(cliente.get("versao_sync"), 20),
    )
    return linha, None


def preparar_lote(eventos: Iterable[Any], cliente: dict | None) -> tuple[list[tuple], list[str]]:
    cliente = cliente if isinstance(cliente, dict) else {}
    linhas: list[tuple] = []
    descartes: list[str] = []
    vistos: set[str] = set()
    for ev in eventos:
        linha, motivo = validar_evento(ev, cliente)
        if linha is None:
            guid = ev.get("guid") if isinstance(ev, dict) else None
            descartes.append(f"{guid}: {motivo}")
            continue
        if linha[0] in vistos:
            continue
        vistos.add(linha[0])
        linhas.append(linha)
    return linhas, descartes


def gravar_eventos(eventos: list[Any], cliente: dict | None, ip_origem: str) -> dict:
    """Grava o lote. Erro de banco sobe para a rota (que responde 503 e o client reenvia)."""
    from database import db

    linhas, descartes = preparar_lote(eventos, cliente)
    if descartes:
        maquina = (cliente or {}).get("maquina") if isinstance(cliente, dict) else None
        logger.warning(
            "sync_eventos: %d evento(s) descartado(s) de %s (%s): %s",
            len(descartes), maquina, ip_origem, "; ".join(descartes[:10]),
        )
    gravados = 0
    if linhas:
        ip = (ip_origem or "")[:45] or None
        with db.cursor() as cursor:
            gravados = cursor.executemany(_INSERT_SQL, [linha + (ip,) for linha in linhas]) or 0
    return {
        "recebidos": len(eventos),
        "gravados": gravados,
        "duplicados": len(eventos) - len(descartes) - gravados,
        "descartados": len(descartes),
    }
