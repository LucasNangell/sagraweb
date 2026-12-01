"""Mídia digital da OS (tabMidiaDigital) — leitura, gravação no MySQL e réplica no MDB.

Estrutura no Access (MDB da faixa: OS Atual < 5000, Papelaria Atual >= 5000):
  tabMidiaDigital(NroProtocoloLinkMidia Long, AnoProtocoloLinkMidia Long,
                  MidiaDigitalLink Texto(20), Qtde Inteiro, MidiaDigitDescricao Memorando)
Uma OS pode ter várias linhas (uma por tipo). Tipos em tabTipoMidiaDigital.

Na Web cada tipo é um checkbox e há um único campo de observação. Regras:
  - tipo desmarcado → as linhas desse tipo são excluídas;
  - tipo novo → linha com Qtde=1 (padrão do Access) e a observação atual;
  - observação alterada → gravada em todas as linhas da OS; sem alteração, as linhas
    existentes ficam como estão (Qtde/descrição originais preservadas).
O Access continua editando a mesma tabela, por isso a leitura prefere o MDB (com
espelho no MySQL) e cai para o MySQL quando o MDB não está disponível.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional, Sequence

logger = logging.getLogger(__name__)

# Ordem do combo do Access (ORDER BY MidiaDigital). CD e Dvd foram retirados a pedido;
# Disquete e Zip Disk já eram ocultos no Access.
MIDIA_TIPOS_DISPONIVEIS: tuple[str, ...] = (
    "Arquivo Sefoc",
    "Criação Sefoc",
    "eDoc",
    "E-mail",
    "Pasta Publica",
    "Pen Drive",
)
# Tipos que existem em tabTipoMidiaDigital mas não são oferecidos: continuam aceitos
# para manter registros antigos (aparecem marcados enquanto existirem na OS).
MIDIA_TIPOS_LEGADOS: tuple[str, ...] = ("CD", "Dvd", "Disquete", "Zip Disk")

MIDIA_TIPO_MAX_LEN = 20  # MidiaDigitalLink Texto(20)
MIDIA_QTDE_PADRAO = 1  # DefaultValue de txtMidiaQtd no Access
_QTDE_MAX = 32767  # Inteiro (16 bits) no Access

_CANONICOS = {t.casefold(): t for t in (*MIDIA_TIPOS_DISPONIVEIS, *MIDIA_TIPOS_LEGADOS)}


@dataclass(frozen=True)
class MidiaRow:
    tipo: str
    qtde: int = MIDIA_QTDE_PADRAO
    descricao: Optional[str] = None


@dataclass
class MidiaPlano:
    remover: list[str] = field(default_factory=list)
    inserir: list[MidiaRow] = field(default_factory=list)
    # Tipos mantidos cuja descrição deve ser regravada
    atualizar_descricao: list[str] = field(default_factory=list)
    descricao: Optional[str] = None

    @property
    def vazio(self) -> bool:
        return not (self.remover or self.inserir or self.atualizar_descricao)


def canonical_tipo(valor: Any) -> Optional[str]:
    """Nome exato do tipo (como em tabTipoMidiaDigital) ou None se desconhecido."""
    texto = str(valor or "").strip()
    if not texto:
        return None
    return _CANONICOS.get(texto.casefold())


def normalizar_tipos(tipos: Iterable[Any]) -> list[str]:
    """Valida e deduplica a lista de tipos; ValueError para tipo inexistente no Access."""
    vistos: list[str] = []
    for bruto in tipos or []:
        tipo = canonical_tipo(bruto)
        if tipo is None:
            raise ValueError(f"Tipo de mídia digital inválido: {bruto!r}")
        if tipo not in vistos:
            vistos.append(tipo)
    return vistos


def normalizar_descricao(valor: Any) -> Optional[str]:
    """Memorando do Access: CRLF; vazio vira NULL (como o Access grava sem descrição)."""
    if valor is None:
        return None
    texto = str(valor).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not texto:
        return None
    return texto.replace("\n", "\r\n")


def _qtde(valor: Any) -> int:
    try:
        n = int(valor)
    except (TypeError, ValueError):
        return MIDIA_QTDE_PADRAO
    if n < 1:
        return MIDIA_QTDE_PADRAO
    return min(n, _QTDE_MAX)


def _row_from_mapping(raw: Any) -> Optional[MidiaRow]:
    def get(name: str, idx: int) -> Any:
        if isinstance(raw, dict):
            return raw.get(name)
        try:
            return getattr(raw, name)
        except AttributeError:
            return raw[idx]

    tipo_raw = get("MidiaDigitalLink", 0)
    texto = str(tipo_raw or "").strip()
    if not texto:
        return None
    # Mantém o texto gravado (mesmo fora da lista conhecida) para exibir como está no banco.
    tipo = canonical_tipo(texto) or texto[:MIDIA_TIPO_MAX_LEN]
    return MidiaRow(
        tipo=tipo,
        qtde=_qtde(get("Qtde", 1)),
        descricao=normalizar_descricao(get("MidiaDigitDescricao", 2)),
    )


def descricao_combinada(rows: Sequence[MidiaRow]) -> Optional[str]:
    """Observações distintas das linhas da OS (na ordem), unidas por quebra de linha."""
    partes: list[str] = []
    for row in rows:
        if row.descricao and row.descricao not in partes:
            partes.append(row.descricao)
    if not partes:
        return None
    return "\r\n".join(partes)


def tipos_marcados(rows: Sequence[MidiaRow]) -> list[str]:
    out: list[str] = []
    for row in rows:
        if row.tipo not in out:
            out.append(row.tipo)
    return out


def planejar_midia(
    atuais: Sequence[MidiaRow],
    tipos_desejados: Sequence[str],
    descricao_nova: Any,
) -> MidiaPlano:
    """Diferença entre as linhas atuais e o que a tela pede (sem tocar no que não mudou)."""
    desejados = normalizar_tipos(tipos_desejados)
    descricao = normalizar_descricao(descricao_nova)
    descricao_mudou = descricao != descricao_combinada(atuais)
    atuais_tipos = tipos_marcados(atuais)

    plano = MidiaPlano(descricao=descricao)
    plano.remover = [t for t in atuais_tipos if t not in desejados]
    plano.inserir = [
        MidiaRow(tipo=t, qtde=MIDIA_QTDE_PADRAO, descricao=descricao)
        for t in desejados
        if t not in atuais_tipos
    ]
    if descricao_mudou:
        plano.atualizar_descricao = [t for t in atuais_tipos if t in desejados]
    return plano


# --------------------------------------------------------------------------- MySQL

_INDEX_LOCK = threading.Lock()
_INDEX_OK = False


def _ensure_mysql_index(cursor) -> None:
    """Índice por OS em tabmidiadigital (a tabela veio do Access sem índice)."""
    global _INDEX_OK
    if _INDEX_OK:
        return
    with _INDEX_LOCK:
        if _INDEX_OK:
            return
        try:
            cursor.execute(
                """
                SELECT COUNT(*) AS n FROM information_schema.statistics
                WHERE table_schema = DATABASE() AND table_name = 'tabmidiadigital'
                  AND index_name = 'idx_midia_os'
                """
            )
            row = cursor.fetchone()
            n = (row.get("n") if isinstance(row, dict) else row[0]) if row else 0
            if not n:
                cursor.execute(
                    "CREATE INDEX idx_midia_os ON tabMidiaDigital "
                    "(NroProtocoloLinkMidia, AnoProtocoloLinkMidia)"
                )
            _INDEX_OK = True
        except Exception as exc:  # índice é otimização: nunca bloqueia a gravação
            logger.warning("tabMidiaDigital: não foi possível garantir o índice: %s", exc)
            _INDEX_OK = True


def ler_midia_mysql_cursor(cursor, nro: int, ano: int) -> list[MidiaRow]:
    cursor.execute(
        """
        SELECT MidiaDigitalLink, Qtde, MidiaDigitDescricao FROM tabMidiaDigital
        WHERE NroProtocoloLinkMidia = %s AND AnoProtocoloLinkMidia = %s
        ORDER BY MidiaDigitalLink
        """,
        (int(nro), int(ano)),
    )
    rows = []
    for raw in cursor.fetchall() or []:
        row = _row_from_mapping(raw)
        if row is not None:
            rows.append(row)
    return rows


def ler_midia_mysql(nro: int, ano: int) -> list[MidiaRow]:
    from database import db

    raws = db.execute_query(
        """
        SELECT MidiaDigitalLink, Qtde, MidiaDigitDescricao FROM tabMidiaDigital
        WHERE NroProtocoloLinkMidia = %s AND AnoProtocoloLinkMidia = %s
        ORDER BY MidiaDigitalLink
        """,
        (int(nro), int(ano)),
    )
    return [r for r in (_row_from_mapping(x) for x in raws or []) if r is not None]


def aplicar_plano_mysql(cursor, nro: int, ano: int, plano: MidiaPlano) -> None:
    if plano.vazio:
        return
    _ensure_mysql_index(cursor)
    for tipo in plano.remover:
        cursor.execute(
            """
            DELETE FROM tabMidiaDigital
            WHERE NroProtocoloLinkMidia = %s AND AnoProtocoloLinkMidia = %s
              AND MidiaDigitalLink = %s
            """,
            (int(nro), int(ano), tipo),
        )
    for tipo in plano.atualizar_descricao:
        cursor.execute(
            """
            UPDATE tabMidiaDigital SET MidiaDigitDescricao = %s
            WHERE NroProtocoloLinkMidia = %s AND AnoProtocoloLinkMidia = %s
              AND MidiaDigitalLink = %s
            """,
            (plano.descricao, int(nro), int(ano), tipo),
        )
    for row in plano.inserir:
        cursor.execute(
            """
            INSERT INTO tabMidiaDigital
            (NroProtocoloLinkMidia, AnoProtocoloLinkMidia, MidiaDigitalLink, Qtde, MidiaDigitDescricao)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (int(nro), int(ano), row.tipo, row.qtde, row.descricao),
        )


def gravar_midia_mysql(
    cursor, nro: int, ano: int, tipos: Sequence[str], descricao: Any
) -> MidiaPlano:
    """Aplica a seleção da tela no MySQL (dentro da transação do save_os)."""
    atuais = ler_midia_mysql_cursor(cursor, nro, ano)
    plano = planejar_midia(atuais, tipos, descricao)
    aplicar_plano_mysql(cursor, nro, ano, plano)
    return plano


def espelhar_no_mysql(nro: int, ano: int, rows: Sequence[MidiaRow]) -> bool:
    """Substitui as linhas da OS no MySQL pelas lidas do MDB (só quando diferem)."""
    from database import db

    def _tx(cursor):
        atuais = ler_midia_mysql_cursor(cursor, nro, ano)
        if _mesmas_linhas(atuais, rows):
            return False
        _ensure_mysql_index(cursor)
        cursor.execute(
            "DELETE FROM tabMidiaDigital WHERE NroProtocoloLinkMidia = %s AND AnoProtocoloLinkMidia = %s",
            (int(nro), int(ano)),
        )
        for row in rows:
            cursor.execute(
                """
                INSERT INTO tabMidiaDigital
                (NroProtocoloLinkMidia, AnoProtocoloLinkMidia, MidiaDigitalLink, Qtde, MidiaDigitDescricao)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (int(nro), int(ano), row.tipo, row.qtde, row.descricao),
            )
        return True

    try:
        return bool(db.execute_transaction([_tx])[0])
    except Exception as exc:
        logger.warning("Mídia OS %s/%s: falha ao espelhar MDB→MySQL: %s", nro, ano, exc)
        return False


def _mesmas_linhas(a: Sequence[MidiaRow], b: Sequence[MidiaRow]) -> bool:
    def chave(rows: Sequence[MidiaRow]):
        return sorted((r.tipo, r.qtde, r.descricao or "") for r in rows)

    return chave(a) == chave(b)


# --------------------------------------------------------------------------- MDB


def ler_midia_mdb_cursor(cursor, nro: int, ano: int) -> Optional[list[MidiaRow]]:
    """Linhas da OS no MDB; None quando a OS não existe nesse MDB."""
    cursor.execute(
        "SELECT COUNT(*) FROM tabProtocolos WHERE NroProtocolo = ? AND AnoProtocolo = ?",
        (int(nro), int(ano)),
    )
    existe = cursor.fetchone()
    if not existe or not existe[0]:
        return None
    cursor.execute(
        """
        SELECT MidiaDigitalLink, Qtde, MidiaDigitDescricao FROM tabMidiaDigital
        WHERE NroProtocoloLinkMidia = ? AND AnoProtocoloLinkMidia = ?
        ORDER BY MidiaDigitalLink
        """,
        (int(nro), int(ano)),
    )
    rows = []
    for raw in cursor.fetchall() or []:
        row = _row_from_mapping(raw)
        if row is not None:
            rows.append(row)
    return rows


MDB_DESLIGADO = "desligado"  # MYSQL_ONLY: MySQL é a fonte
MDB_OK = "ok"
MDB_OS_AUSENTE = "ausente"  # MDB acessível, mas a OS ainda não foi replicada
MDB_INDISPONIVEL = "indisponivel"  # falha/circuito aberto: estado do MDB desconhecido


def ler_midia_mdb_status(nro: int, ano: int) -> tuple[str, Optional[list[MidiaRow]]]:
    """Leitura direta (só leitura) no MDB da faixa, com o motivo quando não há linhas.

    Nunca propaga erro.
    """
    from config_manager import config_manager

    if not config_manager.is_mdb_write_enabled():
        return MDB_DESLIGADO, None
    from routers import mdb_writer

    if mdb_writer.mdb_circuit_open():
        return MDB_INDISPONIVEL, None
    conn = None
    try:
        conn = mdb_writer.get_connection(int(nro))
        rows = ler_midia_mdb_cursor(conn.cursor(), nro, ano)
        return (MDB_OS_AUSENTE, None) if rows is None else (MDB_OK, rows)
    except Exception as exc:
        logger.warning("Mídia OS %s/%s: leitura no MDB indisponível: %s", nro, ano, exc)
        return MDB_INDISPONIVEL, None
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def ler_midia_mdb(nro: int, ano: int) -> Optional[list[MidiaRow]]:
    """Linhas do MDB ou None quando indisponível/desligado/OS ausente."""
    return ler_midia_mdb_status(nro, ano)[1]


def reconciliar_midia_mdb_cursor(
    cursor, nro: int, ano: int, desejadas: Sequence[MidiaRow]
) -> Optional[MidiaPlano]:
    """Deixa tabMidiaDigital do MDB igual às linhas do MySQL, mexendo só no que difere.

    Retorna None (sem gravar) quando a OS não existe no MDB.
    """
    atuais = ler_midia_mdb_cursor(cursor, nro, ano)
    if atuais is None:
        logger.warning("Mídia OS %s/%s: OS ausente no MDB — mídia não replicada", nro, ano)
        return None
    desejadas_por_tipo: dict[str, MidiaRow] = {}
    for row in desejadas:
        tipo = canonical_tipo(row.tipo) or str(row.tipo or "").strip()[:MIDIA_TIPO_MAX_LEN]
        if tipo and tipo not in desejadas_por_tipo:
            desejadas_por_tipo[tipo] = MidiaRow(tipo, _qtde(row.qtde), normalizar_descricao(row.descricao))

    atuais_por_tipo: dict[str, list[MidiaRow]] = {}
    for row in atuais:
        atuais_por_tipo.setdefault(row.tipo, []).append(row)

    plano = MidiaPlano()
    plano.remover = [t for t in atuais_por_tipo if t not in desejadas_por_tipo]
    plano.inserir = [r for t, r in desejadas_por_tipo.items() if t not in atuais_por_tipo]
    atualizar: list[MidiaRow] = []
    for tipo, alvo in desejadas_por_tipo.items():
        existentes = atuais_por_tipo.get(tipo)
        if existentes and any((e.descricao or None) != alvo.descricao for e in existentes):
            atualizar.append(alvo)
    plano.atualizar_descricao = [r.tipo for r in atualizar]

    for tipo in plano.remover:
        cursor.execute(
            """
            DELETE FROM tabMidiaDigital
            WHERE NroProtocoloLinkMidia = ? AND AnoProtocoloLinkMidia = ? AND MidiaDigitalLink = ?
            """,
            (int(nro), int(ano), tipo),
        )
    for alvo in atualizar:
        cursor.execute(
            """
            UPDATE tabMidiaDigital SET MidiaDigitDescricao = ?
            WHERE NroProtocoloLinkMidia = ? AND AnoProtocoloLinkMidia = ? AND MidiaDigitalLink = ?
            """,
            (alvo.descricao, int(nro), int(ano), alvo.tipo),
        )
    for row in plano.inserir:
        cursor.execute(
            """
            INSERT INTO tabMidiaDigital
            (NroProtocoloLinkMidia, AnoProtocoloLinkMidia, MidiaDigitalLink, Qtde, MidiaDigitDescricao)
            VALUES (?, ?, ?, ?, ?)
            """,
            (int(nro), int(ano), row.tipo, row.qtde, row.descricao),
        )
    return plano


# --------------------------------------------------------------------------- API


def tipos_para_exibir(marcados: Sequence[str]) -> list[str]:
    """Tipos oferecidos + legados/desconhecidos que já estão gravados na OS."""
    extras = [t for t in marcados if t not in MIDIA_TIPOS_DISPONIVEIS]
    return [*MIDIA_TIPOS_DISPONIVEIS, *extras]


def obter_midia_os(nro: int, ano: int) -> dict[str, Any]:
    """Mídias da OS para a tela: MDB (fonte também do Access) ou, sem ele, MySQL."""
    fonte = "mysql"
    status, rows = ler_midia_mdb_status(nro, ano)
    if rows is not None:
        fonte = "mdb"
        espelhar_no_mysql(nro, ano, rows)
    else:
        rows = ler_midia_mysql(nro, ano)
    # Com o dual-write ligado e o MDB inacessível, o MySQL pode não ter as mídias que o
    # Access gravou: editar agora faria a réplica apagá-las do MDB. Fica só leitura.
    editavel = status != MDB_INDISPONIVEL
    marcados = tipos_marcados(rows)
    return {
        "tipos": marcados,
        "descricao": descricao_combinada(rows) or "",
        "itens": [
            {"tipo": r.tipo, "qtde": r.qtde, "descricao": r.descricao or ""} for r in rows
        ],
        "tipos_disponiveis": tipos_para_exibir(marcados),
        "fonte": fonte,
        "editavel": editavel,
    }
