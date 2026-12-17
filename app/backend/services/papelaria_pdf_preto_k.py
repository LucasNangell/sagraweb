"""Garante que preto e cinza dos PDFs da Papelaria usem só o canal K.

Preto rico (C+M+Y+K), cinza/preto em RGB e imagens P&B em RGB viram K puro
(`k`/`K`, DeviceGray). Cores cromáticas, spot, degradês e padrões ficam como estão.
Só depende de pikepdf e Pillow (sem PyMuPDF), para rodar em qualquer ambiente.
"""
from __future__ import annotations

import io
import logging
import os
from decimal import Decimal
from typing import Any, Optional, Sequence

import pikepdf
from PIL import Image, ImageChops

logger = logging.getLogger(__name__)

# Tolerâncias: dispersão máxima entre canais para considerar a cor neutra.
_TOL_RGB = 0.03
_TOL_CMY = 0.10
# Escuridão estimada a partir da qual a cor neutra vira preto cheio (K=1).
_ESCURIDAO_PRETO = 0.90
_TOL_IMG = 4  # níveis de 0-255
_MAX_PIXELS_IMG = 16_000_000

_CS_DISPOSITIVO = {
    "/DeviceGray": 1, "/CalGray": 1, "/DeviceRGB": 3, "/CalRGB": 3, "/DeviceCMYK": 4,
}


def k_de_cmyk(c: float, m: float, y: float, k: float) -> Optional[float]:
    """K puro equivalente de um CMYK neutro; None se for cromático ou já for só K."""
    cmy = (c, m, y)
    if max(cmy) <= 0.0005 or max(cmy) - min(cmy) > _TOL_CMY:
        return None
    escuridao = 1 - (1 - k) * (1 - sum(cmy) / 3)
    return 1.0 if escuridao >= _ESCURIDAO_PRETO else escuridao


def k_de_rgb(r: float, g: float, b: float) -> Optional[float]:
    """K puro equivalente de um RGB neutro (cinza/preto); None se for cromático."""
    if max(r, g, b) - min(r, g, b) > _TOL_RGB:
        return None
    return 1 - (r + g + b) / 3


def _preto_k(k: float, traco: bool) -> tuple[list[Decimal], str]:
    k = max(0.0, min(1.0, k))
    return [Decimal(0)] * 3 + [Decimal(str(round(k, 4)))], ("K" if traco else "k")


def _nums(operandos: Sequence[Any]) -> Optional[list[float]]:
    try:
        return [float(o) for o in operandos]
    except (TypeError, ValueError):
        return None  # Name (pattern), string etc.


def _tipo_espaco(nome: Any, recursos: Any) -> Optional[int]:
    """Nº de componentes de um espaço de cor de dispositivo/ICC; None para o resto."""
    if isinstance(nome, pikepdf.Name):
        if (n := _CS_DISPOSITIVO.get(str(nome))) is not None:
            return n
        try:
            nome = recursos.ColorSpace[nome]
        except Exception:
            return None
    if isinstance(nome, pikepdf.Array) and len(nome):
        tipo = str(nome[0])
        if tipo == "/ICCBased":
            try:
                n = int(nome[1].get("/N"))
            except Exception:
                return None
            return n if n in (1, 3, 4) else None
        return _CS_DISPOSITIVO.get(tipo)
    return None


def _converter_cor(operandos: Sequence[Any], n: int, traco: bool) -> Optional[tuple[list[Decimal], str]]:
    v = _nums(operandos)
    if v is None or len(v) != n:
        return None
    if n == 1:
        return _preto_k(1 - v[0], traco)
    k = k_de_rgb(*v) if n == 3 else k_de_cmyk(*v)
    return None if k is None else _preto_k(k, traco)


def _transformar_conteudo(instrucoes: Sequence[Any], recursos: Any, inicial: Optional[int]) -> tuple[list[Any], bool]:
    saida: list[Any] = []
    mudou = False
    estado = {"f": inicial, "s": inicial}
    pilha: list[dict[str, Optional[int]]] = []
    for ins in instrucoes:
        operandos, op = list(ins.operands), str(ins.operator)
        novo: Optional[tuple[list[Any], str]] = None
        if op == "q":
            pilha.append(dict(estado))
        elif op == "Q":
            if pilha:
                estado = pilha.pop()
        elif op in ("g", "G", "rg", "RG", "k", "K"):
            n = {"g": 1, "rg": 3, "k": 4}[op.lower()]
            estado["s" if op.isupper() else "f"] = n
            novo = _converter_cor(operandos, n, op.isupper())
        elif op in ("cs", "CS") and operandos:
            estado["s" if op == "CS" else "f"] = _tipo_espaco(operandos[0], recursos)
        elif op in ("sc", "scn", "SC", "SCN"):
            n = estado["s" if op.isupper() else "f"]
            if n:
                novo = _converter_cor(operandos, n, op.isupper())
        if novo is not None:
            operandos_novos, op_novo = novo
            saida.append(pikepdf.ContentStreamInstruction(operandos_novos, pikepdf.Operator(op_novo)))
            estado["s" if op_novo == "K" else "f"] = 4
            mudou = True
        else:
            saida.append(ins)
    return saida, mudou


def _imagem_para_cinza(img: pikepdf.Stream) -> bool:
    """RGB neutro (ou ICC cinza) -> DeviceGray de 8 bits. True se alterou."""
    if img.get("/ImageMask") or "/Mask" in img or "/Decode" in img or img.get("/BitsPerComponent") != 8:
        return False
    n = _tipo_espaco(img.get("/ColorSpace"), None)
    if n not in (1, 3) or str(img.get("/ColorSpace")) == "/DeviceGray":
        return False
    if int(img.get("/Width", 0)) * int(img.get("/Height", 0)) > _MAX_PIXELS_IMG:
        return False
    try:
        pil = pikepdf.PdfImage(img).as_pil_image()
        if pil.mode == "RGB":
            r, g, b = pil.split()
            for par in ((r, g), (r, b)):
                if ImageChops.difference(*par).point(lambda v: 255 if v > _TOL_IMG else 0).getbbox():
                    return False
            pil = Image.merge("RGB", (r, g, b)).convert("L")
        elif pil.mode != "L":
            return False
        dados = pil.tobytes()
    except Exception:
        return False
    img.write(dados)  # sem filtro: pikepdf comprime ao salvar
    img.ColorSpace = pikepdf.Name.DeviceGray
    for chave in ("/DecodeParms", "/Filter"):
        if chave in img:
            del img[chave]
    return True


def _percorrer(obj: Any, recursos: Any, inicial: Optional[int], pdf: pikepdf.Pdf, vistos: set, pagina: bool) -> int:
    """Normaliza o conteúdo de `obj` (página ou form) e dos recursos que ele usa."""
    alteracoes = 0
    xobjs = recursos.get("/XObject") if recursos is not None else None
    for nome, xo in (xobjs.items() if xobjs is not None else []):
        if xo.objgen in vistos:
            continue
        vistos.add(xo.objgen)
        sub = xo.get("/Subtype")
        if sub == "/Image":
            alteracoes += _imagem_para_cinza(xo)
        elif sub == "/Form":
            alteracoes += _percorrer(xo, xo.get("/Resources", recursos), None, pdf, vistos, False)
    padroes = recursos.get("/Pattern") if recursos is not None else None
    for nome, pat in (padroes.items() if padroes is not None else []):
        if isinstance(pat, pikepdf.Stream) and pat.objgen not in vistos:
            vistos.add(pat.objgen)
            alteracoes += _percorrer(pat, pat.get("/Resources", recursos), None, pdf, vistos, False)
    try:
        instrucoes = pikepdf.parse_content_stream(obj)
    except Exception:
        return alteracoes
    novas, mudou = _transformar_conteudo(instrucoes, recursos, 1 if pagina else None)
    if mudou:
        dados = pikepdf.unparse_content_stream(novas)
        if pagina:
            obj.Contents = pdf.make_stream(dados)
        else:
            obj.write(dados)
        alteracoes += 1
    return alteracoes


def normalizar_preto_k(pdf_bytes: bytes) -> bytes:
    """Devolve o PDF com preto/cinza só em K. Em caso de falha, devolve o original."""
    try:
        with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
            vistos: set = set()
            total = 0
            for pagina in pdf.pages:
                total += _percorrer(pagina.obj, pagina.obj.get("/Resources"), 1, pdf, vistos, True)
            if not total:
                return pdf_bytes
            saida = io.BytesIO()
            pdf.save(saida)
            return saida.getvalue()
    except Exception:
        logger.warning("Não foi possível normalizar preto/cinza para K; PDF mantido.", exc_info=True)
        return pdf_bytes


def normalizar_arquivo(caminho: str | os.PathLike[str]) -> bool:
    """Normaliza o PDF no lugar. True se o arquivo mudou."""
    with open(caminho, "rb") as f:
        antes = f.read()
    depois = normalizar_preto_k(antes)
    if depois is antes:
        return False
    tmp = f"{caminho}.k.tmp"
    with open(tmp, "wb") as f:
        f.write(depois)
    os.replace(tmp, caminho)
    return True
