"""
Controle de cotas por cliente — consumo OS e SP a partir de CotaRepro.

Limites semestrais aplicam-se à categoria Deputado; demais categorias são
registradas sem limite (NULL). Reset de semestre somente via comando explícito.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from database import db
from os_calc_fields import is_papelaria_os, parse_cota_repro_value

logger = logging.getLogger(__name__)

LIMITE_OS_DEPUTADO_PADRAO = 120_000
LIMITE_SP_DEPUTADO_PADRAO = 10_000
BACKFILL_DATA_INICIO = date(2026, 1, 1)
ORIGEM_BACKFILL = "backfill"
_TEXT_COLLATE = "utf8mb4_unicode_ci"


def _collate_param_eq(column: str, param_name: str) -> str:
    return f"{column} COLLATE {_TEXT_COLLATE} = %({param_name})s"


@dataclass
class BackfillResult:
    semestre_id: int
    movimentos_inseridos: int
    clientes_atualizados: int
    protocolos_lidos: int
    skipped_existing: bool


@dataclass
class RecalcularCotasResult:
    semestre_id: int
    movimentos_inseridos: int
    clientes_atualizados: int
    protocolos_lidos: int


def is_deputado_categoria(categoria: Optional[str]) -> bool:
    normalized = (categoria or "").strip().lower()
    return normalized.startswith("deputad")


def _normalize_cod_usuario(value: Any) -> str:
    return str(value or "").strip()


def _normalize_text(value: Any) -> str:
    return str(value or "").strip()


def _semestre_bounds(ano: int, numero: int) -> Tuple[date, date]:
    if numero == 1:
        return date(ano, 1, 1), date(ano, 6, 30)
    return date(ano, 7, 1), date(ano, 12, 31)


def semestre_from_date(ref: Optional[date] = None) -> Tuple[int, int]:
    ref = ref or date.today()
    numero = 1 if ref.month <= 6 else 2
    return ref.year, numero


def valor_cota_protocolo(row: Dict[str, Any]) -> Tuple[str, int]:
    """Retorna ('os'|'sp', valor_inteiro) para uma linha de tabProtocolos."""
    nro = int(row.get("NroProtocolo") or 0)
    valor = parse_cota_repro_value(row.get("CotaRepro")) or 0
    tipo = "sp" if is_papelaria_os(nro) else "os"
    return tipo, max(0, int(valor))


def limites_para_categoria(categoria: Optional[str]) -> Tuple[Optional[int], Optional[int]]:
    if is_deputado_categoria(categoria):
        return LIMITE_OS_DEPUTADO_PADRAO, LIMITE_SP_DEPUTADO_PADRAO
    return None, None


def proximo_semestre_sugerido(
    ano: int,
    numero: int,
    *,
    limite_os: int = LIMITE_OS_DEPUTADO_PADRAO,
    limite_sp: int = LIMITE_SP_DEPUTADO_PADRAO,
) -> Dict[str, Any]:
    """Sugere ano/número, período e limites para o próximo semestre."""
    if numero == 1:
        novo_ano, novo_numero = ano, 2
    else:
        novo_ano, novo_numero = ano + 1, 1
    inicio, fim = _semestre_bounds(novo_ano, novo_numero)
    return {
        "ano": novo_ano,
        "numero_semestre": novo_numero,
        "data_inicio": inicio,
        "data_fim": fim,
        "limite_os_deputado": limite_os,
        "limite_sp_deputado": limite_sp,
    }


def ensure_semestre_aberto(
    *,
    ano: Optional[int] = None,
    numero_semestre: Optional[int] = None,
    limite_os: int = LIMITE_OS_DEPUTADO_PADRAO,
    limite_sp: int = LIMITE_SP_DEPUTADO_PADRAO,
    data_inicio: Optional[date] = None,
    data_fim: Optional[date] = None,
) -> int:
    """Garante registro do semestre (aberto). Retorna ID."""
    if ano is None or numero_semestre is None:
        ano, numero_semestre = semestre_from_date()
    padrao_inicio, padrao_fim = _semestre_bounds(ano, numero_semestre)
    inicio = data_inicio or padrao_inicio
    fim = data_fim or padrao_fim

    rows = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Ano = %s AND NumeroSemestre = %s
        LIMIT 1
        """,
        (ano, numero_semestre),
    )
    if rows:
        existing_id = int(rows[0]["ID"])
        status_rows = db.execute_query(
            "SELECT Status FROM tabCotaSemestre WHERE ID = %s LIMIT 1",
            (existing_id,),
        )
        if status_rows and str(status_rows[0].get("Status")) == "aberto":
            return existing_id
        aberto = id_semestre_aberto()
        if aberto is not None:
            return aberto

    db.execute_query(
        """
        INSERT INTO tabCotaSemestre (
            Ano, NumeroSemestre, DataInicio, DataFim,
            LimiteOsDeputado, LimiteSpDeputado, Status
        ) VALUES (%s, %s, %s, %s, %s, %s, 'aberto')
        """,
        (ano, numero_semestre, inicio, fim, limite_os, limite_sp),
    )
    created = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Ano = %s AND NumeroSemestre = %s
        LIMIT 1
        """,
        (ano, numero_semestre),
    )
    return int(created[0]["ID"])


def id_semestre_aberto() -> Optional[int]:
    """Retorna o ID do semestre com status aberto, se houver."""
    rows = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Status = 'aberto'
        ORDER BY DataInicio DESC, ID DESC
        LIMIT 1
        """
    )
    if not rows:
        return None
    return int(rows[0]["ID"])


def resolver_semestre_ativo_id() -> int:
    """ID do semestre em operação (aberto); cria o do calendário se necessário."""
    aberto = id_semestre_aberto()
    if aberto is not None:
        return aberto
    return ensure_semestre_aberto()


def obter_semestre_aberto_info() -> Optional[Dict[str, Any]]:
    """Retorna metadados do semestre aberto ou None."""
    semestre_id = id_semestre_aberto()
    if semestre_id is None:
        semestre_id = resolver_semestre_ativo_id()
    rows = db.execute_query(
        """
        SELECT ID, Ano, NumeroSemestre, DataInicio, DataFim, Status,
               LimiteOsDeputado, LimiteSpDeputado, ResetadoEm
        FROM tabCotaSemestre
        WHERE ID = %s
        LIMIT 1
        """,
        (semestre_id,),
    )
    if not rows:
        return None
    row = rows[0]
    return {
        "semestre_id": int(row["ID"]),
        "ano": int(row["Ano"]),
        "numero_semestre": int(row["NumeroSemestre"]),
        "data_inicio": row.get("DataInicio"),
        "data_fim": row.get("DataFim"),
        "status": str(row.get("Status") or ""),
        "limite_os_deputado": int(row.get("LimiteOsDeputado") or LIMITE_OS_DEPUTADO_PADRAO),
        "limite_sp_deputado": int(row.get("LimiteSpDeputado") or LIMITE_SP_DEPUTADO_PADRAO),
        "resetado_em": row.get("ResetadoEm"),
    }


# --- Regras de consumo (fonte única: tabProtocolos.CotaRepro) ---------------------
# Consome cota a OP com data e CotaRepro > 0, não cancelada (campo de cancelamento ou
# último andamento "Cancelad*"). Toda OP conta para o próprio solicitante, inclusive a
# CGRAF (o campo DebitarCGRAF não é usado). CGRAF_EXPR só destaca as OPs (OS e SP) da
# própria coordenação no KPI do dashboard. A cota é do semestre em que a OP foi aberta (DataEntrada).
CGRAF_SOLICITANTE = "Coord. de Serviços Gráficos - DEAPA"
CGRAF_EXPR = f"(TRIM(p.NomeUsuario) = '{CGRAF_SOLICITANTE}')"
SEMESTRE_EXPR = "(YEAR(p.DataEntrada) * 10 + IF(MONTH(p.DataEntrada) <= 6, 1, 2))"


def from_protocolos_validos(join: str = "") -> str:
    """FROM/WHERE das OPs que consomem cota no período %(inicio)s <= DataEntrada < %(fim)s."""
    return f"""
FROM tabProtocolos AS p
LEFT JOIN tab_os_ultimo_andamento_operacional AS ua
    ON ua.nro_protocolo = p.NroProtocolo AND ua.ano_protocolo = p.AnoProtocolo{join}
WHERE p.DataEntrada >= %(inicio)s AND p.DataEntrada < %(fim)s
  AND p.CotaRepro > 0
  AND NULLIF(TRIM(p.CancelamentoData), '') IS NULL
  AND (ua.situacao IS NULL OR ua.situacao NOT LIKE 'Cancelad%%')
"""


def _semestre_anterior(ano: int, numero: int) -> Tuple[int, int]:
    return (ano, 1) if numero == 2 else (ano - 1, 2)


def _semestre_seguinte(ano: int, numero: int) -> Tuple[int, int]:
    return (ano, 2) if numero == 1 else (ano + 1, 1)


def _meses_semestre(ano: int, numero: int) -> List[str]:
    inicio = 1 if numero == 1 else 7
    return [f"{ano}-{mes:02d}" for mes in range(inicio, inicio + 6)]


def _parte_meses(valor: int, meses: int) -> int:
    """Parcela de `meses`/6 do semestre, arredondada uma vez só (6 meses = valor exato)."""
    return (valor * meses + 3) // 6


def _cliente_chave(cod_usuario: Optional[str], categoria: str, nome: str) -> str:
    """Código do solicitante (estável); sem ele, o último código usado pelo nome, ou o nome."""
    cod = _normalize_cod_usuario(cod_usuario)
    if cod:
        return cod
    rows = db.execute_query(
        f"""
        SELECT TRIM(CodUsuarioLink) AS cod FROM tabProtocolos
        WHERE {_collate_param_eq('TRIM(NomeUsuario)', 'nome')}
          AND {_collate_param_eq('TRIM(CategoriaLink)', 'categoria')}
          AND NULLIF(TRIM(CodUsuarioLink), '') IS NOT NULL
        ORDER BY DataEntrada DESC LIMIT 1
        """,
        {"nome": nome, "categoria": categoria},
    ) or []
    return _normalize_cod_usuario((rows[0] if rows else {}).get("cod")) or nome


def _filtro_cliente(chave: str) -> str:
    coluna = "p.NomeUsuario" if not chave.lower().startswith(("dep-", "org-", "mes-")) else "p.CodUsuarioLink"
    return f"AND {_collate_param_eq(f'TRIM({coluna})', 'chave')}"


def _selecao_cota(ano: int, numero: int, tipo: str, categoria: str, chave: str) -> Dict[str, Any]:
    """Seleção de cota gravada para o semestre ({} = só a cota do próprio semestre)."""
    rows = db.execute_query(
        f"""
        SELECT Valor, Antecipado, Retido, Meses FROM tabCotaAcumulo
        WHERE Ano = %(ano)s AND NumeroSemestre = %(numero)s AND Tipo = %(tipo)s
          AND {_collate_param_eq('CategoriaLink', 'categoria')}
          AND {_collate_param_eq('ClienteChave', 'chave')}
        """,
        {"ano": ano, "numero": numero, "tipo": tipo, "categoria": categoria, "chave": chave},
    ) or []
    return rows[0] if rows else {}


def cota_semestre_cliente(
    *,
    cod_usuario: Optional[str] = None,
    categoria: Optional[str] = None,
    nome_usuario: Optional[str] = None,
    nro_protocolo: Optional[int] = None,
    ano: Optional[int] = None,
    numero_semestre: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Cota do deputado no semestre (padrão: o do calendário), calculada ao vivo de tabProtocolos
    com as regras do dashboard: limite + cota escolhida de outros semestres - consumo.
    None se não há limite.
    """
    nome = _normalize_text(nome_usuario)
    cat = _normalize_text(categoria)
    if not nome or not is_deputado_categoria(cat):
        return None
    if ano is None or numero_semestre is None:
        ano, numero_semestre = semestre_from_date()
    tipo = "sp" if is_papelaria_os(int(nro_protocolo or 0)) else "os"
    chave = _cliente_chave(cod_usuario, cat, nome)
    inicio, fim = _semestre_bounds(ano, numero_semestre)

    lim = db.execute_query(
        "SELECT LimiteOsDeputado, LimiteSpDeputado FROM tabCotaSemestre "
        "WHERE Ano = %s AND NumeroSemestre = %s LIMIT 1",
        (ano, numero_semestre),
    ) or []
    lim_row = lim[0] if lim else {}
    limite = (
        int(lim_row.get("LimiteSpDeputado") or LIMITE_SP_DEPUTADO_PADRAO)
        if tipo == "sp"
        else int(lim_row.get("LimiteOsDeputado") or LIMITE_OS_DEPUTADO_PADRAO)
    )

    consumo_rows = db.execute_query(
        f"""
        SELECT COALESCE(SUM(p.CotaRepro), 0) AS consumo
        {from_protocolos_validos()}
          AND p.NroProtocolo {'>=' if tipo == 'sp' else '<'} 5000
          AND {_collate_param_eq('TRIM(p.CategoriaLink)', 'categoria')}
          {_filtro_cliente(chave)}
        """,
        {
            "inicio": inicio,
            "fim": fim + timedelta(days=1),
            "categoria": cat,
            "chave": chave,
        },
    ) or []
    consumo = int((consumo_rows[0] if consumo_rows else {}).get("consumo") or 0)

    selecao = _selecao_cota(ano, numero_semestre, tipo, cat, chave)
    acumulado = int(selecao.get("Valor") or 0)
    # O que o semestre anterior antecipou deste já foi gasto lá.
    antecipado = int(
        _selecao_cota(*_semestre_anterior(ano, numero_semestre), tipo, cat, chave).get("Antecipado")
        or 0
    )
    base = limite - antecipado - consumo

    return {
        "ano": ano,
        "numero_semestre": numero_semestre,
        "rotulo": f"{ano}/{numero_semestre}",
        "tipo": tipo,
        "cliente_chave": chave,
        "limite": limite,
        "antecipado": antecipado,
        "acumulado": acumulado,
        "consumo": consumo,
        "base": base,
        "meses_selecionados": selecao.get("Meses"),
        "saldo": max(0, base + acumulado - int(selecao.get("Retido") or 0)),
    }


def obter_saldo_cota_atual(
    *,
    cod_usuario: Optional[str] = None,
    categoria: Optional[str] = None,
    nome_usuario: Optional[str] = None,
    nro_protocolo: Optional[int] = None,
) -> Optional[int]:
    """Disponível do deputado no semestre do calendário (OS ou SP). None se não há limite."""
    cota = cota_semestre_cliente(
        cod_usuario=cod_usuario,
        categoria=categoria,
        nome_usuario=nome_usuario,
        nro_protocolo=nro_protocolo,
    )
    return None if cota is None else int(cota["saldo"])


def cota_semestres_selecao(**cliente: Any) -> Optional[Dict[str, Any]]:
    """Cota do semestre anterior, do atual e do próximo, com os meses escolhidos para o atual."""
    ano, numero = semestre_from_date()
    atual = cota_semestre_cliente(**cliente, ano=ano, numero_semestre=numero)
    if atual is None:
        return None
    ano_ant, numero_ant = _semestre_anterior(ano, numero)
    ano_prox, numero_prox = _semestre_seguinte(ano, numero)
    anterior = cota_semestre_cliente(**cliente, ano=ano_ant, numero_semestre=numero_ant)
    proximo = cota_semestre_cliente(**cliente, ano=ano_prox, numero_semestre=numero_prox)
    disponiveis = (
        # Retido fica de fora: mês não escolhido no semestre passado não foi gasto.
        ("anterior", anterior, anterior["base"] + anterior["acumulado"]),
        ("atual", atual, atual["base"]),
        # O antecipado do próximo é desta mesma seleção, que será substituída.
        ("proximo", proximo, proximo["base"] + proximo["antecipado"]),
    )
    meses_atual = _meses_semestre(ano, numero)
    if atual["meses_selecionados"]:
        selecionados = atual["meses_selecionados"].split(",")
    elif atual["acumulado"] > 0:  # gravado pelo antigo "Acumular"
        selecionados = _meses_semestre(ano_ant, numero_ant) + meses_atual
    else:
        selecionados = meses_atual
    return {
        "tipo": atual["tipo"],
        "saldo_atual": atual["saldo"],
        # Consumo que passou da cota do semestre: sempre abate do total escolhido.
        "excedente": max(0, -atual["base"]),
        "selecionados": selecionados,
        "semestres": [
            {
                "semestre": cota["rotulo"],
                "periodo": periodo,
                "limite": cota["limite"],
                "consumo": cota["consumo"],
                "disponivel": max(0, disponivel),
                "meses": _meses_semestre(cota["ano"], cota["numero_semestre"]),
            }
            for periodo, cota, disponivel in disponiveis
        ],
    }


def salvar_selecao_cota(
    meses: List[str], *, ponto: Optional[int] = None, **cliente: Any
) -> Dict[str, Any]:
    """Grava de quais meses vem a cota do semestre atual (valores recalculados no servidor)."""
    info = cota_semestres_selecao(**cliente)
    if info is None:
        raise ValueError("Só deputados têm cota para selecionar.")
    escolhidos = sorted(set(meses))
    if not escolhidos:
        raise ValueError("Selecione ao menos um mês.")
    if set(escolhidos) - {mes for s in info["semestres"] for mes in s["meses"]}:
        raise ValueError("Mês fora dos semestres disponíveis para seleção.")
    partes = {
        s["periodo"]: _parte_meses(s["disponivel"], len(set(s["meses"]) & set(escolhidos)))
        for s in info["semestres"]
    }
    disponivel_atual = next(s["disponivel"] for s in info["semestres"] if s["periodo"] == "atual")
    ano, numero = semestre_from_date()
    cat = _normalize_text(cliente.get("categoria"))
    nome = _normalize_text(cliente.get("nome_usuario"))
    # Salvar de novo substitui a seleção: a cota nunca soma duas vezes.
    db.execute_query(
        """
        INSERT INTO tabCotaAcumulo (
            Ano, NumeroSemestre, Tipo, ClienteChave, CategoriaLink, NomeUsuario,
            Valor, Antecipado, Retido, Meses, CriadoPorPonto
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE Valor = VALUES(Valor), Antecipado = VALUES(Antecipado),
            Retido = VALUES(Retido), Meses = VALUES(Meses), NomeUsuario = VALUES(NomeUsuario),
            CriadoPorPonto = VALUES(CriadoPorPonto)
        """,
        (
            ano,
            numero,
            info["tipo"],
            _cliente_chave(cliente.get("cod_usuario"), cat, nome),
            cat,
            nome,
            partes["anterior"] + partes["proximo"],
            partes["proximo"],
            disponivel_atual - partes["atual"],
            ",".join(escolhidos),
            ponto,
        ),
    )
    return cota_semestres_selecao(**cliente) or info


def _fetch_protocolos_periodo(
    data_inicio: date,
    data_fim: date,
) -> List[Dict[str, Any]]:
    """OPs do período que consomem cota do solicitante (sem canceladas e sem OS da CGRAF)."""
    return db.execute_query(
        f"""
        SELECT
            p.NroProtocolo,
            p.AnoProtocolo,
            p.DataEntrada,
            p.CategoriaLink,
            p.CodUsuarioLink,
            p.NomeUsuario,
            p.GabSalaUsuario,
            p.CotaRepro
        {from_protocolos_validos()}
        ORDER BY p.DataEntrada ASC, p.AnoProtocolo ASC, p.NroProtocolo ASC
        """,
        {"inicio": data_inicio, "fim": data_fim + timedelta(days=1)},
    ) or []


def _cliente_key(row: Dict[str, Any]) -> Tuple[str, str, str]:
    return (
        _normalize_cod_usuario(row.get("CodUsuarioLink")),
        _normalize_text(row.get("CategoriaLink")),
        _normalize_text(row.get("NomeUsuario")),
    )


def _fetch_solicitante_display_map() -> Dict[Tuple[str, str, str], str]:
    """Nome de exibição mais frequente por cliente (tabProtocolos)."""
    rows = db.execute_query(
        """
        SELECT
            CodUsuarioLink,
            CategoriaLink,
            NomeUsuario,
            COALESCE(NULLIF(TRIM(Solicitante), ''), NomeUsuario) AS solicitante,
            COUNT(*) AS cnt
        FROM tabProtocolos
        GROUP BY CodUsuarioLink, CategoriaLink, NomeUsuario, solicitante
        ORDER BY cnt DESC
        """
    ) or []
    result: Dict[Tuple[str, str, str], str] = {}
    for row in rows:
        key = _cliente_key(row)
        if key in result:
            continue
        result[key] = _normalize_text(row.get("solicitante"))
    return result


def _solicitante_exibicao(
    key: Tuple[str, str, str],
    nome_usuario: str,
    display_map: Dict[Tuple[str, str, str], str],
) -> str:
    mapped = display_map.get(key)
    if mapped:
        return mapped
    return _normalize_text(nome_usuario)


def _semestre_has_backfill(semestre_id: int) -> bool:
    rows = db.execute_query(
        """
        SELECT 1 FROM tabCotaMovimento
        WHERE SemestreID = %s AND Origem = %s
        LIMIT 1
        """,
        (semestre_id, ORIGEM_BACKFILL),
    )
    return bool(rows)


def backfill_consumo_cotas(
    *,
    semestre_id: Optional[int] = None,
    data_inicio: date = BACKFILL_DATA_INICIO,
    data_fim: Optional[date] = None,
    force: bool = False,
) -> BackfillResult:
    """
    Calcula consumo inicial a partir de tabProtocolos e grava movimentos/agregados.
    Idempotente: não repete se já houver backfill no semestre (use force=True).
    """
    data_fim = data_fim or date.today()
    if semestre_id is None:
        semestre_id = resolver_semestre_ativo_id()

    if not force and _semestre_has_backfill(semestre_id):
        clientes = db.execute_query(
            "SELECT COUNT(*) AS cnt FROM tabCotaCliente WHERE SemestreID = %s",
            (semestre_id,),
        )
        return BackfillResult(
            semestre_id=semestre_id,
            movimentos_inseridos=0,
            clientes_atualizados=int((clientes[0] or {}).get("cnt") or 0),
            protocolos_lidos=0,
            skipped_existing=True,
        )

    if force:
        db.execute_query(
            "DELETE FROM tabCotaMovimento WHERE SemestreID = %s AND Origem = %s",
            (semestre_id, ORIGEM_BACKFILL),
        )
        db.execute_query("DELETE FROM tabCotaCliente WHERE SemestreID = %s", (semestre_id,))

    protocolos = _fetch_protocolos_periodo(data_inicio, data_fim)
    movimentos = 0

    for row in protocolos:
        tipo, valor = valor_cota_protocolo(row)
        if valor <= 0:
            continue

        cod, categoria, nome = _cliente_key(row)
        data_entrada = row.get("DataEntrada")
        if isinstance(data_entrada, datetime):
            data_entrada = data_entrada.date()
        elif data_entrada is not None and not isinstance(data_entrada, date):
            data_entrada = None

        db.execute_query(
            """
            INSERT INTO tabCotaMovimento (
                SemestreID, NroProtocolo, AnoProtocolo, Tipo, ValorCota,
                DataEntrada, CodUsuarioLink, CategoriaLink, NomeUsuario,
                Origem, ReferenciaExterna
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, '')
            ON DUPLICATE KEY UPDATE
                Tipo = VALUES(Tipo),
                ValorCota = VALUES(ValorCota),
                DataEntrada = VALUES(DataEntrada),
                CodUsuarioLink = VALUES(CodUsuarioLink),
                CategoriaLink = VALUES(CategoriaLink),
                NomeUsuario = VALUES(NomeUsuario),
                Origem = VALUES(Origem)
            """,
            (
                semestre_id,
                int(row["NroProtocolo"]),
                int(row["AnoProtocolo"]),
                tipo,
                valor,
                data_entrada,
                cod,
                categoria,
                nome,
                ORIGEM_BACKFILL,
            ),
        )
        movimentos += 1

    clientes_atualizados = rebuild_cliente_agregados(semestre_id)
    return BackfillResult(
        semestre_id=semestre_id,
        movimentos_inseridos=movimentos,
        clientes_atualizados=clientes_atualizados,
        protocolos_lidos=len(protocolos),
        skipped_existing=False,
    )


def rebuild_cliente_agregados(semestre_id: int) -> int:
    """Recalcula tabCotaCliente a partir dos movimentos do semestre."""
    semestre_rows = db.execute_query(
        """
        SELECT LimiteOsDeputado, LimiteSpDeputado
        FROM tabCotaSemestre WHERE ID = %s
        """,
        (semestre_id,),
    )
    if not semestre_rows:
        raise ValueError(f"Semestre {semestre_id} não encontrado.")

    limite_os_dep = int(semestre_rows[0].get("LimiteOsDeputado") or LIMITE_OS_DEPUTADO_PADRAO)
    limite_sp_dep = int(semestre_rows[0].get("LimiteSpDeputado") or LIMITE_SP_DEPUTADO_PADRAO)

    agg_rows = db.execute_query(
        """
        SELECT
            CodUsuarioLink,
            CategoriaLink,
            NomeUsuario,
            SUM(CASE WHEN Tipo = 'os' THEN ValorCota ELSE 0 END) AS consumo_os,
            SUM(CASE WHEN Tipo = 'sp' THEN ValorCota ELSE 0 END) AS consumo_sp
        FROM tabCotaMovimento
        WHERE SemestreID = %s AND Origem = %s
        GROUP BY CodUsuarioLink, CategoriaLink, NomeUsuario
        """,
        (semestre_id, ORIGEM_BACKFILL),
    ) or []

    display_map = _fetch_solicitante_display_map()

    db.execute_query("DELETE FROM tabCotaCliente WHERE SemestreID = %s", (semestre_id,))

    count = 0
    for row in agg_rows:
        categoria = _normalize_text(row.get("CategoriaLink"))
        nome_usuario = _normalize_text(row.get("NomeUsuario"))
        cod = _normalize_cod_usuario(row.get("CodUsuarioLink"))
        key = (cod, categoria, nome_usuario)
        limite_os, limite_sp = limites_para_categoria(categoria)
        if limite_os is None:
            limite_os_val = None
            limite_sp_val = None
        else:
            limite_os_val = limite_os_dep
            limite_sp_val = limite_sp_dep

        db.execute_query(
            """
            INSERT INTO tabCotaCliente (
                SemestreID, CodUsuarioLink, CategoriaLink, NomeUsuario,
                SolicitanteExibicao, LimiteOs, LimiteSp, ConsumoOs, ConsumoSp
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                semestre_id,
                cod,
                categoria,
                nome_usuario,
                _solicitante_exibicao(key, nome_usuario, display_map),
                limite_os_val,
                limite_sp_val,
                int(row.get("consumo_os") or 0),
                int(row.get("consumo_sp") or 0),
            ),
        )
        count += 1

    _link_movimentos_cliente(semestre_id)
    return count


def recalcular_cotas_semestre(*, semestre_id: Optional[int] = None) -> RecalcularCotasResult:
    """
    Repopula tabCotaMovimento (OS/SP via tabProtocolos) e tabCotaCliente do semestre.
    Consumos importados (ex.: Gráfica Rápida) ficam guardados, mas não entram no saldo.
    """
    if semestre_id is None:
        semestre_id = resolver_semestre_ativo_id()

    semestre_rows = db.execute_query(
        """
        SELECT DataInicio, DataFim FROM tabCotaSemestre WHERE ID = %s LIMIT 1
        """,
        (semestre_id,),
    )
    if not semestre_rows:
        raise ValueError(f"Semestre {semestre_id} não encontrado.")

    data_inicio = semestre_rows[0].get("DataInicio")
    data_fim = semestre_rows[0].get("DataFim")
    if not isinstance(data_inicio, date) or not isinstance(data_fim, date):
        raise ValueError("Semestre sem período válido (DataInicio/DataFim).")

    backfill = backfill_consumo_cotas(
        semestre_id=semestre_id,
        data_inicio=data_inicio,
        data_fim=data_fim,
        force=True,
    )
    return RecalcularCotasResult(
        semestre_id=semestre_id,
        movimentos_inseridos=backfill.movimentos_inseridos,
        clientes_atualizados=backfill.clientes_atualizados,
        protocolos_lidos=backfill.protocolos_lidos,
    )


def _link_movimentos_cliente(semestre_id: int) -> None:
    db.execute_query(
        """
        UPDATE tabCotaMovimento AS m
        INNER JOIN tabCotaCliente AS c
            ON c.SemestreID = m.SemestreID
           AND c.CodUsuarioLink = m.CodUsuarioLink
           AND c.CategoriaLink = m.CategoriaLink
           AND c.NomeUsuario = m.NomeUsuario
        SET m.ClienteCotaID = c.ID
        WHERE m.SemestreID = %s AND m.ClienteCotaID IS NULL
        """,
        (semestre_id,),
    )


def iniciar_novo_semestre_cotas(
    semestre_id_atual: int,
    *,
    ano: int,
    numero_semestre: int,
    data_inicio: date,
    data_fim: date,
    limite_os: int,
    limite_sp: int,
    ponto: Optional[int] = None,
) -> int:
    """
    Fecha o semestre atual e abre um novo com período e limites informados.
    Retorna o ID do novo semestre aberto.
    """
    if numero_semestre not in (1, 2):
        raise ValueError("Número do semestre deve ser 1 ou 2.")
    if data_fim < data_inicio:
        raise ValueError("Data fim deve ser posterior ou igual à data início.")
    if limite_os < 0 or limite_sp < 0:
        raise ValueError("Limites devem ser valores não negativos.")

    rows = db.execute_query(
        """
        SELECT Status FROM tabCotaSemestre WHERE ID = %s
        """,
        (semestre_id_atual,),
    )
    if not rows:
        raise ValueError(f"Semestre {semestre_id_atual} não encontrado.")
    if str(rows[0].get("Status")) == "fechado":
        raise ValueError("Semestre atual já está fechado.")

    existing = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Ano = %s AND NumeroSemestre = %s
        LIMIT 1
        """,
        (ano, numero_semestre),
    )
    if existing:
        raise ValueError(
            f"Já existe registro para {ano}/{numero_semestre}º semestre. "
            "Ajuste ano ou número do semestre."
        )

    outros_abertos = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Status = 'aberto' AND ID != %s
        LIMIT 1
        """,
        (semestre_id_atual,),
    )
    if outros_abertos:
        raise ValueError("Existe outro semestre aberto. Feche-o antes de iniciar um novo.")

    db.execute_query(
        """
        UPDATE tabCotaSemestre
        SET Status = 'fechado',
            ResetadoEm = NOW(),
            ResetadoPorPonto = %s
        WHERE ID = %s
        """,
        (ponto, semestre_id_atual),
    )

    db.execute_query(
        """
        INSERT INTO tabCotaSemestre (
            Ano, NumeroSemestre, DataInicio, DataFim,
            LimiteOsDeputado, LimiteSpDeputado, Status
        ) VALUES (%s, %s, %s, %s, %s, %s, 'aberto')
        """,
        (ano, numero_semestre, data_inicio, data_fim, limite_os, limite_sp),
    )
    created = db.execute_query(
        """
        SELECT ID FROM tabCotaSemestre
        WHERE Ano = %s AND NumeroSemestre = %s
        LIMIT 1
        """,
        (ano, numero_semestre),
    )
    return int(created[0]["ID"])
