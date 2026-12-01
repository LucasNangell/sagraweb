"""Impressos herdados do Access (relatórios do "OS Atual"), reproduzidos em HTML.

Cada impresso replica o relatório original: mesmo papel e margens (PrtMip), posições
em twips de cada controle, fontes, formatos e as regras de visibilidade do VBA.
O fundo dos formulários (WMF embutido no relatório) foi convertido em PNG e fica em
``templates/impresso_*.png``.

- ``guia``          relatProtEncaminhamento  Guia SECOG/SEDIR (Transporte de Trabalhos), A4
- ``checklist``     relatChecklist           Checklist (A4)
- ``boneca_ficha``  relatFichaOSboneca       Ficha de OS p/ boneca impressa, A5
- ``boneca_rs``     relatRScgrafBoneca       RS p/ boneca impressa, A5

O Access mostra o nº da OS conforme ``_tabChecagemInicial.BaseDePapelaria``; no SAGRA Web
as duas bases estão no mesmo MySQL e a faixa da OS (``is_papelaria_os``) faz esse papel.
"""

from __future__ import annotations

import base64
import datetime as _dt
import html
import logging
import math
import os
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Callable, Iterable, Optional, Sequence

from os_calc_fields import is_papelaria_os

logger = logging.getLogger(__name__)

MAX_OS_POR_IMPRESSO = 200

# Papel (twips): 1 mm = 56,6929 twips
A4 = (11906, 16838)
A5 = (8391, 11906)


@dataclass(frozen=True)
class TipoImpresso:
    chave: str
    permissao: str
    titulo: str


TIPOS: dict[str, TipoImpresso] = {
    "guia": TipoImpresso("guia", "ctx_imprimir_guia", "Guia SECOG/SEDIR"),
    "checklist": TipoImpresso("checklist", "ctx_imprimir_checklist", "Checklist"),
    "boneca_ficha": TipoImpresso("boneca_ficha", "ctx_imprimir_boneca_ficha", "Boneca - Ficha"),
    "boneca_rs": TipoImpresso("boneca_rs", "ctx_imprimir_boneca_rs", "Boneca - RS"),
}


class ImpressoError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# ---------------------------------------------------------------------------
# Elementos de página (coordenadas em twips, relativas à área útil da página)
# ---------------------------------------------------------------------------


@dataclass
class Texto:
    left: int
    top: int
    width: int
    height: int
    valor: Any
    size: float = 8
    weight: int = 400
    italic: bool = False
    underline: bool = False
    align: str = "left"
    cor: str = "#000000"
    fonte: str = "Arial"
    fundo: Optional[str] = None
    # Rótulo fixo: uma linha, sem corte (a métrica do navegador difere da do Access).
    rotulo: bool = False


@dataclass
class Retangulo:
    left: int
    top: int
    width: int
    height: int
    borda: Optional[str] = None
    borda_pt: float = 1
    fundo: Optional[str] = None


@dataclass
class Linha:
    left: int
    top: int
    width: int
    height: int
    cor: str = "#000000"
    pt: float = 1


@dataclass
class Imagem:
    left: int
    top: int
    width: int
    height: int
    src: str


@dataclass
class Pagina:
    papel: tuple[int, int]
    margens: tuple[int, int, int, int]  # top, right, bottom, left
    elementos: list = field(default_factory=list)

    def add(self, *items) -> None:
        self.elementos.extend(i for i in items if i is not None)


def deslocar(elementos: Iterable, dy: int) -> list:
    """Copia elementos de uma seção posicionando-a ``dy`` twips abaixo."""
    out = []
    for e in elementos:
        d = dict(e.__dict__)
        d["top"] = d["top"] + dy
        out.append(type(e)(**d))
    return out


# ---------------------------------------------------------------------------
# Formatação no estilo do Access (pt-BR)
# ---------------------------------------------------------------------------


def _vazio(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def as_bool(v: Any) -> bool:
    """Sim/Não do Access: no MySQL vem como texto '0'/'1' (ou -1/True)."""
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float, Decimal)):
        return v != 0
    return str(v).strip().lower() in ("1", "-1", "true", "sim", "s", "yes", "verdadeiro")


def _num(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float, Decimal)):
        return float(v)
    t = str(v).strip()
    if not t:
        return None
    try:
        return float(t.replace(".", "").replace(",", ".")) if "," in t else float(t)
    except ValueError:
        return None


def _arred(x: float) -> int:
    """Arredondamento de exibição do Format (metade para longe do zero)."""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


def _milhar(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def fmt_milhar(v: Any) -> str:
    """Format "#,###": zero e nulo ficam em branco."""
    n = _num(v)
    if n is None:
        return "" if v is None else str(v)
    i = _arred(n)
    return "" if i == 0 else _milhar(i)


def fmt_decimal(v: Any) -> str:
    """Format "#,##0.##"."""
    n = _num(v)
    if n is None:
        return ""
    cent = _arred(n * 100)
    inteiro, frac = divmod(abs(cent), 100)
    s = _milhar(inteiro)
    if frac:
        s += "," + f"{frac:02d}".rstrip("0")
    return ("-" if cent < 0 else "") + s


def fmt_zeros(v: Any, digitos: int) -> str:
    n = _num(v)
    return "" if n is None else str(int(n)).zfill(digitos)


def fmt_data(v: Any, ano4: bool = True) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, (_dt.date, _dt.datetime)):
        return v.strftime("%d/%m/%Y" if ano4 else "%d/%m/%y")
    return str(v)


def ano2(ano: Any) -> str:
    return str(ano or "")[-2:]


def fmt_cs(v: Any, zeros_esquerda: bool) -> str:
    """Format(CSnro, "#####/####") ou "00000/####": os 4 últimos dígitos são o ano."""
    if _vazio(v):
        return ""
    t = str(v).strip()
    if not t.isdigit():
        return t
    esq, ano = t[:-4], t[-4:]
    esq_n = str(int(esq)) if esq else ""
    if zeros_esquerda:
        esq_n = (esq_n or "0").zfill(5)
    return f"{esq_n}/{ano}"


def fmt_ramal(v: Any) -> str:
    """InputMask 0-0000 dos relatórios."""
    if _vazio(v):
        return ""
    t = str(v).strip()
    if t.isdigit() and len(t) == 5:
        return f"{t[0]}-{t[1:]}"
    return t


def txt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (_dt.date, _dt.datetime)):
        return fmt_data(v)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def access_color(c: int) -> str:
    """Cor do Access (BGR inteiro) → #rrggbb."""
    r, g, b = c & 0xFF, (c >> 8) & 0xFF, (c >> 16) & 0xFF
    return f"#{r:02x}{g:02x}{b:02x}"


BRANCO = access_color(16777215)
CINZA = access_color(12632256)  # #c0c0c0
CINZA_ESC = access_color(8421504)  # #808080
MARROM = access_color(13209)  # #993300


# ---------------------------------------------------------------------------
# Recursos (fundos PNG)
# ---------------------------------------------------------------------------


def _templates_dir() -> str:
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "templates")


_DATA_URI_CACHE: dict[str, str] = {}


def imagem_data_uri(nome: str) -> str:
    """PNG de ``templates/`` como data URI ("" se o arquivo não existir)."""
    if nome in _DATA_URI_CACHE:
        return _DATA_URI_CACHE[nome]
    path = os.path.join(_templates_dir(), nome)
    if not os.path.isfile(path):
        logger.warning("Fundo de impresso ausente: %s", path)
        return ""
    with open(path, "rb") as f:
        uri = "data:image/png;base64," + base64.b64encode(f.read()).decode("ascii")
    _DATA_URI_CACHE[nome] = uri
    return uri


FUNDO_RS = "impresso_rs_cgraf.png"
FUNDO_FICHA = "impresso_ficha_os.png"
FUNDO_CHECKLIST_SUP = "impresso_checklist_superior.png"
# Imagem inferior do checklist (ChecklistAccessInf-v8.wmf) é um arquivo vinculado ao
# relatório, não embutido no MDB. Coloque-a convertida em PNG com este nome.
FUNDO_CHECKLIST_INF = "impresso_checklist_inferior.png"


# ---------------------------------------------------------------------------
# Dados
# ---------------------------------------------------------------------------

OS_COLUNAS = """
    p.NroProtocolo, p.AnoProtocolo, p.DataEntrada, p.ProcessoSolicit, p.CSnro,
    p.CategoriaLink, p.CodigoRequisic, p.NomeUsuario, p.OrgInteressado, p.SiglaOrgao,
    p.Titular, p.GabSalaUsuario, p.RamalUsuario, p.ContatoTrab, p.ResponsavelGrafLink,
    p.EntregaFormaLink, p.EntregPrazoLink, p.EntregData, p.EntregPeriodo,
    p.CotaRepro, p.CotaCartao, p.DebitarCGRAF,
    d.ElemGrafBrasao, d.ElemGrafTimbre, d.ElemGrafArteGab, d.ElemGrafAssinatura,
    d.ElemGrafCarimbo, d.InsumosFornecidos, d.MaterialFornecido, d.ModeloDobra,
    d.Fotolito, d.ProvaImpressa, d.TipoPublicacaoLink, d.Titulo, d.MaquinaLink, d.Pags,
    d.Tiragem, d.CotaTotal, d.FormatoLink, d.PapelLink, d.PapelDescricao, d.FrenteVerso,
    d.Cores, d.CoresDescricao, d.DescAcabamento, d.Observ, d.ModelosArq
"""


def parse_lista_os(valores: Sequence[str]) -> list[tuple[int, int]]:
    """``["2026-1932", "2026-1933,2026-5001"]`` → [(1932, 2026), ...] sem repetir."""
    pares: list[tuple[int, int]] = []
    for bruto in valores or []:
        for item in str(bruto).split(","):
            item = item.strip()
            if not item:
                continue
            partes = item.replace("/", "-").split("-")
            if len(partes) != 2 or not all(p.strip().isdigit() for p in partes):
                raise ImpressoError(400, f"OS inválida: {item!r} (use ano-número).")
            ano, nro = int(partes[0]), int(partes[1])
            if ano < 1900 or nro <= 0:
                raise ImpressoError(400, f"OS inválida: {item!r} (use ano-número).")
            if (nro, ano) not in pares:
                pares.append((nro, ano))
    if not pares:
        raise ImpressoError(400, "Informe ao menos uma OS.")
    if len(pares) > MAX_OS_POR_IMPRESSO:
        raise ImpressoError(400, f"Máximo de {MAX_OS_POR_IMPRESSO} OS por impressão.")
    return pares


def _where_pares(pares: Sequence[tuple[int, int]], col_nro: str, col_ano: str):
    cond = " OR ".join(f"({col_nro} = %s AND {col_ano} = %s)" for _ in pares)
    params: list[int] = []
    for nro, ano in pares:
        params.extend((nro, ano))
    return f"({cond})", tuple(params)


def carregar_os(db_obj, pares: Sequence[tuple[int, int]]) -> list[dict]:
    """Linhas de consProtocolosComDetalhes na ordem pedida (+ ``_midias``)."""
    where, params = _where_pares(pares, "p.NroProtocolo", "p.AnoProtocolo")
    rows = db_obj.execute_query(
        f"SELECT {OS_COLUNAS} FROM tabProtocolos p "
        "LEFT JOIN tabDetalhesServico d ON p.NroProtocolo = d.NroProtocoloLinkDet "
        "AND p.AnoProtocolo = d.AnoProtocoloLinkDet "
        f"WHERE {where}",
        params,
    ) or []
    por_os = {(int(r["NroProtocolo"]), int(r["AnoProtocolo"])): dict(r) for r in rows}
    faltando = [f"{n}/{a}" for n, a in pares if (n, a) not in por_os]
    if faltando:
        raise ImpressoError(404, "OS não encontrada: " + ", ".join(faltando))

    where_m, params_m = _where_pares(pares, "NroProtocoloLinkMidia", "AnoProtocoloLinkMidia")
    midias = db_obj.execute_query(
        "SELECT NroProtocoloLinkMidia AS nro, AnoProtocoloLinkMidia AS ano, COUNT(*) AS n "
        f"FROM tabMidiaDigital WHERE {where_m} "
        "GROUP BY NroProtocoloLinkMidia, AnoProtocoloLinkMidia",
        params_m,
    ) or []
    for m in midias:
        chave = (int(m["nro"]), int(m["ano"]))
        if chave in por_os:
            por_os[chave]["_midias"] = int(m["n"] or 0)
    return [por_os[p] for p in pares]


def carregar_guia(db_obj, pares: Sequence[tuple[int, int]]) -> list[dict]:
    """consProtocolosUltAndamento: OS, usuário e setor do último andamento."""
    where, params = _where_pares(pares, "p.NroProtocolo", "p.AnoProtocolo")
    rows = db_obj.execute_query(
        "SELECT p.NroProtocolo, p.AnoProtocolo, p.NomeUsuario, a.SetorLink "
        "FROM tabProtocolos p LEFT JOIN tabAndamento a "
        "ON a.NroProtocoloLink = p.NroProtocolo AND a.AnoProtocoloLink = p.AnoProtocolo "
        "AND a.UltimoStatus = 1 "
        f"WHERE {where} ORDER BY p.AnoProtocolo, p.NroProtocolo",
        params,
    ) or []
    vistos: dict[tuple[int, int], dict] = {}
    for r in rows:  # agrupado por NroProtocolo como no relatório
        vistos.setdefault((int(r["NroProtocolo"]), int(r["AnoProtocolo"])), dict(r))
    faltando = [f"{n}/{a}" for n, a in pares if (n, a) not in vistos]
    if faltando:
        raise ImpressoError(404, "OS não encontrada: " + ", ".join(faltando))
    return list(vistos.values())


# ---------------------------------------------------------------------------
# Regras dos relatórios
# ---------------------------------------------------------------------------


def cota_rs_boneca(row: dict) -> Optional[float]:
    """relatRScgrafBoneca: cota por exemplar (tiragem fixa 1).

    txtCota = CotaRepro; com CotaCartao: Round(CotaTotal - CotaRepro) / 4; depois / Tiragem.
    """
    cota = _num(row.get("CotaRepro"))
    if row.get("CotaCartao") is not None:
        total = _num(row.get("CotaTotal"))
        cota = None if total is None else round(total - (cota or 0)) / 4
    tiragem = _num(row.get("Tiragem"))
    if cota is None or not tiragem:
        return None
    return cota / tiragem


def paginas_rs_boneca(cota: Optional[float]) -> str:
    if cota is None:
        return ""
    return fmt_milhar(cota) if float(cota).is_integer() else fmt_decimal(cota)


def cota_ficha_boneca(row: dict) -> str:
    """relatFichaOSboneca: txtCota = CotaRepro / Tiragem (0 sem cota)."""
    cota = _num(row.get("CotaRepro"))
    if cota is None:
        return "0"
    tiragem = _num(row.get("Tiragem"))
    if not tiragem:
        return ""
    return fmt_decimal(cota / tiragem)


def observ_com_insumos(row: dict) -> str:
    """[txtObs] & CrLf & [txtSeparaInsumo] & CrLf & [txtInsumos]."""
    obs = txt(row.get("Observ"))
    insumos = txt(row.get("InsumosFornecidos"))
    sep = "------Insumos:------" if not _vazio(row.get("InsumosFornecidos")) else ""
    return f"{obs}\n{sep}\n{insumos}".rstrip("\n")


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------


def _t(left, top, width, height, valor, **kw) -> Texto:
    return Texto(left, top, width, height, valor, **kw)


def pagina_boneca_rs(row: dict) -> Pagina:
    nro = int(row["NroProtocolo"])
    papelaria = is_papelaria_os(nro)
    categoria = row.get("CategoriaLink")
    debitar = as_bool(row.get("DebitarCGRAF"))
    mesmo = True if row.get("CotaCartao") is not None else debitar
    oposto = not mesmo

    rot_categ, rot_gab, rot_dep = "Órgão.:", "Gab:", True
    if categoria == "Deputado":
        rot_categ, rot_gab, rot_dep = "Dep.:", "Gab.:", True
    elif categoria == "Mesa":
        rot_categ, rot_gab, rot_dep = "Órgão:", "", False
    elif categoria == "Orgao":
        rot_categ, rot_gab, rot_dep = "Órgão:", "Sigla:", False
    if debitar:
        rot_categ, rot_gab = "Órgão:", "Sigla:"
    rot_dep = rot_dep and mesmo

    cs = row.get("CSnro")
    cs_fmt = fmt_cs(cs, zeros_esquerda=True)
    rot_processo: Optional[str] = None
    cs2_visivel = papelaria
    cs2_valor = "PAPELARIA OFICIAL" if papelaria else cs_fmt
    if not _vazio(row.get("ProcessoSolicit")):
        rot_processo = "Processo:"
    elif not _vazio(cs):
        rot_processo = "CS:"
        cs2_visivel = True

    cota = cota_rs_boneca(row)
    ita = {"italic": True}
    p = Pagina(A5, (300, 300, 300, 300))
    p.add(Imagem(0, 0, 6067, 8618, imagem_data_uri(FUNDO_RS)))
    if not papelaria:
        p.add(
            _t(3853, 1380, 1026, 256, fmt_data(row.get("DataEntrada")), size=9, align="right"),
            _t(1288, 5865, 771, 330, fmt_zeros(nro, 4), size=11, align="right", **ita),
            _t(2053, 5865, 120, 315, "/", size=11, **ita),
            _t(2128, 5865, 459, 330, ano2(row.get("AnoProtocolo")), size=11, **ita),
        )
    p.add(
        _t(283, 1605, 645, 285, rot_gab, size=10, fonte="Tahoma"),
        _t(283, 1949, 750, 285, rot_categ, size=10, fonte="Tahoma"),
        _t(853, 2805, 666, 240, paginas_rs_boneca(cota), size=9, align="right"),
        _t(2068, 2805, 1146, 256, "1", size=9, align="right"),
        _t(3798, 2834, 1221, 240, fmt_milhar(cota), size=9, align="right"),
        _t(2950, 5445, 2151, 240, txt(row.get("ProcessoSolicit")), size=10, **ita),
        _t(405, 5895, 1050, 285, "Nº da OS:", size=10, weight=700, fonte="Tahoma", rotulo=True),
        _t(3658, 5865, 1371, 315, cs_fmt, size=11, align="right", **ita),
        _t(453, 6689, 4581, 240, txt(row.get("Titulo"))),
        _t(1695, 7003, 2661, 256, txt(row.get("TipoPublicacaoLink")), size=9, **ita),
    )
    if rot_processo:
        p.add(_t(1873, 5445, 1035, 285, rot_processo, size=10, align="right", **ita))
    if cs2_visivel:
        p.add(_t(3015, 5430, 1371, 270, cs2_valor, size=10, **ita))
    if row.get("CotaCartao") is not None:
        p.add(_t(1650, 5445, 3456, 240, txt(row.get("Titulo")), size=10, **ita))
    if mesmo:
        p.add(
            _t(988, 1605, 1815, 255, "Contador CGRAF", size=10, weight=700),
            _t(1018, 1965, 4050, 525, "Contador CGRAF (Papelaria e Cart. PB)", size=10, weight=700),
            _t(4483, 1710, 675, 255, "30272", size=9, weight=700, align="right"),
            _t(405, 7290, 945, 255, "Solicitante:", size=9),
            _t(1755, 7260, 3351, 466, txt(row.get("NomeUsuario")), size=9, **ita),
            _t(735, 7499, 906, 240, fmt_ramal(row.get("RamalUsuario")), align="right", **ita),
        )
    if rot_dep:
        p.add(_t(1365, 7275, 450, 255, "Dep.", size=9, **ita))
    if oposto:
        p.add(
            _t(1003, 1970, 4050, 525, txt(row.get("NomeUsuario")), size=10, weight=700),
            _t(4483, 1710, 675, 255, txt(row.get("CodigoRequisic")), size=9, weight=700, align="right"),
            _t(973, 1620, 1815, 225, txt(row.get("GabSalaUsuario")), size=10, weight=700),
            _t(973, 1620, 1815, 225, txt(row.get("SiglaOrgao")), size=10, weight=700),
        )
    return p


def pagina_boneca_ficha(row: dict) -> Pagina:
    nro = int(row["NroProtocolo"])
    papelaria = is_papelaria_os(nro)
    categoria = row.get("CategoriaLink")
    branco = {"cor": BRANCO, "weight": 700}

    mostra_sigla = mostra_titular = mostra_gab = True
    rot_gab = "Gab.:"
    if categoria == "Deputado":
        mostra_sigla = mostra_titular = False
        rot_gab = "Gabinete"
    elif categoria == "Orgao":
        mostra_titular = mostra_gab = False
        rot_gab = "Sigla"
    elif categoria == "Mesa":
        mostra_sigla = mostra_gab = False
        rot_gab = "Titular"

    p = Pagina(A5, (240, 262, 259, 259))
    p.add(Imagem(0, 0, 7655, 11057, imagem_data_uri(FUNDO_FICHA)))
    # Requisição
    if not papelaria:
        p.add(
            _t(180, 645, 1026, 256, fmt_data(row.get("DataEntrada")), size=9, align="right"),
            _t(5715, 570, 540, 420, "OS", size=16, weight=700),
            _t(6225, 555, 876, 420, fmt_zeros(nro, 5), size=14, align="right", **branco),
            _t(7065, 555, 165, 420, "/", size=16, **branco),
            _t(7110, 555, 444, 420, ano2(row.get("AnoProtocolo")), size=14, **branco),
        )
    else:
        p.add(_t(5715, 570, 540, 420, "CS", size=16, weight=700, underline=True))
    p.add(
        _t(930, 990, 450, 256, "Sim", size=9),
        _t(930, 1320, 450, 256, "Sim", size=9),
        _t(3405, 690, 1251, 240, cota_ficha_boneca(row), size=10),
        _t(4740, 1005, 735, 390, "Contador\nCGRAF" if as_bool(row.get("DebitarCGRAF")) else "Usuário"),
        _t(6120, 1215, 1320, 270, "1", size=11, align="right"),
    )
    if not _vazio(row.get("ProcessoSolicit")):
        p.add(_t(1890, 660, 1266, 256, txt(row.get("ProcessoSolicit")), size=9))
    if not _vazio(row.get("CSnro")):
        p.add(_t(1920, 1168, 1176, 255, fmt_cs(row.get("CSnro"), zeros_esquerda=False), size=9, align="right"))
    # Entidade solicitante
    p.add(
        _t(120, 2220, 921, 256, txt(categoria), size=9),
        _t(2205, 2220, 951, 256, txt(row.get("CodigoRequisic")), size=9),
        _t(4470, 2295, 3066, 900, txt(row.get("ContatoTrab")), size=9),
        _t(150, 2730, 4251, 466, txt(row.get("NomeUsuario")), size=9, **branco),
        _t(135, 3195, 1425, 195, rot_gab, size=7, weight=700, cor=MARROM),
        _t(3195, 3435, 906, 256, fmt_ramal(row.get("RamalUsuario")), size=9),
        _t(4545, 3435, 2976, 256, txt(row.get("OrgInteressado")), size=9),
    )
    if mostra_sigla:
        p.add(_t(135, 3435, 1026, 256, txt(row.get("SiglaOrgao")), size=9))
    if mostra_titular:
        p.add(_t(135, 3435, 2391, 256, txt(row.get("Titular")), size=9))
    if mostra_gab:
        p.add(_t(225, 3435, 606, 256, txt(row.get("GabSalaUsuario")), size=9))
    # Informações técnicas
    p.add(
        _t(135, 4410, 2391, 256, txt(row.get("TipoPublicacaoLink")), size=9, **branco),
        _t(2850, 4395, 1701, 256, txt(row.get("MaquinaLink")), size=9),
        _t(5370, 4410, 501, 256, fmt_milhar(row.get("Pags")), size=9, align="right"),
        _t(6630, 4410, 450, 256, "Sim" if as_bool(row.get("FrenteVerso")) else "Não", size=9),
        _t(135, 4920, 4926, 466, txt(row.get("Titulo")), size=9, **branco),
        _t(5235, 4935, 2271, 256, txt(row.get("FormatoLink")), size=9),
        _t(150, 5655, 1851, 256, txt(row.get("Cores")), size=9),
        _t(2130, 5655, 3066, 663, txt(row.get("CoresDescricao")), size=9),
        _t(5415, 5655, 2096, 1631, txt(row.get("DescAcabamento"))),
        _t(150, 6645, 1851, 256, txt(row.get("PapelLink")), size=9),
        _t(2130, 6630, 3066, 663, txt(row.get("PapelDescricao")), size=9),
        _t(75, 7665, 3296, 1961, observ_com_insumos(row)),
    )
    # Elementos gráficos / material entregue
    marcas = [
        (row.get("ElemGrafTimbre"), 3690, 7845, 765, "- Timbre"),
        (row.get("ElemGrafBrasao"), 3690, 8100, 780, "- Brasão"),
        (row.get("ElemGrafArteGab"), 3690, 8355, 1590, "- Arte do Gabinete"),
        (row.get("ElemGrafAssinatura"), 3690, 8610, 1380, "- Assinatura"),
        (row.get("ProvaImpressa"), 5715, 7860, 1665, "- Original Impresso"),
        (row.get("ModeloDobra"), 5685, 8115, 1620, "- Modelo de Dobra"),
        (row.get("MaterialFornecido"), 5685, 8370, 1755, "- Amostra de Papel"),
        (row.get("Fotolito"), 5685, 8625, 900, "- Fotolito"),
        (row.get("_midias", 0) > 0, 5685, 8880, 1410, "- Mídia Digital"),
    ]
    for flag, left, top, width, rotulo in marcas:
        if as_bool(flag):
            p.add(_t(left, top, width, 256, rotulo, size=9))
    if not _vazio(row.get("ElemGrafCarimbo")):
        p.add(
            _t(3690, 9060, 945, 270, "- Carimbo:", size=9),
            _t(3810, 9285, 1701, 270, txt(row.get("ElemGrafCarimbo")), size=9, weight=700),
        )
    # Dados de entrega
    p.add(
        _t(2100, 10185, 1251, 256, txt(row.get("EntregPrazoLink")), size=9),
        _t(90, 10680, 1851, 256, txt(row.get("EntregaFormaLink")), size=9),
    )
    if not _vazio(row.get("ResponsavelGrafLink")):
        p.add(_t(150, 10200, 1551, 256, txt(row.get("ResponsavelGrafLink")), size=9))
    if row.get("EntregData") is not None:
        p.add(_t(2100, 10650, 1131, 256, fmt_data(row.get("EntregData")), size=9))
    if not _vazio(row.get("EntregPeriodo")):
        p.add(_t(3401, 10651, 1056, 256, txt(row.get("EntregPeriodo")), size=9))
    return p


def pagina_checklist(row: dict, agora: _dt.datetime) -> Pagina:
    nro = int(row["NroProtocolo"])
    papelaria = is_papelaria_os(nro)
    cal = {"fonte": "Calibri"}
    branco = {"cor": BRANCO, "fonte": "Calibri"}

    p = Pagina(A4, (300, 355, 362, 360))
    # Cabeçalho da página (5725)
    p.add(
        Imagem(0, 0, 11146, 5670, imagem_data_uri(FUNDO_CHECKLIST_SUP)),
        _t(975, 390, 1236, 300, fmt_data(row.get("DataEntrada"), ano4=False), size=10, weight=700, align="right", **cal),
        _t(990, 795, 1251, 225, txt(row.get("ProcessoSolicit")), align="right", **cal),
        _t(4035, 390, 1131, 240, txt(row.get("ResponsavelGrafLink")), **cal),
        _t(3465, 795, 1701, 225, txt(row.get("EntregaFormaLink")), **cal),
        _t(5940, 420, 1146, 225, txt(row.get("EntregPrazoLink")), size=10, align="right", **branco),
        _t(6015, 795, 1041, 285, fmt_data(row.get("EntregData"), ano4=False), size=10, align="right", **cal),
        _t(9015, 195, 450, 405, "SP" if papelaria else "OS", size=16, weight=700,
           underline=papelaria, **cal),
        _t(9465, 225, 891, 330, fmt_zeros(nro, 5), size=13, weight=700, align="right", **branco),
        _t(10365, 225, 225, 345, "/", size=13, weight=700, **branco),
        _t(10485, 225, 396, 330, ano2(row.get("AnoProtocolo")), size=13, weight=700, **branco),
        _t(8280, 705, 501, 285, fmt_milhar(row.get("ModelosArq")), size=12, align="right", **cal),
        _t(9870, 690, 1026, 285, fmt_milhar(row.get("Tiragem")), size=12, align="right", **cal),
        _t(1215, 1335, 4476, 270, txt(row.get("NomeUsuario")), size=10, **branco),
        _t(1200, 1695, 4416, 225, txt(row.get("OrgInteressado")), size=10, **cal),
        _t(1185, 2040, 1146, 225, fmt_ramal(row.get("RamalUsuario")), **cal),
        _t(6750, 1305, 2781, 960, txt(row.get("ContatoTrab")), **cal),
        _t(1020, 2985, 2271, 285, txt(row.get("TipoPublicacaoLink")), size=10, **branco),
        _t(4380, 3000, 1371, 225, txt(row.get("MaquinaLink")), **cal),
        _t(6870, 2955, 396, 285, fmt_milhar(row.get("Pags")), align="center", **cal),
        _t(9615, 2955, 450, 255, "Sim" if as_bool(row.get("FrenteVerso")) else "Não", size=9, **cal),
        _t(1020, 3420, 4716, 270, txt(row.get("Titulo")), size=10, **branco),
        _t(6870, 3435, 3126, 225, txt(row.get("FormatoLink")), size=9, **cal),
        _t(225, 4170, 1701, 225, txt(row.get("Cores")), **cal),
        _t(2145, 4140, 2226, 615, txt(row.get("CoresDescricao")), **cal),
        _t(225, 4905, 1701, 225, txt(row.get("PapelLink")), **cal),
        _t(2145, 4875, 2226, 570, txt(row.get("PapelDescricao")), **cal),
        _t(4650, 4155, 2616, 1308, txt(row.get("DescAcabamento")), size=7, **cal),
        _t(7590, 4155, 3411, 1293, txt(row.get("Observ")), size=7, **cal),
    )
    originais = [
        (row.get("ProvaImpressa"), 1515, "Original Impresso"),
        (row.get("ModeloDobra"), 1695, "Modelo de Dobra"),
        (row.get("MaterialFornecido"), 1875, "Amostra do Papel"),
        (as_bool(row.get("Fotolito")) or row.get("_midias", 0) > 0, 2040, "Midia Digital"),
    ]
    for flag, top, rotulo in originais:
        if as_bool(flag):
            p.add(_t(9690, top, 1230, 210, rotulo, **cal))
    # Detalhe (10093): folha inferior vinculada ao relatório
    inferior = imagem_data_uri(FUNDO_CHECKLIST_INF)
    if inferior:
        p.add(
            Imagem(30, 5725, 11145, 10093, inferior),
            _t(225, 5725 + 570, 180, 210, "x", **cal),
        )
    # Rodapé da página (226), no pé da área útil
    rodape = A4[1] - 300 - 362 - 226
    p.add(_t(0, rodape, 11100, 225, f"Impresso em {agora.strftime('%d/%m/%Y %H:%M:%S')}",
             align="right", fonte="Tahoma"))
    return p


# --- Guia SECOG/SEDIR (relatProtEncaminhamento) ---------------------------------

GUIA_MARGENS = (259, 259, 262, 1134)
GUIA_ALTURA_UTIL = A4[1] - GUIA_MARGENS[0] - GUIA_MARGENS[2]
GUIA_CAB_RELATORIO = 2325
GUIA_CAB_PAGINA = 345
GUIA_LINHA = 394
GUIA_RODAPE_PAGINA = 340
GUIA_RODAPE_RELATORIO = 3382
GUIA_LARGURA = 8560
ROT = {"size": 10, "weight": 700, "rotulo": True}


def _guia_cabecalho_relatorio(encaminhado_por: str, para: str, agora: _dt.datetime, pagina_txt: str) -> list:
    return [
        _t(570, 450, 7785, 915, "Transporte de Trabalhos", size=24, weight=900, align="center",
           cor=BRANCO, fundo=CINZA),
        _t(4965, 1140, 3380, 255, pagina_txt, size=9, weight=700, align="right", cor=BRANCO),
        _t(766, 1515, 1815, 255, "Encaminhado por:", **ROT),
        _t(2655, 1530, 1875, 330, encaminhado_por, size=10),
        _t(5925, 1515, 570, 285, "Para:", **ROT),
        _t(6525, 1515, 1830, 345, para, size=10),
        _t(765, 1970, 585, 285, "Data:", **ROT),
        _t(1410, 1980, 1065, 330, agora.strftime("%d/%m/%Y"), size=10),
        _t(3764, 1998, 585, 285, "Hora:", **ROT),
        _t(4410, 1995, 615, 330, agora.strftime("%H:%M"), size=10),
    ]


def _guia_cabecalho_pagina() -> list:
    neg = {"size": 11, "weight": 900, "rotulo": True}
    return [
        Retangulo(0, 0, GUIA_LARGURA, GUIA_CAB_PAGINA, fundo=CINZA),
        _t(990, 60, 450, 285, "OS", **neg),
        _t(2025, 60, 2760, 255, "Nome do Usuário", **neg),
        _t(5895, 60, 690, 285, "Nome", **neg),
        _t(6870, 60, 1170, 255, "Destino", **neg),
    ]


def _guia_linha(row: dict) -> list:
    cinza = {"cor": CINZA, "pt": 2}
    return [
        _t(585, 30, 570, 315, fmt_zeros(row.get("NroProtocolo"), 4), size=10, weight=700, align="right"),
        _t(1140, 45, 135, 255, "/", size=10),
        _t(1230, 30, 510, 315, fmt_zeros(row.get("AnoProtocolo"), 4), size=10),
        _t(1936, 30, 3585, 315, txt(row.get("NomeUsuario")), size=10),
        _t(6849, 30, 1305, 330, txt(row.get("SetorLink")), size=10),
        Linha(1815, 0, 0, GUIA_LINHA, **cinza),
        Linha(5610, 0, 0, GUIA_LINHA, **cinza),
        Linha(6789, 0, 0, GUIA_LINHA, **cinza),
        Linha(570, 390, 7843, 0, **cinza),
    ]


def _guia_rodape_relatorio() -> list:
    cinza = {"cor": CINZA, "pt": 2}
    caixa = {"borda": CINZA_ESC, "borda_pt": 1}
    els: list = [
        Retangulo(0, 105, 8548, 461, fundo=CINZA),
        _t(570, 75, 1845, 225, "Material Fornecido", size=9, rotulo=True),
        _t(990, 285, 390, 315, "OS", size=11, weight=900, rotulo=True),
        _t(2025, 285, 2760, 255, "Nome do Usuário", size=11, weight=900, rotulo=True),
        _t(5205, 285, 930, 285, "Material", size=11, weight=900, rotulo=True),
        _t(6345, 315, 525, 255, "Visto", size=9, weight=900, rotulo=True),
        _t(6870, 300, 1170, 255, "Destino", size=11, weight=900, rotulo=True),
    ]
    for topo, rot in ((570, 615), (975, 1020), (1365, 1410)):
        els.append(_t(1125, rot, 135, 255, "/", size=10))
        for x in (1830, 4770, 6386, 6804):
            els.append(Linha(x, topo, 0, 394, **cinza))
    for y in (960, 1365, 1755):
        els.append(Linha(600, y, 7738, 0, **cinza))
    els += [
        _t(570, 2040, 1950, 255, "Total de Envelopes:", **ROT),
        Retangulo(2625, 1950, 969, 388, **caixa),
        _t(570, 2525, 1425, 285, "Recebido por:", **ROT),
        Retangulo(2625, 2460, 3579, 388, **caixa),
        _t(2640, 2655, 570, 210, "Assinat.", size=7, rotulo=True),
        _t(6360, 2520, 720, 285, "Ponto:", **ROT),
        Retangulo(7095, 2430, 1254, 403, **caixa),
        _t(570, 3045, 585, 285, "Data:", **ROT),
        Retangulo(1275, 2994, 624, 388, **caixa),
        _t(1899, 3042, 150, 285, "/", **ROT),
        Retangulo(2012, 2985, 624, 388, **caixa),
        _t(2635, 3042, 150, 285, "/", **ROT),
        Retangulo(2748, 2985, 624, 388, **caixa),
        _t(4050, 3042, 585, 285, "Hora:", **ROT),
        Retangulo(4785, 2994, 624, 388, **caixa),
        _t(5409, 3042, 150, 285, ":", **ROT),
        Retangulo(5522, 2985, 624, 388, **caixa),
    ]
    return els


def paginas_guia(rows: Sequence[dict], encaminhado_por: str, para: str, agora: _dt.datetime) -> list[Pagina]:
    """Paginação do Access: cabeçalho do relatório só na 1ª página, cabeçalho e
    rodapé de página em todas e o rodapé do relatório após a última OS."""
    limite = GUIA_ALTURA_UTIL - GUIA_RODAPE_PAGINA
    blocos: list[list[tuple[str, Any, int]]] = [[]]
    y = GUIA_CAB_RELATORIO + GUIA_CAB_PAGINA
    for row in rows:
        if y + GUIA_LINHA > limite:
            blocos.append([])
            y = GUIA_CAB_PAGINA
        blocos[-1].append(("linha", row, y))
        y += GUIA_LINHA
    if y + GUIA_RODAPE_RELATORIO > limite:
        blocos.append([])
        y = GUIA_CAB_PAGINA
    blocos[-1].append(("rodape", None, y))

    total = len(blocos)
    paginas = []
    for i, bloco in enumerate(blocos):
        pg = Pagina(A4, GUIA_MARGENS)
        topo_cab = 0
        if i == 0:
            pg.add(*_guia_cabecalho_relatorio(encaminhado_por, para, agora, f"Página 1/{total}"))
            topo_cab = GUIA_CAB_RELATORIO
        pg.add(*deslocar(_guia_cabecalho_pagina(), topo_cab))
        for kind, row, top in bloco:
            pg.add(*deslocar(_guia_linha(row) if kind == "linha" else _guia_rodape_relatorio(), top))
        pg.add(Retangulo(0, limite, GUIA_LARGURA, GUIA_RODAPE_PAGINA, fundo=CINZA))
        paginas.append(pg)
    return paginas


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------


LINE_HEIGHT = 1.15


def _pt(twips: float) -> str:
    return f"{twips / 20:.2f}pt"


def _render_elemento(e, imagens: dict[str, str]) -> str:
    base = f"left:{_pt(e.left)};top:{_pt(e.top)};width:{_pt(e.width)};height:{_pt(e.height)}"
    if isinstance(e, Imagem):
        if not e.src:
            return ""
        classe = imagens.setdefault(e.src, f"bg{len(imagens)}")
        return f'<div class="bg {classe}" style="{base}"></div>'
    if isinstance(e, Retangulo):
        st = base
        if e.fundo:
            st += f";background:{e.fundo}"
        if e.borda:
            st += f";border:{e.borda_pt}pt solid {e.borda}"
        return f'<div class="r" style="{st}"></div>'
    if isinstance(e, Linha):
        if e.width == 0:
            st = f"left:{_pt(e.left)};top:{_pt(e.top)};height:{_pt(e.height)};border-left:{e.pt}pt solid {e.cor}"
        else:
            st = f"left:{_pt(e.left)};top:{_pt(e.top)};width:{_pt(e.width)};border-top:{e.pt}pt solid {e.cor}"
        return f'<div class="l" style="{st}"></div>'
    valor = txt(e.valor)
    if not valor:
        return ""
    if e.rotulo:
        base += ";white-space:pre;overflow:visible"
    elif not e.fundo:
        # Como o Access: só linhas inteiras cabem na caixa (sem meia linha cortada).
        linha = e.size * 20 * LINE_HEIGHT
        linhas = max(1, int(e.height // linha))
        base = (
            f"left:{_pt(e.left)};top:{_pt(e.top)};width:{_pt(e.width)};"
            f"height:{_pt(min(e.height, linhas * linha) if linhas > 1 else linha)}"
        )
    st = (
        f"{base};font-family:'{e.fonte}',Arial,sans-serif;font-size:{e.size}pt;"
        f"font-weight:{e.weight};text-align:{e.align};color:{e.cor}"
    )
    if e.italic:
        st += ";font-style:italic"
    if e.underline:
        st += ";text-decoration:underline"
    if e.fundo:
        st += f";background:{e.fundo}"
    return f'<div class="t" style="{st}">{html.escape(valor)}</div>'


def render_html(titulo: str, paginas: Sequence[Pagina]) -> str:
    papel = paginas[0].papel
    w, h = papel
    corpo = []
    imagens: dict[str, str] = {}  # data URI → classe CSS (uma cópia por documento)
    for pg in paginas:
        mt, mr, mb, ml = pg.margens
        area = (
            f"left:{_pt(ml)};top:{_pt(mt)};width:{_pt(w - ml - mr)};height:{_pt(h - mt - mb)}"
        )
        itens = "".join(_render_elemento(e, imagens) for e in pg.elementos)
        corpo.append(f'<section class="pg"><div class="area" style="{area}">{itens}</div></section>')
    nome_papel = "A4" if papel == A4 else "A5"
    css_imagens = "\n".join(f".{c} {{ background-image: url({src}); }}" for src, c in imagens.items())
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{html.escape(titulo)}</title>
<style>
@page {{ size: {nome_papel} portrait; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #e5e5e5; }}
#paginas {{ width: {_pt(w)}; margin: 0 auto; padding: 8pt 0; }}
.pg {{ position: relative; width: {_pt(w)}; height: {_pt(h)}; background: #fff; overflow: hidden;
  margin: 0 auto 8pt; box-shadow: 0 1px 4px rgba(0,0,0,.35); }}
.area {{ position: absolute; }}
.area > * {{ position: absolute; }}
.bg {{ background-repeat: no-repeat; background-size: 100% 100%; }}
{css_imagens}
.t {{ overflow: hidden; white-space: pre-wrap; overflow-wrap: break-word; line-height: {LINE_HEIGHT};
  padding: 0 1.5pt; }}
.l {{ width: 0; height: 0; }}
@media print {{
  html, body {{ background: #fff; }}
  #paginas {{ zoom: 1 !important; padding: 0; width: auto; }}
  .pg {{ margin: 0; box-shadow: none; break-after: page; page-break-after: always; }}
  .pg:last-child {{ break-after: auto; page-break-after: auto; }}
  * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
}}
</style></head>
<body><div id="paginas">{"".join(corpo)}</div>
<script>
(function () {{
  var PT = 96 / 72, W = {w / 20} * PT, H = {h / 20} * PT, N = {len(paginas)};
  var box = document.getElementById('paginas');
  function ajustar(maxW, maxH) {{
    var s = Math.min(1, (maxW - 24) / W, N === 1 ? (maxH - 24) / H : 99);
    if (!(s > 0)) s = 1;
    box.style.zoom = String(s);
    var alto = N === 1 ? H * s + 24 : maxH;
    try {{
      window.parent.postMessage({{ type: 'sagra-ficha-preview-size', width: Math.ceil(W * s + 24),
        height: Math.ceil(alto) }}, '*');
    }} catch (e) {{}}
  }}
  window.addEventListener('message', function (ev) {{
    var d = ev.data;
    if (d && d.type === 'preview-resize' && d.maxWidth > 0) ajustar(d.maxWidth, d.maxHeight || window.innerHeight);
    if (d === 'print') {{ setTimeout(function () {{ window.print(); }}, 100); }}
  }});
}})();
</script>
</body></html>"""


# ---------------------------------------------------------------------------
# Ponto de entrada
# ---------------------------------------------------------------------------


def gerar_impresso(
    tipo: str,
    pares: Sequence[tuple[int, int]],
    *,
    encaminhado_por: str = "",
    para: str = "",
    db_obj=None,
    agora: Optional[_dt.datetime] = None,
) -> str:
    if tipo not in TIPOS:
        raise ImpressoError(404, f"Impresso desconhecido: {tipo}")
    if db_obj is None:
        from database import db as db_obj  # noqa: N813
    agora = agora or _dt.datetime.now()
    info = TIPOS[tipo]
    rotulo_os = ", ".join(f"{n}/{a}" for n, a in pares[:3]) + ("…" if len(pares) > 3 else "")
    titulo = f"{info.titulo} — OS {rotulo_os}"

    if tipo == "guia":
        rows = carregar_guia(db_obj, pares)
        paginas = paginas_guia(rows, (encaminhado_por or "").strip(), (para or "").strip(), agora)
        return render_html(titulo, paginas)

    rows = carregar_os(db_obj, pares)
    montar: Callable[[dict], Pagina]
    if tipo == "checklist":
        montar = lambda r: pagina_checklist(r, agora)  # noqa: E731
    elif tipo == "boneca_ficha":
        montar = pagina_boneca_ficha
    else:
        montar = pagina_boneca_rs
    return render_html(titulo, [montar(r) for r in rows])
