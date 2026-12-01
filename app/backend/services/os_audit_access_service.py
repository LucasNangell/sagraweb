"""Histórico da OS (tab_os_audit_log) para alterações feitas no Access.

O sync de andamentos é quem grava no MySQL o que mudou no MDB; nesse momento ele tem o
valor antigo (MySQL) e o novo (MDB). Este módulo monta as linhas do histórico com esses
valores e atribui a alteração pelo evento que o cliente Access mandou em ``sync_eventos``
(usuário do Windows, máquina, IP e rotina). O Access não manda os campos alterados
(``sync_eventos.campos`` vem vazio): o "o que mudou" vem sempre da comparação.

Regras:
* ponto: o do andamento (o Access grava o ponto de quem lançou); nos demais casos o do
  usuário do Windows (``P_923935`` -> 923935), que bate com ``tabUsuarios`` na prática;
* atribuição: o evento mais recente do cliente para o andamento (CodStatus) ou para a OS
  nos últimos ``JANELA_EVENTO_MIN`` minutos; sem evento, a linha fica só com "Access";
* nada aqui pode atrapalhar o sync: ``gravar`` engole qualquer erro e devolve False.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional

from routers.os_audit_service import (
    ORIGEM_ACCESS,
    _ensure_origem_columns,
    _entry,
    ensure_audit_table,
    field_label,
    insert_entries,
    normalize_value,
)

logger = logging.getLogger(__name__)

JANELA_EVENTO_MIN = 30
_USUARIO_PONTO_RE = re.compile(r"^[Pp]_?(\d{3,9})$")
# Campos que não vão para o histórico: calculados pelo Access ou controle do sync.
_IGNORAR_PREFIXOS = ("Calc",)
_IGNORAR = {"sync", "lastupdate", "UltimoStatus"}
_ENTIDADE_TABELA = {"tabprotocolos": "protocolo", "tabdetalhesservico": "detalhes"}
_CAMPOS_ANDAMENTO = ("SituacaoLink", "SetorLink", "Data", "Observaçao", "Ponto")


def ponto_do_usuario_windows(usuario: Optional[str]) -> Optional[str]:
    match = _USUARIO_PONTO_RE.match(str(usuario or "").strip())
    return match.group(1) if match else None


def _linha(row: Any, cursor) -> Dict[str, Any]:
    if row is None or isinstance(row, dict):
        return row or {}
    nomes = [d[0] for d in (cursor.description or [])]
    return dict(zip(nomes, row))


def atribuir(
    cursor, nro: int, ano: int, cod_status: Optional[str] = None,
    janela_min: int = JANELA_EVENTO_MIN,
) -> Optional[Dict[str, Any]]:
    """Evento do cliente Access que explica a alteração (ou None)."""
    consultas = []
    if cod_status:
        consultas.append(("tabAndamento", str(cod_status)))
    consultas.append(("tabProtocolos", f"{int(nro)}/{int(ano)}"))
    for tabela, chave in consultas:
        cursor.execute(
            """
            SELECT id, usuario, maquina, ip_origem, rotina, recebido_em
            FROM sync_eventos
            WHERE tabela = %s AND chave = %s AND origem = 'cliente_mdb'
              AND recebido_em >= NOW() - INTERVAL %s MINUTE
            ORDER BY id DESC
            LIMIT 1
            """,
            (tabela, chave, int(janela_min)),
        )
        evento = _linha(cursor.fetchone(), cursor)
        if evento:
            return evento
    return None


def _descricao(base: str, evento: Optional[Mapping[str, Any]]) -> str:
    if not evento:
        return f"{base} no Access"
    partes = [p for p in (evento.get("maquina"), evento.get("usuario")) if p]
    quem = f" ({' · '.join(str(p) for p in partes)})" if partes else ""
    return f"{base} no Access{quem}"


def _comum(evento: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    evento = evento or {}
    recebido = evento.get("recebido_em")
    return {
        "origem": ORIGEM_ACCESS,
        "client_ip": evento.get("ip_origem") or None,
        "maquina": evento.get("maquina") or None,
        "usuario_rede": evento.get("usuario") or None,
        "rotina": evento.get("rotina") or None,
        "evento_em": recebido if isinstance(recebido, datetime) else datetime.now(),
    }


def _ponto(rec: Optional[Mapping[str, Any]], evento: Optional[Mapping[str, Any]]) -> Optional[str]:
    ponto = normalize_value((rec or {}).get("Ponto"))
    if ponto:
        return ponto
    return ponto_do_usuario_windows((evento or {}).get("usuario"))


def _andamento_json(rec: Mapping[str, Any]) -> str:
    return json.dumps(
        {
            "situacao": normalize_value(rec.get("SituacaoLink")),
            "setor": normalize_value(rec.get("SetorLink")),
            "observacao": normalize_value(rec.get("Observaçao")),
        },
        ensure_ascii=False,
    )


def entradas_andamento(
    acao: str, nro: int, ano: int, cod_status: str,
    novo: Optional[Mapping[str, Any]], antigo: Optional[Mapping[str, Any]],
    evento: Optional[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """acao: 'add' | 'update' | 'delete' (mesmo formato das linhas gravadas pela web)."""
    comum = _comum(evento)
    if acao == "add" and novo:
        situacao = normalize_value(novo.get("SituacaoLink"))
        setor = normalize_value(novo.get("SetorLink"))
        obs = normalize_value(novo.get("Observaçao"))
        base = f"Andamento: {situacao} — Setor {setor}"
        if obs:
            base += f" — {obs[:240]}"
        return [_entry(
            nro=nro, ano=ano, acao="ANDAMENTO_ADD", entidade="andamento",
            ponto=_ponto(novo, evento), ref_cod=cod_status,
            descricao=_descricao(base, evento), valor_novo=_andamento_json(novo), **comum,
        )]
    if acao == "delete" and antigo:
        situacao = normalize_value(antigo.get("SituacaoLink"))
        setor = normalize_value(antigo.get("SetorLink"))
        return [_entry(
            nro=nro, ano=ano, acao="ANDAMENTO_DELETE", entidade="andamento",
            ponto=ponto_do_usuario_windows((evento or {}).get("usuario")) or _ponto(antigo, None),
            ref_cod=cod_status,
            descricao=_descricao(f"Andamento excluído: {situacao} — Setor {setor}", evento),
            valor_anterior=_andamento_json(antigo), **comum,
        )]
    if acao == "update" and novo and antigo:
        linhas = []
        for campo in _CAMPOS_ANDAMENTO:
            de, para = normalize_value(antigo.get(campo)), normalize_value(novo.get(campo))
            if campo == "Data":
                de, para = de[:10], para[:10]
            if de == para:
                continue
            linhas.append(_entry(
                nro=nro, ano=ano, acao="ANDAMENTO_UPDATE", entidade="andamento",
                ponto=_ponto(novo, evento), ref_cod=cod_status, campo=field_label(campo),
                valor_anterior=de or None, valor_novo=para or None,
                descricao=_descricao(f"Andamento {cod_status}: {field_label(campo)} alterado", evento),
                **comum,
            ))
        return linhas
    return []


def _ignorar(campo: str) -> bool:
    return campo in _IGNORAR or campo.startswith(_IGNORAR_PREFIXOS)


def entradas_relacionadas(
    tabela: str, nro: int, ano: int, antigo: Optional[Mapping[str, Any]],
    novos: Mapping[str, Any], evento: Optional[Mapping[str, Any]],
    campos_chave: Iterable[str] = (),
) -> List[Dict[str, Any]]:
    """Protocolo/Detalhes: uma linha por campo (CREATE se a linha não existia no MySQL)."""
    entidade = _ENTIDADE_TABELA.get(str(tabela).lower(), str(tabela))
    chaves = set(campos_chave)
    comum = _comum(evento)
    ponto = ponto_do_usuario_windows((evento or {}).get("usuario"))
    linhas = []
    for campo, valor in novos.items():
        if campo in chaves or _ignorar(campo):
            continue
        para = normalize_value(valor)
        de = normalize_value((antigo or {}).get(campo)) if antigo is not None else ""
        if de == para or (antigo is None and not para):
            continue
        linhas.append(_entry(
            nro=nro, ano=ano, acao="CREATE" if antigo is None else "UPDATE",
            entidade=entidade, ponto=ponto, campo=field_label(campo),
            valor_anterior=de or None, valor_novo=para or None,
            descricao=_descricao(f"{field_label(campo)} alterado", evento), **comum,
        ))
    return linhas


def gravar(conn, pendentes: Iterable[Dict[str, Any]]) -> bool:
    """Grava as alterações (já confirmadas no MySQL) no histórico. Nunca levanta erro.

    ``pendentes``: dicts com ``tipo`` ('andamento' | 'relacionada'), ``nro``, ``ano`` e os
    argumentos de ``entradas_andamento``/``entradas_relacionadas``. Usar fora de transação
    do chamador (o ALTER das colunas novas faz COMMIT implícito).
    """
    try:
        # só o que vira linha no histórico (ex.: patch só de Calc* não abre cursor)
        itens = [i for i in (pendentes or ()) if _entradas(i, None)]
    except Exception as exc:
        logger.warning("Histórico das alterações do Access ignorado: %s", exc)
        return False
    if not itens or conn is None:
        return True
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True) if _aceita_dictionary(conn) else conn.cursor()
        ensure_audit_table(cursor)
        _ensure_origem_columns(cursor, criar=True)
        cache: Dict[tuple, Optional[Dict[str, Any]]] = {}
        entradas: List[Dict[str, Any]] = []
        for item in itens:
            nro, ano = int(item["nro"]), int(item["ano"])
            cod = item.get("cod_status") if item["tipo"] == "andamento" else None
            chave = (nro, ano, cod)
            if chave not in cache:
                cache[chave] = atribuir(cursor, nro, ano, cod)
            entradas += _entradas(item, cache[chave])
        insert_entries(cursor, entradas)
        conn.commit()
        return True
    except Exception as exc:
        logger.warning("Histórico das alterações do Access não gravado: %s", exc)
        try:
            conn.rollback()
        except Exception:
            pass
        return False
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                pass


def _entradas(item: Mapping[str, Any], evento: Optional[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    nro, ano = int(item["nro"]), int(item["ano"])
    if item["tipo"] == "andamento":
        return entradas_andamento(
            item["acao"], nro, ano, item["cod_status"],
            item.get("novo"), item.get("antigo"), evento,
        )
    return entradas_relacionadas(
        item["tabela"], nro, ano, item.get("antigo"), item.get("novos") or {},
        evento, item.get("campos_chave") or (),
    )


def _aceita_dictionary(conn) -> bool:
    """mysql.connector aceita ``cursor(dictionary=True)``; PyMySQL não."""
    return type(conn).__module__.startswith("mysql.connector")
