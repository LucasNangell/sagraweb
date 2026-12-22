"""
Modo «Prova PDF»: prova gerada no servidor a partir de um PDF do modelo.

O designer exporta o modelo do CorelDRAW para PDF com as fontes incorporadas
(sem subconjunto). Os textos variáveis do PDF (ex.: «SUB», «LEB», o nome de
exemplo) são ligados a templates de campos (``{nome_deputado}``…). Na geração,
só o texto desses marcadores é removido e o texto novo é escrito com a MESMA
fonte embutida no PDF, mesmo tamanho, cor (CMYK) e espaçamento entre letras —
sem CorelDRAW e sem worker. Todo o resto do PDF fica intacto.

Arquivos por modelo: ``Modelos/papelaria/prova_pdf/{modelo_id}/modelo.pdf`` e
``config.json`` (campos ligados). Só é usado quando o modo de prova é
``prova_pdf``; os outros modos não passam por aqui.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import time
import zlib
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from config_manager import PROJECT_ROOT
from services.papelaria_pdf_cores import (
    PRETO_K,
    CoresPagina,
    normalizar_cor_texto,
    operador_cor,
)
from services.papelaria_pdf_preto_k import normalizar_preto_k

logger = logging.getLogger(__name__)

RAIZ_MODELOS_PDF = PROJECT_ROOT / "Modelos" / "papelaria" / "prova_pdf"
WORKER_ID_SERVIDOR = "servidor-prova-pdf"
ALINHAMENTOS = ("auto", "esquerda", "centro", "direita")
ANCORAS = ("auto", "topo", "base", "centro")
MAX_PDF_BYTES = 30 * 1024 * 1024
# «Reduzir para caber»: distância mínima do texto até a borda da página.
MARGEM_MINIMA_MM = 3.0
MARGEM_MINIMA_PT = MARGEM_MINIMA_MM * 72.0 / 25.4
# Limite de legibilidade: abaixo disso o texto não é mais reduzido (gera aviso).
FATOR_REDUCAO_MINIMO = 0.6
# Caracteres que um campo costuma precisar (aviso se a fonte embutida não tiver).
CARACTERES_COMUNS = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    "çÇãõáéíóúâêôàÁÉÍÓÚÂÊÔÃÕ@.,;:-/()&ºª "
)


class ProvaPdfError(ValueError):
    """Erro de configuração/geração da Prova PDF (mensagem para o usuário)."""


# ---------------------------------------------------------------------------
# Arquivos do modelo
# ---------------------------------------------------------------------------


def _pasta(modelo_id: int) -> Path:
    return RAIZ_MODELOS_PDF / str(int(modelo_id))


def caminho_pdf(modelo_id: int) -> Path:
    return _pasta(modelo_id) / "modelo.pdf"


def _caminho_config(modelo_id: int) -> Path:
    return _pasta(modelo_id) / "config.json"


def tem_modelo_pdf(modelo_id: Optional[int]) -> bool:
    if not modelo_id:
        return False
    if not caminho_pdf(modelo_id).is_file():
        return False
    config = carregar_config(modelo_id)
    if (config.get("redes") or {}).get("ativo"):
        return True
    return any(c.get("template") for c in config.get("campos") or [])


def carregar_config(modelo_id: int) -> dict[str, Any]:
    path = _caminho_config(modelo_id)
    if not path.is_file():
        return {"campos": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"campos": []}
    return data if isinstance(data, dict) else {"campos": []}


def _salvar_config(modelo_id: int, config: dict[str, Any]) -> None:
    path = _caminho_config(modelo_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------------------
# Fonte embutida (CID / Identity-H)
# ---------------------------------------------------------------------------


@dataclass
class FonteEmbutida:
    xref: int
    nome: str
    uni_cid: dict[str, int]
    larguras: dict[int, float]
    largura_padrao: float
    completa: bool
    # Fonte simples (Type1/TrueType, 1 byte por letra); senão Type0/Identity-H (2 bytes).
    simples: bool = False

    def faltando(self, texto: str) -> list[str]:
        return sorted({c for c in texto if c not in ("\n", "\r") and c not in self.uni_cid})

    def largura(self, texto: str, tamanho: float, espacamento: float = 0.0) -> float:
        cids = [self.uni_cid[c] for c in texto if c in self.uni_cid]
        base = sum(self.larguras.get(c, self.largura_padrao) for c in cids) * tamanho / 1000.0
        return base + espacamento * max(0, len(cids) - 1)

    def codificar(self, texto: str) -> str:
        largura = 2 if self.simples else 4
        return "".join(f"{self.uni_cid[c]:0{largura}X}" for c in texto)


def _nome_sem_subconjunto(nome: str) -> str:
    return nome.split("+", 1)[1] if re.match(r"^[A-Z]{6}\+", nome or "") else (nome or "")


def _nome_fonte_legivel(nome: str) -> str:
    """Remove prefixo de subset e decodifica escapes PDF (#20 → espaço)."""
    base = _nome_sem_subconjunto(nome or "")
    return re.sub(r"#([0-9A-Fa-f]{2})", lambda m: chr(int(m.group(1), 16)), base)


def _ler_larguras(doc: Any, texto_w: str) -> tuple[dict[int, float], float]:
    larg: dict[int, float] = {}
    toks = re.findall(r"\[|\]|-?[\d.]+", texto_w)
    if toks and toks[0] == "[":
        toks = toks[1:-1]
    i = 0
    while i < len(toks):
        try:
            ini = int(float(toks[i]))
        except ValueError:
            i += 1
            continue
        if i + 1 < len(toks) and toks[i + 1] == "[":
            j = i + 2
            c = ini
            while j < len(toks) and toks[j] != "]":
                larg[c] = float(toks[j])
                c += 1
                j += 1
            i = j + 1
        elif i + 2 < len(toks):
            fim, w = int(float(toks[i + 1])), float(toks[i + 2])
            for c in range(ini, fim + 1):
                larg[c] = w
            i += 3
        else:
            break
    return larg, 1000.0


def _ler_fonte_simples(doc: Any, xref: int, obj: str) -> Optional[FonteEmbutida]:
    """
    Fonte simples com WinAnsiEncoding (provas antigas exportadas do Corel:
    Type1/CFF ou TrueType em subconjunto): letra → código de 1 byte. Só entram
    as letras que existem na fonte (largura > 0 na tabela /Widths).
    """
    if "/WinAnsiEncoding" not in obj or "/Differences" in obj:
        return None
    m_fc = re.search(r"/FirstChar (\d+)", obj)
    m_w = re.search(r"/Widths\s*(\[[^\]]*\]|\d+ 0 R)", obj)
    if not m_fc or not m_w:
        return None
    w_txt = m_w.group(1)
    ref = re.fullmatch(r"(\d+) 0 R", w_txt)
    if ref:
        w_txt = doc.xref_object(int(ref.group(1)))
    valores = [float(v) for v in re.findall(r"-?[\d.]+", w_txt)]
    primeiro = int(m_fc.group(1))
    uni_cid: dict[str, int] = {}
    larguras: dict[int, float] = {}
    for i, w in enumerate(valores):
        codigo = primeiro + i
        if w <= 0 or codigo < 32 or codigo > 255:
            continue
        try:
            letra = bytes([codigo]).decode("cp1252")
        except UnicodeDecodeError:
            continue
        uni_cid.setdefault(letra, codigo)
        larguras[codigo] = w
    if " " not in uni_cid and "\xa0" in uni_cid:
        uni_cid[" "] = uni_cid["\xa0"]
    if not uni_cid:
        return None
    m_nome = re.search(r"/BaseFont /([^\s/]+)", obj)
    return FonteEmbutida(
        xref=xref,
        nome=_nome_sem_subconjunto(m_nome.group(1) if m_nome else "Fonte"),
        uni_cid=uni_cid,
        larguras=larguras,
        largura_padrao=0.0,
        completa=all(c in uni_cid for c in CARACTERES_COMUNS if c != " "),
        simples=True,
    )


def ler_fonte_embutida(doc: Any, xref: int) -> Optional[FonteEmbutida]:
    """Mapa letra→glifo e larguras da fonte (Type0/Identity-H ou simples WinAnsi)."""
    obj = doc.xref_object(xref)
    if "/Type0" not in obj or "Identity-H" not in obj:
        if re.search(r"/Subtype /(Type1|TrueType|MMType1)\b", obj):
            return _ler_fonte_simples(doc, xref, obj)
        return None
    m_tu = re.search(r"/ToUnicode (\d+) 0 R", obj)
    m_desc = re.search(r"/DescendantFonts \[ ?(\d+) 0 R", obj)
    if not m_tu or not m_desc:
        return None
    tu = doc.xref_stream(int(m_tu.group(1))).decode("latin-1")
    uni_cid: dict[str, int] = {}
    for bloco in re.findall(r"beginbfchar(.*?)endbfchar", tu, re.S):
        for cid, uni in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloco):
            if len(uni) <= 4 and uni.upper() != "FFFF":
                uni_cid.setdefault(chr(int(uni, 16)), int(cid, 16))
    for bloco in re.findall(r"beginbfrange(.*?)endbfrange", tu, re.S):
        for ini, fim, uni in re.findall(
            r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", bloco
        ):
            a, b, u = int(ini, 16), int(fim, 16), int(uni, 16)
            for k in range(b - a + 1):
                uni_cid.setdefault(chr(u + k), a + k)
    dobj = doc.xref_object(int(m_desc.group(1)))
    m_w = re.search(r"/W (\d+) 0 R", dobj)
    if m_w:
        w_txt = doc.xref_object(int(m_w.group(1)))
    else:
        m_wi = re.search(r"/W\s*(\[.*\])", dobj, re.S)
        w_txt = m_wi.group(1) if m_wi else "[]"
    larguras, _ = _ler_larguras(doc, w_txt)
    m_dw = re.search(r"/DW (\d+)", dobj)
    nome = _nome_sem_subconjunto(re.search(r"/BaseFont /([^\s/]+)", obj).group(1))
    # Alguns geradores mapeiam o espaço como NBSP: usa o mesmo glifo.
    if " " not in uni_cid and " " in uni_cid:
        uni_cid[" "] = uni_cid[" "]
    completa = all(c in uni_cid for c in CARACTERES_COMUNS if c != " ")
    return FonteEmbutida(
        xref=xref,
        nome=nome,
        uni_cid=uni_cid,
        larguras=larguras,
        largura_padrao=float(m_dw.group(1)) if m_dw else 1000.0,
        completa=completa,
    )


# ---------------------------------------------------------------------------
# Análise do PDF (textos candidatos a campo)
# ---------------------------------------------------------------------------


def _cores_por_trecho(page: Any, leitura: CoresPagina | None = None) -> list[tuple[Any, str]]:
    leitura = leitura or CoresPagina(page)
    # A leitura em RGB só é necessária para cores especiais sem operador direto.
    alternativas = [
        (tr.get("bbox"), operador_cor(tr["color"]))
        for tr in page.get_texttrace() if tr.get("color")
    ] if any(cor is None for _, cor in leitura.textos) else []
    return [
        (bbox, cor or _cor_do_span(alternativas, bbox))
        for bbox, cor in leitura.textos
    ]


_TOKENS_CONTEUDO = re.compile(
    rb"\[(?:\\.|[^\]\\])*\]\s*TJ"
    rb"|<[0-9A-Fa-f\s]*>\s*Tj"
    rb"|/[^\s/<>\[\]()]+\s+(?:-?[\d.]+\s+Tf|cs(?![A-Za-z]))"
    # Uma alternativa só para k/rg/g/sc/scn, ancorada no início do número: com
    # quatro alternativas soltas o scan de 2 MB de vetores levava ~1 s por página.
    rb"|(?<![\d.\-])(?:-?[\d.]+\s+)+(?:/[^\s/<>\[\]()]+\s+)?(?:k|rg|g|scn?)(?![A-Za-z])"
    rb"|(?<![A-Za-z/])(?:BT|ET|q|Q)(?![A-Za-z])"
)


_CACHE_CORES: "OrderedDict[tuple[Any, ...], dict[str, str]]" = OrderedDict()
_CACHE_CORES_MAX = 32


def cores_originais_por_texto(doc: Any, page: Any) -> dict[str, str]:
    """
    Cor de preenchimento ORIGINAL (CMYK, RGB, cinza ou cor especial) de cada
    bloco de texto, lida do fluxo de conteúdo — a cor que a biblioteca devolve
    nos spans já vem convertida para RGB.

    Ler o fluxo é a parte cara da prévia (centenas de ms em PDFs do Corel);
    o resultado fica em cache pelo conteúdo da página + fontes.
    """
    try:
        conteudo = page.read_contents()
        chave = (
            hashlib.sha1(conteudo).hexdigest(),
            tuple((f[0], f[3], f[4]) for f in page.get_fonts(full=True)),
        )
    except Exception:
        chave = None
    if chave is not None and chave in _CACHE_CORES:
        _CACHE_CORES.move_to_end(chave)
        return dict(_CACHE_CORES[chave])
    out = _cores_originais_por_texto(doc, page)
    if chave is not None:
        _CACHE_CORES[chave] = dict(out)
        while len(_CACHE_CORES) > _CACHE_CORES_MAX:
            _CACHE_CORES.popitem(last=False)
    return out


def _cores_originais_por_texto(doc: Any, page: Any) -> dict[str, str]:
    fontes: dict[str, Optional[FonteEmbutida]] = {}
    for f in page.get_fonts(full=True):
        fontes[f[4]] = ler_fonte_embutida(doc, f[0])
    cid_uni: dict[str, dict[int, str]] = {
        nome: {cid: ch for ch, cid in emb.uni_cid.items()} for nome, emb in fontes.items() if emb
    }
    try:
        conteudo = page.read_contents()
    except Exception:
        return {}
    out: dict[str, str] = {}
    cor, espaco = PRETO_K, ""
    pilha: list[tuple[str, str]] = []
    fonte_atual = ""
    texto_bt: list[str] = []
    cor_bt = cor
    for m in _TOKENS_CONTEUDO.finditer(conteudo):
        tok = m.group(0).decode("latin-1")
        parte = tok.split()
        m_op = re.search(r"(TJ|Tj|Tf|scn|sc|cs|rg|BT|ET|k|g|q|Q)\s*$", tok)
        op = m_op.group(1) if m_op else ""
        if op in ("k", "rg", "g", "Tf", "cs") and parte and parte[-1] != op:
            parte = parte[:-1] + [parte[-1][: -len(op)], op]
        if op == "q":
            pilha.append((cor, espaco))
        elif op == "Q":
            if pilha:
                cor, espaco = pilha.pop()
        elif op in ("k", "rg", "g"):
            cor, espaco = " ".join(parte), ""
        elif op == "cs":
            espaco = tok
        elif op in ("sc", "scn"):
            cor = (espaco + " " if espaco else "") + tok
        elif op == "BT":
            texto_bt, cor_bt = [], cor
        elif op == "Tf":
            fonte_atual = parte[0].lstrip("/")
        elif op in ("Tj", "TJ"):
            if not texto_bt:
                cor_bt = cor
            mapa = cid_uni.get(fonte_atual) or {}
            for hexa in re.findall(r"<([0-9A-Fa-f\s]*)>", tok):
                h = re.sub(r"\s+", "", hexa)
                texto_bt.append("".join(mapa.get(int(h[i : i + 4], 16), "") for i in range(0, len(h) - 3, 4)))
        elif op == "ET":
            chave = "".join(texto_bt).replace(" ", " ").strip()
            if chave and chave not in out:
                out[chave] = normalizar_cor_texto(cor_bt)
            texto_bt = []
    return out


def _fonte_da_biblioteca(
    doc: Any,
    page: Any,
    nome: str,
    texto: str,
    cache: dict[str, Optional[tuple[int, str, FonteEmbutida]]],
) -> Optional[tuple[int, str, FonteEmbutida]]:
    """
    Fonte inteira da biblioteca (Configurações → Papelaria → Fontes) para a
    fonte ``nome`` do PDF, embutida uma vez por documento. None se não houver
    ou se também faltarem letras do texto nela.
    """
    from services import papelaria_fontes_service as fontes_svc

    caminho = fontes_svc.buscar(nome)
    if caminho is None:
        return None
    chave = str(caminho)
    if chave not in cache:
        # Nome fixo por fonte: um «SGFB1» já existente na página seria devolvido no lugar desta.
        recurso = f"SGF{zlib.crc32(caminho.name.encode()):08X}"
        xref = page.insert_font(fontname=recurso, fontbuffer=caminho.read_bytes())
        emb = ler_fonte_embutida(doc, xref)
        cache[chave] = (xref, recurso, emb) if emb else None
    achada = cache[chave]
    if achada is None or achada[2].faltando(texto):
        return None
    return achada


def garantir_recurso_fonte(doc: Any, page: Any, recurso: str, xref_fonte: int) -> None:
    """Recoloca a fonte nos recursos da página (a remoção do texto pode tirá-la)."""
    tipo, valor = doc.xref_get_key(page.xref, "Resources")
    if tipo == "xref":
        alvo_xref, caminho = int(valor.split()[0]), f"Font/{recurso}"
    else:
        alvo_xref, caminho = page.xref, f"Resources/Font/{recurso}"
    tipo_f, valor_f = doc.xref_get_key(alvo_xref, caminho.rsplit("/", 1)[0])
    if tipo_f == "xref":
        alvo_xref, caminho = int(valor_f.split()[0]), recurso
    doc.xref_set_key(alvo_xref, caminho, f"{int(xref_fonte)} 0 R")


def _cor_do_span(cores: list[tuple[Any, str]], bbox: Any) -> str:
    import fitz

    alvo = fitz.Rect(bbox)
    melhor, area = PRETO_K, 0.0
    for tb, cor in cores:
        if tb is None:
            continue
        inter = alvo & fitz.Rect(tb)
        a = inter.get_area() if not inter.is_empty else 0.0
        if a > area:
            melhor, area = cor, a
    return melhor


def alinhamento_sugerido(x0: float, x1: float, largura_pagina: float) -> str:
    cx = (x0 + x1) / 2.0
    if abs(cx - largura_pagina / 2.0) <= largura_pagina * 0.06:
        return "centro"
    if x1 >= largura_pagina * 0.75 and x0 > largura_pagina / 2.0:
        return "direita"
    return "esquerda"


def ancora_sugerida(y0: float, y1: float, altura_pagina: float) -> str:
    return "base" if (y0 + y1) / 2.0 > altura_pagina * 0.6 else "topo"


# ---------------------------------------------------------------------------
# Linhas de texto: uma linha visual do PDF pode vir partida em vários spans
# (o CorelDRAW abre um span novo a cada troca de fonte/estilo — ex.: o nome do
# deputado em Semibold no meio de «Gabinete do Deputado Nome - PARTIDO/UF»).
# Spans encostados da mesma linha formam UM texto do PDF.
# ---------------------------------------------------------------------------


def _texto_span(span: dict[str, Any]) -> str:
    """Texto de um span de ``get_text("dict")`` ou ``get_text("rawdict")``."""
    if "text" in span:
        bruto = span["text"]
    else:
        bruto = "".join(c["c"] for c in span.get("chars") or [])
    return bruto.replace("\u00a0", " ")


def agrupar_spans_da_linha(spans: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """
    Junta spans encostados de uma mesma linha. Um espaço grande entre dois
    spans (textos distantes na mesma altura) separa os grupos.
    """
    grupos: list[list[dict[str, Any]]] = []
    atual: list[dict[str, Any]] = []
    fim: Optional[float] = None
    for span in spans:
        if not _texto_span(span).strip():
            if atual:
                atual.append(span)  # espaço entre estilos faz parte do texto
            continue
        x0 = float(span["bbox"][0])
        limite = max(float(span.get("size") or 0.0), 1.0) * 1.2
        if atual and fim is not None and x0 - fim > limite:
            grupos.append(atual)
            atual = []
        atual.append(span)
        fim = float(span["bbox"][2])
    if atual:
        grupos.append(atual)
    return grupos


def _texto_do_grupo(grupo: list[dict[str, Any]]) -> str:
    return "".join(_texto_span(s) for s in grupo).strip()


def _spans_com_texto(grupo: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [s for s in grupo if _texto_span(s).strip()]


def _span_base(grupo: list[dict[str, Any]]) -> dict[str, Any]:
    """Span cuja fonte representa o texto: o primeiro em estilo não negrito."""
    com_texto = _spans_com_texto(grupo) or grupo
    for span in com_texto:
        if not _eh_fonte_negrito(_nome_sem_subconjunto(span["font"])):
            return span
    return com_texto[0]


def _negrito_do_grupo(grupo: list[dict[str, Any]]) -> list[tuple[int, int]]:
    """Intervalos de ``_texto_do_grupo`` que o PDF desenha em fonte negrito."""
    bruto = "".join(_texto_span(s) for s in grupo)
    recuo = len(bruto) - len(bruto.lstrip())
    lim = len(bruto.strip())
    out: list[tuple[int, int]] = []
    pos = -recuo
    for span in grupo:
        fim = pos + len(_texto_span(span))
        if _eh_fonte_negrito(_nome_sem_subconjunto(span["font"])) and max(0, pos) < min(lim, fim):
            out.append((max(0, pos), min(lim, fim)))
        pos = fim
    return out


def _bbox_do_grupo(grupo: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    caixas = [s["bbox"] for s in (_spans_com_texto(grupo) or grupo)]
    return (
        min(float(b[0]) for b in caixas),
        min(float(b[1]) for b in caixas),
        max(float(b[2]) for b in caixas),
        max(float(b[3]) for b in caixas),
    )


def _fontes_do_grupo(grupo: list[dict[str, Any]]) -> list[str]:
    vistas: list[str] = []
    for span in _spans_com_texto(grupo):
        nome = _nome_sem_subconjunto(span["font"])
        if nome not in vistas:
            vistas.append(nome)
    return vistas


def _abrir(content_or_path: Any) -> Any:
    import fitz

    if isinstance(content_or_path, (bytes, bytearray)):
        return fitz.open(stream=bytes(content_or_path), filetype="pdf")
    return fitz.open(str(content_or_path))


def analisar_pdf(content_or_path: Any) -> dict[str, Any]:
    """Páginas, fontes e textos (spans) do PDF, com alinhamento/âncora sugeridos."""
    doc = _abrir(content_or_path)
    try:
        paginas: list[dict[str, Any]] = []
        textos: list[dict[str, Any]] = []
        fontes: dict[str, dict[str, Any]] = {}
        for pidx, page in enumerate(doc):
            w, h = page.rect.width, page.rect.height
            paginas.append(
                {"pagina": pidx + 1, "largura_mm": round(w * 25.4 / 72, 2), "altura_mm": round(h * 25.4 / 72, 2)}
            )
            for f in page.get_fonts(full=True):
                nome = _nome_sem_subconjunto(f[3])
                if nome in fontes:
                    continue
                emb = ler_fonte_embutida(doc, f[0])
                fontes[nome] = {
                    "nome": nome,
                    "editavel": emb is not None,
                    "completa": bool(emb and emb.completa),
                    "glifos": len(emb.uni_cid) if emb else 0,
                    "faltam": (emb.faltando(CARACTERES_COMUNS) if emb else []),
                }
            cores = _cores_por_trecho(page)
            originais = cores_originais_por_texto(doc, page)
            for bloco in page.get_text("dict")["blocks"]:
                for linha in bloco.get("lines", []):
                    for grupo in agrupar_spans_da_linha(linha["spans"]):
                        texto = _texto_do_grupo(grupo)
                        if not texto:
                            continue
                        base = _span_base(grupo)
                        x0, y0, x1, y1 = _bbox_do_grupo(grupo)
                        fontes_linha = _fontes_do_grupo(grupo)
                        item: dict[str, Any] = {
                            "marcador": texto,
                            "pagina": pidx + 1,
                            "fonte": _nome_sem_subconjunto(base["font"]),
                            "tamanho": round(float(base["size"]), 2),
                            "cor": originais.get(texto)
                            or originais.get(_texto_span(base).strip())
                            or _cor_do_span(cores, base["bbox"]),
                            "x_mm": round(x0 * 25.4 / 72, 2),
                            "y_mm": round(y0 * 25.4 / 72, 2),
                            "alinhamento_sugerido": alinhamento_sugerido(x0, x1, w),
                            "ancora_sugerida": ancora_sugerida(y0, y1, h),
                            # Geometria em pt (blocos de linhas na repetição).
                            "bbox_pt": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
                            "base_pt": round(float(base["origin"][1]), 2),
                        }
                        if len(fontes_linha) > 1:
                            # Linha com estilos mistos (ex.: nome em negrito).
                            item["fontes"] = fontes_linha
                            item["trechos"] = [
                                {
                                    "texto": _texto_span(sp),
                                    "fonte": _nome_sem_subconjunto(sp["font"]),
                                    "negrito": _eh_fonte_negrito(_nome_sem_subconjunto(sp["font"])),
                                }
                                for sp in grupo
                                if _texto_span(sp)
                            ]
                        textos.append(item)
        return {"paginas": paginas, "fontes": list(fontes.values()), "textos": textos}
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Configuração (admin)
# ---------------------------------------------------------------------------


def _normalizar_campo(raw: Any, marcadores: set[str]) -> Optional[dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    marcador = str(raw.get("marcador") or "").strip()
    if not marcador or marcador not in marcadores:
        return None
    template = str(raw.get("template") or "")
    if len(template) > 2000:
        raise ProvaPdfError(f"Template do campo «{marcador}» muito longo.")
    alinhamento = str(raw.get("alinhamento") or "auto")
    ancora = str(raw.get("ancora") or "auto")
    if alinhamento not in ALINHAMENTOS:
        alinhamento = "auto"
    if ancora not in ANCORAS:
        ancora = "auto"
    try:
        entrelinha = float(raw.get("entrelinha") or 1.2)
    except (TypeError, ValueError):
        entrelinha = 1.2
    try:
        pagina = int(raw.get("pagina") or 0)
    except (TypeError, ValueError):
        pagina = 0
    # Textos do PDF (abaixo deste) que formam um campo só com ele — ex.: as
    # duas linhas do rodapé viram um bloco de várias linhas.
    juntar: list[str] = []
    for extra in raw.get("juntar") or []:
        extra = str(extra or "").strip()
        if extra and extra != marcador and extra in marcadores and extra not in juntar:
            juntar.append(extra)
    juntar = juntar[:10]
    return {
        "marcador": marcador,
        "pagina": pagina,  # 0 = qualquer página
        "juntar": juntar,
        "template": template,
        "alinhamento": alinhamento,
        "ancora": ancora,
        "entrelinha": max(0.8, min(3.0, entrelinha)),
        "reduzir_para_caber": bool(raw.get("reduzir_para_caber", True)),
        "uppercase": bool(raw.get("uppercase", False)),
        "bloquear_edicao": bool(raw.get("bloquear_edicao", False)),
        # Base da repetição: o texto só é redesenhado se o usuário editar na
        # prévia; sem edição fica o original do PDF, intocado.
        "somente_se_editado": bool(raw.get("somente_se_editado", False)),
        # Grupo de campos empilhados (o alinhamento vertical é do grupo).
        "grupo": (str(raw.get("grupo") or "").strip()[:40] or None),
        "grupo_ancora": (
            str(raw.get("grupo_ancora") or "auto")
            if str(raw.get("grupo_ancora") or "auto") in ANCORAS
            else "auto"
        ),
        "grupo_alinhamento": (
            str(raw.get("grupo_alinhamento") or "auto")
            if str(raw.get("grupo_alinhamento") or "auto") in ALINHAMENTOS
            else "auto"
        ),
    }


def normalizar_grupos(raw: Any) -> list[dict[str, Any]]:
    """
    Grupos de campos (como o bloco de redes sociais): ``[{"id", "nome",
    "ancora", "alinhamento"}]`` — vertical (topo/centro/base) e horizontal
    (esquerda/centro/direita) do grupo, na área que junta os campos.
    """
    out: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for g in raw or []:
        if not isinstance(g, dict):
            continue
        gid = str(g.get("id") or "").strip()[:40]
        if not gid or gid in vistos:
            continue
        vistos.add(gid)
        ancora = str(g.get("ancora") or "auto")
        alinhamento = str(g.get("alinhamento") or "auto")
        out.append(
            {
                "id": gid,
                "nome": str(g.get("nome") or gid).strip()[:60] or gid,
                "ancora": ancora if ancora in ANCORAS else "auto",
                "alinhamento": alinhamento if alinhamento in ALINHAMENTOS else "auto",
            }
        )
    return out[:30]


def obter_modelo_pdf(modelo_id: int) -> dict[str, Any]:
    pdf = caminho_pdf(modelo_id)
    config = carregar_config(modelo_id)
    if not pdf.is_file():
        return {"tem_pdf": False, "campos": config.get("campos") or [], "analise": None}
    return {
        "tem_pdf": True,
        "arquivo": config.get("arquivo_original") or pdf.name,
        "atualizado_em": config.get("atualizado_em"),
        "campos": config.get("campos") or [],
        "grupos": config.get("grupos") or [],
        "redes": config.get("redes"),
        "analise": analisar_pdf(pdf),
    }


def salvar_pdf_modelo(modelo_id: int, *, filename: str, content: bytes) -> dict[str, Any]:
    if not content:
        raise ProvaPdfError("Arquivo vazio.")
    if len(content) > MAX_PDF_BYTES:
        raise ProvaPdfError("PDF maior que 30 MB.")
    if not (filename or "").lower().endswith(".pdf") or not content.startswith(b"%PDF"):
        raise ProvaPdfError("Envie um arquivo PDF.")
    content = normalizar_preto_k(content)  # preto/cinza do modelo só em K
    analise = analisar_pdf(content)
    if not analise["textos"]:
        raise ProvaPdfError(
            "O PDF não tem textos editáveis (estão em curvas?). Exporte com os textos como texto."
        )
    pasta = _pasta(modelo_id)
    pasta.mkdir(parents=True, exist_ok=True)
    caminho_pdf(modelo_id).write_bytes(content)
    marcadores = {t["marcador"] for t in analise["textos"]}
    anterior = carregar_config(modelo_id)
    campos = [
        c
        for c in (
            _normalizar_campo(x, marcadores) for x in (anterior.get("campos") or [])
        )
        if c
    ]
    novo: dict[str, Any] = {
        "arquivo_original": os.path.basename(filename or "modelo.pdf"),
        "atualizado_em": time.strftime("%Y-%m-%d %H:%M:%S"),
        "campos": campos,
    }
    redes = anterior.get("redes")
    if isinstance(redes, dict) and redes.get("fonte_marcador") in marcadores:
        novo["redes"] = redes
    _salvar_config(modelo_id, novo)
    return obter_modelo_pdf(modelo_id)


def salvar_campos(
    modelo_id: int,
    campos: list[Any],
    *,
    limpar: bool = False,
    grupos: Optional[list[Any]] = None,
) -> dict[str, Any]:
    pdf = caminho_pdf(modelo_id)
    if not pdf.is_file():
        raise ProvaPdfError("Envie primeiro o PDF do modelo.")
    analise = analisar_pdf(pdf)
    marcadores = {t["marcador"] for t in analise["textos"]}
    config = carregar_config(modelo_id)
    existentes = [
        c
        for c in (config.get("campos") or [])
        if isinstance(c, dict) and str(c.get("template") or "").strip()
    ]
    # Aceita órfãos já salvos (marcador sumiu da análise após trocar o PDF).
    marcadores_aceitos = marcadores | {
        str(c.get("marcador") or "").strip()
        for c in existentes
        if str(c.get("marcador") or "").strip()
    }
    normalizados = []
    vistos: set[tuple[str, int]] = set()
    for raw in campos or []:
        c = _normalizar_campo(raw, marcadores_aceitos)
        if not c or not c["template"].strip():
            continue
        chave = (c["marcador"], c["pagina"])
        if chave in vistos:
            continue
        vistos.add(chave)
        normalizados.append(c)
    # Texto juntado a outro campo deixa de ser campo próprio.
    juntados = {(m, c["pagina"]) for c in normalizados for m in c.get("juntar") or []}
    normalizados = [c for c in normalizados if (c["marcador"], c["pagina"]) not in juntados]
    # Evita apagar vínculos por payload vazio acidental (ex.: closure stale no admin).
    if not normalizados and existentes and not limpar:
        raise ProvaPdfError(
            "Nenhum campo foi enviado, mas este modelo já tem campos salvos. "
            "Envie os campos novamente ou confirme a limpeza explícita."
        )
    # Grupos: só os que têm ao menos 2 campos; cada campo leva a âncora do grupo.
    if grupos is not None:
        lista = normalizar_grupos(grupos)
    else:
        lista = normalizar_grupos(config.get("grupos"))
    por_id = {g["id"]: g for g in lista}
    uso: dict[str, int] = {}
    for c in normalizados:
        if c.get("grupo") in por_id:
            uso[c["grupo"]] = uso.get(c["grupo"], 0) + 1
    lista = [g for g in lista if uso.get(g["id"], 0) >= 2]
    por_id = {g["id"]: g for g in lista}
    for c in normalizados:
        g = por_id.get(c.get("grupo") or "")
        c["grupo"] = g["id"] if g else None
        c["grupo_ancora"] = g["ancora"] if g else "auto"
        c["grupo_alinhamento"] = g["alinhamento"] if g else "auto"
    config["grupos"] = lista
    config["campos"] = normalizados
    config["atualizado_em"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _salvar_config(modelo_id, config)
    try:
        from services.papelaria_modelo_admin_service import sincronizar_campos_modelo_pdf

        sincronizar_campos_modelo_pdf(modelo_id, normalizados)
    except Exception as exc:  # o vínculo já foi salvo; o formulário é recalculado no próximo salvar
        logger.warning("Prova PDF: não foi possível atualizar os campos do modelo %s: %s", modelo_id, exc)
    return obter_modelo_pdf(modelo_id)


def remover_modelo_pdf(modelo_id: int) -> dict[str, Any]:
    for path in (caminho_pdf(modelo_id), _caminho_config(modelo_id)):
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("Prova PDF: não foi possível remover %s: %s", path, exc)
    return obter_modelo_pdf(modelo_id)


# ---------------------------------------------------------------------------
# Renderização
# ---------------------------------------------------------------------------


def _espacamento_do_marcador(fonte: FonteEmbutida, chars: list[dict[str, Any]], tamanho: float) -> float:
    extras = []
    for a, b in zip(chars, chars[1:]):
        cid = fonte.uni_cid.get(a["c"])
        if cid is None:
            continue
        avanco = fonte.larguras.get(cid, fonte.largura_padrao) * tamanho / 1000.0
        extras.append(b["origin"][0] - a["origin"][0] - avanco)
    if not extras:
        return 0.0
    extras.sort()
    meio = extras[len(extras) // 2]
    return round(meio, 4) if abs(meio) > 0.01 else 0.0


def _linhas_com_informacao(template: str, dados: dict[str, Any]) -> str:
    """
    Tira do template as linhas cujas variáveis estão todas vazias — junto com o
    texto fixo delas («Fone: », «/»). Linhas só com texto fixo ficam.
    """
    from services.papelaria_models_service import enriquecer_variaveis_derivadas

    resolvidos = enriquecer_variaveis_derivadas(dados)

    def valor(nome: str) -> str:
        nome = nome.strip()
        if nome == "nome_acessor":
            nome = "nome_assessor"
        return str(resolvidos.get(nome) or "").strip()

    linhas = (template or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    mantidas = []
    for linha in linhas:
        variaveis = re.findall(r"\{([^{}]+)\}", linha)
        if variaveis and not any(valor(v) for v in variaveis):
            continue
        mantidas.append(linha)
    return "\n".join(mantidas)


def _texto_do_campo(
    template: str, dados: dict[str, Any]
) -> tuple[str, list[tuple[int, int]]]:
    """Substitui variáveis e interpreta `**negrito**` → texto plano + intervalos."""
    from services.papelaria_models_service import (
        _substituir_placeholders,
        parse_inline_bold,
    )

    texto = _substituir_placeholders(_linhas_com_informacao(template, dados), dados)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    plain, ranges = parse_inline_bold(texto)
    linhas = plain.split("\n")
    while linhas and not linhas[-1].strip():
        linhas.pop()
    plain = "\n".join(linhas)
    lim = len(plain)
    ranges = [(a, min(b, lim)) for a, b in ranges if a < lim and a < b]
    return plain, ranges


TEXTOS_DADOS_KEY = "__textos"
TEXTOS_MAX = 200
TEXTO_EDITADO_MAX = 2000


def _texto_editado(texto: str) -> tuple[str, list[tuple[int, int]]]:
    """Texto digitado na prévia: literal (sem variáveis), aceita `**negrito**`."""
    from services.papelaria_models_service import parse_inline_bold

    bruto = str(texto or "").replace("\r\n", "\n").replace("\r", "\n")
    plain, ranges = parse_inline_bold(bruto)
    linhas = plain.split("\n")
    while linhas and not linhas[-1].strip():
        linhas.pop()
    plain = "\n".join(linhas)
    lim = len(plain)
    ranges = [(a, min(b, lim)) for a, b in ranges if a < lim and a < b]
    return plain, ranges


def normalizar_textos(raw: Any) -> dict[str, str]:
    """
    Textos editados na prévia (chave ``__textos``): ``{"modelo:pagina:marcador": texto}``.
    Levanta ``ProvaPdfError`` quando o formato é inválido.
    """
    if raw in (None, ""):
        return {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProvaPdfError("Textos editados: JSON inválido.") from exc
    if not isinstance(raw, dict):
        raise ProvaPdfError("Textos editados devem ser um objeto.")
    if len(raw) > TEXTOS_MAX:
        raise ProvaPdfError("Textos editados demais.")
    out: dict[str, str] = {}
    for chave, valor in raw.items():
        partes = str(chave).split(":", 2)
        if len(partes) != 3 or not partes[0].isdigit() or not partes[1].isdigit() or not partes[2]:
            raise ProvaPdfError("Chave de texto editado inválida.")
        if len(partes[2]) > 500:
            raise ProvaPdfError("Chave de texto editado inválida.")
        if not isinstance(valor, str):
            raise ProvaPdfError("Texto editado inválido.")
        if len(valor) > TEXTO_EDITADO_MAX:
            raise ProvaPdfError("Texto editado longo demais.")
        out[f"{int(partes[0])}:{int(partes[1])}:{partes[2]}"] = valor
    return out


def textos_do_modelo(dados: dict[str, Any], modelo_id: int) -> dict[str, str]:
    """Textos editados de um modelo, por ``"pagina:marcador"`` (formato inválido → nenhum)."""
    try:
        todos = normalizar_textos((dados or {}).get(TEXTOS_DADOS_KEY))
    except ProvaPdfError:
        return {}
    prefixo = f"{int(modelo_id)}:"
    return {k[len(prefixo):]: v for k, v in todos.items() if k.startswith(prefixo)}


def _valores_do_template(template: str, dados: dict[str, Any]) -> dict[str, str]:
    from services.papelaria_models_service import enriquecer_variaveis_derivadas

    resolvidos = enriquecer_variaveis_derivadas(dados)
    out: dict[str, str] = {}
    for nome in re.findall(r"\{([^{}]+)\}", template or ""):
        chave = nome.strip()
        real = "nome_assessor" if chave == "nome_acessor" else chave
        out[nome] = str(resolvidos.get(real, "") or "")
    return out


def _chave_fonte(nome: str) -> str:
    chave = re.sub(r"[^a-z0-9]", "", _nome_fonte_legivel(nome).lower())
    for sufixo in ("regular", "mt", "psmt"):
        if chave.endswith(sufixo) and len(chave) > len(sufixo):
            chave = chave[: -len(sufixo)]
    return chave


def _familia_fonte(nome: str) -> str:
    """Família tipográfica sem sufixo de estilo (regular/bold/italic…)."""
    chave = re.sub(r"[^a-z0-9]", "", _nome_fonte_legivel(nome).lower())
    # Repete até não sobrar estilo: «Medium-SemiBold», «SemiboldItalic», «BoldMT»…
    while m := _SUFIXO_ESTILO.fullmatch(chave):
        chave = m.group(1)
    return chave


_SUFIXO_ESTILO = re.compile(
    r"(.+?)(?:semi|demi|extra|bold|black|heavy|italic|oblique|regular|medium|light|psmt|ps|mt)"
)


def _eh_fonte_italica(nome: str) -> bool:
    return bool(re.search(r"italic|oblique", _nome_fonte_legivel(nome).lower()))


def _eh_fonte_negrito(nome: str) -> bool:
    chave = re.sub(r"[^a-z0-9]", "", _nome_fonte_legivel(nome).lower())
    return any(tag in chave for tag in ("bold", "black", "heavy", "semibold"))


def _fonte_do_span(
    fontes_pg: dict[str, tuple[int, str]], nome_span: str
) -> Optional[tuple[int, str]]:
    """Fonte da página usada pelo span (o nome do span pode vir do arquivo da fonte)."""
    nome = _nome_sem_subconjunto(nome_span)
    if nome in fontes_pg:
        return fontes_pg[nome]
    chave = _chave_fonte(nome)
    candidatas = [v for k, v in fontes_pg.items() if _chave_fonte(k) == chave]
    if len(candidatas) == 1:
        return candidatas[0]
    if len(fontes_pg) == 1:
        return next(iter(fontes_pg.values()))
    return None


def _resolver_variante(
    doc: Any,
    page: Any,
    fontes_pg: dict[str, tuple[int, str]],
    fonte: FonteEmbutida,
    texto: str,
    fontes_cache: dict[int, FonteEmbutida],
    biblioteca: dict[str, Optional[tuple[int, str, FonteEmbutida]]],
    *,
    negrito: bool,
) -> Optional[tuple[int, str, FonteEmbutida]]:
    """
    Fonte da mesma família em negrito (ou normal) que tenha as letras de
    ``texto``: a do próprio PDF ou, se faltar, a da biblioteca de fontes.
    """
    from services import papelaria_fontes_service as fontes_svc

    familia, italica = _familia_fonte(fonte.nome), _eh_fonte_italica(fonte.nome)

    def serve(nome: str) -> bool:
        return (
            _eh_fonte_negrito(nome) == negrito
            and _eh_fonte_italica(nome) == italica
            and _familia_fonte(nome) == familia
        )

    for nome, (xref, recurso) in fontes_pg.items():
        if xref == fonte.xref or not serve(nome):
            continue
        emb = fontes_cache.get(xref) or ler_fonte_embutida(doc, xref)
        if emb is None:
            continue
        fontes_cache[xref] = emb
        if not emb.faltando(texto):
            return xref, recurso, emb
    for info in fontes_svc.listar():
        if serve(info["nome"]):
            achada = _fonte_da_biblioteca(doc, page, info["nome"], texto, biblioteca)
            if achada is not None:
                return achada
    return None


def _texto_dos_intervalos(texto: str, ranges: list[tuple[int, int]], negrito: bool) -> str:
    return "".join(t for t, n in _segmentos_com_negrito(texto, ranges) if n == negrito)


def _op_texto(
    cor: str, recurso: str, tam: float, tc: float, x: float, y: float, hexa: str, *, engrossar: bool = False
) -> str:
    """Operadores de um trecho; ``engrossar`` simula o negrito com contorno na mesma cor."""
    op = f"BT {cor} /{recurso} {tam:.4f} Tf {tc:.4f} Tc 1 0 0 1 {x:.4f} {y:.4f} Tm <{hexa}> Tj ET"
    if not engrossar:
        return op
    contorno = re.sub(r"(?<=\s)(?:k|rg|g|cs|scn?)(?=\s|$)", lambda m: m.group(0).upper(), cor)
    return f"q {contorno} {tam * 0.03:.4f} w 2 Tr {op} Q"


def _segmentos_com_negrito(
    texto: str, ranges: list[tuple[int, int]]
) -> list[tuple[str, bool]]:
    """Parte o texto em segmentos (trecho, é_negrito) segundo intervalos 0-based."""
    if not texto:
        return []
    if not ranges:
        return [(texto, False)]
    marks = [False] * len(texto)
    for ini, fim in ranges:
        for i in range(max(0, ini), min(len(texto), fim)):
            marks[i] = True
    segs: list[tuple[str, bool]] = []
    i = 0
    while i < len(texto):
        flag = marks[i]
        j = i + 1
        while j < len(texto) and marks[j] == flag:
            j += 1
        segs.append((texto[i:j], flag))
        i = j
    return segs


def _segmentos_por_linha(
    texto: str, ranges: list[tuple[int, int]]
) -> list[list[tuple[str, bool]]]:
    """Segmentos de cada linha (offsets globais do texto completo)."""
    linhas = texto.split("\n")
    out: list[list[tuple[str, bool]]] = []
    offset = 0
    for i, linha in enumerate(linhas):
        locais = [
            (max(0, a - offset), min(len(linha), b - offset))
            for a, b in ranges
            if b > offset and a < offset + len(linha)
        ]
        locais = [(a, b) for a, b in locais if a < b]
        out.append(_segmentos_com_negrito(linha, locais))
        offset += len(linha) + (1 if i < len(linhas) - 1 else 0)
    return out


def _largura_segmentos(
    segs: list[tuple[str, bool]],
    fonte: FonteEmbutida,
    fonte_bold: Optional[FonteEmbutida],
    tamanho: float,
    espacamento: float,
) -> float:
    total = 0.0
    for trecho, negrito in segs:
        if not trecho:
            continue
        f = fonte_bold if negrito and fonte_bold is not None else fonte
        total += f.largura(trecho, tamanho, espacamento)
    return total


# Altura de uma linha em relação ao tamanho da fonte (acima / abaixo da base).
_ASC = 0.85
_DESC = 0.25


def _grupo_exibido(campo: dict[str, Any], estilo: Optional[dict[str, Any]]) -> Optional[str]:
    """Id do bloco que a prévia mostra como um campo só (agrupado nela ou detectado na repetição)."""
    if (estilo or {}).get("grupo"):
        return str(estilo["grupo"])
    g = str(campo.get("grupo") or "")
    return g if g.startswith("auto-") else None


def _grupo_efetivo(campo: dict[str, Any], estilo: Optional[dict[str, Any]]) -> Optional[str]:
    """Id usado no empilhamento (o agrupado na prévia não se mistura com os do modelo)."""
    if (estilo or {}).get("grupo"):
        return f"previa:{estilo['grupo']}"
    return _grupo_exibido(campo, estilo)


def _grupo_da_regiao(campo: dict[str, Any], grupo: Optional[str]) -> dict[str, Any]:
    """Campos da região para a prévia juntar o bloco (alinhamento do bloco inteiro)."""
    from services.papelaria_campos_estilo_service import align_v_de_ancora

    if not grupo:
        return {"grupo": None}
    alinhamento = campo.get("grupo_alinhamento")
    return {
        "grupo": grupo,
        "grupo_align_v": align_v_de_ancora(campo.get("grupo_ancora") or "topo"),
        "grupo_align_h": alinhamento if alinhamento in ("esquerda", "centro", "direita") else None,
    }


def _empilhar_grupos(layouts: list[dict[str, Any]], altura_pg: float) -> None:
    """
    Campos do mesmo grupo viram uma pilha: na ordem em que estão no modelo,
    com os mesmos espaços entre eles. Se um campo ganha linhas, os de baixo
    descem e/ou os de cima sobem conforme a âncora do grupo (topo: tudo desce;
    base: tudo sobe; centro: o meio do grupo fica onde estava). Campo vazio
    some com o espaço dele.
    Campos com posição absoluta (``__campos_estilo`` x_pt/y_pt) ficam de fora.
    """
    grupos: dict[str, list[dict[str, Any]]] = {}
    for lay in layouts:
        if lay.get("pos_abs"):
            continue
        gid = lay["campo"].get("grupo")
        if gid:
            grupos.setdefault(str(gid), []).append(lay)
    for membros in grupos.values():
        if len(membros) < 2:
            continue
        geo = []
        for lay in membros:
            alvo = lay["alvo"]
            t0 = float(alvo["tamanho"])
            primeira = float(alvo["topo_y"])
            ultima = float(alvo["origem_base"].y) if alvo.get("origem_base") is not None else primeira
            geo.append((primeira - _ASC * t0, ultima + _DESC * t0, lay))
        geo.sort(key=lambda g: g[0])
        topo0 = min(g[0] for g in geo)
        base0 = max(g[1] for g in geo)
        ancora = str(membros[0]["campo"].get("grupo_ancora") or "auto")
        if ancora == "auto":
            ancora = ancora_sugerida(topo0, base0, altura_pg)
        # Pilha nova: alturas pelo nº de linhas; espaço = o do modelo antes do campo.
        pilha: list[tuple[float, float, dict[str, Any]]] = []  # (espaço antes, altura, layout)
        for i, (topo, _base, lay) in enumerate(geo):
            if lay["vazio"]:
                continue
            espaco = (topo - geo[i - 1][1]) if i > 0 and pilha else 0.0
            n = len(lay["segs_linhas"])
            altura = (_ASC + _DESC) * lay["tam"] + (n - 1) * lay["entrelinha"]
            pilha.append((espaco, altura, lay))
        if not pilha:
            continue
        total = sum(e + h for e, h, _ in pilha)
        if ancora == "base":
            cursor = base0 - total
        elif ancora == "centro":
            cursor = (topo0 + base0) / 2.0 - total / 2.0
        else:
            cursor = topo0
        alinhamento = str(membros[0]["campo"].get("grupo_alinhamento") or "auto")
        caixa = None
        if alinhamento != "auto":
            caixa = (
                min(float(l["alvo"]["bbox"].x0) for l in membros),
                max(float(l["alvo"]["bbox"].x1) for l in membros),
            )
        for espaco, altura, lay in pilha:
            cursor += espaco
            lay["ancora"] = "topo"
            lay["base_y"] = cursor + _ASC * lay["tam"]
            if caixa is not None:
                lay["alinhar"] = alinhamento
                lay["caixa_x"] = caixa
            cursor += altura


def _area_relativa(area: Any, largura: float, altura: float) -> list[float]:
    """Retângulo em frações da página (0–1), origem no canto superior esquerdo."""
    return [
        round(max(0.0, area.x0 / largura), 5),
        round(max(0.0, area.y0 / altura), 5),
        round(min(1.0, area.x1 / largura), 5),
        round(min(1.0, area.y1 / altura), 5),
    ]


def _alvo_juntado(principal: dict[str, Any], extras: list[dict[str, Any]]) -> dict[str, Any]:
    """Alvo de um campo com textos juntados: caixa única, redação de todos."""
    import fitz

    todos = [principal, *extras]
    caixa = fitz.Rect(principal["bbox"])
    for a in extras:
        caixa |= a["bbox"]
    primeiro = min(todos, key=lambda a: a["origem"].y)
    ultimo = max(todos, key=lambda a: a["origem"].y)
    return {
        **principal,
        "bbox": caixa,
        "bboxes": [a["bbox"] for a in todos],
        # Âncora «topo»: começa na primeira linha; «base»: termina na última.
        "origem": fitz.Point(min(a["origem"].x for a in todos), primeiro["origem"].y),
        "origem_base": fitz.Point(min(a["origem"].x for a in todos), ultimo["origem"].y),
        "topo_y": primeiro["origem"].y,
        "tamanho": primeiro["tamanho"],
    }


# Linha «acima do texto»: até esta distância (pt) acima do topo do campo.
DISTANCIA_LINHA_ACIMA_PT = 20.0
ESPESSURA_MAX_LINHA_PT = 2.0


def _linhas_horizontais(page: Any, leitura: CoresPagina) -> list[dict[str, Any]]:
    """Fios horizontais simples da página (traço reto ou retângulo bem fino)."""
    linhas: list[dict[str, Any]] = []
    try:
        desenhos = page.get_drawings()
    except Exception:
        return linhas
    for d in desenhos:
        itens = d.get("items") or []
        r = d.get("rect")
        if r is None or r.width < 20 or len(itens) != 1:
            continue
        tipo = itens[0][0]
        if tipo == "l" and d.get("type") == "s":
            p1, p2 = itens[0][1], itens[0][2]
            if abs(p1.y - p2.y) > 0.5 or float(d.get("width") or 0) > ESPESSURA_MAX_LINHA_PT:
                continue
            linhas.append(
                {
                    "tipo": "l",
                    "y": (p1.y + p2.y) / 2,
                    "x0": min(p1.x, p2.x),
                    "x1": max(p1.x, p2.x),
                    "rect": r,
                    "cor": leitura.cor_fio(r, d.get("color"), traco=True),
                    "largura": float(d.get("width") or 0.5),
                }
            )
        elif tipo == "re" and d.get("type") == "f" and r.height <= ESPESSURA_MAX_LINHA_PT:
            linhas.append(
                {
                    "tipo": "re",
                    "y": (r.y0 + r.y1) / 2,
                    "x0": r.x0,
                    "x1": r.x1,
                    "rect": r,
                    "cor": leitura.cor_fio(r, d.get("fill"), traco=False),
                    "largura": r.height,
                }
            )
    return linhas


_NUM = r"(-?\d+(?:\.\d+)?|-?\.\d+)"
_RE_TRACO = re.compile(_NUM + r"\s+" + _NUM + r"\s+m\s+" + _NUM + r"\s+" + _NUM + r"\s+l\s+S\b")
_RE_RETANGULO = re.compile(_NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+" + _NUM + r"\s+re\s+f\*?\b")


def _deslocar_no_conteudo(doc: Any, page: Any, linha: dict[str, Any], delta: float) -> bool:
    """
    Move o fio no próprio conteúdo da página (mesma cor, espessura e estado
    gráfico): procura «x y m x y l S» / «x y w h re f» com as coordenadas do
    fio (só bate quando não há transformação em volta) e troca o y.
    """
    import fitz

    inv = ~page.transformation_matrix
    a = fitz.Point(linha["x0"], linha["y"]) * inv
    b = fitz.Point(linha["x1"], linha["y"]) * inv
    tol = 0.6
    for xref in page.get_contents():
        bruto = doc.xref_stream(xref)
        if not bruto:
            continue
        texto = bruto.decode("latin-1")
        novo_texto = None
        if linha["tipo"] == "l":
            for m in _RE_TRACO.finditer(texto):
                x1, y1, x2, y2 = (float(v) for v in m.groups())
                if abs(y1 - y2) > 0.05 or abs(y1 - a.y) > tol:
                    continue
                if abs(min(x1, x2) - min(a.x, b.x)) > tol or abs(max(x1, x2) - max(a.x, b.x)) > tol:
                    continue
                ny = y1 - delta
                troca = f"{x1:.4f} {ny:.4f} m\n{x2:.4f} {ny:.4f} l\nS"
                novo_texto = texto[: m.start()] + troca + texto[m.end():]
                break
        else:
            r = linha["rect"]
            topo = fitz.Point(r.x0, r.y1) * inv  # canto inferior (PDF) do retângulo
            for m in _RE_RETANGULO.finditer(texto):
                x, y, w, h = (float(v) for v in m.groups())
                y_min = min(y, y + h)
                if abs(x - topo.x) > tol or abs(y_min - topo.y) > tol or abs(abs(w) - r.width) > tol:
                    continue
                fim = m.group(0)[m.group(0).rindex("re"):]
                troca = f"{x:.4f} {y - delta:.4f} {w:.4f} {h:.4f} {fim}"
                novo_texto = texto[: m.start()] + troca + texto[m.end():]
                break
        if novo_texto is not None:
            doc.update_stream(xref, novo_texto.encode("latin-1"))
            return True
    return False


def _mover_linhas_acima(
    doc: Any,
    page: Any,
    linhas: list[dict[str, Any]],
    medidas: list[dict[str, Any]],
) -> list[str]:
    """
    Fio logo acima de um campo acompanha o texto: se o texto ganhou (ou
    perdeu) linhas para cima, o fio sobe (ou desce) o mesmo tanto, mantendo a
    distância do modelo. Devolve operadores extras quando o fio precisou ser
    redesenhado (fio que não pôde ser movido no próprio conteúdo).
    """
    import fitz

    altura_pg = page.rect.height
    ops: list[str] = []
    redesenhar: list[tuple[dict[str, Any], float]] = []
    for linha in linhas:
        grupo = [
            m
            for m in medidas
            if 0 < m["bbox"].y0 - linha["y"] <= DISTANCIA_LINHA_ACIMA_PT
            and m["bbox"].x1 > linha["x0"]
            and m["bbox"].x0 < linha["x1"]
        ]
        novos = [m["topo_novo"] for m in grupo if m["topo_novo"] is not None]
        if not grupo or not novos:
            continue
        delta = min(novos) - min(m["topo_original"] for m in grupo)
        if abs(delta) < 0.3:
            continue
        if not _deslocar_no_conteudo(doc, page, linha, delta):
            redesenhar.append((linha, delta))
    for linha, delta in redesenhar:
        # Sem achar o fio no conteúdo: apaga só ele e desenha no lugar novo.
        page.add_redact_annot(fitz.Rect(linha["rect"]) + (-0.6, -0.6, 0.6, 0.6), fill=False)
    if redesenhar:
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=fitz.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED,
            text=fitz.PDF_REDACT_TEXT_NONE,
        )
        for linha, delta in redesenhar:
            y = altura_pg - (linha["y"] + delta)
            if linha["tipo"] == "l":
                ops.append(
                    f"q {linha['cor']} {linha['largura']:.4f} w "
                    f"{linha['x0']:.4f} {y:.4f} m {linha['x1']:.4f} {y:.4f} l S Q"
                )
            else:
                h = linha["largura"]
                ops.append(
                    f"q {linha['cor']} {linha['x0']:.4f} {y - h / 2:.4f} "
                    f"{linha['x1'] - linha['x0']:.4f} {h:.4f} re f Q"
                )
    return ops


def renderizar(
    pdf_modelo: Any,
    campos: list[dict[str, Any]],
    dados: dict[str, Any],
    avisos: Optional[list[str]] = None,
    *,
    exigir_campos: bool = True,
    textos: Optional[dict[str, str]] = None,
    estilos: Optional[dict[str, dict[str, Any]]] = None,
    regioes: Optional[list[dict[str, Any]]] = None,
) -> bytes:
    """
    Aplica os campos ao PDF do modelo e devolve o PDF final (bytes).

    ``textos`` (``"pagina:marcador"`` -> texto) substitui o texto do campo pelo
    que o usuário digitou na prévia — com a mesma fonte, alinhamento, âncora e
    redução do campo. ``estilos`` (``"pagina:marcador"`` -> tipografia) sobrescreve
    tamanho e alinhamento na prévia/prova. ``regioes``, quando fornecida, recebe
    onde cada campo ficou na página (para editar o texto direto na prévia).

    Remove só o texto de cada marcador e escreve o texto novo com a fonte
    embutida no PDF, mesmo tamanho, cor e espaçamento entre letras.
    Se houver `**negrito**` sem a fonte em negrito (no PDF ou na biblioteca), simula
    o negrito e acrescenta aviso em ``avisos`` (quando fornecido).
    """
    import fitz

    from services.papelaria_campos_estilo_service import (
        align_v_de_ancora,
        ancora_de_align_v,
    )

    doc = _abrir(pdf_modelo)
    try:
        por_pagina: dict[int, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
        linhas_por_pagina: dict[int, list[dict[str, Any]]] = {}
        for pidx, page in enumerate(doc):
            fontes_pg = {
                _nome_sem_subconjunto(f[3]): (f[0], f[4]) for f in page.get_fonts(full=True)
            }
            leitura = CoresPagina(page, incluir_fios=True)
            cores = _cores_por_trecho(page, leitura)
            originais = cores_originais_por_texto(doc, page)
            def _da_pagina(c: dict[str, Any], pagina: int = pidx + 1) -> bool:
                return not (c.get("pagina") and int(c["pagina"]) != pagina)

            # Textos juntados a outro campo não são campos por si.
            juntados_pg = {m for c in campos if _da_pagina(c) for m in c.get("juntar") or []}

            def _campos_do_texto(texto: str) -> list[dict[str, Any]]:
                return [
                    c
                    for c in campos
                    if c.get("texto_pdf", c["marcador"]) == texto and _da_pagina(c) and texto not in juntados_pg
                ]

            def _alvo(
                grupo: list[dict[str, Any]],
                texto: str,
                fontes_pg: dict[str, tuple[int, str]] = fontes_pg,
                cores: list[tuple[Any, str]] = cores,
                originais: dict[str, str] = originais,
            ) -> dict[str, Any]:
                base = _span_base(grupo)
                achada = _fonte_do_span(fontes_pg, base["font"])
                if achada is None:
                    raise ProvaPdfError(f"Fonte do campo «{texto}» não encontrada no PDF.")
                xref, recurso = achada
                primeiro = (_spans_com_texto(grupo) or grupo)[0]
                return {
                    "bbox": fitz.Rect(_bbox_do_grupo(grupo)),
                    # x do início da linha; linha de base do trecho principal.
                    "origem": fitz.Point(float(primeiro["origin"][0]), float(base["origin"][1])),
                    "tamanho": float(base["size"]),
                    "chars": [c for c in base["chars"] if c["c"].strip()],
                    "xref": xref,
                    "recurso": recurso,
                    "cor": originais.get(texto)
                    or originais.get(_texto_span(base).strip())
                    or _cor_do_span(cores, base["bbox"]),
                    "topo_y": float(base["origin"][1]),
                    "negrito": _negrito_do_grupo(grupo),
                }

            extras_pg: dict[str, dict[str, Any]] = {}
            vistos: dict[str, int] = {}
            for bloco in page.get_text("rawdict")["blocks"]:
                for linha in bloco.get("lines", []):
                    for grupo in agrupar_spans_da_linha(linha["spans"]):
                        texto = _texto_do_grupo(grupo)
                        if not texto:
                            continue
                        if texto in juntados_pg and texto not in extras_pg:
                            extras_pg[texto] = _alvo(grupo, texto)
                            continue
                        vistos[texto] = vistos.get(texto, 0) + 1
                        ligados = [
                            c for c in _campos_do_texto(texto) if c.get("ocorrencia") in (None, vistos[texto])
                        ]
                        if ligados:
                            alvo = _alvo(grupo, texto)
                            for campo in ligados:
                                por_pagina.setdefault(pidx, []).append((campo, alvo))
                            continue
                        # Compatibilidade: campos salvos antes do agrupamento
                        # apontam para um span isolado da linha.
                        com_texto = _spans_com_texto(grupo)
                        if len(com_texto) < 2:
                            continue
                        for span in com_texto:
                            texto_span = _texto_span(span).strip()
                            ligados_span = [c for c in _campos_do_texto(texto_span) if not c.get("ocorrencia")]
                            if not ligados_span:
                                continue
                            alvo = _alvo([span], texto_span)
                            for campo in ligados_span:
                                por_pagina.setdefault(pidx, []).append((campo, alvo))
            # Campo com textos juntados: um alvo só, do primeiro ao último.
            if extras_pg:
                itens_pg = por_pagina.get(pidx, [])
                for i, (campo, alvo) in enumerate(itens_pg):
                    extras = [extras_pg[m] for m in campo.get("juntar") or [] if m in extras_pg]
                    if extras:
                        itens_pg[i] = (campo, _alvo_juntado(alvo, extras))
            # Linhas horizontais finas (ex.: fio acima do rodapé), antes de mexer na página.
            linhas_por_pagina[pidx] = _linhas_horizontais(page, leitura)
        if not por_pagina:
            if not exigir_campos:
                return doc.tobytes(garbage=3, deflate=True)
            raise ProvaPdfError("Nenhum campo configurado foi encontrado no PDF do modelo.")

        fontes_cache: dict[int, FonteEmbutida] = {}
        biblioteca: dict[str, Optional[tuple[int, str, FonteEmbutida]]] = {}
        for pidx, itens in por_pagina.items():
            page = doc[pidx]
            largura_pg, altura_pg = page.rect.width, page.rect.height
            fontes_pg = {
                _nome_sem_subconjunto(f[3]): (f[0], f[4]) for f in page.get_fonts(full=True)
            }
            planos = []
            fixos: list[tuple[dict[str, Any], dict[str, Any]]] = []
            # Bloco (agrupado na prévia ou detectado na repetição) com alguma linha
            # editada: todas as linhas dele são redesenhadas, empilhadas.
            grupos_editados = {
                g
                for campo, _a in itens
                if (g := _grupo_efetivo(campo, (estilos or {}).get(f"{pidx + 1}:{campo['marcador']}")))
                and textos is not None
                and f"{pidx + 1}:{campo['marcador']}" in textos
            }
            for campo, alvo in itens:
                estilo_item = (estilos or {}).get(f"{pidx + 1}:{campo['marcador']}") or {}
                if campo.get("somente_se_editado") and not (
                    textos is not None and f"{pidx + 1}:{campo['marcador']}" in textos
                ) and not any(
                    # Movido/redimensionado na prévia: redesenha mesmo sem texto editado.
                    estilo_item.get(k) is not None for k in ("x_pt", "y_pt", "tamanho_pt", "align_h", "align_v")
                ) and _grupo_efetivo(campo, (estilos or {}).get(f"{pidx + 1}:{campo['marcador']}")) not in grupos_editados:
                    fixos.append((campo, alvo))
                    continue
                fonte = fontes_cache.get(alvo["xref"])
                if fonte is None:
                    fonte = ler_fonte_embutida(doc, alvo["xref"])
                    if fonte is None:
                        raise ProvaPdfError(
                            f"A fonte do campo «{campo['marcador']}» não está incorporada de forma "
                            "editável. Exporte o PDF do Corel com as fontes incorporadas."
                        )
                    fontes_cache[alvo["xref"]] = fonte
                chave_local = f"{pidx + 1}:{campo['marcador']}"
                # Campos com edição bloqueada ignoram `__textos` da prévia.
                editado = (
                    textos is not None
                    and chave_local in textos
                    and not campo.get("bloquear_edicao")
                )
                if editado:
                    texto, ranges_negrito = _texto_editado(textos[chave_local])
                else:
                    texto, ranges_negrito = _texto_do_campo(campo["template"], dados)
                if campo.get("uppercase"):
                    texto = texto.upper()
                    # Ranges de negrito: offsets se mantêm (mesma quantidade de chars).
                # Texto que já nasce em negrito no modelo: sem marca, continua negrito;
                # com ``negrito_manual`` valem só os trechos marcados no editor.
                base_negrito = _eh_fonte_negrito(fonte.nome)
                if base_negrito and not (editado and estilo_item.get("negrito_manual")):
                    ranges_negrito = [(0, len(texto))] if texto else []
                elif not editado and campo.get("somente_se_editado") and texto == campo.get("texto_pdf", campo["marcador"]):
                    # Réplica só movida/redimensionada: mantém o negrito parcial da linha.
                    ranges_negrito = alvo["negrito"]
                fonte_bold: Optional[FonteEmbutida] = None
                bold_xref = 0
                bold_recurso = ""
                normal_txt = _texto_dos_intervalos(texto, ranges_negrito, False)
                negrito_txt = _texto_dos_intervalos(texto, ranges_negrito, True)
                if base_negrito and normal_txt.strip():
                    normal = _resolver_variante(
                        doc, page, fontes_pg, fonte, normal_txt, fontes_cache, biblioteca, negrito=False
                    )
                    if normal is None:
                        if avisos is not None:
                            avisos.append(
                                f"Não dá para tirar o negrito do campo «{campo['marcador']}»: falta a "
                                f"versão normal da fonte {fonte.nome}. Envie-a em Configurações → "
                                "Papelaria → Fontes."
                            )
                        ranges_negrito, normal_txt, negrito_txt = [(0, len(texto))], "", texto
                    else:
                        # A fonte do modelo passa a ser a dos trechos em negrito.
                        bold_xref, bold_recurso, fonte_bold = alvo["xref"], alvo["recurso"], fonte
                        alvo = {**alvo, "xref": normal[0], "recurso": normal[1], "fonte_medida": fonte}
                        fonte = normal[2]
                elif not base_negrito and negrito_txt.strip():
                    resolvida = _resolver_variante(
                        doc, page, fontes_pg, fonte, negrito_txt, fontes_cache, biblioteca, negrito=True
                    )
                    if resolvida is not None:
                        bold_xref, bold_recurso, fonte_bold = resolvida
                    elif avisos is not None:
                        avisos.append(
                            f"O campo «{campo['marcador']}» usa negrito, mas falta a versão negrito da "
                            f"fonte {fonte.nome}: o negrito foi simulado. Para o traço original, "
                            "envie-a em Configurações → Papelaria → Fontes."
                        )
                faltam = fonte.faltando(normal_txt if fonte_bold is not None else texto)
                if faltam:
                    inteira = _fonte_da_biblioteca(
                        doc, page, fonte.nome, normal_txt if fonte_bold is not None else texto, biblioteca
                    )
                    if inteira is None:
                        raise ProvaPdfError(
                            f"A fonte {fonte.nome} do PDF não tem os caracteres {' '.join(faltam)} "
                            f"(campo «{campo['marcador']}»). Envie a fonte inteira em Configurações → "
                            "Papelaria → Fontes, ou exporte o PDF com a fonte inteira (sem subconjunto)."
                        )
                    xref_i, recurso_i, fonte = inteira
                    alvo = {**alvo, "xref": xref_i, "recurso": recurso_i}
                if fonte_bold is not None and (faltam_b := fonte_bold.faltando(negrito_txt)):
                    inteira = _fonte_da_biblioteca(doc, page, fonte_bold.nome, negrito_txt, biblioteca)
                    if inteira is None:
                        raise ProvaPdfError(
                            f"A fonte negrito {fonte_bold.nome} não tem os caracteres "
                            f"{' '.join(faltam_b)} (campo «{campo['marcador']}»). Envie a fonte "
                            "inteira em Configurações → Papelaria → Fontes, ou exporte o PDF com a "
                            "fonte Bold inteira (sem subconjunto)."
                        )
                    bold_xref, bold_recurso, fonte_bold = inteira
                alvo = {**alvo, "base_negrito": base_negrito}
                planos.append(
                    (campo, alvo, fonte, texto, ranges_negrito, fonte_bold, bold_xref, bold_recurso, editado)
                )
                for caixa in alvo.get("bboxes") or [alvo["bbox"]]:
                    page.add_redact_annot(caixa, fill=False)
            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
                text=fitz.PDF_REDACT_TEXT_REMOVE,
            )
            for _campo, alvo, _fonte, _texto, _ranges, fonte_bold, bold_xref, bold_recurso, _ed in planos:
                garantir_recurso_fonte(doc, page, alvo["recurso"], alvo["xref"])
                if fonte_bold is not None and bold_xref and bold_recurso:
                    garantir_recurso_fonte(doc, page, bold_recurso, bold_xref)

            ops = ["q"]
            # Topo do texto (estimado pela linha de base) antes e depois, por campo.
            medidas: list[dict[str, Any]] = []
            # 1º passo: linhas, tamanho (já reduzido) e posição de cada campo.
            layouts: list[dict[str, Any]] = []
            for campo, alvo, fonte, texto, ranges_negrito, fonte_bold, _bx, bold_recurso, editado in planos:
                bbox: fitz.Rect = alvo["bbox"]
                medida: dict[str, Any] = {
                    "bbox": fitz.Rect(bbox),
                    "topo_original": alvo["topo_y"] - alvo["tamanho"] * 0.85,
                    "topo_novo": None,
                }
                medidas.append(medida)
                regiao: Optional[dict[str, Any]] = None
                chave_estilo = f"{pidx + 1}:{campo['marcador']}"
                estilo_campo = (estilos or {}).get(chave_estilo) or {}
                grupo_exibido = _grupo_exibido(campo, estilo_campo)
                if grupo_exibido:
                    # Bloco: uma pilha com o alinhamento escolhido no editor (padrão:
                    # o detectado, ou desce a partir do topo, cada linha onde estava).
                    campo = {
                        **campo,
                        "grupo": _grupo_efetivo(campo, estilo_campo),
                        "grupo_ancora": ancora_de_align_v(estilo_campo.get("align_v"))
                        or campo.get("grupo_ancora")
                        or "topo",
                        "grupo_alinhamento": estilo_campo.get("align_h")
                        or campo.get("grupo_alinhamento")
                        or "auto",
                    }
                pos_abs = (
                    estilo_campo.get("x_pt") is not None
                    and estilo_campo.get("y_pt") is not None
                )
                if regioes is not None:
                    regiao = {
                        "pagina": pidx + 1,
                        "marcador": campo["marcador"],
                        "texto": texto,
                        "negrito": [[a, b] for a, b in ranges_negrito],
                        "template": "" if editado else _linhas_com_informacao(campo["template"], dados),
                        "valores": {} if editado else _valores_do_template(campo["template"], dados),
                        "editado": editado,
                        "bloquear_edicao": bool(campo.get("bloquear_edicao")),
                        "fonte": getattr(fonte, "nome", None),
                        "fonte_negrito": alvo["base_negrito"],
                        **_grupo_da_regiao(campo, grupo_exibido),
                        "page_w": largura_pg,
                        "page_h": altura_pg,
                    }
                    if editado and not campo.get("uppercase"):
                        # Texto editado na prévia: o template original permite
                        # reconhecer uma nova edição como valor de campo.
                        regiao["template_base"] = _linhas_com_informacao(campo["template"], dados)
                        regiao["valores_base"] = _valores_do_template(campo["template"], dados)
                    regioes.append(regiao)
                lay: dict[str, Any] = {
                    "campo": campo,
                    "alvo": alvo,
                    "fonte": fonte,
                    "fonte_bold": fonte_bold,
                    "bold_recurso": bold_recurso,
                    "medida": medida,
                    "regiao": regiao,
                    "area": fitz.Rect(bbox),
                    "vazio": not texto,
                    "estilo": estilo_campo,
                    "pos_abs": pos_abs,
                    # Texto intacto da repetição: a prévia o move pela esquerda/topo da caixa.
                    "intacto": bool(campo.get("somente_se_editado")) and not editado,
                }
                layouts.append(lay)
                if not texto:
                    continue
                tam = alvo["tamanho"]
                tc = _espacamento_do_marcador(alvo.get("fonte_medida") or fonte, alvo["chars"], tam)
                if estilo_campo.get("tamanho_pt") is not None:
                    novo_tam = float(estilo_campo["tamanho_pt"])
                    if tam > 0:
                        tc *= novo_tam / tam
                    tam = novo_tam
                alinhar = campo.get("alinhamento") or "auto"
                if estilo_campo.get("align_h"):
                    alinhar = str(estilo_campo["align_h"])
                if alinhar == "auto":
                    alinhar = alinhamento_sugerido(bbox.x0, bbox.x1, largura_pg)
                ancora = campo.get("ancora") or "auto"
                av_ui = estilo_campo.get("align_v")
                if av_ui:
                    ancora_ui = ancora_de_align_v(str(av_ui))
                    if ancora_ui:
                        ancora = ancora_ui
                if ancora == "auto":
                    ancora = ancora_sugerida(bbox.y0, bbox.y1, altura_pg)
                segs_linhas = _segmentos_por_linha(texto, ranges_negrito)
                margem = MARGEM_MINIMA_PT
                if alinhar == "esquerda":
                    disponivel = largura_pg - margem - alvo["origem"].x
                elif alinhar == "direita":
                    disponivel = bbox.x1 - margem
                else:
                    cx = (bbox.x0 + bbox.x1) / 2.0
                    disponivel = 2.0 * min(cx - margem, largura_pg - margem - cx)
                maior = max(
                    (
                        _largura_segmentos(segs, fonte, fonte_bold, tam, tc)
                        for segs in segs_linhas
                    ),
                    default=0.0,
                )
                # «Reduzir para caber»: só quando a linha mais larga invadiria a
                # margem mínima de 3 mm da página — e só o necessário para
                # encostar nela (fonte e espaçamento escalam juntos).
                if campo.get("reduzir_para_caber", True) and disponivel > 0 and maior > disponivel:
                    fator = disponivel / maior
                    if fator < FATOR_REDUCAO_MINIMO:
                        fator = FATOR_REDUCAO_MINIMO
                        if avisos is not None:
                            avisos.append(
                                f"O campo «{campo['marcador']}» ficou longo demais: mesmo reduzido a "
                                f"{int(FATOR_REDUCAO_MINIMO * 100)}% ele passa da margem de "
                                f"{MARGEM_MINIMA_MM:g} mm da página."
                            )
                    tam *= fator
                    tc *= fator
                base_y = alvo["origem"].y
                if ancora == "base" and alvo.get("origem_base") is not None:
                    # Campo juntado: a última linha fica onde estava a última do modelo.
                    base_y = alvo["origem_base"].y
                lay.update(
                    {
                        "tam": tam,
                        "tc": tc,
                        "alinhar": alinhar,
                        "ancora": ancora,
                        "segs_linhas": segs_linhas,
                        "entrelinha": tam * float(campo.get("entrelinha") or 1.2),
                        "base_y": base_y,
                    }
                )
            # 2º passo: grupos empilhados — cada campo respeita os outros e o
            # alinhamento vertical (topo/centro/base) é do grupo.
            _empilhar_grupos(layouts, altura_pg)
            # 2b: posição absoluta de `__campos_estilo` (arraste na prévia).
            if any(lay.get("pos_abs") for lay in layouts):
                from services.papelaria_campos_extras_service import _box_from_ancora

                for lay in layouts:
                    if not lay.get("pos_abs"):
                        continue
                    estilo_abs = lay.get("estilo") or {}
                    try:
                        ax = float(estilo_abs["x_pt"])
                        ay = float(estilo_abs["y_pt"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    alinhar_abs = str(
                        estilo_abs.get("align_h")
                        or ("esquerda" if lay.get("intacto") else lay.get("alinhar"))
                        or "esquerda"
                    )
                    if alinhar_abs not in ("esquerda", "centro", "direita"):
                        alinhar_abs = "esquerda"
                    av_ui = "topo"
                    if estilo_abs.get("align_v"):
                        av_ui = str(estilo_abs["align_v"])
                    elif lay.get("ancora") and not lay.get("intacto"):
                        av_ui = align_v_de_ancora(lay.get("ancora"))
                    if av_ui not in ("topo", "meio", "base"):
                        av_ui = "topo"
                    tam_abs = float(lay.get("tam") or lay["alvo"]["tamanho"])
                    entrelinha_abs = float(lay.get("entrelinha") or tam_abs * 1.2)
                    segs_abs = lay.get("segs_linhas") or []
                    n_abs = max(1, len(segs_abs)) if not lay.get("vazio") else 1
                    fonte_abs = lay["fonte"]
                    fonte_bold_abs = lay.get("fonte_bold")
                    tc_abs = float(lay.get("tc") or 0.0)
                    if lay.get("vazio") or not segs_abs:
                        w_abs = max(8.0, float(lay["alvo"]["bbox"].width))
                    else:
                        w_abs = max(
                            (
                                _largura_segmentos(
                                    segs, fonte_abs, fonte_bold_abs, tam_abs, tc_abs
                                )
                                for segs in segs_abs
                            ),
                            default=8.0,
                        )
                        w_abs = max(8.0, w_abs)
                    h_abs = tam_abs * 1.1 + (n_abs - 1) * entrelinha_abs
                    box_abs = _box_from_ancora(
                        ax, ay, w_abs, h_abs, alinhar_abs, av_ui, largura_pg, altura_pg
                    )
                    lay["ancora"] = "topo"
                    # A prévia recalcula x_pt/y_pt pela âncora que valeu aqui (não «topo»):
                    # senão arrastar/setas num campo de base o mandam para o lado oposto.
                    lay["align_v_abs"] = av_ui
                    lay["alinhar"] = alinhar_abs
                    lay["base_y"] = float(box_abs.y0) + tam_abs * 0.85
                    lay["caixa_x"] = (float(box_abs.x0), float(box_abs.x1))
                    lay["area"] = fitz.Rect(box_abs)
            # 3º passo: desenha.
            for lay in layouts:
                if lay["vazio"]:
                    if lay["regiao"] is not None:
                        lay["regiao"]["area"] = _area_relativa(lay["area"], largura_pg, altura_pg)
                        lay["regiao"]["tamanho_pt"] = float(
                            (lay.get("estilo") or {}).get("tamanho_pt") or lay["alvo"]["tamanho"]
                        )
                        alinhar_vazio = (lay.get("estilo") or {}).get("align_h") or lay["campo"].get(
                            "alinhamento"
                        ) or "esquerda"
                        if alinhar_vazio == "auto":
                            alinhar_vazio = "esquerda"
                        lay["regiao"]["align_h"] = alinhar_vazio
                        ancora_vazio = lay.get("ancora") or (lay.get("estilo") or {}).get("align_v") or "topo"
                        if lay.get("align_v_abs"):
                            lay["regiao"]["align_v"] = lay["align_v_abs"]
                        elif ancora_vazio in ("topo", "centro", "base"):
                            lay["regiao"]["align_v"] = align_v_de_ancora(ancora_vazio)
                        else:
                            lay["regiao"]["align_v"] = align_v_de_ancora(
                                ancora_de_align_v(str(ancora_vazio)) or "topo"
                            )
                    continue
                alvo, fonte, fonte_bold = lay["alvo"], lay["fonte"], lay["fonte_bold"]
                bold_recurso, medida, area = lay["bold_recurso"], lay["medida"], lay["area"]
                bbox = alvo["bbox"]
                tam, tc, alinhar, ancora = lay["tam"], lay["tc"], lay["alinhar"], lay["ancora"]
                segs_linhas, entrelinha, base_y = lay["segs_linhas"], lay["entrelinha"], lay["base_y"]
                n = len(segs_linhas)
                # Área = só as linhas desenhadas (apagar uma linha encolhe o campo).
                desenhada: Optional[fitz.Rect] = None
                for i, segs in enumerate(segs_linhas):
                    if ancora == "base":
                        y = base_y - (n - 1 - i) * entrelinha
                    elif ancora == "centro":
                        y = base_y + (i - (n - 1) / 2.0) * entrelinha
                    else:
                        y = base_y + i * entrelinha
                    w = _largura_segmentos(segs, fonte, fonte_bold, tam, tc)
                    # Grupo com alinhamento próprio: a área é a que junta os campos.
                    gx0, gx1 = lay.get("caixa_x") or (bbox.x0, bbox.x1)
                    if alinhar == "direita":
                        x = gx1 - w
                    elif alinhar == "centro":
                        x = (gx0 + gx1) / 2.0 - w / 2.0
                    else:
                        x = gx0 if lay.get("caixa_x") else alvo["origem"].x
                    if w > 0:
                        linha_r = fitz.Rect(x, y - tam * 0.85, x + w, y + tam * 0.25)
                        desenhada = linha_r if desenhada is None else desenhada | linha_r
                        topo = y - tam * 0.85
                        if medida["topo_novo"] is None or topo < medida["topo_novo"]:
                            medida["topo_novo"] = topo
                    cursor = x
                    for trecho, negrito in segs:
                        if not trecho:
                            continue
                        if negrito and fonte_bold is not None:
                            f_use, rec_use = fonte_bold, bold_recurso
                        else:
                            f_use, rec_use = fonte, alvo["recurso"]
                        ops.append(
                            _op_texto(
                                alvo["cor"], rec_use, tam, tc, cursor, altura_pg - y, f_use.codificar(trecho),
                                engrossar=negrito and fonte_bold is None and not alvo["base_negrito"],
                            )
                        )
                        cursor += f_use.largura(trecho, tam, tc)
                if desenhada is not None:
                    area = desenhada
                if lay["regiao"] is not None:
                    lay["regiao"]["area"] = _area_relativa(area, largura_pg, altura_pg)
                    lay["regiao"]["tamanho_pt"] = float(tam)
                    lay["regiao"]["align_h"] = alinhar if alinhar in ("esquerda", "centro", "direita") else "esquerda"
                    lay["regiao"]["align_v"] = lay.get("align_v_abs") or align_v_de_ancora(ancora)
            ops.append("Q")
            if regioes is not None:
                # Textos não editados (base da repetição): clicáveis, mas intactos.
                nomes_xref = {xref: nome for nome, (xref, _rec) in fontes_pg.items()}
                for campo, alvo in fixos:
                    # Linha juntada (pedaços lado a lado): o texto inteiro.
                    texto = campo.get("template") or campo["marcador"]
                    nome_fonte = nomes_xref.get(alvo["xref"]) or ""
                    base_negrito = _eh_fonte_negrito(nome_fonte)
                    if base_negrito:
                        negrito_fixo = [[0, len(texto)]]
                    elif texto == campo.get("texto_pdf", campo["marcador"]):
                        negrito_fixo = [[a, b] for a, b in alvo["negrito"]]
                    else:
                        negrito_fixo = []
                    regioes.append(
                        {
                            "pagina": pidx + 1,
                            "marcador": campo["marcador"],
                            "texto": texto,
                            "negrito": negrito_fixo,
                            "fonte": nome_fonte or None,
                            "fonte_negrito": base_negrito,
                            # Sem isto, o editor aplicava o tamanho padrão (11 pt).
                            "tamanho_pt": float(alvo["tamanho"]),
                            "template": "",
                            "valores": {},
                            "editado": False,
                            "bloquear_edicao": bool(campo.get("bloquear_edicao")),
                            "page_w": largura_pg,
                            "page_h": altura_pg,
                            "area": _area_relativa(alvo["bbox"], largura_pg, altura_pg),
                            **_grupo_da_regiao(campo, _grupo_exibido(campo, {})),
                        }
                    )
            ops_linhas = _mover_linhas_acima(
                doc, page, linhas_por_pagina.get(pidx) or [], medidas
            )
            if ops_linhas:
                ops.extend(ops_linhas)
            page.wrap_contents()
            novo = doc.get_new_xref()
            doc.update_object(novo, "<<>>")
            doc.update_stream(novo, ("\n".join(ops) + "\n").encode("latin-1"))
            conteudos = page.get_contents() + [novo]
            doc.xref_set_key(page.xref, "Contents", "[" + " ".join(f"{x} 0 R" for x in conteudos) + "]")
        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()


def _aplicar_redes(
    modelo_id: int,
    conteudo: bytes,
    selecao: Optional[list[dict[str, str]]],
    avisos: Optional[list[str]],
    *,
    exemplo: bool = False,
    estilo: Optional[str] = None,
    regioes: Optional[list[dict[str, Any]]] = None,
) -> bytes:
    """Bloco de redes sociais do modelo (se configurado) com a escolha do usuário."""
    bloco = carregar_config(int(modelo_id)).get("redes")
    if not isinstance(bloco, dict) or not bloco.get("ativo"):
        return conteudo
    from services import papelaria_redes_service as redes_svc

    if selecao is None and exemplo:
        selecao = redes_svc.selecao_exemplo(bloco)
    return redes_svc.aplicar_bloco(
        conteudo, bloco, selecao or [], avisos, estilo=estilo, regioes=regioes
    )


def _aplicar_campos_extras(
    conteudo: bytes,
    dados: dict[str, Any],
    regioes: list[dict[str, Any]],
    *,
    modelo_id: int,
    estilo_redes: Optional[str] = None,
    avisos: Optional[list[str]] = None,
) -> bytes:
    """Desenha ``__campos_extras`` relativos às regiões já calculadas."""
    from services.papelaria_campos_extras_service import (
        aplicar_campos_extras,
        campos_extras_dos_dados,
    )

    extras = campos_extras_dos_dados(dados or {})
    if not extras:
        return conteudo
    return aplicar_campos_extras(
        conteudo,
        extras,
        regioes,
        modelo_id=int(modelo_id),
        estilo_redes=estilo_redes,
        avisos=avisos,
        partido=str((dados or {}).get("partido") or (dados or {}).get("deputado_partido") or ""),
    )


def estilo_redes_dos_dados(dados: dict[str, Any]) -> Optional[str]:
    """Estilo de logo escolhido pelo usuário (chave ``__redes_estilo``)."""
    from services import papelaria_redes_service as redes_svc

    try:
        return redes_svc.normalizar_estilo_selecao((dados or {}).get(redes_svc.ESTILO_DADOS_KEY))
    except redes_svc.RedesError:
        return None


def selecao_redes_dos_dados(dados: dict[str, Any]) -> Optional[list[dict[str, str]]]:
    """Escolha de redes gravada nos dados (chave ``__redes``)."""
    from services import papelaria_redes_service as redes_svc

    try:
        return redes_svc.normalizar_selecao((dados or {}).get(redes_svc.DADOS_KEY))
    except redes_svc.RedesError:
        return None


def renderizar_composicao(
    composicao: dict[str, dict[str, int]],
    dados: dict[str, Any],
    avisos: Optional[list[str]] = None,
    redes: Optional[list[dict[str, str]]] = None,
    estilo_redes: Optional[str] = None,
    *,
    textos: Optional[dict[str, str]] = None,
    estilos: Optional[dict[str, dict[str, Any]]] = None,
    regioes: Optional[list[dict[str, Any]]] = None,
) -> bytes:
    """
    Frente e verso independentes: aplica os campos na página de frente de um
    modelo e na página de verso de outro e junta as duas num PDF (frente = 1,
    verso = 2), como um modelo frente e verso único.

    ``textos``: textos editados na prévia (``"modelo:pagina:marcador"``).
    ``regioes`` recebe as áreas dos campos com ``pagina_saida`` (0 = frente).
    """
    import fitz

    final = fitz.open()
    try:
        for face in ("frente", "verso"):
            parte = composicao[face]
            mid, pagina = int(parte["modelo_id"]), int(parte["pagina"])
            pdf = caminho_pdf(mid)
            if not pdf.is_file():
                raise ProvaPdfError(f"O modelo do {face} não tem PDF configurado.")
            campos = [
                c
                for c in carregar_config(mid).get("campos") or []
                if c.get("template") and int(c.get("pagina") or 0) in (0, pagina)
            ]
            prefixo = f"{mid}:"
            textos_modelo = {k[len(prefixo):]: v for k, v in (textos or {}).items() if k.startswith(prefixo)}
            estilos_modelo = {
                k[len(prefixo) :]: v for k, v in (estilos or {}).items() if k.startswith(prefixo)
            }
            regioes_face: list[dict[str, Any]] = []
            conteudo = (
                renderizar(
                    pdf,
                    campos,
                    dados,
                    avisos=avisos,
                    exigir_campos=False,
                    textos=textos_modelo,
                    estilos=estilos_modelo,
                    regioes=regioes_face if regioes is not None else None,
                )
                if campos
                else pdf.read_bytes()
            )
            saida = 0 if face == "frente" else 1
            if regioes is not None:
                for r in regioes_face:
                    if r["pagina"] == pagina:
                        regioes.append({**r, "modelo_id": mid, "pagina_saida": saida})
            regioes_redes: list[dict[str, Any]] = []
            conteudo = _aplicar_redes(
                mid,
                conteudo,
                redes,
                avisos,
                estilo=estilo_redes,
                regioes=regioes_redes if regioes is not None else None,
            )
            if regioes is not None:
                for r in regioes_redes:
                    if r["pagina"] == pagina:
                        regioes.append({**r, "modelo_id": mid, "pagina_saida": saida})
            src = fitz.open(stream=conteudo, filetype="pdf")
            try:
                if pagina > src.page_count:
                    raise ProvaPdfError(
                        f"O PDF do modelo do {face} não tem a página {pagina}."
                    )
                final.insert_pdf(src, from_page=pagina - 1, to_page=pagina - 1)
            finally:
                src.close()
        return final.tobytes(garbage=3, deflate=True)
    finally:
        final.close()


# Prévia: maior lado da página com ~2400 px (zoom e telas de alta densidade),
# entre 150 e 600 dpi. Rasterizar custa pouco perto de montar o PDF
# (A4 ≈ 80 ms; cartão 85×50 a 600 dpi ≈ 70 ms).
PREVIA_LADO_PX = 2400
PREVIA_DPI_MIN = 150
PREVIA_DPI_MAX = 600


def dpi_da_previa(page: Any) -> int:
    """Resolução da prévia para a página (adapta ao tamanho do produto)."""
    lado_pol = max(page.rect.width, page.rect.height) / 72.0
    if lado_pol <= 0:
        return PREVIA_DPI_MIN
    return int(max(PREVIA_DPI_MIN, min(PREVIA_DPI_MAX, PREVIA_LADO_PX / lado_pol)))


def _png_da_pagina(page: Any, dpi: Optional[int]) -> str:
    resolucao = dpi or dpi_da_previa(page)
    return "data:image/png;base64," + base64.b64encode(page.get_pixmap(dpi=resolucao).tobytes("png")).decode()


def previa_png(
    modelo_id: int,
    dados: dict[str, Any],
    dpi: Optional[int] = None,
    *,
    modelo: Optional[dict[str, Any]] = None,
    composicao: Optional[dict[str, dict[str, int]]] = None,
    exemplo_redes: bool = False,
) -> dict[str, Any]:
    """
    Aplica os valores e devolve as páginas em PNG (data URL).

    Usada no admin (valores de teste) e na prévia ao vivo da página Papelaria
    (valores do formulário) — a mesma renderização da prova final.
    """
    import fitz

    from services.papelaria_corel_dados_service import preparar_dados
    from services import papelaria_models_service as models_svc

    pdf = caminho_pdf(modelo_id)
    campos: list[dict[str, Any]] = []
    redes = selecao_redes_dos_dados(dados)
    estilo_redes = estilo_redes_dos_dados(dados)
    tem_bloco = bool((carregar_config(modelo_id).get("redes") or {}).get("ativo"))
    if composicao is None:
        if not pdf.is_file():
            raise ProvaPdfError("Envie primeiro o PDF do modelo.")
        campos = [c for c in carregar_config(modelo_id).get("campos") or [] if c.get("template")]
        if not campos and not tem_bloco:
            raise ProvaPdfError("Ligue ao menos um texto do PDF a um campo.")

    if modelo is None:
        modelo = models_svc.get_modelo_by_id(int(modelo_id)) or {}
    avisos: list[str] = []
    t0 = time.perf_counter()
    dados_ok = preparar_dados({k: v for k, v in (dados or {}).items() if not str(k).startswith("__")}, modelo)
    try:
        textos = normalizar_textos((dados or {}).get(TEXTOS_DADOS_KEY))
    except ProvaPdfError:
        textos = {}
    from services.papelaria_campos_estilo_service import campos_estilo_dos_dados

    estilos = campos_estilo_dos_dados(dados or {})
    regioes: list[dict[str, Any]] = []
    if composicao is not None:
        saida = renderizar_composicao(
            composicao,
            dados_ok,
            avisos=avisos,
            redes=redes,
            estilo_redes=estilo_redes,
            textos=textos,
            estilos=estilos,
            regioes=regioes,
        )
    else:
        prefixo = f"{int(modelo_id)}:"
        regioes_modelo: list[dict[str, Any]] = []
        saida = (
            renderizar(
                pdf,
                campos,
                dados_ok,
                avisos=avisos,
                exigir_campos=False,
                textos={k[len(prefixo):]: v for k, v in textos.items() if k.startswith(prefixo)},
                estilos={k[len(prefixo):]: v for k, v in estilos.items() if k.startswith(prefixo)},
                regioes=regioes_modelo,
            )
            if campos
            else pdf.read_bytes()
        )
        regioes = [
            {**r, "modelo_id": int(modelo_id), "pagina_saida": int(r["pagina"]) - 1} for r in regioes_modelo
        ]
        regioes_redes: list[dict[str, Any]] = []
        saida = _aplicar_redes(
            modelo_id,
            saida,
            redes,
            avisos,
            exemplo=exemplo_redes,
            estilo=estilo_redes,
            regioes=regioes_redes,
        )
        for r in regioes_redes:
            regioes.append(
                {
                    **r,
                    "modelo_id": int(modelo_id),
                    "pagina_saida": int(r["pagina"]) - 1,
                }
            )
    for r in regioes:
        if not r.get("chave"):
            r["chave"] = f"{r['modelo_id']}:{r['pagina']}:{r['marcador']}"
    saida = _aplicar_campos_extras(
        saida,
        dados or {},
        regioes,
        modelo_id=int(modelo_id),
        estilo_redes=estilo_redes,
        avisos=avisos,
    )
    ms = int((time.perf_counter() - t0) * 1000)
    doc = fitz.open(stream=saida, filetype="pdf")
    try:
        paginas = [_png_da_pagina(p, dpi) for p in doc]
    finally:
        doc.close()
    return {"paginas": paginas, "ms": ms, "avisos": avisos, "regioes": regioes}


# ---------------------------------------------------------------------------
# Job (modo prova_pdf)
# ---------------------------------------------------------------------------


REPETICAO_DADOS_KEY = "__repeticao"
# Chave dos textos editados na base da repetição: «0:pagina:marcador».
MODELO_ID_REPETICAO = 0


def repeticao_dos_dados(dados: dict[str, Any]) -> Optional[tuple[int, int]]:
    """(ano, nro) da base de repetição pedida nos dados (``__repeticao = "ano-nro"``)."""
    bruto = str((dados or {}).get(REPETICAO_DADOS_KEY) or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,6})", bruto)
    return (int(m.group(1)), int(m.group(2))) if m else None


def renderizar_base_repeticao(
    ano: int,
    nro: int,
    dados_brutos: dict[str, Any],
    avisos: Optional[list[str]] = None,
    regioes: Optional[list[dict[str, Any]]] = None,
) -> tuple[bytes, int]:
    """
    Base da repetição com os textos editados na prévia (os demais intactos).

    OS antiga só frente e OS nova frente e verso: a base é a Frente e o Verso
    vem do modelo escolhido (verso de ``__composicao``), com os dados do
    formulário — como na composição frente/verso independente.
    ``regioes`` recebe ``modelo_id`` e ``pagina_saida`` já definidos.
    """
    import fitz

    from services import papelaria_repeticao_service as rep_svc
    from services.papelaria_faces_service import composicao_do_job

    brutos = dados_brutos or {}
    pdf = rep_svc.caminho_base(ano, nro)
    if not pdf.is_file():
        raise ProvaPdfError("A base da repetição desta SP não existe mais — replique a SP de novo.")
    campos = rep_svc.separar_repetidos(
        [c for c in rep_svc.carregar_config_base(ano, nro).get("campos") or [] if c.get("template")]
    )
    try:
        textos = normalizar_textos(brutos.get(TEXTOS_DADOS_KEY))
    except ProvaPdfError:
        textos = {}
    prefixo = f"{MODELO_ID_REPETICAO}:"
    locais = {k[len(prefixo):]: v for k, v in textos.items() if k.startswith(prefixo)}
    from services.papelaria_campos_estilo_service import campos_estilo_dos_dados

    estilos_todos = campos_estilo_dos_dados(brutos)
    estilos_locais = {k[len(prefixo) :]: v for k, v in estilos_todos.items() if k.startswith(prefixo)}
    regioes_base: list[dict[str, Any]] = []
    # Logos, brasão, fios…: antes dos textos, que reescrevem o conteúdo da página.
    base, movidos, regioes_objetos = rep_svc.retirar_objetos(pdf, locais, estilos_locais)
    conteudo = (
        renderizar(
            base,
            campos,
            {},
            avisos=avisos,
            exigir_campos=False,
            textos=locais,
            estilos=estilos_locais,
            regioes=regioes_base,
        )
        if campos
        else (base if isinstance(base, bytes) else pdf.read_bytes())
    )
    conteudo = rep_svc.colar_objetos(conteudo, pdf, movidos)
    # Objetos primeiro: na prévia os textos ficam por cima e continuam clicáveis.
    regioes_base = [*regioes_objetos, *regioes_base]
    if regioes is not None:
        for r in regioes_base:
            regioes.append({**r, "modelo_id": MODELO_ID_REPETICAO, "pagina_saida": int(r["pagina"]) - 1})
    editados = len(locais)

    from services.papelaria_faces_service import ComposicaoError, normalizar_composicao

    try:
        composicao = normalizar_composicao(brutos.get("__composicao"), permitir_repeticao=True)
    except ComposicaoError:
        composicao = None
    if composicao is None:
        return conteudo, editados

    # Frente e verso montados face a face: da base da repetição (modelo 0) ou
    # de um modelo escolhido na lista (com os dados do formulário).
    from services.papelaria_corel_dados_service import preparar_dados
    from services import papelaria_models_service as models_svc

    if regioes is not None:
        regioes.clear()
    final = fitz.open()
    try:
        with fitz.open(stream=conteudo, filetype="pdf") as doc_base:
            for saida, face in enumerate(("frente", "verso")):
                mid, pag = int(composicao[face]["modelo_id"]), int(composicao[face]["pagina"])
                if mid == MODELO_ID_REPETICAO:
                    if pag > doc_base.page_count:
                        raise ProvaPdfError(
                            "A OS repetida não tem "
                            + ("frente" if face == "frente" else "verso")
                            + " — escolha um modelo para essa face."
                        )
                    final.insert_pdf(doc_base, from_page=pag - 1, to_page=pag - 1)
                    if regioes is not None:
                        for r in regioes_base:
                            if int(r["pagina"]) == pag:
                                regioes.append({**r, "modelo_id": MODELO_ID_REPETICAO, "pagina_saida": saida})
                    continue
                pdf_m = caminho_pdf(mid)
                if not pdf_m.is_file():
                    raise ProvaPdfError(f"O modelo do {face} não tem PDF configurado.")
                modelo_m = models_svc.get_modelo_by_id(mid) or {}
                dados_m = preparar_dados(
                    {k: v for k, v in brutos.items() if not str(k).startswith("__")}, modelo_m
                )
                campos_m = [
                    c
                    for c in carregar_config(mid).get("campos") or []
                    if c.get("template") and int(c.get("pagina") or 0) in (0, pag)
                ]
                prefixo_m = f"{mid}:"
                textos_m = {k[len(prefixo_m):]: v for k, v in textos.items() if k.startswith(prefixo_m)}
                estilos_m = {
                    k[len(prefixo_m) :]: v for k, v in estilos_todos.items() if k.startswith(prefixo_m)
                }
                editados += len(textos_m)
                regioes_m: list[dict[str, Any]] = []
                parte = (
                    renderizar(
                        pdf_m, campos_m, dados_m, avisos=avisos, exigir_campos=False,
                        textos=textos_m, estilos=estilos_m, regioes=regioes_m,
                    )
                    if campos_m
                    else pdf_m.read_bytes()
                )
                parte = _aplicar_redes(
                    mid, parte, selecao_redes_dos_dados(brutos), avisos, estilo=estilo_redes_dos_dados(brutos)
                )
                with fitz.open(stream=parte, filetype="pdf") as src:
                    if pag > src.page_count:
                        raise ProvaPdfError(f"O PDF do modelo do {face} não tem a página {pag}.")
                    final.insert_pdf(src, from_page=pag - 1, to_page=pag - 1)
                if regioes is not None:
                    for r in regioes_m:
                        if int(r["pagina"]) == pag:
                            regioes.append({**r, "modelo_id": mid, "pagina_saida": saida})
        return final.tobytes(garbage=3, deflate=True), editados
    finally:
        final.close()


def previa_repeticao(ano: int, nro: int, dados: dict[str, Any], dpi: Optional[int] = None) -> dict[str, Any]:
    """Prévia ao vivo da base da repetição (mesma resposta de ``previa_png``)."""
    import fitz

    avisos: list[str] = []
    regioes: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    saida, _n = renderizar_base_repeticao(ano, nro, dados, avisos=avisos, regioes=regioes)
    for r in regioes:
        if not r.get("chave"):
            r["chave"] = f"{r['modelo_id']}:{r['pagina']}:{r['marcador']}"
    saida = _aplicar_campos_extras(
        saida,
        dados or {},
        regioes,
        modelo_id=0,
        estilo_redes=estilo_redes_dos_dados(dados or {}),
        avisos=avisos,
    )
    ms = int((time.perf_counter() - t0) * 1000)
    doc = fitz.open(stream=saida, filetype="pdf")
    try:
        paginas = [_png_da_pagina(p, dpi) for p in doc]
    finally:
        doc.close()
    return {"paginas": paginas, "ms": ms, "avisos": avisos, "regioes": regioes}


def renderizar_pdf_final(
    modelo_id: int,
    dados_brutos: dict[str, Any],
    modelo: dict[str, Any],
    avisos: Optional[list[str]] = None,
) -> tuple[bytes, int]:
    """PDF final da prova com preto e cinza só no canal K (ver `_renderizar_pdf_final`)."""
    conteudo, n = _renderizar_pdf_final(modelo_id, dados_brutos, modelo, avisos)
    return normalizar_preto_k(conteudo), n


def _renderizar_pdf_final(
    modelo_id: int,
    dados_brutos: dict[str, Any],
    modelo: dict[str, Any],
    avisos: Optional[list[str]] = None,
) -> tuple[bytes, int]:
    """
    PDF final do produto com os dados do job (os mesmos da prova): campos,
    textos editados na prévia, frente/verso independentes e redes sociais.
    Devolve (PDF, nº de campos aplicados).
    """
    from services.papelaria_corel_dados_service import preparar_dados
    from services.papelaria_faces_service import composicao_do_job

    brutos = dados_brutos or {}
    repeticao = repeticao_dos_dados(brutos)
    if repeticao is not None:
        # Repetição de SP: a prova sai da base recortada da prova antiga.
        regioes_rep: list[dict[str, Any]] = []
        conteudo, n = renderizar_base_repeticao(
            repeticao[0], repeticao[1], brutos, avisos=avisos, regioes=regioes_rep
        )
        for r in regioes_rep:
            if not r.get("chave"):
                r["chave"] = f"{r['modelo_id']}:{r['pagina']}:{r['marcador']}"
        conteudo = _aplicar_campos_extras(
            conteudo,
            brutos,
            regioes_rep,
            modelo_id=0,
            estilo_redes=estilo_redes_dos_dados(brutos),
            avisos=avisos,
        )
        return conteudo, n
    dados = preparar_dados({k: v for k, v in brutos.items() if not str(k).startswith("__")}, modelo)
    composicao = composicao_do_job({"modelo_id": modelo_id, "dados": brutos})
    redes_sel = selecao_redes_dos_dados(brutos)
    estilo_sel = estilo_redes_dos_dados(brutos)
    try:
        textos = normalizar_textos(brutos.get(TEXTOS_DADOS_KEY))
    except ProvaPdfError:
        textos = {}
    from services.papelaria_campos_estilo_service import campos_estilo_dos_dados

    estilos = campos_estilo_dos_dados(brutos)
    if composicao is not None:
        # Frente de um modelo + verso de outro (frente e verso independentes).
        n_campos = sum(
            1
            for face in ("frente", "verso")
            for c in carregar_config(composicao[face]["modelo_id"]).get("campos") or []
            if c.get("template")
        )
        regioes_comp: list[dict[str, Any]] = []
        conteudo = renderizar_composicao(
            composicao,
            dados,
            avisos=avisos,
            redes=redes_sel,
            estilo_redes=estilo_sel,
            textos=textos,
            estilos=estilos,
            regioes=regioes_comp,
        )
        for r in regioes_comp:
            if not r.get("chave"):
                r["chave"] = f"{r['modelo_id']}:{r['pagina']}:{r['marcador']}"
        conteudo = _aplicar_campos_extras(
            conteudo,
            brutos,
            regioes_comp,
            modelo_id=int(modelo_id),
            estilo_redes=estilo_sel,
            avisos=avisos,
        )
        return conteudo, n_campos
    campos = [c for c in carregar_config(int(modelo_id)).get("campos") or [] if c.get("template")]
    pdf = caminho_pdf(int(modelo_id))
    if not pdf.is_file():
        raise ProvaPdfError("O modelo não tem PDF configurado.")
    prefixo = f"{int(modelo_id)}:"
    regioes_modelo: list[dict[str, Any]] = []
    conteudo = (
        renderizar(
            pdf,
            campos,
            dados,
            avisos=avisos,
            exigir_campos=False,
            textos={k[len(prefixo):]: v for k, v in textos.items() if k.startswith(prefixo)},
            estilos={k[len(prefixo):]: v for k, v in estilos.items() if k.startswith(prefixo)},
            regioes=regioes_modelo,
        )
        if campos
        else pdf.read_bytes()
    )
    regioes: list[dict[str, Any]] = [
        {**r, "modelo_id": int(modelo_id), "pagina_saida": int(r["pagina"]) - 1}
        for r in regioes_modelo
    ]
    regioes_redes: list[dict[str, Any]] = []
    conteudo = _aplicar_redes(
        int(modelo_id), conteudo, redes_sel, avisos, estilo=estilo_sel, regioes=regioes_redes
    )
    for r in regioes_redes:
        regioes.append(
            {
                **r,
                "modelo_id": int(modelo_id),
                "pagina_saida": int(r["pagina"]) - 1,
            }
        )
    for r in regioes:
        if not r.get("chave"):
            r["chave"] = f"{r['modelo_id']}:{r['pagina']}:{r['marcador']}"
    conteudo = _aplicar_campos_extras(
        conteudo,
        brutos,
        regioes,
        modelo_id=int(modelo_id),
        estilo_redes=estilo_sel,
        avisos=avisos,
    )
    return conteudo, len(campos)


def gerar_prova_do_job(job_id: int) -> dict[str, Any]:
    """
    Gera BaseSefoc.pdf + ProvaN.pdf do job no servidor e conclui o job como
    o worker faria (aguardando OK do técnico). O job deve estar «processing»
    com WorkerID = WORKER_ID_SERVIDOR.
    """
    from database import db
    from services import papelaria_jobs_service as jobs_svc
    from services import papelaria_models_service as models_svc

    job = jobs_svc.get_job(job_id)
    if not job:
        raise LookupError("Job não encontrado.")
    t0 = time.perf_counter()
    try:
        modelo = models_svc.get_modelo_by_id(int(job["modelo_id"] or 0)) or {}
        conteudo, n_campos = renderizar_pdf_final(int(job["modelo_id"]), job.get("dados") or {}, modelo)

        ano, nro = int(job["ano_protocolo"]), int(job["nro_protocolo"])
        sefoc = jobs_svc.resolve_os_papelaria_dir(ano, nro, create=True)
        _cdr, base_pdf = jobs_svc.build_output_filenames(ano, nro)
        prova_pdf = jobs_svc.build_prova_web_pdf_name(ano, nro)
        prova_numero = jobs_svc.extract_prova_version_from_filename(prova_pdf)
        Path(sefoc, base_pdf).write_bytes(conteudo)
        Path(sefoc, prova_pdf).write_bytes(conteudo)
        ms = int((time.perf_counter() - t0) * 1000)

        dados_job = dict(job.get("dados") or {})
        dados_job.update(
            {
                "prova_web_pdf_name": prova_pdf,
                "prova_numero": prova_numero,
                "prova_pdf_ms": ms,
                "gerado_por": "prova_pdf",
            }
        )
        db.execute_query(
            """
            UPDATE tabPapelariaJobs
            SET Status = %(completed)s,
                ArquivoCdrGerado = NULL,
                ArquivoPdfGerado = %(pdf)s,
                ProvaRevisao = %(pending)s,
                DadosJson = %(dados)s,
                Versao = %(versao)s,
                ConcluidoEm = NOW(),
                Erro = NULL
            WHERE ID = %(id)s AND Status = %(processing)s AND WorkerID = %(worker)s
            """,
            {
                "id": job_id,
                "completed": jobs_svc.STATUS_COMPLETED,
                "pending": jobs_svc.PROVA_REVISAO_PENDING,
                "pdf": base_pdf,
                "dados": json.dumps(dados_job, ensure_ascii=False),
                "versao": prova_numero or 1,
                "processing": jobs_svc.STATUS_PROCESSING,
                "worker": WORKER_ID_SERVIDOR,
            },
        )
        jobs_svc.append_job_log(
            job_id,
            f"Prova PDF gerada no servidor em {ms} ms ({n_campos} campo(s)) — "
            f"{base_pdf} e {prova_pdf}. Aguardando aprovação do técnico.",
            "info",
        )
    except Exception as exc:
        msg = str(exc) if isinstance(exc, (ProvaPdfError, LookupError, OSError)) else f"Falha na Prova PDF: {exc}"
        logger.exception("Prova PDF do job %s falhou", job_id)
        jobs_svc.fail_job(job_id, WORKER_ID_SERVIDOR, msg, retryable=False)
        return jobs_svc.get_job(job_id) or job
    updated = jobs_svc.get_job(job_id) or job
    jobs_svc.broadcast_job_update(updated)
    return updated



# ---------------------------------------------------------------------------
# Bloco de redes sociais (admin)
# ---------------------------------------------------------------------------


def detectar_bloco_redes(modelo_id: int, pagina: int, marcadores: list[str]) -> dict[str, Any]:
    from services import papelaria_redes_service as redes_svc

    pdf = caminho_pdf(modelo_id)
    if not pdf.is_file():
        raise ProvaPdfError("Envie primeiro o PDF do modelo.")
    return redes_svc.detectar_bloco(pdf, int(pagina), [str(m) for m in marcadores or []])


def salvar_bloco_redes(modelo_id: int, raw: Any) -> dict[str, Any]:
    """Grava (ou remove, com vazio) o bloco de redes sociais do modelo."""
    from services import papelaria_redes_service as redes_svc

    pdf = caminho_pdf(modelo_id)
    if not pdf.is_file():
        raise ProvaPdfError("Envie primeiro o PDF do modelo.")
    bloco = redes_svc.normalizar_bloco(raw)
    config = carregar_config(modelo_id)
    if bloco is None:
        config.pop("redes", None)
    else:
        marcadores = {t["marcador"] for t in analisar_pdf(pdf)["textos"]}
        if bloco["fonte_marcador"] not in marcadores:
            raise ProvaPdfError("A linha de referência de fonte não existe no PDF do modelo.")
        config["redes"] = bloco
        # As linhas de exemplo das redes deixam de ser campos de texto.
        exemplo = set(bloco["marcadores"])
        config["campos"] = [c for c in config.get("campos") or [] if c.get("marcador") not in exemplo]
    config["atualizado_em"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _salvar_config(modelo_id, config)
    try:
        from services.papelaria_modelo_admin_service import sincronizar_campos_modelo_pdf

        sincronizar_campos_modelo_pdf(modelo_id, config.get("campos") or [])
    except Exception as exc:
        logger.warning("Prova PDF: campos do modelo %s não atualizados: %s", modelo_id, exc)
    return obter_modelo_pdf(modelo_id)
