"""Dashboard de Cotas Gráficas, calculado direto de tabProtocolos (CotaRepro).

Semestres seguem o calendário (jan–jun, jul–dez). Consome cota a OS não cancelada com
CotaRepro > 0 (OS < 5000, SP >= 5000); a cota é do deputado só na categoria Deputado.
Toda OP conta para o próprio solicitante, inclusive a CGRAF (órgão como os demais); o KPI da CGRAF destaca as OPs
(OS e SP) solicitadas pela Coord. de Serviços Gráficos - DEAPA (o campo DebitarCGRAF não é usado). A cota total da gráfica é a dos
deputados (bancada × limite); Órgãos e Mesa não têm limite e entram em valores absolutos.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, Iterable, List, Optional

from database import db
from services.cliente_cota_service import (
    CGRAF_EXPR,
    SEMESTRE_EXPR,
    from_protocolos_validos,
    is_deputado_categoria,
)
from services.deputados_camara_service import normalizar_nome

TOTAL_DEPUTADOS_PADRAO = 513
LIMITE_OS_PADRAO = 120_000
LIMITE_SP_PADRAO = 10_000
SEMESTRES_HISTORICO = 12  # atual + 11 anteriores
TIPOS_VALIDOS = ("os", "sp", "ambos")
FAIXAS_USO = (
    ("0%", None, 0.0),
    ("1–25%", 0.0, 25.0),
    ("25–50%", 25.0, 50.0),
    ("50–75%", 50.0, 75.0),
    ("75–100%", 75.0, 100.0),
    ("> 100% (saldo acumulado)", 100.0, None),
)
TOP_ORGAOS = 15
TOP_PRODUTOS = 12
PRODUTO_SEM_NOME = "Não informado"


def _int(value: Any) -> int:
    return int(value or 0)


def _pct(parte: float, total: float) -> float:
    if not total:
        return 0.0
    return round(parte * 100.0 / total, 2)


def _as_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def _valor_tipo(os_val: int, sp_val: int, tipo: str) -> int:
    if tipo == "os":
        return os_val
    if tipo == "sp":
        return sp_val
    return os_val + sp_val


def semestre_id(ano: int, numero: int) -> int:
    return ano * 10 + numero


def semestres_calendario(
    hoje: date,
    limites: Iterable[Dict[str, Any]] = (),
    quantidade: int = SEMESTRES_HISTORICO,
) -> List[Dict[str, Any]]:
    """Últimos semestres do calendário até o atual; limites de tabCotaSemestre quando houver."""
    por_chave = {(_int(r.get("Ano")), _int(r.get("NumeroSemestre"))): r for r in limites}
    ano, numero = hoje.year, 1 if hoje.month <= 6 else 2
    result: List[Dict[str, Any]] = []
    for _ in range(quantidade):
        lim = por_chave.get((ano, numero), {})
        result.append(
            {
                "ID": semestre_id(ano, numero),
                "Ano": ano,
                "NumeroSemestre": numero,
                "DataInicio": date(ano, 1, 1) if numero == 1 else date(ano, 7, 1),
                "DataFim": date(ano, 6, 30) if numero == 1 else date(ano, 12, 31),
                "LimiteOsDeputado": _int(lim.get("LimiteOsDeputado")) or LIMITE_OS_PADRAO,
                "LimiteSpDeputado": _int(lim.get("LimiteSpDeputado")) or LIMITE_SP_PADRAO,
            }
        )
        ano, numero = (ano, 1) if numero == 2 else (ano - 1, 2)
    return list(reversed(result))


def _rotulo(sem: Dict[str, Any]) -> str:
    return f"{_int(sem.get('Ano'))}/{_int(sem.get('NumeroSemestre'))}"


def _semestre_info(sem: Dict[str, Any], hoje: date) -> Dict[str, Any]:
    inicio = _as_date(sem.get("DataInicio")) or hoje
    fim = _as_date(sem.get("DataFim")) or hoje
    dias_total = max(1, (fim - inicio).days + 1)
    decorridos = min(dias_total, max(0, (hoje - inicio).days + 1))
    return {
        "id": _int(sem.get("ID")),
        "rotulo": _rotulo(sem),
        "ano": _int(sem.get("Ano")),
        "numero": _int(sem.get("NumeroSemestre")),
        "atual": inicio <= hoje <= fim,
        "data_inicio": inicio.isoformat(),
        "data_fim": fim.isoformat(),
        "limite_os": _int(sem.get("LimiteOsDeputado")),
        "limite_sp": _int(sem.get("LimiteSpDeputado")),
        "dias_total": dias_total,
        "dias_decorridos": decorridos,
        "_inicio": inicio,
    }


def _deputados_por_cod(clientes: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Agrupa as linhas de Deputado por CodUsuarioLink (um deputado pode ter várias chaves)."""
    result: Dict[str, Dict[str, Any]] = {}
    for row in clientes:
        if not is_deputado_categoria(row.get("CategoriaLink")):
            continue
        cod = str(row.get("CodUsuarioLink") or "").strip() or normalizar_nome(
            str(row.get("NomeUsuario") or "")
        )
        if not cod:
            continue
        item = result.setdefault(
            cod,
            {
                "cod": cod,
                "nome": str(row.get("SolicitanteExibicao") or row.get("NomeUsuario") or "").strip(),
                "nome_usuario": str(row.get("NomeUsuario") or "").strip(),
                "consumo_os": 0,
                "consumo_sp": 0,
            },
        )
        item["consumo_os"] += _int(row.get("ConsumoOs"))
        item["consumo_sp"] += _int(row.get("ConsumoSp"))
    return result


def _indice_camara(deputados_camara: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    indice: Dict[str, Dict[str, Any]] = {}
    for row in deputados_camara:
        info = {
            "partido": str(row.get("SiglaPartido") or "").strip(),
            "uf": str(row.get("SiglaUf") or "").strip(),
            "foto": str(row.get("UrlFoto") or "").strip(),
        }
        for chave in (
            str(row.get("NomeNormalizado") or ""),
            normalizar_nome(str(row.get("Nome") or "")),
            str(row.get("NomeCivilNormalizado") or ""),
        ):
            if chave and chave not in indice:
                indice[chave] = info
    return indice


def _resumo_semestre(
    sem: Dict[str, Any],
    clientes: List[Dict[str, Any]],
    total_deputados: int,
) -> Dict[str, Any]:
    deputados = _deputados_por_cod(clientes)
    dep_os = sum(d["consumo_os"] for d in deputados.values())
    dep_sp = sum(d["consumo_sp"] for d in deputados.values())
    usuarios = sum(1 for d in deputados.values() if d["consumo_os"] + d["consumo_sp"] > 0)
    cota_os = total_deputados * sem["limite_os"]
    cota_sp = total_deputados * sem["limite_sp"]
    return {
        "rotulo": sem["rotulo"],
        "consumo_os": sum(_int(c.get("ConsumoOs")) for c in clientes),
        "consumo_sp": sum(_int(c.get("ConsumoSp")) for c in clientes),
        "consumo_dep_os": dep_os,
        "consumo_dep_sp": dep_sp,
        "pct_os": _pct(dep_os, cota_os),
        "pct_sp": _pct(dep_sp, cota_sp),
        "deputados_usuarios": min(usuarios, total_deputados),
        "pct_adesao": _pct(min(usuarios, total_deputados), total_deputados),
    }


def _evolucao(
    sem: Dict[str, Any],
    comparado: Optional[Dict[str, Any]],
    diario: List[Dict[str, Any]],
    total_deputados: int,
) -> Dict[str, Any]:
    """Consumo acumulado dos deputados, em % da cota, por semana do semestre."""
    semanas = max(1, math.ceil(sem["dias_total"] / 7))
    if comparado:
        semanas = max(semanas, math.ceil(comparado["dias_total"] / 7))

    def serie(info: Dict[str, Any], tipo: str) -> List[Optional[float]]:
        por_semana = [0] * semanas
        for row in diario:
            if _int(row.get("SemestreID")) != info["id"] or row.get("Tipo") != tipo:
                continue
            if not _int(row.get("deputado")) or _int(row.get("cgraf")):
                continue
            dia = _as_date(row.get("DataEntrada"))
            if dia is None:
                continue
            idx = min(semanas - 1, max(0, (dia - info["_inicio"]).days // 7))
            por_semana[idx] += _int(row.get("valor"))
        cota = total_deputados * (info["limite_os"] if tipo == "os" else info["limite_sp"])
        semanas_validas = math.ceil(info["dias_decorridos"] / 7)
        acumulado = 0
        result: List[Optional[float]] = []
        for i, valor in enumerate(por_semana):
            acumulado += valor
            result.append(_pct(acumulado, cota) if i < semanas_validas else None)
        return result

    semanas_sem = max(1, math.ceil(sem["dias_total"] / 7))
    return {
        "semanas": list(range(1, semanas + 1)),
        "atual_os": serie(sem, "os"),
        "atual_sp": serie(sem, "sp"),
        "comparado_os": serie(comparado, "os") if comparado else [],
        "comparado_sp": serie(comparado, "sp") if comparado else [],
        "ritmo_linear": [
            round(min(100.0, (i + 1) * 100.0 / semanas_sem), 2) for i in range(semanas)
        ],
    }


def montar_dashboard(
    *,
    semestres: List[Dict[str, Any]],
    clientes: List[Dict[str, Any]],
    diario: List[Dict[str, Any]],
    produtos: List[Dict[str, Any]],
    deputados_camara: List[Dict[str, Any]],
    semestre_id: Optional[int],
    comparar_com: Optional[int],
    tipo: str,
    hoje: Optional[date] = None,
) -> Dict[str, Any]:
    """Monta o payload do dashboard a partir das linhas já lidas do banco (sem I/O)."""
    hoje = hoje or date.today()
    tipo = tipo if tipo in TIPOS_VALIDOS else "ambos"
    infos = {_int(s.get("ID")): _semestre_info(s, hoje) for s in semestres}
    ordem = sorted(infos.values(), key=lambda s: (s["ano"], s["numero"]))
    if not ordem:
        raise ValueError("Nenhum semestre informado.")

    if semestre_id not in infos:
        atuais = [s for s in ordem if s["atual"]]
        semestre_id = (atuais or ordem)[-1]["id"]
    sem = infos[semestre_id]

    if comparar_com not in infos or comparar_com == semestre_id:
        # Padrão: mesmo semestre da legislatura anterior (4 anos antes); sem ele, o semestre anterior.
        legislatura_anterior = [s for s in ordem if (s["ano"], s["numero"]) == (sem["ano"] - 4, sem["numero"])]
        anteriores = [s for s in ordem if (s["ano"], s["numero"]) < (sem["ano"], sem["numero"])]
        padrao = legislatura_anterior or anteriores
        comparar_com = padrao[-1]["id"] if padrao else None
    comparado = infos.get(comparar_com) if comparar_com else None

    total_deputados = len(deputados_camara) or TOTAL_DEPUTADOS_PADRAO
    clientes_por_sem: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for row in clientes:
        clientes_por_sem[_int(row.get("SemestreID"))].append(row)
    clientes_sem = clientes_por_sem.get(sem["id"], [])

    resumo = _resumo_semestre(sem, clientes_sem, total_deputados)
    resumo_comp = (
        _resumo_semestre(comparado, clientes_por_sem.get(comparado["id"], []), total_deputados)
        if comparado
        else None
    )

    # Quantidades e cota debitada da CGRAF (solicitante DEAPA) a partir do diário.
    qtd = {"os": 0, "sp": 0}
    cgraf = {"os": 0, "sp": 0, "qtd": 0}
    cgraf_comp = 0
    for row in diario:
        tipo_row = str(row.get("Tipo"))
        sem_row = _int(row.get("SemestreID"))
        if _int(row.get("cgraf")):
            if comparado and sem_row == comparado["id"]:
                cgraf_comp += _int(row.get("valor"))
            if sem_row == sem["id"]:
                cgraf[tipo_row] = cgraf.get(tipo_row, 0) + _int(row.get("valor"))
                cgraf["qtd"] += _int(row.get("qtd"))
        if sem_row == sem["id"]:
            qtd[tipo_row] = qtd.get(tipo_row, 0) + _int(row.get("qtd"))

    fator = sem["dias_total"] / sem["dias_decorridos"] if sem["dias_decorridos"] else 0.0
    deputados = _deputados_por_cod(clientes_sem)
    limite_os, limite_sp = sem["limite_os"], sem["limite_sp"]
    for d in deputados.values():
        d["pct_os"] = _pct(d["consumo_os"], limite_os)
        d["pct_sp"] = _pct(d["consumo_sp"], limite_sp)

    def pct_dep(d: Dict[str, Any]) -> float:
        return d["pct_sp"] if tipo == "sp" else d["pct_os"]

    kpis = {
        "cota_total_os": total_deputados * limite_os,
        "cota_total_sp": total_deputados * limite_sp,
        "consumo_dep_os": resumo["consumo_dep_os"],
        "consumo_dep_sp": resumo["consumo_dep_sp"],
        "pct_os": resumo["pct_os"],
        "pct_sp": resumo["pct_sp"],
        "projecao_pct_os": round(resumo["pct_os"] * fator, 2),
        "projecao_pct_sp": round(resumo["pct_sp"] * fator, 2),
        "consumo_total_os": resumo["consumo_os"],
        "consumo_total_sp": resumo["consumo_sp"],
        "consumo_cgraf_os": cgraf["os"],
        "consumo_cgraf_sp": cgraf["sp"],
        "qtd_cgraf": cgraf["qtd"],
        "consumo_cgraf_comparado": cgraf_comp if comparado else None,
        "qtd_os": qtd.get("os", 0),
        "qtd_sp": qtd.get("sp", 0),
        "deputados_usuarios": resumo["deputados_usuarios"],
        "pct_adesao": resumo["pct_adesao"],
        "deputados_alerta": sum(1 for d in deputados.values() if 80.0 <= pct_dep(d) < 100.0),
        "deputados_esgotados": sum(1 for d in deputados.values() if pct_dep(d) >= 100.0),
        # A OS consome a cota do semestre em que foi aberta; passar de 100% só por exceção
        # (uso de saldo acumulado de semestres anteriores).
        "deputados_saldo_acumulado": sum(1 for d in deputados.values() if pct_dep(d) > 100.0),
        "excedente_saldo_acumulado": sum(
            max(0, d["consumo_sp"] - limite_sp) if tipo == "sp" else max(0, d["consumo_os"] - limite_os)
            for d in deputados.values()
        ),
        "comparado": resumo_comp,
    }

    # Ranking e vínculo com a Câmara (partido/UF/foto).
    indice = _indice_camara(deputados_camara)
    sem_vinculo = 0
    for d in deputados.values():
        info = indice.get(normalizar_nome(d["nome_usuario"])) or indice.get(
            normalizar_nome(d["nome"])
        )
        if info is None:
            sem_vinculo += 1
            info = {"partido": "", "uf": "", "foto": ""}
        d.update(info)

    def valor_dep(d: Dict[str, Any]) -> int:
        return _valor_tipo(d["consumo_os"], d["consumo_sp"], tipo)

    # Mesma medida que o gráfico exibe (% da cota de OS, ou de SP quando filtrado).
    ranking = sorted(deputados.values(), key=lambda d: (pct_dep(d), valor_dep(d)), reverse=True)
    top_deputados = [
        {k: d[k] for k in ("cod", "nome", "partido", "uf", "foto", "consumo_os", "consumo_sp", "pct_os", "pct_sp")}
        for d in ranking
        if valor_dep(d) > 0
    ]

    # Faixas sobre a cota de OS (ou SP quando filtrado); "ambos" usa OS, a cota principal.
    campo_faixa = "consumo_sp" if tipo == "sp" else "consumo_os"
    usuarios_tipo = [d for d in deputados.values() if d[campo_faixa] > 0]
    faixas = []
    for rotulo, minimo, maximo in FAIXAS_USO:
        if minimo is None:
            qtd_faixa = max(0, total_deputados - len(usuarios_tipo))
        else:
            qtd_faixa = sum(
                1
                for d in usuarios_tipo
                if (pct_dep(d) > minimo or minimo == 0.0)
                and (maximo is None or pct_dep(d) <= maximo)
            )
        faixas.append({"faixa": rotulo, "deputados": qtd_faixa})

    # Participação por categoria e ranking de órgãos.
    participacao_map: Dict[str, int] = defaultdict(int)
    orgaos: List[Dict[str, Any]] = []
    for row in clientes_sem:
        valor = _valor_tipo(_int(row.get("ConsumoOs")), _int(row.get("ConsumoSp")), tipo)
        categoria = str(row.get("CategoriaLink") or "").strip() or "Outros"
        if is_deputado_categoria(categoria):
            participacao_map["Deputados"] += valor
            continue
        rotulo_cat = "Órgãos" if categoria.lower().startswith("org") else categoria
        participacao_map[rotulo_cat] += valor
        if valor > 0:
            orgaos.append(
                {
                    "nome": str(row.get("SolicitanteExibicao") or row.get("NomeUsuario") or "").strip(),
                    # Chave do drill-down (OPs do órgão): mesmo agrupamento de _SQL_CLIENTES.
                    "cod": row.get("CodUsuarioLink"),
                    "nome_usuario": row.get("NomeUsuario"),
                    "categoria": rotulo_cat,
                    "consumo": valor,
                }
            )
    orgaos.sort(key=lambda o: o["consumo"], reverse=True)
    participacao = [
        {"categoria": cat, "consumo": valor}
        for cat, valor in sorted(participacao_map.items(), key=lambda kv: kv[1], reverse=True)
        if valor > 0
    ]

    # Produtos.
    produtos_map: Dict[str, Dict[str, Any]] = {}
    for row in produtos:
        if tipo != "ambos" and row.get("Tipo") != tipo:
            continue
        nome = str(row.get("produto") or "").strip() or PRODUTO_SEM_NOME
        item = produtos_map.setdefault(nome, {"produto": nome, "consumo": 0, "quantidade": 0})
        item["consumo"] += _int(row.get("valor"))
        item["quantidade"] += _int(row.get("qtd"))
    por_produto = sorted(produtos_map.values(), key=lambda p: p["consumo"], reverse=True)[
        :TOP_PRODUTOS
    ]

    # Partido e UF (bancada = deputados da Câmara com aquele partido/UF).
    def agrupar(campo: str) -> List[Dict[str, Any]]:
        bancada: Dict[str, int] = defaultdict(int)
        for row in deputados_camara:
            chave = str(row.get("SiglaPartido" if campo == "partido" else "SiglaUf") or "").strip()
            if chave:
                bancada[chave] += 1
        grupos: Dict[str, Dict[str, Any]] = {}
        for d in deputados.values():
            chave = d.get(campo) or ""
            if not chave:
                continue
            g = grupos.setdefault(chave, {"sigla": chave, "consumo": 0, "usuarios": 0})
            g["consumo"] += valor_dep(d)
            g["usuarios"] += 1 if valor_dep(d) > 0 else 0
        result = []
        for chave, g in grupos.items():
            g["bancada"] = bancada.get(chave, g["usuarios"]) or 1
            g["media"] = round(g["consumo"] / g["bancada"])
            result.append(g)
        return sorted(result, key=lambda g: g["consumo"], reverse=True)

    comparativo = [
        _resumo_semestre(s, clientes_por_sem.get(s["id"], []), total_deputados) for s in ordem
    ]

    def publico(info: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if info is None:
            return None
        return {k: v for k, v in info.items() if not k.startswith("_")}

    return {
        "tipo": tipo,
        "semestre": publico(sem),
        "comparado": publico(comparado),
        "semestres": [
            {"id": s["id"], "rotulo": s["rotulo"], "atual": s["atual"]} for s in reversed(ordem)
        ],
        "total_deputados": total_deputados,
        "deputados_sem_vinculo": sem_vinculo,
        "kpis": kpis,
        "evolucao": _evolucao(sem, comparado, diario, total_deputados),
        "top_deputados": top_deputados,
        "faixas_uso": faixas,
        "participacao": participacao,
        "por_orgao": orgaos[:TOP_ORGAOS],
        "por_produto": por_produto,
        "por_partido": agrupar("partido"),
        "por_uf": agrupar("uf"),
        "comparativo": comparativo,
    }


# Regras de consumo compartilhadas com o controle de saldo (cliente_cota_service).
_SEM_EXPR = SEMESTRE_EXPR
_CGRAF_EXPR = CGRAF_EXPR
_from_validas = from_protocolos_validos

_JOIN_DETALHES = """
LEFT JOIN tabDetalhesServico AS d
    ON d.NroProtocoloLinkDet = p.NroProtocolo AND d.AnoProtocoloLinkDet = p.AnoProtocolo"""


_SQL_LIMITES = "SELECT Ano, NumeroSemestre, LimiteOsDeputado, LimiteSpDeputado FROM tabCotaSemestre"

_SQL_CLIENTES = f"""
SELECT
    {_SEM_EXPR} AS SemestreID,
    p.CodUsuarioLink,
    p.CategoriaLink,
    p.NomeUsuario,
    p.NomeUsuario AS SolicitanteExibicao,
    SUM(CASE WHEN p.NroProtocolo < 5000 THEN p.CotaRepro ELSE 0 END) AS ConsumoOs,
    SUM(CASE WHEN p.NroProtocolo >= 5000 THEN p.CotaRepro ELSE 0 END) AS ConsumoSp
{_from_validas()}
GROUP BY SemestreID, p.CodUsuarioLink, p.CategoriaLink, p.NomeUsuario
"""

_SQL_DIARIO = f"""
SELECT
    {_SEM_EXPR} AS SemestreID,
    DATE(p.DataEntrada) AS DataEntrada,
    IF(p.NroProtocolo >= 5000, 'sp', 'os') AS Tipo,
    IF(LOWER(TRIM(p.CategoriaLink)) LIKE 'deputad%%', 1, 0) AS deputado,
    IF({_CGRAF_EXPR}, 1, 0) AS cgraf,
    SUM(p.CotaRepro) AS valor,
    COUNT(*) AS qtd
{_from_validas()}
  AND {_SEM_EXPR} IN %(ids)s
GROUP BY SemestreID, DATE(p.DataEntrada), Tipo, deputado, cgraf
"""

_SQL_PRODUTOS = f"""
SELECT
    NULLIF(TRIM(d.TipoPublicacaoLink), '') AS produto,
    IF(p.NroProtocolo >= 5000, 'sp', 'os') AS Tipo,
    SUM(p.CotaRepro) AS valor,
    COUNT(*) AS qtd
{_from_validas(_JOIN_DETALHES)}
  AND {_SEM_EXPR} = %(sem)s
GROUP BY produto, Tipo
"""

_SQL_OPS = f"""
SELECT
    p.NroProtocolo AS nr,
    p.AnoProtocolo AS ano,
    DATE(p.DataEntrada) AS data,
    p.NomeUsuario AS solicitante,
    NULLIF(TRIM(d.Titulo), '') AS titulo,
    NULLIF(TRIM(d.TipoPublicacaoLink), '') AS produto,
    p.CotaRepro AS cota
{_from_validas(_JOIN_DETALHES)}
"""
_FILTRO_TIPO = {"os": " AND p.NroProtocolo < 5000", "sp": " AND p.NroProtocolo >= 5000"}
FILTROS_OPS = ("orgao", "deputado", "produto")


def listar_ops(
    *,
    semestre_id: int,
    filtro: str,
    tipo: str = "ambos",
    cod: Optional[str] = None,
    nome: Optional[str] = None,
    produto: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """OPs do semestre de um órgão, deputado ou produto (drill-down dos gráficos), da maior cota para a menor."""
    ano, numero = divmod(semestre_id, 10)
    if numero not in (1, 2) or ano < 2000:
        raise ValueError("Semestre inválido.")
    params: Dict[str, Any] = {
        "inicio": date(ano, 1 if numero == 1 else 7, 1),
        "fim": date(ano, 7, 1) if numero == 1 else date(ano + 1, 1, 1),
    }
    # Mesmos agrupamentos dos gráficos: órgão por (código, nome); deputado por código; produto pelo tipo.
    if filtro == "orgao" and nome:
        where = " AND p.CodUsuarioLink <=> %(cod)s AND p.NomeUsuario = %(nome)s"
        params.update(cod=cod or None, nome=nome)
    elif filtro == "deputado" and cod:
        # shortcut: deputado sem CodUsuarioLink (chave = nome normalizado) não tem drill-down; tratar se aparecer.
        where = " AND p.CodUsuarioLink = %(cod)s AND LOWER(TRIM(p.CategoriaLink)) LIKE 'deputad%%'"
        params["cod"] = cod
    elif filtro == "produto" and produto:
        if produto == PRODUTO_SEM_NOME:
            where = " AND NULLIF(TRIM(d.TipoPublicacaoLink), '') IS NULL"
        else:
            where = " AND TRIM(d.TipoPublicacaoLink) = %(produto)s"
            params["produto"] = produto
    else:
        raise ValueError("Filtro inválido.")
    sql = (
        _SQL_OPS
        + where
        + _FILTRO_TIPO.get(tipo, "")
        + " ORDER BY p.CotaRepro DESC, p.AnoProtocolo DESC, p.NroProtocolo DESC"
    )
    rows = db.execute_query(sql, params) or []
    return [
        {
            "nr": _int(r.get("nr")),
            "ano": _int(r.get("ano")),
            "data": r["data"].isoformat() if isinstance(r.get("data"), date) else r.get("data"),
            "solicitante": r.get("solicitante") or "",
            "titulo": r.get("titulo") or "",
            "produto": r.get("produto") or "",
            "cota": _int(r.get("cota")),
        }
        for r in rows
    ]


_SQL_DEPUTADOS_CAMARA = """
SELECT Nome, NomeNormalizado, NomeCivilNormalizado, SiglaPartido, SiglaUf, UrlFoto
FROM tabDeputadosCamara
"""


def carregar_dashboard(
    *,
    semestre_id: Optional[int] = None,
    comparar_com: Optional[int] = None,
    tipo: str = "ambos",
) -> Dict[str, Any]:
    hoje = date.today()
    try:
        limites = db.execute_query(_SQL_LIMITES) or []
    except Exception:  # noqa: BLE001 - sem a tabela, valem os limites padrão
        limites = []
    semestres = semestres_calendario(hoje, limites)
    # Resolve semestre e comparação antes de ler o diário e os produtos.
    previa = montar_dashboard(
        semestres=semestres,
        clientes=[],
        diario=[],
        produtos=[],
        deputados_camara=[],
        semestre_id=semestre_id,
        comparar_com=comparar_com,
        tipo=tipo,
        hoje=hoje,
    )
    sem_id = previa["semestre"]["id"]
    comp_id = previa["comparado"]["id"] if previa["comparado"] else None
    periodo = {"inicio": semestres[0]["DataInicio"], "fim": date(hoje.year + 1, 1, 1)}
    try:
        deputados_camara = db.execute_query(_SQL_DEPUTADOS_CAMARA) or []
    except Exception:  # noqa: BLE001 - tabela da Câmara ausente não impede o dashboard
        deputados_camara = []
    ids = tuple(i for i in (sem_id, comp_id) if i)
    return montar_dashboard(
        semestres=semestres,
        clientes=db.execute_query(_SQL_CLIENTES, periodo) or [],
        diario=db.execute_query(_SQL_DIARIO, {**periodo, "ids": ids}) or [],
        produtos=db.execute_query(_SQL_PRODUTOS, {**periodo, "sem": sem_id}) or [],
        deputados_camara=deputados_camara,
        semestre_id=sem_id,
        comparar_com=comp_id,
        tipo=tipo,
        hoje=hoje,
    )
