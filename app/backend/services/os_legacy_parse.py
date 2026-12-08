"""
Leitura dos campos técnicos legados do Access (tabDetalhesServico) para o TechSpec da Web.

O Access guarda papel, cores e acabamentos numa linha por OS:

- ``PapelLink`` (Texto 20) / ``Cores`` (Texto 16): valor de catálogo (combo do AntigaCore),
  "Diversos"/"Diversas" quando mistura, ou texto livre curto.
- ``PapelDescricao`` / ``CoresDescricao`` (Memo): livre; com vários componentes, uma linha por
  componente ("Capa: CF 250g", "Capa CF 250g", "Capa - CF 250g", "1ª e 4ª capas em Policromia").
- ``DescAcabamento`` (Memo): lista "- item" ou linhas livres.

Princípios deste leitor:

- Só preenche o lote com o que entende com segurança; o resto fica como observação livre
  (o formatador preserva essas linhas, então nada se perde).
- Nunca injeta "Diversos"/"Diversas" num lote — esses valores só existem no nível da OS.
- Todas as funções são puras (sem banco), exceto ``load_legacy_catalogs``.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

CRLF = "\r\n"
PAPEL_DIVERSOS = "Diversos"
CORES_DIVERSAS = "Diversas"
GENERICO_NOME = "Arquivo"
TIPO_LABELS = {"CAPA": "Capa", "MIOLO": "Miolo", "ENCARTE": "Encarte"}
COMPONENT_SLOT_ORDER = ("CAPA", "MIOLO", "ENCARTE")

# Catálogos de fallback (espelho do AntigaCore) quando o MySQL não responde.
_FALLBACK_PAPEIS = (
    "Diversos", "Normal", "ap 75gr AA", "ap 75gr BB", "ap 90gr", "ap 120gr", "ap 150gr",
    "ap 180gr", "ap 240gr", "Opaline 120gr", "Opaline 220gr", "Couché Fosco 90gr",
    "Couché Fosco 115gr B", "Couché Fosco 120gr", "Couché Fosco 170gr", "Couché Fosco 230gr",
    "Couché Fosco 250gr", "Couché Fosco 270gr", "Couché Fosco 300gr", "Couché Br 115gr",
    "Couché Brilho 90gr", "Linho Brilho 180gr", "Linho Fosco 180gr", "Reciclado 75gr",
    "Reciclado 90gr", "Reciclado 150gr", "Reciclado 180gr", "Cartão Magnu 400gr",
    "Cartão 350 gr", "Carbonado", "Craft",
)
_FALLBACK_CORES = (
    "Azul", "Diversas", "Duas Cores", "Policromia", "Pantone", "Preto", "Relev Seco", "Sem Cor",
)


# ---------------------------------------------------------------------------
# Normalização de texto
# ---------------------------------------------------------------------------

def strip_accents(text: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def norm_key(value: Any) -> str:
    """Chave de comparação: sem acento, minúscula, espaços colapsados, sem pontuação final."""
    if value is None:
        return ""
    text = strip_accents(str(value)).lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" .;,")


def normalize_crlf(value: Any) -> str:
    """Quebras no padrão do Access (CRLF), sem espaços finais nem linhas vazias nas bordas."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return CRLF.join(lines)


def split_memo_lines(value: Any) -> List[str]:
    text = normalize_crlf(value)
    if not text:
        return []
    return [ln for ln in text.split(CRLF)]


def papel_key(value: Any) -> str:
    """Chave de papel: unifica abreviações (CF, CB, AP) e gramatura (g/gr/grs)."""
    key = norm_key(value)
    if not key:
        return ""
    key = re.sub(r"([a-z])(\d)", r"\1 \2", key)
    key = re.sub(r"\bc\.?\s?f\.?(?=\s|$)", "couche fosco", key)
    key = re.sub(r"\bc\.?\s?b\.?(?=\s|$)", "couche brilho", key)
    key = re.sub(r"\bcouche br\b", "couche brilho", key)
    key = re.sub(r"\bcouche\s+fosc\b", "couche fosco", key)
    key = re.sub(r"(\d+)\s*(?:grs|gr|gramas|g/m2|g/m²|g)\b", r"\1gr", key)
    key = re.sub(r"(\d+)\s+gr\b", r"\1gr", key)
    return re.sub(r"\s+", " ", key).strip()


def is_diversos(value: Any) -> bool:
    return norm_key(value) in ("diversos", "diversas")


def is_generico_nome(nome: Any) -> bool:
    return norm_key(nome) in ("arquivo", "generico")


# ---------------------------------------------------------------------------
# Catálogos (tabpapel / tabcores no MySQL, espelho do AntigaCore)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LegacyCatalogs:
    papeis: Tuple[str, ...]
    cores: Tuple[str, ...]
    _papel_index: Dict[str, str] = field(default_factory=dict, compare=False, repr=False)
    _cores_index: Dict[str, str] = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def build(cls, papeis: Iterable[str], cores: Iterable[str]) -> "LegacyCatalogs":
        p = tuple(dict.fromkeys(s.strip() for s in papeis if s and str(s).strip()))
        c = tuple(dict.fromkeys(s.strip() for s in cores if s and str(s).strip()))
        p_index: Dict[str, str] = {}
        for name in p:
            if name.startswith("-"):
                continue  # separadores do combo ("- Estoque")
            p_index.setdefault(papel_key(name), name)
        c_index = {norm_key(name): name for name in c}
        return cls(p, c, p_index, c_index)

    def papel_canonico(self, value: Any) -> Optional[str]:
        return self._papel_index.get(papel_key(value)) if value else None

    def cor_canonica(self, value: Any) -> Optional[str]:
        return self._cores_index.get(norm_key(value)) if value else None


DEFAULT_CATALOGS = LegacyCatalogs.build(_FALLBACK_PAPEIS, _FALLBACK_CORES)

_CATALOG_TTL_S = 300.0
_catalog_lock = threading.Lock()
_catalog_cache: Optional[Tuple[float, LegacyCatalogs]] = None


def load_legacy_catalogs(*, force: bool = False) -> LegacyCatalogs:
    """Catálogos do MySQL com cache curto; em falha, usa o fallback embutido."""
    global _catalog_cache
    now = time.monotonic()
    with _catalog_lock:
        if not force and _catalog_cache and now - _catalog_cache[0] < _CATALOG_TTL_S:
            return _catalog_cache[1]
    try:
        from database import db

        papeis = [r.get("Papel") for r in (db.execute_query("SELECT Papel FROM tabpapel") or [])]
        cores = [r.get("Cor") for r in (db.execute_query("SELECT Cor FROM tabcores") or [])]
        catalogs = LegacyCatalogs.build(
            [p for p in papeis if p] or _FALLBACK_PAPEIS,
            [c for c in cores if c] or _FALLBACK_CORES,
        )
    except Exception as exc:  # pragma: no cover - depende do banco
        logger.warning("Catálogos tabpapel/tabcores indisponíveis; usando fallback: %s", exc)
        catalogs = DEFAULT_CATALOGS
    with _catalog_lock:
        _catalog_cache = (now, catalogs)
    return catalogs


# ---------------------------------------------------------------------------
# Rótulos de componente nas linhas dos memos
# ---------------------------------------------------------------------------

@dataclass
class LabeledLine:
    label: str            # rótulo de exibição ("Capa", "Miolo", "Guardas")
    tipo: Optional[str]   # CAPA / MIOLO / ENCARTE / GENERICO / None (nome livre conhecido)
    value: str            # texto após o rótulo (pode ser vazio: cabeçalho "Capa:")
    raw: str              # linha original

    @property
    def key(self) -> str:
        return norm_key(self.label)


_ORD = r"\s*[ªaº°]?\.?\s*"
_SEP = r"(?:\s*[:\-–]\s*|\s+(?:em\s+)?)"
_STANDARD_LABELS: Sequence[Tuple[str, str, str]] = (
    (rf"1{_ORD}(?:e|,|/|&)\s*4{_ORD}capas?", "CAPA", "Capa"),
    (r"capas?\s+1\s*(?:e|,|/)\s*4", "CAPA", "Capa"),
    # "Capa frontal/traseira/dura", "Capa e contracapa", "Capa e 2 pgs": não são o componente inteiro.
    (r"capas?(?!\s+(?:frontal|traseira|dura|e\b|\d))", "CAPA", "Capa"),
    (r"miolos?", "MIOLO", "Miolo"),
    (r"encartes?", "ENCARTE", "Encarte"),
    (r"arquivo|gen[eé]rico", "GENERICO", GENERICO_NOME),
)
_BULLET_RE = re.compile(r"^\s*[-•*]\s*")
_SUFFIX_RE = re.compile(r"^(?P<value>.+?)\s*\((?P<label>capas?|miolo|encartes?)\)\.?$", re.I)


def tipo_label(tipo: Optional[str]) -> str:
    return TIPO_LABELS.get((tipo or "").upper(), "")


def _match_label(text: str, known_labels: Sequence[str]) -> Optional[LabeledLine]:
    body = _BULLET_RE.sub("", text, count=1) if _BULLET_RE.match(text) else text
    body_s = body.strip()
    for pattern, tipo, display in _STANDARD_LABELS:
        m = re.match(rf"^(?:{pattern})(?:{_SEP}(?P<value>\S.*)|\s*:?\s*$)", body_s, re.I)
        if m:
            return LabeledLine(display, tipo, (m.group("value") or "").strip(), text)
    for label in known_labels:
        label = (label or "").strip()
        if not label or norm_key(label) in ("capa", "miolo", "encarte", "arquivo", "generico"):
            continue
        m = re.match(
            rf"^{re.escape(label)}\s*(?::|\s-\s)\s*(?P<value>.*)$", body_s, re.I
        ) or re.match(
            rf"^{re.escape(strip_accents(label))}\s*(?::|\s-\s)\s*(?P<value>.*)$",
            strip_accents(body_s),
            re.I,
        )
        if m:
            value = body_s[len(body_s) - len(m.group("value")):] if m.group("value") else ""
            return LabeledLine(label, None, value.strip(), text)
    m = _SUFFIX_RE.match(body_s)
    if m:
        lab = norm_key(m.group("label"))
        tipo = "CAPA" if lab.startswith("capa") else "MIOLO" if lab.startswith("miolo") else "ENCARTE"
        return LabeledLine(TIPO_LABELS[tipo], tipo, m.group("value").strip(), text)
    return None


def split_labeled_lines(
    memo: Any, known_labels: Sequence[str] = ()
) -> Tuple[List[LabeledLine], List[str]]:
    """Separa linhas com rótulo de componente das linhas livres (observações)."""
    labeled: List[LabeledLine] = []
    rest: List[str] = []
    for line in split_memo_lines(memo):
        if not line.strip():
            continue
        hit = _match_label(line, known_labels)
        if hit is not None:
            labeled.append(hit)
        else:
            rest.append(line)
    return labeled, rest


# ---------------------------------------------------------------------------
# Valores de papel / cores
# ---------------------------------------------------------------------------

_IMPRESSAO_RE = re.compile(r"(?<!\d)([1-4])\s*[xX×/]\s*([0-4])(?!\d)")
_POLIC_BARRA_RE = re.compile(r"\bpolicromia\s*/\s*([0-4])(?!\d)", re.I)
_FV_RE = re.compile(r"\bf\s*/\s*v\b|\bfrente\s+e\s+verso\b|\bfrente\s*/\s*verso\b", re.I)
_PRETO_KEYS = {"pb", "p/b", "p b", "preto", "pto", "preto e branco", "1 cor", "monocromatico"}
_POLIC_KEYS = {"policromia", "polic", "policrom", "cor", "colorido", "colorida", "cmyk", "4 cores", "cores"}


def parse_impressao(value: Any) -> Optional[Tuple[int, int]]:
    if not value:
        return None
    m = _IMPRESSAO_RE.search(str(value))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def parse_papel_value(value: Any, catalogs: LegacyCatalogs) -> Dict[str, str]:
    """Papel de um componente: catálogo → papel_link; senão texto livre em papel_desc."""
    text = (str(value or "")).strip().strip(";").strip()
    if not text or is_diversos(text):
        return {"papel_link": "", "papel_desc": ""}
    canon = catalogs.papel_canonico(text)
    if canon:
        return {"papel_link": canon, "papel_desc": ""}
    return {"papel_link": "", "papel_desc": text}


def parse_cores_value(value: Any, catalogs: LegacyCatalogs) -> Dict[str, Any]:
    """Cores de um componente: cor de catálogo + impressão N/M + F/V; senão texto livre."""
    text = (str(value or "")).strip().strip(";").strip()
    out: Dict[str, Any] = {"cores_link": "", "cores_desc": "", "impressao": "", "frente_verso": None}
    if not text or is_diversos(text):
        return out
    m_pb = _POLIC_BARRA_RE.search(text)
    imp = (4, int(m_pb.group(1))) if m_pb else parse_impressao(text)
    if imp:
        out["impressao"] = f"{imp[0]}/{imp[1]}"
        out["frente_verso"] = imp[1] > 0
    if _FV_RE.search(text):
        out["frente_verso"] = True
    rest = _POLIC_BARRA_RE.sub("policromia", text)
    rest = _IMPRESSAO_RE.sub(" ", rest)
    rest = _FV_RE.sub(" ", rest)
    rest_key = norm_key(re.sub(r"[()\-–,]", " ", rest))
    rest_key = re.sub(r"^(?:em|na|no)\s+", "", rest_key)
    rest_key = re.sub(r"\s+(?:na frente|frente)$", "", rest_key).strip()
    canon: Optional[str] = None
    if rest_key in _PRETO_KEYS:
        canon = catalogs.cor_canonica("Preto") or "Preto"
    elif rest_key in _POLIC_KEYS:
        canon = catalogs.cor_canonica("Policromia") or "Policromia"
    elif rest_key and not is_diversos(rest_key):
        canon = catalogs.cor_canonica(rest_key)
    if canon:
        out["cores_link"] = canon
    elif rest_key or not out["impressao"]:
        out["cores_desc"] = text
    else:
        # Só impressão ("4/0"): cor deduzida da frente.
        frente = imp[0] if imp else 0
        out["cores_link"] = "Policromia" if frente >= 4 else "Preto" if frente == 1 else ""
        if not out["cores_link"]:
            out["cores_desc"] = text
    return out


# Variações de um componente na mesma linha do memo. O Access escreve "AP 120g + 1 folha CF 170g"
# / "PB + cor especial"; a Web antiga gravava "A; B". "+" entre números ("4+4") não separa.
COMPONENTE_VALORES_SEP = " + "
_VALORES_SEP_RE = re.compile(r"\s*;\s*|\s+\+\s*|\s*\+\s+")


def split_component_values(value: Any, conhecido: Optional[Callable[[str], bool]] = None) -> List[str]:
    """Valores (variações) de um componente numa linha do memo, na ordem em que aparecem.

    ``conhecido``: diz se um texto é um item do catálogo. Partes vizinhas cuja junção com
    " + " é um item do catálogo (a cor "PB + Pantone") ficam juntas — não são duas variações.
    """
    text = str(value or "").strip()
    if not text:
        return []
    partes = [p.strip() for p in _VALORES_SEP_RE.split(text) if p.strip()]
    if conhecido is None or len(partes) < 2:
        return partes
    out: List[str] = []
    i = 0
    while i < len(partes):
        fim = i + 1
        for j in range(len(partes), i + 1, -1):  # a junção mais longa primeiro
            if conhecido(COMPONENTE_VALORES_SEP.join(partes[i:j])):
                fim = j
                break
        out.append(COMPONENTE_VALORES_SEP.join(partes[i:fim]))
        i = fim
    return out


def cor_do_catalogo(text: Any, catalogs: "LegacyCatalogs") -> bool:
    """O texto, sem a impressão N/M, é uma cor do catálogo."""
    resto = _IMPRESSAO_RE.sub(" ", _POLIC_BARRA_RE.sub("policromia", str(text or "")))
    return bool(catalogs.cor_canonica(" ".join(resto.split())))


def papel_do_catalogo(text: Any, catalogs: "LegacyCatalogs") -> bool:
    return bool(catalogs.papel_canonico(str(text or "").strip()))


def lote_papel_value(lote: Dict[str, Any]) -> str:
    link = str(lote.get("papel_link") or "").strip()
    if link and not is_diversos(link):
        return link
    return str(lote.get("papel_desc") or "").strip()


def lote_cores_value(lote: Dict[str, Any]) -> str:
    link = str(lote.get("cores_link") or "").strip()
    if link and not is_diversos(link):
        return link
    return str(lote.get("cores_desc") or "").strip()


# ---------------------------------------------------------------------------
# DescAcabamento
# ---------------------------------------------------------------------------

def acabamento_text_key(text: Any) -> str:
    """
    Chave de um item de acabamento. Ignora parênteses: a descrição antes saía como
    "Lombada (12 mm)" e agora sai como "Lombada 12 mm" — os dois são o mesmo item,
    então o texto já gravado no Access não é reescrito só por causa do formato.
    """
    return norm_key(re.sub(r"[()]", " ", str(text or "")))


def acabamento_line_key(line: str, known_labels: Sequence[str] = ()) -> Tuple[Optional[str], str]:
    """(rótulo do componente ou None, chave do item) de uma linha do DescAcabamento."""
    hit = _match_label(line, known_labels)
    if hit is not None and hit.tipo != "GENERICO":
        # "Capa:" sozinho é cabeçalho; "Capa: Laminação" é item do componente.
        if not hit.value:
            return hit.label, ""
        sep = re.match(r"^\s*(?:[-•*]\s*)?[^:\-–]+?\s*[:\-–]", line)
        if sep or hit.tipo is None:
            return hit.label, acabamento_text_key(_BULLET_RE.sub("", hit.value))
    body = _BULLET_RE.sub("", line, count=1)
    return None, acabamento_text_key(body)


@dataclass
class ParsedAcabamentos:
    gerais_raw: str                                   # texto livre restante (CRLF)
    por_componente: Dict[str, List[str]]              # rótulo → itens
    labels: Dict[str, Optional[str]] = field(default_factory=dict)  # rótulo → tipo


def parse_desc_acabamento(memo: Any, known_labels: Sequence[str] = ()) -> ParsedAcabamentos:
    """Separa itens por componente ("- Capa: X" ou bloco "Capa:" + itens) do texto geral."""
    por_comp: Dict[str, List[str]] = {}
    tipos: Dict[str, Optional[str]] = {}
    gerais: List[str] = []
    bloco: Optional[str] = None
    for line in split_memo_lines(memo):
        if not line.strip():
            bloco = None
            continue
        hit = _match_label(line, known_labels)
        explicit_sep = bool(re.match(r"^\s*(?:[-•*]\s*)?[^:]{1,40}:", line))
        if hit is not None and hit.tipo != "GENERICO" and explicit_sep:
            if not hit.value:
                bloco = hit.label
                tipos.setdefault(bloco, hit.tipo)
                por_comp.setdefault(bloco, [])
                continue
            por_comp.setdefault(hit.label, []).append(_BULLET_RE.sub("", hit.value).strip())
            tipos.setdefault(hit.label, hit.tipo)
            bloco = None
            continue
        if bloco is not None and (line[:1] in (" ", "\t")):
            por_comp[bloco].append(_BULLET_RE.sub("", line).strip())
            continue
        bloco = None
        gerais.append(line)
    return ParsedAcabamentos(CRLF.join(gerais).strip(), por_comp, tipos)


# ---------------------------------------------------------------------------
# Access → TechSpec
# ---------------------------------------------------------------------------

def _to_int(value: Any) -> int:
    try:
        return int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return 0


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in ("1", "true", "sim", "s", "yes", "-1")


def _new_lote(lote_id: str) -> Dict[str, Any]:
    return {
        "id": lote_id,
        "paginas": 0,
        "maquina_link": "",
        "papel_link": "",
        "cores_link": "",
        "papel_desc": "",
        "cores_desc": "",
        "impressao": "",
        "frente_verso": False,
        "formato": "",
        "acabamentos": [],
    }


def _split_maquina(maquina: str) -> Tuple[str, str]:
    parts = [p.strip() for p in (maquina or "").split("/") if p.strip()]
    if len(parts) == 2:
        return parts[0], parts[1]
    return maquina.strip(), maquina.strip()


@dataclass
class LegacyParseResult:
    techspec: Dict[str, Any]
    obs_papel: List[str]
    obs_cores: List[str]


def techspec_from_legacy(
    detalhes: Dict[str, Any],
    *,
    catalogs: Optional[LegacyCatalogs] = None,
    known_labels: Sequence[str] = (),
) -> LegacyParseResult:
    """Monta componentes a partir de tabDetalhesServico (sem acessar banco)."""
    cat = catalogs or DEFAULT_CATALOGS
    papel_lines, papel_rest = split_labeled_lines(detalhes.get("PapelDescricao"), known_labels)
    cores_lines, cores_rest = split_labeled_lines(detalhes.get("CoresDescricao"), known_labels)
    acab = parse_desc_acabamento(detalhes.get("DescAcabamento"), known_labels)

    os_papel = str(detalhes.get("PapelLink") or "").strip()
    os_cores = str(detalhes.get("Cores") or "").strip()
    os_fv = _bool(detalhes.get("FrenteVerso"))
    maquina = str(detalhes.get("MaquinaLink") or "").strip()
    pags = _to_int(detalhes.get("Pags"))

    # Componentes na ordem em que aparecem (papel, depois cores, depois acabamentos).
    order: List[Tuple[str, Optional[str]]] = []
    seen: Dict[str, int] = {}

    def _register(label: str, tipo: Optional[str]) -> None:
        if tipo == "GENERICO":
            return
        key = norm_key(label)
        if key not in seen:
            seen[key] = len(order)
            order.append((label, tipo))

    for ln in papel_lines:
        _register(ln.label, ln.tipo)
    for ln in cores_lines:
        _register(ln.label, ln.tipo)
    for label, tipo in acab.labels.items():
        _register(label, tipo)

    papel_by = {}
    for ln in papel_lines:
        if ln.tipo == "GENERICO":
            continue
        papel_by.setdefault(norm_key(ln.label), []).append(ln.value)
    cores_by = {}
    for ln in cores_lines:
        if ln.tipo == "GENERICO":
            continue
        cores_by.setdefault(norm_key(ln.label), []).append(ln.value)
    generic_papel = [ln.value for ln in papel_lines if ln.tipo == "GENERICO" and ln.value]
    generic_cores = [ln.value for ln in cores_lines if ln.tipo == "GENERICO" and ln.value]

    fallback_papel = parse_papel_value(os_papel, cat)
    fallback_cores = parse_cores_value(os_cores, cat)

    componentes: List[Dict[str, Any]] = []
    if not order:
        lote = _new_lote("legado-1")
        if generic_papel:
            lote.update(parse_papel_value(generic_papel[0], cat))
        elif fallback_papel["papel_link"] or fallback_papel["papel_desc"]:
            lote.update(fallback_papel)
        elif is_diversos(os_papel) and len(papel_rest) == 1:
            lote.update(parse_papel_value(papel_rest[0], cat))
        cores_src = generic_cores[0] if generic_cores else None
        cparsed = parse_cores_value(cores_src, cat) if cores_src else fallback_cores
        if not cores_src and not (cparsed["cores_link"] or cparsed["cores_desc"]) and is_diversos(os_cores) and len(cores_rest) == 1:
            cparsed = parse_cores_value(cores_rest[0], cat)
        lote.update({k: v for k, v in cparsed.items() if k != "frente_verso"})
        lote["frente_verso"] = cparsed["frente_verso"] if cparsed["frente_verso"] is not None else os_fv
        lote["maquina_link"] = maquina
        lote["paginas"] = pags
        componentes.append({"nome": GENERICO_NOME, "lotes": [lote], "acabamentos": []})
        if papel_rest and lote["papel_desc"] and papel_rest == [lote["papel_desc"]]:
            papel_rest = []
        if cores_rest and lote["cores_desc"] and cores_rest == [lote["cores_desc"]]:
            cores_rest = []
    else:
        maq_capa, maq_miolo = _split_maquina(maquina)
        for idx, (label, tipo) in enumerate(order, start=1):
            key = norm_key(label)
            lotes: List[Dict[str, Any]] = []
            papeis = [v for v in papel_by.get(key, []) if v] or [None]
            cores = [v for v in cores_by.get(key, []) if v] or [None]
            # "CF 250g + AP 90g" (ou "; ") → um lote por variação; papel e cor pareados pela ordem.
            papel_vals: List[Optional[str]] = []
            for v in papeis:
                papel_vals.extend(split_component_values(v, lambda t: papel_do_catalogo(t, cat)) or [None])
            cores_vals: List[Optional[str]] = []
            for v in cores:
                cores_vals.extend(split_component_values(v, lambda t: cor_do_catalogo(t, cat)) or [None])
            for lidx in range(1, max(len(papel_vals), len(cores_vals)) + 1):
                pv = papel_vals[min(lidx, len(papel_vals)) - 1]
                lote = _new_lote(f"legado-{idx}-{lidx}")
                if pv:
                    lote.update(parse_papel_value(pv, cat))
                else:
                    lote.update(fallback_papel)
                cv = cores_vals[min(lidx, len(cores_vals)) - 1]
                cparsed = parse_cores_value(cv, cat) if cv else fallback_cores
                lote.update({k: v for k, v in cparsed.items() if k != "frente_verso"})
                # F/V do Access é da OS inteira; a capa só herda quando é o único componente.
                herda_fv = os_fv and (tipo != "CAPA" or len(order) == 1)
                lote["frente_verso"] = (
                    cparsed["frente_verso"] if cparsed["frente_verso"] is not None else herda_fv
                )
                lote["maquina_link"] = maq_capa if tipo == "CAPA" else maq_miolo
                lotes.append(lote)
            comp: Dict[str, Any] = {"nome": label, "lotes": lotes, "acabamentos": []}
            if tipo in TIPO_LABELS:
                comp["tipo"] = tipo
            componentes.append(comp)
        if pags > 0 and sum(l["paginas"] for c in componentes for l in c["lotes"]) == 0:
            alvo = next((c for c in componentes if c.get("tipo") == "MIOLO"), componentes[-1])
            capa = next((c for c in componentes if c.get("tipo") == "CAPA"), None)
            if capa is not None and capa is not alvo and pags > 4:
                capa["lotes"][0]["paginas"] = 4
                alvo["lotes"][0]["paginas"] = pags - 4
            else:
                alvo["lotes"][0]["paginas"] = pags

    # Acabamentos por componente.
    by_key = {norm_key(c["nome"]): c for c in componentes}
    for label, itens in acab.por_componente.items():
        comp = by_key.get(norm_key(label))
        if comp is None:
            continue
        for item in itens:
            if item:
                comp["acabamentos"].append({"label": item})
    gerais = [{"label": acab.gerais_raw}] if acab.gerais_raw else []

    techspec = {"version": 1, "componentes": componentes, "acabamentosGerais": gerais}
    return LegacyParseResult(techspec, papel_rest, cores_rest)
