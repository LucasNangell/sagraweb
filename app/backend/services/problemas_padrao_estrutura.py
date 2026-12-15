"""
Biblioteca tabProblemasPadrao estruturada: conversão do HTML legado em campos
(Descricao, Observacoes, NotaInterna, providências por opção) e projeção de volta
para ProbTecHTML. Ver docs/PLANO_BIBLIOTECA_PROBLEMAS_PADRAO.md.
"""
from __future__ import annotations

import html as html_module
import re
import unicodedata
from html.parser import HTMLParser
from typing import Any, Optional

from services.pdf_html_convert import PT_DOCUMENT_STYLES

TIPO_CLIENTE = "cliente_corrige"
TIPO_GRAFICA = "grafica_ajusta"
TIPO_IMPRIMIR = "imprimir_como_esta"
TIPOS_PROVIDENCIA = (TIPO_CLIENTE, TIPO_GRAFICA, TIPO_IMPRIMIR)

# Ordem de exibição na biblioteca do Lab.
CATEGORIAS = (
    "Arquivo",
    "Divergências na OS",
    "Formato final",
    "Paginação e montagem",
    "Numeração de páginas",
    "Margens",
    "Sangria",
    "Lombada",
    "Acabamento",
    "Cores",
    "Imagens",
    "Fontes",
    "Editoração",
    "Elementos oficiais",
)

# (regex sobre o título normalizado, categoria) — a primeira que casar vence.
_REGRAS_CATEGORIA = (
    (r"^acabamento", "Acabamento"),
    (r"^cores|calco inadequado de ciano", "Cores"),
    (r"^arquivo", "Arquivo"),
    (r"^divergencias na os", "Divergências na OS"),
    (r"^editoracao|^restricoes editoriais", "Editoração"),
    (r"chancela", "Elementos oficiais"),
    (r"^fonte", "Fontes"),
    (r"^formato final|cartao de visita", "Formato final"),
    (r"^imagens", "Imagens"),
    (r"^mancha grafica|^margens", "Margens"),
    (r"lombada", "Lombada"),
    (r"^sangria", "Sangria"),
    (r"^numeracao de paginas", "Numeração de páginas"),
    (r"^espelhamento|^multiplo de 4|^paginas no arquivo|^sequencia", "Paginação e montagem"),
)

_INLINE_TAGS = {"strong", "b", "em", "i", "u", "br", "table", "tr", "th", "td", "thead", "tbody"}
_VOID_TAGS = {"br", "meta", "img", "hr", "link"}
_SKIP_TAGS = {"head", "title", "style", "script"}
_SEFOC_PREFIX_RE = re.compile(r"^\s*alerta\s+sefoc\s*:?\s*", re.IGNORECASE)
_OBS_SEFOC_RE = re.compile(r"\(\s*para\s+sefoc\s*\)", re.IGNORECASE)
_OU_FINAL_RE = re.compile(r"[\s;,]*\bou\s*[.;]?\s*$", re.IGNORECASE)


def normalizar(value: str) -> str:
    s = unicodedata.normalize("NFD", value or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip().lower()


def categoria_por_titulo(titulo: str) -> Optional[str]:
    t = normalizar(titulo)
    for padrao, categoria in _REGRAS_CATEGORIA:
        if re.search(padrao, t):
            return categoria
    return None


def tipo_providencia(texto: str) -> str:
    t = normalizar(texto)
    if not t.startswith("autoriz"):
        return TIPO_CLIENTE
    if "desconsiderando" in t or re.match(r"autoriza\w* (a )?impressao", t):
        return TIPO_IMPRIMIR
    return TIPO_GRAFICA


class _Bloco:
    def __init__(self, tag: str, classes: list[str]) -> None:
        self.tag = tag
        self.classes = classes
        self.html: list[str] = []
        self.texto: list[str] = []

    @property
    def text(self) -> str:
        # Só <br> vira quebra de linha; o resto do espaço em branco colapsa.
        linhas = (re.sub(r"\s+", " ", l).strip() for l in "".join(self.texto).split("\n"))
        return "\n".join(l for l in linhas if l)

    @property
    def inner(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.html)).strip()


class _Leitor(HTMLParser):
    """Lê o corpo do HTML legado como sequência de blocos classificados."""

    _BLOCO_CLASSES = ("description", "action-item", "alert-sefoc", "tips-title", "providencias-bar", "section-title")

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocos: list[_Bloco] = []
        self._atual: Optional[_Bloco] = None
        self._depth = 0  # profundidade dentro do bloco atual
        self._skip = 0
        self.avisos: list[str] = []

    def _classes(self, attrs) -> list[str]:
        return (dict(attrs).get("class") or "").split()

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if self._skip:
            return
        classes = self._classes(attrs)
        if self._atual is not None:
            if tag not in _VOID_TAGS:
                self._depth += 1
            if tag in _INLINE_TAGS:
                self._atual.html.append(f"<{tag}>")
            if tag == "br":
                self._atual.texto.append("\n")
            return
        if any(c in self._BLOCO_CLASSES for c in classes) or tag == "table":
            self._atual = _Bloco(tag, classes)
            self._depth = 0
            if tag == "table":
                self._atual.html.append("<table>")
            return
        if "img-placeholder" in classes or tag == "img":
            self.avisos.append("imagem descartada (não há arquivo de imagem no modelo)")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in _VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if self._skip or self._atual is None:
            return
        if self._depth > 0:
            self._depth -= 1
            if tag in _INLINE_TAGS and tag != "br":
                self._atual.html.append(f"</{tag}>")
            return
        if self._atual.tag == "table":
            self._atual.html.append("</table>")
        self.blocos.append(self._atual)
        self._atual = None

    def handle_data(self, data):
        if self._skip:
            return
        if self._atual is not None:
            self._atual.html.append(html_module.escape(data, quote=False))
            self._atual.texto.append(data.replace("\n", " "))
        elif data.strip():
            self.avisos.append(f"texto fora de bloco conhecido: {data.strip()[:80]!r}")


def _paragrafo(bloco: _Bloco) -> str:
    if bloco.tag == "table":
        return bloco.inner
    if "tips-title" in bloco.classes:
        return f'<p class="tips-title">{bloco.inner}</p>'
    if "obs" in bloco.classes:
        return f'<p class="description obs">{bloco.inner}</p>'
    return f'<p class="description">{bloco.inner}</p>'


def _agrupar_opcoes(itens: list[str]) -> list[dict[str, str]]:
    """Linhas soltas → opções. «ou» fecha a opção; «Autorizar…» sempre abre outra."""
    opcoes: list[list[str]] = []
    atual: list[str] = []

    def fechar() -> None:
        nonlocal atual
        if atual:
            opcoes.append(atual)
        atual = []

    for item in itens:
        texto = item.strip()
        if normalizar(texto).strip(" ;.,") in ("ou", ""):
            fechar()
            continue
        if normalizar(texto).startswith("autoriz"):
            fechar()
        sem_ou = _OU_FINAL_RE.sub("", texto)
        atual.append(sem_ou.strip())
        if sem_ou != texto:
            fechar()
    fechar()
    return [{"texto": "\n".join(linhas), "tipo": tipo_providencia(linhas[0])} for linhas in opcoes]


def _nomear_placeholders(*textos: str) -> tuple[list[str], list[str]]:
    """Troca ## por {{nome}} único dentro do modelo; devolve textos e nomes."""
    usados: dict[str, int] = {}
    nomes: list[str] = []

    def nome_para(antes: str, depois: str) -> str:
        if depois.strip().lower().startswith("mm"):
            base = "medida_mm"
        elif "pagina" in normalizar(antes):
            base = "paginas"
        else:
            base = "valor"
        usados[base] = usados.get(base, 0) + 1
        nome = base if usados[base] == 1 else f"{base}_{usados[base]}"
        nomes.append(nome)
        return nome

    out = []
    for texto in textos:
        partes = re.split(r"##", texto or "")
        acc = partes[0]
        for depois in partes[1:]:
            acc += "{{" + nome_para(acc[-20:], depois[:4]) + "}}" + depois
        out.append(acc)
    return out, nomes


def parse_problema_html(html: str, titulo: str = "") -> dict[str, Any]:
    leitor = _Leitor()
    leitor.feed(html or "")
    leitor.close()
    avisos = list(leitor.avisos)

    descricao: list[str] = []
    observacoes: list[str] = []
    notas: list[str] = []
    itens: list[str] = []
    fase = "descricao"
    titulo_html = ""

    for bloco in leitor.blocos:
        if "section-title" in bloco.classes:
            titulo_html = bloco.text
            continue
        if "providencias-bar" in bloco.classes:
            fase = "providencias"
            continue
        if "action-item" in bloco.classes:
            if bloco.text:
                itens.append(bloco.text)
            continue
        if "alert-sefoc" in bloco.classes:
            nota = _SEFOC_PREFIX_RE.sub("", bloco.text).strip()
            if nota:
                notas.append(nota)
            else:
                avisos.append("alerta SEFOC vazio")
            continue
        if "obs" in bloco.classes and _OBS_SEFOC_RE.search(bloco.text):
            nota = re.sub(r"^\s*observa\w*\s*\(\s*para\s+sefoc\s*\)\s*:?\s*", "", bloco.text, flags=re.I)
            notas.append(nota.strip())
            continue
        if not bloco.text and bloco.tag != "table":
            continue
        if fase == "descricao":
            descricao.append(_paragrafo(bloco))
        else:
            # Tudo que vem depois das providências (dicas, observações) vai ao cliente.
            observacoes.append(_paragrafo(bloco))

    providencias = _agrupar_opcoes(itens)
    if not providencias:
        avisos.append("sem providências")
    for p in providencias:
        if len(normalizar(p["texto"])) < 15:
            avisos.append(f"providência curta/incompleta: {p['texto']!r}")
    if titulo and titulo_html and normalizar(titulo_html) != normalizar(titulo):
        avisos.append(f"título do HTML difere: {titulo_html!r}")

    textos = ["".join(descricao), "".join(observacoes)] + [p["texto"] for p in providencias]
    textos, placeholders = _nomear_placeholders(*textos)
    for p, texto in zip(providencias, textos[2:]):
        p["texto"] = texto

    return {
        "descricao": textos[0],
        "observacoes": textos[1],
        "nota_interna": "\n".join(notas),
        "providencias": providencias,
        "placeholders": placeholders,
        "avisos": avisos,
    }


def render_problema_html(
    titulo: str,
    descricao: str,
    providencias: list[dict[str, Any]],
    observacoes: str = "",
) -> str:
    """Projeção para ProbTecHTML (mesmo layout dos snapshots). Nota interna nunca entra."""
    partes = [
        f"<style>{PT_DOCUMENT_STYLES}</style>",
        '<div class="document-container">',
        f'<h2 class="section-title">{html_module.escape(titulo or "", quote=False)}</h2>',
        descricao or "",
    ]
    itens = [p for p in providencias if (p.get("texto") or "").strip()]
    if itens:
        lis = []
        for i, p in enumerate(itens):
            linhas = [html_module.escape(l.strip(), quote=False) for l in p["texto"].splitlines() if l.strip()]
            sufixo = "; ou" if i < len(itens) - 1 else ""
            corpo = "<br>\n".join(linhas)
            lis.append(f'<li class="action-item">{corpo}{sufixo}</li>')
        partes.append('<div class="providencias-bar">Providências</div>')
        partes.append(f'<ul class="action-list">{"".join(lis)}</ul>')
    partes.append(observacoes or "")
    partes.append("</div>")
    return "".join(partes)
