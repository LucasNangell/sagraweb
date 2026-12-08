"""
Campos Calc* e TiragemSolicitada para tabDetalhesServico (MySQL e réplica MDB).

Regras de negócio (as mesmas do formulário de detalhes do Access, CalcularCotaTiragem):
o Access calcula ``Soma = Σ(CalcQtdCores_i × CalcPgs_i) × ModelosArq`` e
``cota por exemplar = Soma / CoeficienteA4``. Para a sugestão do Access bater com a cota da
Web, a Web grava:
- CalcPgs1..3: páginas impressas da linha (CAPA / MIOLO / ENCARTE).
- CalcQtdCores1..3: Deputado com 0 < OS < 5000 conta tinta especial, múltiplas cores e
  cor indefinida ×4; preto e sem tinta ×1. Demais categorias e papelaria contam sempre ×1.
  Componente misto vira layout por fator (linha 1 = cor ×4, linha 2 = P/B ×1).
- CalcCor1..3: texto de cores da linha (tech spec ou CoresDescricao).
- CoeficienteA4: coeficiente usado na cota da Web (1 casa decimal, como o front).
- TiragemSolicitada: tiragem pretendida (campo op_tiragem_pret / TiragemSolicitada).
"""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any, Dict, Optional

COMPONENT_SLOT_ORDER = ("CAPA", "MIOLO", "ENCARTE")
# A Web nunca apaga Calc* no MDB: cálculo vazio = preservar o valor existente.
WEB_PROTECTED_FROM_CLEAR = (
    "CalcPgs1",
    "CalcQtdCores1",
    "CalcCor1",
    "CalcPgs2",
    "CalcQtdCores2",
    "CalcCor2",
    "CalcPgs3",
    "CalcQtdCores3",
    "CalcCor3",
    "CoeficienteA4",
)
_COMPONENT_LABELS = {
    "CAPA": ("Capa", "capa"),
    "MIOLO": ("Miolo", "miolo"),
    "ENCARTE": ("Encarte", "encarte"),
}
_CORES_XY_RE = re.compile(r"(\d)\s*[xX×/]\s*(\d)")


def _to_float(value: Any) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


PAPELARIA_OS_MIN = 5000


def is_papelaria_os(nro: int) -> bool:
    return int(nro) >= PAPELARIA_OS_MIN


def cota_protocolo_column(nro: int) -> str:
    """Coluna de cota estimada em tabProtocolos (OS e SP usam CotaRepro)."""
    return "CotaRepro"


def parse_cota_repro_value(value: Any) -> Optional[int]:
    """Converte Cota Estimada (decimal) para inteiro (CotaRepro)."""
    if value is None or value == "":
        return None
    try:
        normalized = str(value).strip().replace(",", ".")
        return int(math.ceil(float(normalized)))
    except (TypeError, ValueError):
        return None


def cota_repro_from_calculos(calculos: Any) -> Optional[int]:
    if calculos is None:
        return None
    cal: Dict[str, Any] = {}
    if hasattr(calculos, "model_dump"):
        cal = calculos.model_dump()
    elif isinstance(calculos, dict):
        cal = calculos
    return parse_cota_repro_value(cal.get("cota_total"))


def _to_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        n = int(float(str(value).strip().replace(",", ".")))
        return n
    except (TypeError, ValueError):
        return None


# Sangria de 5 mm em cada lateral: +10 mm em altura e em largura no coef A4.
COEF_A4_SANGRIA_LATERAL_MM = 5
COEF_A4_SANGRIA_EIXO_MM = COEF_A4_SANGRIA_LATERAL_MM * 2


def calculate_coef_a4(altura_mm: Any, largura_mm: Any) -> float:
    """Coeficiente A4 = área A4 / área do formato com sangria (mm²)."""
    area_a4 = 210 * 297
    h = _to_float(altura_mm)
    w = _to_float(largura_mm)
    if h <= 0 or w <= 0:
        return 0.0
    area_prod = (h + COEF_A4_SANGRIA_EIXO_MM) * (w + COEF_A4_SANGRIA_EIXO_MM)
    if area_prod <= 0:
        return 0.0
    return area_a4 / area_prod


def parse_impressao(cores: Optional[str]) -> Optional[tuple[int, int]]:
    if not cores or not str(cores).strip():
        return None
    match = _CORES_XY_RE.search(str(cores).replace(" ", ""))
    if not match:
        return None
    frente, verso = int(match.group(1)), int(match.group(2))
    if frente < 1 or frente > 4 or verso < 0 or verso > 4:
        return None
    return frente, verso


def printed_pages_for_cota(
    pages: int,
    *,
    impressao: Optional[str] = None,
    cores_link: Optional[str] = None,
    cores_desc: Optional[str] = None,
    verso_em_branco: bool = False,
) -> int:
    pages = max(0, int(pages or 0))
    parsed = parse_impressao(impressao)
    if parsed is not None:
        return math.ceil(pages / 2) if parsed[1] == 0 else pages
    if verso_em_branco:
        return math.ceil(pages / 2)
    parsed_cores = parse_impressao(cores_link) or parse_impressao(cores_desc)
    if parsed_cores is not None and parsed_cores[1] == 0:
        return math.ceil(pages / 2)
    return pages


def classify_cores_kind(cores: Optional[str]) -> Optional[str]:
    """Retorna 'PB', 'COLOR' ou None."""
    c = (cores or "").strip().upper()
    if not c:
        return None
    parsed = parse_impressao(c)
    if parsed is not None:
        frente, verso = parsed
        if frente >= 4 or verso >= 4:
            return "COLOR"
        if frente == 1 and verso <= 1:
            return "PB"
        return None
    if (
        "P/B" in c
        or " PB" in c
        or c.startswith("PB")
        or "1X1" in c
        or "1X0" in c
        or "1/1" in c
        or "1/0" in c
        or c == "PRETO"
        or "PRETO" in c
        or "RELEV" in c
    ):
        return "PB"
    if "4" in c or "CMYK" in c or "POLIC" in c or "COLOR" in c:
        return "COLOR"
    return None


def _normalize_quota_text(texto: Any) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", str(texto or ""))
        if unicodedata.category(c) != "Mn"
    ).strip().upper()


def classificar_cor_cota(texto: Optional[str]) -> Optional[str]:
    """Classe exclusiva da cota; não altera a classificação legada de impressão."""
    text = _normalize_quota_text(texto)
    if not text or text in ("DIVERSAS", "DIVERSOS"):
        return None
    parsed = parse_impressao(text)
    nome = _CORES_XY_RE.sub("", text).strip()
    # P/B é uma única tinta; outras combinações de nomes indicam múltiplas tintas.
    combinacao = re.search(r"[+/]", nome.replace("P/B", "PB"))
    if (parsed and max(parsed) >= 2) or combinacao or re.search(
        r"POLIC|CMYK|DUAS\s+CORES|COLOR", text
    ) or text == "COR":
        return "MULTI"
    if re.search(r"RELEV|SEM\s+COR", text) or nome in ("BRANCO", "EM BRANCO"):
        return "SEM_TINTA"
    if nome in ("PRETO", "PB", "P/B") or (parsed and not nome):
        return "PRETO"
    return "ESPECIAL"


def _quota_bucket(kind: Optional[str]) -> str:
    if kind in ("PRETO", "SEM_TINTA"):
        return "pb"
    if kind in ("ESPECIAL", "MULTI"):
        return "color"
    return "outras"


def _is_polychrome(texto: Optional[str]) -> bool:
    parsed = parse_impressao(texto)
    return bool(
        (parsed and max(parsed) >= 4)
        or re.search(r"POLIC|CMYK", _normalize_quota_text(texto))
    )


def _parse_cores_descricao(cores_descricao: Optional[str]) -> Dict[str, str]:
    """Extrai texto de cores por componente a partir de CoresDescricao agregada."""
    out: Dict[str, str] = {t: "" for t in COMPONENT_SLOT_ORDER}
    if not cores_descricao:
        return out
    normalized = str(cores_descricao).replace("\r\n", "\n").replace("\r", "\n")
    chunks: list[str] = []
    for line in normalized.replace("|", "\n").split("\n"):
        part = line.strip()
        if part:
            chunks.append(part)
    for part in chunks:
        for tipo in COMPONENT_SLOT_ORDER:
            for label, _key in [_COMPONENT_LABELS[tipo]]:
                prefix = f"{label}:"
                if part.lower().startswith(prefix.lower()):
                    out[tipo] = part.split(":", 1)[1].strip()
                    break
    return out


def _component_pages_from_calculos(calculos: Dict[str, Any]) -> Dict[str, Dict[str, int]]:
    """Páginas color/PB por tipo a partir do payload Calculos."""
    keys = {
        "CAPA": ("capa_color", "capa_pb"),
        "MIOLO": ("miolo_color", "miolo_pb"),
        "ENCARTE": ("encarte_color", "encarte_pb"),
    }
    result: Dict[str, Dict[str, int]] = {}
    for tipo, (k_color, k_pb) in keys.items():
        result[tipo] = {
            "color": _to_int(calculos.get(k_color)) or 0,
            "pb": _to_int(calculos.get(k_pb)) or 0,
        }
    return result


def _lote_get(lote: Any, key: str) -> Any:
    if isinstance(lote, dict):
        return lote.get(key)
    return getattr(lote, key, None)


def _comp_get(comp: Any, key: str) -> Any:
    if isinstance(comp, dict):
        return comp.get(key)
    return getattr(comp, key, None)


def _lote_cota_allocation(lote: Any, *, verso_em_branco: bool) -> tuple[Dict[str, int], int]:
    """Baldes da cota e páginas ×4 que são efetivamente policromia."""
    pages = _to_int(_lote_get(lote, "paginas")) or 0
    impressao = _lote_get(lote, "impressao")
    cores_link = _lote_get(lote, "cores_link")
    cores_desc = _lote_get(lote, "cores_desc")
    printed = printed_pages_for_cota(
        pages,
        impressao=impressao,
        cores_link=cores_link,
        cores_desc=cores_desc,
        verso_em_branco=verso_em_branco,
    )
    cores = str(cores_link or "").strip() or str(cores_desc or "").strip()
    kind = classificar_cor_cota(cores)
    parsed = parse_impressao(impressao) or parse_impressao(cores_link) or parse_impressao(cores_desc)
    nome = _CORES_XY_RE.sub("", _normalize_quota_text(cores)).strip()
    especial = bool(nome) and kind in ("ESPECIAL", "MULTI")
    policromia = bool(re.search(r"POLIC|CMYK", _normalize_quota_text(cores)))
    buckets = {"color": 0, "pb": 0, "outras": 0}
    poly_pages = 0
    if parsed:
        frente, verso = parsed
        lados = [(frente, printed)] if verso == 0 else [
            (frente, math.ceil(printed / 2)), (verso, math.floor(printed / 2)),
        ]
        for tintas, pgs in lados:
            bucket = "color" if tintas >= 2 or especial else "pb"
            buckets[bucket] += pgs
            if bucket == "color" and (tintas >= 4 or policromia):
                poly_pages += pgs
    else:
        bucket = _quota_bucket(kind)
        buckets[bucket] = printed
        if bucket == "color" and policromia:
            poly_pages = printed
    return buckets, poly_pages


def _lote_cota_pages(lote: Any, *, verso_em_branco: bool = False) -> Dict[str, int]:
    return _lote_cota_allocation(lote, verso_em_branco=verso_em_branco)[0]


def _component_pages_from_techspec(
    techspec: Any, *, polychrome_pages: Optional[Dict[str, int]] = None,
) -> Dict[str, Dict[str, int]]:
    """Páginas impressas color / PB / sem tipo ("outras") por componente."""
    result: Dict[str, Dict[str, int]] = {
        t: {"color": 0, "pb": 0, "outras": 0} for t in COMPONENT_SLOT_ORDER
    }
    if not techspec:
        return result
    componentes = getattr(techspec, "componentes", None)
    if componentes is None and isinstance(techspec, dict):
        componentes = techspec.get("componentes") or []

    def _somar(comp: Any, tipo: str) -> Dict[str, int]:
        lotes = _comp_get(comp, "lotes") or []
        verso_em_branco = bool(_comp_get(comp, "verso_em_branco"))
        soma = {"color": 0, "pb": 0, "outras": 0}
        poly = 0
        for lote in lotes or []:
            buckets, lote_poly = _lote_cota_allocation(lote, verso_em_branco=verso_em_branco)
            for bucket, pages in buckets.items():
                soma[bucket] += pages
            poly += lote_poly
        if polychrome_pages is not None:
            polychrome_pages[tipo] = poly
        return soma

    for comp in componentes or []:
        tipo = str(_comp_get(comp, "tipo") or "").upper()
        if tipo in result:
            result[tipo] = _somar(comp, tipo)

    if not any(sum(result[t].values()) for t in COMPONENT_SLOT_ORDER):
        # Componente genérico (sem CAPA/MIOLO/ENCARTE): ocupa a linha do MIOLO.
        for comp in componentes or []:
            tipo = str(_comp_get(comp, "tipo") or "").upper()
            if tipo in result:
                continue
            soma = _somar(comp, "MIOLO")
            if sum(soma.values()):
                result["MIOLO"] = soma
                break
    return result


def _primary_cores_from_techspec_component(comp: Any) -> str:
    """Cor do componente para CalcCor: catálogo do lote, texto livre ou a impressão (N/M).

    "Diversas"/"Diversos" só existem no nível da OS — um lote com esse valor (herdado de
    leitura antiga dos memos) não define a cor do componente.
    """
    lotes = getattr(comp, "lotes", None)
    if lotes is None and isinstance(comp, dict):
        lotes = comp.get("lotes") or []
    fallback = ""
    for lote in lotes or []:
        for key in ("cores_link", "cores_desc"):
            value = _lote_get(lote, key)
            text = str(value).strip() if value else ""
            if text and text.lower() not in ("diversas", "diversos"):
                return text
        if not fallback:
            imp = parse_impressao(str(_lote_get(lote, "impressao") or ""))
            if imp is not None:
                frente, verso = imp
                if frente >= 4 or verso >= 4:
                    fallback = "Policromia"
                elif frente == 1:
                    fallback = "Preto"
    return fallback


def _cores_text_per_component(
    techspec: Any,
    cores_descricao: Optional[str],
    cores_fallback: Optional[str],
) -> Dict[str, str]:
    parsed = _parse_cores_descricao(cores_descricao)
    if not techspec:
        return {t: parsed.get(t) or (cores_fallback or "") for t in COMPONENT_SLOT_ORDER}

    componentes = getattr(techspec, "componentes", None)
    if componentes is None and isinstance(techspec, dict):
        componentes = techspec.get("componentes") or []

    by_tipo: Dict[str, str] = {t: "" for t in COMPONENT_SLOT_ORDER}
    for comp in componentes or []:
        tipo = (getattr(comp, "tipo", None) or (comp.get("tipo") if isinstance(comp, dict) else "") or "").upper()
        if tipo in by_tipo:
            by_tipo[tipo] = _primary_cores_from_techspec_component(comp)

    for tipo in COMPONENT_SLOT_ORDER:
        if not by_tipo[tipo]:
            by_tipo[tipo] = parsed.get(tipo) or (cores_fallback or "")

    if not by_tipo["MIOLO"]:
        for comp in componentes or []:
            tipo = (
                getattr(comp, "tipo", None)
                or (comp.get("tipo") if isinstance(comp, dict) else "")
                or ""
            ).upper()
            if tipo in by_tipo:
                continue
            cores_text = _primary_cores_from_techspec_component(comp)
            if cores_text:
                by_tipo["MIOLO"] = cores_text
                break

    return by_tipo


DEPUTADO_POLICROMIA_FATOR = 4


def is_deputado_os_quota_rule(categoria: Any, nro: Any) -> bool:
    """Mesma regra do front (isDeputadoOsQuotaRule): Deputado e OS reprográfica (< 5000)."""
    if _normalize_quota_text(categoria) != "DEPUTADO":
        return False
    n = _to_int(nro)
    return n is not None and 0 < n < PAPELARIA_OS_MIN


def round_coef_a4(coef: float) -> float:
    """Arredonda para 1 casa como ``Math.round(coef * 10) / 10`` do front (meio para cima)."""
    if not coef or not math.isfinite(coef) or coef <= 0:
        return 0.0
    return math.floor(coef * 10 + 0.5) / 10


def _cores_texts_from_form(cores: Optional[str], cores_descricao: Optional[str]) -> list[str]:
    componentes = _parse_cores_descricao(cores_descricao)
    return [cores or "", *(
        componentes.values() if any(componentes.values()) else [cores_descricao or ""]
    )]


def _cores_kind_from_form(cores: Optional[str], cores_descricao: Optional[str]) -> Optional[str]:
    """Como o front: tinta especial/múltipla vence preto/sem tinta."""
    kinds = {
        _quota_bucket(classificar_cor_cota(t))
        for t in _cores_texts_from_form(cores, cores_descricao)
    }
    if "color" in kinds:
        return "COLOR"
    if "pb" in kinds:
        return "PB"
    return None


def _preenchido(valor: Any) -> bool:
    return valor is not None and valor != "" and _to_float(valor) != 0


CALC_COR_MAX = 10  # tabDetalhesServico.CalcCorN: Texto(10) no MDB


def compute_detalhes_calc_fields(
    *,
    calculos: Optional[Any] = None,
    techspec: Optional[Any] = None,
    cores: Optional[str] = None,
    cores_descricao: Optional[str] = None,
    tiragem_solicitada: Optional[Any] = None,
    categoria: Optional[str] = None,
    nro: Optional[Any] = None,
    anterior: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Retorna dict com CalcPgs1..3, CalcQtdCores1..3, CalcCor1..3, CoeficienteA4 e
    TiragemSolicitada. Valor None = preservar o que já está gravado (COALESCE / null guard):
    sem páginas na Web, as linhas digitadas no Access ficam como estão.

    ``anterior`` é a linha atual de tabDetalhesServico: quando a Web calcula as linhas e uma
    linha que estava preenchida deixa de existir, ela é zerada (0 páginas × 0 cores) para o
    Access não somar páginas antigas.
    """
    cal: Dict[str, Any] = {}
    if calculos is not None:
        if hasattr(calculos, "model_dump"):
            cal = calculos.model_dump()
        elif isinstance(calculos, dict):
            cal = calculos
        else:
            cal = dict(calculos)

    coef = _to_float(cal.get("coef_a4"))
    if coef <= 0:
        coef = calculate_coef_a4(cal.get("altura_mm"), cal.get("largura_mm"))
    coef = round_coef_a4(coef)

    pages_cal = _component_pages_from_calculos(cal)
    polychrome_pages: Dict[str, int] = {}
    pages_spec = _component_pages_from_techspec(techspec, polychrome_pages=polychrome_pages)
    cores_by_tipo = _cores_text_per_component(techspec, cores_descricao, cores)
    deputado = is_deputado_os_quota_rule(categoria, nro)

    # Páginas por componente: tech spec (impressas) quando houver; senão o payload Calculos.
    componentes: Dict[str, Dict[str, int]] = {}
    for tipo in COMPONENT_SLOT_ORDER:
        spec = pages_spec.get(tipo) or {}
        if sum(spec.values()) > 0:
            componentes[tipo] = dict(spec)
        else:
            pcal = pages_cal.get(tipo) or {}
            componentes[tipo] = {
                "color": pcal.get("color", 0), "pb": pcal.get("pb", 0), "outras": 0,
            }
            polychrome_pages[tipo] = (
                componentes[tipo]["color"]
                if _is_polychrome(cores_by_tipo[tipo]) else 0
            )

    # linha (1..3) -> (páginas, qtd de cores, rótulo de cores ou None = texto do componente)
    linhas: Dict[int, tuple] = {}
    if deputado:
        # Páginas sem tipo seguem a OS; indefinidas contam ×4, como o front.
        destino = "pb" if _cores_kind_from_form(cores, cores_descricao) == "PB" else "color"
        color_texts = [
            t for t in _cores_texts_from_form(cores, cores_descricao)
            if _quota_bucket(classificar_cor_cota(t)) == "color"
        ]
        form_polychrome = bool(color_texts) and all(_is_polychrome(t) for t in color_texts)
        for tipo, pg in componentes.items():
            outras = pg.pop("outras", 0)
            pg[destino] += outras
            if destino == "color" and form_polychrome:
                polychrome_pages[tipo] = polychrome_pages.get(tipo, 0) + outras
        if any(pg["color"] and pg["pb"] for pg in componentes.values()):
            linhas[1] = (
                sum(pg["color"] for pg in componentes.values()),
                DEPUTADO_POLICROMIA_FATOR,
                "Policromia" if sum(polychrome_pages.values()) == sum(
                    pg["color"] for pg in componentes.values()
                ) else "Cor",
            )
            linhas[2] = (sum(pg["pb"] for pg in componentes.values()), 1, "P/B")
        else:
            for idx, tipo in enumerate(COMPONENT_SLOT_ORDER, start=1):
                pg = componentes[tipo]
                if pg["color"]:
                    linhas[idx] = (pg["color"], DEPUTADO_POLICROMIA_FATOR, None)
                elif pg["pb"]:
                    linhas[idx] = (pg["pb"], 1, None)
    else:
        for idx, tipo in enumerate(COMPONENT_SLOT_ORDER, start=1):
            total = sum(componentes[tipo].values())
            if total > 0:
                linhas[idx] = (total, 1, None)

    out: Dict[str, Any] = {}
    for idx, tipo in enumerate(COMPONENT_SLOT_ORDER, start=1):
        linha = linhas.get(idx)
        if linha is None:
            out[f"CalcPgs{idx}"] = None
            out[f"CalcQtdCores{idx}"] = None
            out[f"CalcCor{idx}"] = None
            continue
        paginas, qtd_cores, rotulo = linha
        cores_text = rotulo or (cores_by_tipo.get(tipo) or "").strip() or (cores or "").strip()
        out[f"CalcPgs{idx}"] = int(paginas)
        out[f"CalcQtdCores{idx}"] = int(qtd_cores)
        # CalcCor é Texto(10) no Access; o driver corta calado — corta aqui igual.
        out[f"CalcCor{idx}"] = cores_text[:CALC_COR_MAX] or None

    if linhas and anterior:
        for idx in range(1, len(COMPONENT_SLOT_ORDER) + 1):
            if idx in linhas:
                continue
            if _preenchido(anterior.get(f"CalcPgs{idx}")) or _preenchido(
                anterior.get(f"CalcQtdCores{idx}")
            ):
                out[f"CalcPgs{idx}"] = 0
                out[f"CalcQtdCores{idx}"] = 0

    out["CoeficienteA4"] = coef if coef > 0 else None
    out["TiragemSolicitada"] = _to_int(tiragem_solicitada)

    return out


def merge_calc_into_detalhes_row(row: Dict[str, Any], calc_fields: Dict[str, Any]) -> Dict[str, Any]:
    """Mescla campos calculados em dict de detalhes (para MDB)."""
    merged = dict(row)
    for key, value in calc_fields.items():
        if value is not None:
            merged[key] = value
    return merged
