"""
Geração Corel/PDF — lógica extraída de Modelos/papelaria/papelaria.py.
Sempre trabalha em cópia temporária do modelo; nunca salva por cima do original.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from dataclasses import dataclass
from datetime import date
from typing import Any, Callable, Optional

from runtime import dispatch_corel_application

logger = logging.getLogger(__name__)


class CorelGenerationError(Exception):
    pass


# HRESULT COM comuns (pywintypes.com_error args[0])
_COM_HRESULT_MESSAGES: dict[int, str] = {
    -2146959355: (
        "Não foi possível iniciar o CorelDRAW nesta máquina. "
        "Verifique se o CorelDRAW está instalado, licenciado e não bloqueado "
        "por outro processo."
    ),
    -2147221164: (
        "CorelDRAW não está instalado ou não está registrado no Windows "
        "(automação COM indisponível)."
    ),
    -2147024891: "Acesso negado ao recurso solicitado.",
    -2147024894: "Arquivo não encontrado.",
    -2147024893: "Caminho não encontrado ou indisponível na rede.",
    -2147024864: "Arquivo em uso por outro programa — feche o CorelDRAW ou o arquivo e tente novamente.",
    -2147220995: "Conexão com o CorelDRAW perdida durante a geração.",
    -2147023174: "CorelDRAW não respondeu (RPC indisponível).",
    -2147417848: "CorelDRAW ocupado — operação não concluída a tempo.",
}


def humanizar_erro_corel(exc: BaseException, *, contexto: str = "") -> str:
    """Traduz erros COM/OS genéricos para mensagens claras ao usuário."""
    prefixo = f"{contexto}: " if contexto else ""

    try:
        import pywintypes

        if isinstance(exc, pywintypes.com_error):
            hr = int(exc.args[0]) if exc.args else None
            if hr is not None and hr in _COM_HRESULT_MESSAGES:
                return prefixo + _COM_HRESULT_MESSAGES[hr]
            texto = str(exc.args[1]).strip() if len(exc.args) > 1 and exc.args[1] else ""
            if texto and texto.lower() not in ("none", "falha na execução do servidor"):
                return prefixo + texto
            if hr is not None:
                return prefixo + (
                    f"Erro do CorelDRAW (código {hr}). "
                    "Verifique instalação, licença e acesso aos arquivos."
                )
    except Exception:
        pass

    if isinstance(exc, CorelGenerationError):
        return prefixo + str(exc)

    if isinstance(exc, FileNotFoundError):
        return prefixo + (
            f"Arquivo não encontrado: {exc.filename or exc}. "
            "Confira se o modelo .cdr existe na pasta de modelos do worker "
            "e se o caminho de rede está acessível."
        )

    if isinstance(exc, PermissionError):
        alvo = getattr(exc, "filename", None) or str(exc)
        return prefixo + (
            f"Sem permissão para acessar ou gravar: {alvo}. "
            "Verifique permissões de rede/pasta com o administrador."
        )

    if isinstance(exc, OSError):
        msg = str(exc).lower()
        alvo = getattr(exc, "filename", None) or ""
        if exc.errno in (13, 5) or "permission" in msg or "acesso negado" in msg:
            return prefixo + (
                f"Sem permissão para acessar o caminho{f': {alvo}' if alvo else ''}. "
                "Verifique permissões de rede/pasta."
            )
        if exc.errno in (2, 3) or "not found" in msg or "não encontrado" in msg:
            return prefixo + (
                f"Caminho ou arquivo não encontrado{f': {alvo}' if alvo else ''}. "
                "Verifique se a pasta da OS e o modelo existem e estão acessíveis."
            )
        if "network" in msg or "rede" in msg or "unc" in msg:
            return prefixo + (
                "Caminho de rede indisponível. Verifique conexão com o servidor de arquivos."
            )

    texto = str(exc).strip()
    if texto.startswith("(-214") and "Falha na execução do servidor" in texto:
        return prefixo + _COM_HRESULT_MESSAGES[-2146959355]

    if texto:
        return prefixo + texto
    return prefixo + "Falha desconhecida na geração Corel/PDF."


def validar_acesso_job(
    caminho_modelo: str,
    output_dir: str,
    *,
    models_cache_dir: str = "",
) -> None:
    """Valida modelo e pasta de saída antes de abrir o CorelDRAW (fail-fast)."""
    if not caminho_modelo or not str(caminho_modelo).strip():
        raise CorelGenerationError("Caminho do modelo .cdr não informado.")

    if not os.path.isfile(caminho_modelo):
        raise CorelGenerationError(
            humanizar_erro_corel(
                FileNotFoundError(caminho_modelo),
                contexto="Modelo indisponível",
            )
        )

    try:
        with open(caminho_modelo, "rb") as handle:
            handle.read(1)
    except OSError as exc:
        raise CorelGenerationError(
            humanizar_erro_corel(exc, contexto="Não foi possível ler o modelo")
        ) from exc

    if models_cache_dir:
        try:
            os.makedirs(models_cache_dir, exist_ok=True)
        except OSError as exc:
            raise CorelGenerationError(
                humanizar_erro_corel(exc, contexto="Cache local de modelos indisponível")
            ) from exc

    if not output_dir or not str(output_dir).strip():
        raise CorelGenerationError("Pasta de saída (Sefoc da OS) não informada.")

    try:
        os.makedirs(output_dir, exist_ok=True)
        probe = os.path.join(output_dir, ".sagra_write_probe")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        os.remove(probe)
    except OSError as exc:
        raise CorelGenerationError(
            humanizar_erro_corel(
                exc,
                contexto=f"Não foi possível gravar na pasta de saída ({output_dir})",
            )
        ) from exc


def validar_acesso_export_cdr(caminho_cdr: str, output_dir: str) -> None:
    """Valida CDR existente da OS e pasta de saída antes de exportar PDF."""
    if not caminho_cdr or not str(caminho_cdr).strip():
        raise CorelGenerationError("Caminho do Corel existente não informado.")

    if not os.path.isfile(caminho_cdr):
        raise CorelGenerationError(
            humanizar_erro_corel(
                FileNotFoundError(caminho_cdr),
                contexto="Corel da OS indisponível",
            )
        )

    try:
        with open(caminho_cdr, "rb") as handle:
            handle.read(1)
    except OSError as exc:
        raise CorelGenerationError(
            humanizar_erro_corel(exc, contexto="Não foi possível ler o Corel da OS")
        ) from exc

    if not output_dir or not str(output_dir).strip():
        raise CorelGenerationError("Pasta de saída (Sefoc da OS) não informada.")

    try:
        os.makedirs(output_dir, exist_ok=True)
        probe = os.path.join(output_dir, ".sagra_write_probe")
        with open(probe, "w", encoding="utf-8") as handle:
            handle.write("ok")
        os.remove(probe)
    except OSError as exc:
        raise CorelGenerationError(
            humanizar_erro_corel(
                exc,
                contexto=f"Não foi possível gravar na pasta de saída ({output_dir})",
            )
        ) from exc


def encerrar_corel_forcadamente(*, matar_processo: bool = False) -> None:
    """Encerra sessão COM; opcionalmente finaliza CorelDRW.exe (job cancelado/timeout)."""
    if not matar_processo:
        reset_corel_session()
        return
    if _corel_session.tomada_pelo_usuario():
        # Instância passou a ser do designer: nunca matar o Corel dele.
        _corel_session.descartar()
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    for image_name in COREL_PROCESS_IMAGE_NAMES:
        try:
            subprocess.run(
                ["taskkill", "/F", "/IM", image_name],
                capture_output=True,
                timeout=15,
                creationflags=flags,
            )
        except Exception:
            pass
    # Processo morto: a referência COM não vale mais. Se a chamada veio de fora
    # da thread do Corel (timeout/cancelamento), ela pode estar presa: recria.
    _corel_session.descartar()
    if not _corel_thread.na_thread():
        _corel_thread.reiniciar()


@dataclass
class GenerationResult:
    cdr_path: str
    pdf_path: str
    logs: list[str]
    # PDF completo (com contornos de referência) para montar a prova do cliente
    # quando o PDF Base (JDF) saiu sem eles. None = o PDF Base serve à prova.
    prova_pdf_path: Optional[str] = None


def limpar_nome_arquivo(texto: str) -> str:
    texto = str(texto).strip()
    texto = re.sub(r'[\\/*?:"<>|]', "", texto)
    texto = re.sub(r"\s+", "_", texto)
    return texto


def normalizar_gabinete(valor: str) -> str:
    numeros = re.findall(r"\d+", str(valor))
    if not numeros:
        return str(valor).strip()
    numero = numeros[-1]
    if len(numero) > 3:
        numero = numero[-3:]
    return numero.zfill(3)


def normalizar_quebras_para_corel(texto: Optional[str]) -> str:
    if texto is None:
        return ""
    texto = str(texto)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return texto.replace("\n", chr(13))


def overlay_campos_com_templates_preview(
    campos: dict[str, Any],
    preview_config: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """Usa o template da prévia (ex.: **negrito**) no objeto Corel de mesmo id."""
    if not preview_config or not isinstance(campos, dict):
        return campos
    overlay: dict[str, str] = {}
    for face in preview_config.get("faces") or []:
        if not isinstance(face, dict):
            continue
        for el in face.get("elementos") or []:
            if not isinstance(el, dict):
                continue
            eid = str(el.get("id") or "").strip()
            tpl = el.get("template")
            if eid and tpl is not None and str(tpl).strip():
                overlay[eid] = str(tpl)
    if not overlay:
        return campos
    out = dict(campos)
    lower_to_key = {str(k).lower(): k for k in out}
    for eid, tpl in overlay.items():
        if eid in out:
            out[eid] = tpl
        elif eid.lower() in lower_to_key:
            out[lower_to_key[eid.lower()]] = tpl
    return out


VARIAVEIS_DERIVADAS = frozenset({"artigo", "genero_curto"})


def enriquecer_variaveis_derivadas(dados: dict[str, Any]) -> dict[str, Any]:
    out = dict(dados)
    feminino = "deputada" in str(out.get("genero") or "").lower()
    out["artigo"] = "da" if feminino else "do"
    out["genero_curto"] = "Deputada" if feminino else "Deputado"
    return out


def parse_inline_bold(texto: str) -> tuple[str, list[tuple[int, int]]]:
    """Remove pares `**...**` e devolve texto plano + intervalos 0-based em negrito."""
    plain_parts: list[str] = []
    ranges: list[tuple[int, int]] = []
    plain_len = 0
    i = 0
    n = len(texto)
    while i < n:
        if texto.startswith("**", i):
            close = texto.find("**", i + 2)
            if close < 0:
                plain_parts.append(texto[i:])
                break
            inner = texto[i + 2 : close]
            if inner:
                start = plain_len
                plain_parts.append(inner)
                plain_len += len(inner)
                ranges.append((start, start + len(inner)))
            i = close + 2
            continue
        plain_parts.append(texto[i])
        plain_len += 1
        i += 1
    return "".join(plain_parts), ranges


def _substituir_placeholders(texto_modelo: str, dados: dict[str, Any]) -> str:
    resolvidos = enriquecer_variaveis_derivadas(dados)

    def trocar(match: re.Match[str]) -> str:
        nome_var = match.group(1).strip()
        if nome_var == "nome_acessor":
            nome_var = "nome_assessor"
        return str(resolvidos.get(nome_var, ""))

    return re.sub(r"\{([^{}]+)\}", trocar, texto_modelo)


def substituir_variaveis_com_estilo(
    texto_modelo: Optional[str], dados: dict[str, Any]
) -> Optional[tuple[str, list[tuple[int, int]]]]:
    if texto_modelo is None:
        return None
    texto = _substituir_placeholders(str(texto_modelo), dados)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    plain, ranges = parse_inline_bold(texto)
    return normalizar_quebras_para_corel(plain), ranges


def substituir_variaveis(texto_modelo: Optional[str], dados: dict[str, Any]) -> Optional[str]:
    if texto_modelo is None:
        return None
    styled = substituir_variaveis_com_estilo(texto_modelo, dados)
    if styled is None:
        return None
    return styled[0]


def extrair_variaveis(texto: Optional[str]) -> set[str]:
    if not texto:
        return set()
    variaveis = set(re.findall(r"\{([^{}]+)\}", str(texto)))
    if "nome_acessor" in variaveis:
        variaveis.remove("nome_acessor")
        variaveis.add("nome_assessor")
    return variaveis - VARIAVEIS_DERIVADAS


def dividir_frente_verso(texto: Optional[str]) -> Optional[dict[int, str]]:
    if not texto:
        return None

    texto = str(texto).strip()
    if texto.startswith('"') and texto.endswith('"'):
        texto = texto[1:-1]
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")

    padrao = re.compile(
        r"^\s*Frente:\s*\n?(.*?)\n\s*Verso:\s*\n?(.*?)\s*$",
        re.IGNORECASE | re.DOTALL,
    )
    match = padrao.match(texto)
    if not match:
        return None

    return {
        1: match.group(1).strip("\n"),
        2: match.group(2).strip("\n"),
    }


def _normalizar_nome_shape(nome: str) -> str:
    """Normaliza nome de objeto Corel para comparação (case/espaços)."""
    return re.sub(r"\s+", "", (nome or "").strip().lower())


def encontrar_shapes_por_nome(shapes, nome_procurado: str, encontrados: Optional[list] = None) -> list:
    if encontrados is None:
        encontrados = []

    alvo = _normalizar_nome_shape(nome_procurado)
    for i in range(1, shapes.Count + 1):
        shape = shapes.Item(i)
        try:
            nome_shape = str(shape.Name).strip()
        except Exception:
            nome_shape = ""

        if nome_shape and _normalizar_nome_shape(nome_shape) == alvo:
            encontrados.append(shape)

        try:
            if shape.Shapes.Count > 0:
                encontrar_shapes_por_nome(shape.Shapes, nome_procurado, encontrados)
        except Exception:
            pass

    return encontrados


def encontrar_shapes_na_pagina(page, nome_procurado: str) -> list:
    encontrados = []
    for l in range(1, page.Layers.Count + 1):
        layer = page.Layers.Item(l)
        encontrar_shapes_por_nome(layer.Shapes, nome_procurado, encontrados)
    return encontrados


def _registrar_shape_no_indice(
    indice: dict[str, list[dict[str, Any]]],
    nome_shape: str,
    pagina: int,
    shape: Any,
) -> None:
    nome = (nome_shape or "").strip()
    if not nome:
        return
    indice.setdefault(nome, []).append({"pagina": pagina, "shape": shape})


def _indexar_shapes_recursivo(
    shapes,
    pagina: int,
    indice: dict[str, list[dict[str, Any]]],
) -> None:
    for i in range(1, shapes.Count + 1):
        shape = shapes.Item(i)
        try:
            nome_shape = str(shape.Name).strip()
        except Exception:
            nome_shape = ""
        if nome_shape:
            _registrar_shape_no_indice(indice, nome_shape, pagina, shape)
        try:
            if shape.Shapes.Count > 0:
                _indexar_shapes_recursivo(shape.Shapes, pagina, indice)
        except Exception:
            pass


def construir_indice_por_nomes(
    doc: Any,
    nomes: list[str],
) -> dict[str, list[dict[str, Any]]]:
    """
    Índice só dos objetos pedidos, pela busca nativa do Corel (FindShapes).

    Percorrer o documento inteiro via COM custa ~3 ms por objeto (18 s num
    cartão antigo com brasão e 1.700 objetos); buscar os ~5 campos do modelo
    leva ~0,2 s. Mesma estrutura de ``construir_indice_shapes_documento``.
    """
    import cdr_formato_legado as legado

    indice: dict[str, list[dict[str, Any]]] = {}
    unicos = [n for n in dict.fromkeys((n or "").strip() for n in nomes) if n]
    for p in range(1, doc.Pages.Count + 1):
        page = doc.Pages.Item(p)
        for nome in unicos:
            for shape in legado.buscar_por_nome(page, nome):
                indice.setdefault(nome, []).append({"pagina": p, "shape": shape})
    return indice


def construir_indice_shapes_documento(doc) -> dict[str, list[dict[str, Any]]]:
    """
    Percorre o documento uma única vez e indexa shapes por nome.
    Mesma lógica de encontrar_shapes_no_documento, sem repetir a varredura por campo.
    """
    indice: dict[str, list[dict[str, Any]]] = {}
    for p in range(1, doc.Pages.Count + 1):
        page = doc.Pages.Item(p)
        for l in range(1, page.Layers.Count + 1):
            layer = page.Layers.Item(l)
            _indexar_shapes_recursivo(layer.Shapes, p, indice)
    return indice


def encontrar_shapes_no_documento(
    doc,
    nome_procurado: str,
    indice: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> list[dict[str, Any]]:
    chave = (nome_procurado or "").strip()
    if indice is not None:
        if chave in indice:
            return list(indice.get(chave, []))
        alvo = _normalizar_nome_shape(chave)
        if not alvo:
            return []
        encontrados_idx: list[dict[str, Any]] = []
        for nome_idx, occs in indice.items():
            if _normalizar_nome_shape(str(nome_idx)) == alvo:
                encontrados_idx.extend(occs)
        return encontrados_idx

    encontrados = []
    for p in range(1, doc.Pages.Count + 1):
        page = doc.Pages.Item(p)
        for shape in encontrar_shapes_na_pagina(page, chave):
            encontrados.append({"pagina": p, "shape": shape})
    return encontrados


def ler_texto_shape(shape) -> Optional[str]:
    """Lê o conteúdo textual de um shape Corel, se existir."""
    for reader in (
        lambda s: str(s.Text.Story.Text),
        lambda s: str(s.Text.Story.Characters.All.Text),
        lambda s: str(s.Text.Story),
    ):
        try:
            texto = reader(shape)
            if texto is not None:
                return texto.replace("\r", "\n")
        except Exception:
            continue
    return None


def _ler_float_shape(shape: Any, *attrs: str, default: Optional[float] = None) -> Optional[float]:
    for attr in attrs:
        try:
            return float(getattr(shape, attr))
        except Exception:
            continue
    return default


def _corel_bounds_to_preview_rect(
    left: float,
    bottom: float,
    right: float,
    top: float,
    page_w: float,
    page_h: float,
) -> Optional[dict[str, int]]:
    """Converte bounds Corel (Y para cima) em retângulo da prévia SVG (Y para baixo)."""
    if page_w <= 0 or page_h <= 0:
        return None
    width = right - left
    height = top - bottom
    if width <= 0 or height <= 0:
        return None
    x = left
    y = page_h - top
    return {
        "x": int(round(max(0.0, x))),
        "y": int(round(max(0.0, y))),
        "width": int(round(max(1.0, width))),
        "height": int(round(max(1.0, height))),
    }


def _bounds_from_xywh(x: float, y: float, w: float, h: float) -> Optional[tuple[float, float, float, float]]:
    if w <= 0 or h <= 0:
        return None
    return x, y, x + w, y + h


def _extrair_bounds_shape(shape: Any) -> Optional[tuple[float, float, float, float]]:
    left = _ler_float_shape(shape, "LeftX", "PositionX", "Left")
    right = _ler_float_shape(shape, "RightX", "Right")
    top = _ler_float_shape(shape, "TopY", "PositionY", "Top")
    bottom = _ler_float_shape(shape, "BottomY", "Bottom")
    if None not in (left, right, top, bottom) and right > left and top > bottom:
        return left, bottom, right, top

    cx = _ler_float_shape(shape, "CenterX", "PositionX")
    cy = _ler_float_shape(shape, "CenterY", "PositionY")
    sw = _ler_float_shape(shape, "SizeWidth", "Width")
    sh = _ler_float_shape(shape, "SizeHeight", "Height")
    if None not in (cx, cy, sw, sh) and sw > 0 and sh > 0:
        return cx - sw / 2, cy - sh / 2, cx + sw / 2, cy + sh / 2

    try:
        bb = shape.GetBoundingBox()
        if bb is not None:
            parts = list(bb) if hasattr(bb, "__iter__") else [bb]
            if len(parts) >= 4:
                x, y, w, h = (float(parts[i]) for i in range(4))
                bounds = _bounds_from_xywh(x, y, w, h)
                if bounds:
                    return bounds
    except Exception:
        pass

    try:
        abb = shape.AbsoluteBoundingBox
        if abb is not None and hasattr(abb, "__iter__"):
            parts = list(abb)
            if len(parts) >= 4:
                left, bottom, right, top = (float(parts[i]) for i in range(4))
                if right > left and top > bottom:
                    return left, bottom, right, top
    except Exception:
        pass

    try:
        bb_obj = shape.BoundingBox
        x = _ler_float_shape(bb_obj, "x", "X", "Left")
        y = _ler_float_shape(bb_obj, "y", "Y", "Bottom")
        w = _ler_float_shape(bb_obj, "Width", "w")
        h = _ler_float_shape(bb_obj, "Height", "h")
        bounds = _bounds_from_xywh(x or 0.0, y or 0.0, w or 0.0, h or 0.0)
        if bounds:
            return bounds
    except Exception:
        pass

    try:
        story = shape.Text.Story
        for reader in (
            lambda s: s.GetBoundingBox(),
            lambda s: (float(s.Frame.X), float(s.Frame.Y), float(s.Frame.Width), float(s.Frame.Height)),
        ):
            try:
                raw = reader(story)
                if raw is None:
                    continue
                parts = list(raw) if hasattr(raw, "__iter__") else [raw]
                if len(parts) >= 4:
                    x, y, w, h = (float(parts[i]) for i in range(4))
                    bounds = _bounds_from_xywh(x, y, w, h)
                    if bounds:
                        return bounds
            except Exception:
                continue
    except Exception:
        pass

    return None


def _extrair_alinhamento_texto_shape(shape: Any) -> tuple[str, str]:
    align = "left"
    anchor = "start"
    value: Optional[int] = None
    for reader in (
        lambda s: int(s.Text.Story.Alignment),
        lambda s: int(s.Text.Story.Paragraphs.First.Alignment),
    ):
        try:
            value = reader(shape)
            break
        except Exception:
            continue
    if value == 1:
        align, anchor = "center", "middle"
    elif value == 2:
        align, anchor = "right", "end"
    return align, anchor


def _extrair_estilo_texto_shape(shape: Any, nome_campo: str) -> dict[str, Any]:
    font_family = "Arial, sans-serif"
    font_size = 32.0
    font_weight = 700 if nome_campo.lower() in ("nomedep", "nomeassessor") else 500
    color = "#231f20"
    line_height = 1.1

    try:
        raw_font = str(shape.Text.Story.Font)
        if raw_font.strip():
            font_family = f'"{raw_font.strip()}", Arial, Helvetica, sans-serif'
    except Exception:
        pass

    try:
        font_size = float(shape.Text.Story.Size)
    except Exception:
        pass

    try:
        if bool(getattr(shape.Text.Story.Font, "Bold", False)):
            font_weight = 700
    except Exception:
        pass

    align, anchor = _extrair_alinhamento_texto_shape(shape)
    if nome_campo.lower() in ("endereco", "contato", "rodape"):
        line_height = 1.2

    return {
        "fontFamily": font_family,
        "fontSize": int(round(max(8.0, font_size))),
        "fontWeight": font_weight,
        "fontStyle": "normal",
        "color": color,
        "align": align,
        "anchor": anchor,
        "lineHeight": line_height,
    }


def _extrair_layout_elemento_campo(
    nome_campo: str,
    pagina: int,
    shape: Any,
    page_w: float,
    page_h: float,
) -> dict[str, Any]:
    """Retorna página e estilo do shape; inclui x/y/width/height quando o Corel expõe bounds."""
    estilo = _extrair_estilo_texto_shape(shape, nome_campo)
    item: dict[str, Any] = {
        "campo": nome_campo,
        "page": pagina,
        "pageWidth": int(round(page_w)),
        "pageHeight": int(round(page_h)),
        **estilo,
    }
    bounds = _extrair_bounds_shape(shape)
    if not bounds:
        return item
    rect = _corel_bounds_to_preview_rect(*bounds, page_w, page_h)
    if rect:
        item.update(rect)
    return item


def extrair_preview_layout_documento(
    doc: Any,
    indice: dict[str, list[dict[str, Any]]],
    campos: dict[str, str],
) -> dict[str, Any]:
    """Extrai canvas e posições dos campos nomeados para PreviewConfigJson."""
    pages_meta: list[dict[str, int]] = []
    canvas_w = 1200
    canvas_h = 800

    try:
        for p in range(1, doc.Pages.Count + 1):
            page = doc.Pages.Item(p)
            pw = float(page.SizeWidth)
            ph = float(page.SizeHeight)
            pages_meta.append(
                {
                    "page": p,
                    "width": int(round(pw)),
                    "height": int(round(ph)),
                }
            )
        if pages_meta:
            canvas_w = pages_meta[0]["width"]
            canvas_h = pages_meta[0]["height"]
    except Exception:
        pages_meta = [{"page": 1, "width": canvas_w, "height": canvas_h}]

    page_sizes = {item["page"]: (item["width"], item["height"]) for item in pages_meta}
    elementos: list[dict[str, Any]] = []

    for nome_campo in sorted(campos.keys()):
        ocorrencias = indice.get(nome_campo) or []
        if not ocorrencias:
            continue
        ocorrencia = ocorrencias[0]
        pagina = int(ocorrencia.get("pagina") or 1)
        shape = ocorrencia.get("shape")
        if shape is None:
            continue
        pw, ph = page_sizes.get(pagina, (canvas_w, canvas_h))
        elementos.append(
            _extrair_layout_elemento_campo(nome_campo, pagina, shape, float(pw), float(ph))
        )

    return {
        "canvas": {"width": canvas_w, "height": canvas_h},
        "pages": pages_meta,
        "elementos": elementos,
    }


def alterar_texto(shape, novo_texto: str, logs: list[str]) -> None:
    texto = normalizar_quebras_para_corel(novo_texto)
    nome = getattr(shape, "Name", "?")

    try:
        shape.Text.Story.Text = texto
        return
    except Exception as exc1:
        err1 = str(exc1)

    try:
        shape.Text.Story.Characters.All.Text = texto
        return
    except Exception as exc2:
        err2 = str(exc2)

    try:
        shape.Text.Story = texto
        return
    except Exception as exc3:
        err3 = str(exc3)

    raise CorelGenerationError(
        f"Não foi possível alterar o texto do objeto '{nome}'. "
        f"Tentativas: Story.Text={err1}; Characters.All={err2}; Story={err3}"
    )


def _cdr_tristate_true() -> int:
    try:
        import win32com.client

        return int(win32com.client.constants.cdrTrue)
    except Exception:
        return -1


def _textrange_parece_negrito(text_range: Any) -> bool:
    try:
        val = text_range.Bold
        if val in (True, 1, -1):
            return True
        if str(val).lower() in ("true", "cdrtrue"):
            return True
    except Exception:
        pass
    try:
        font = text_range.Font
        if bool(getattr(font, "Bold", False)):
            return True
    except Exception:
        pass
    return False


def _set_textrange_bold(text_range: Any) -> bool:
    cdr_true = _cdr_tristate_true()
    for val in (cdr_true, True, 1):
        try:
            text_range.Bold = val
            if _textrange_parece_negrito(text_range):
                return True
        except Exception:
            continue
    try:
        font_name = str(text_range.Font or "").strip()
        if font_name and "bold" not in font_name.lower():
            text_range.Font = f"{font_name} Bold"
            return True
    except Exception:
        pass
    try:
        font = text_range.Font
        font.Bold = cdr_true
        return _textrange_parece_negrito(text_range)
    except Exception:
        return _textrange_parece_negrito(text_range)


def _map_plain_index_to_story(plain: str, story_text: str) -> list[int]:
    """Mapeia cada índice de `plain` (\\r) para índice 0-based em `story_text` (\\r ou \\r\\n)."""
    mapping: list[int] = []
    si = 0
    slen = len(story_text)
    for ch in plain:
        if si >= slen:
            mapping.append(max(0, slen - 1))
            continue
        mapping.append(si)
        if ch == "\r" and story_text[si : si + 2] == "\r\n":
            si += 2
        elif ch == "\n" and story_text[si : si + 2] == "\r\n":
            si += 2
        else:
            si += 1
    return mapping


def aplicar_negrito_inline(
    shape: Any,
    ranges: list[tuple[int, int]],
    logs: list[str],
    *,
    plain_texto: str = "",
) -> None:
    """Aplica Bold em intervalos 0-based do texto plano (Index COM 1-based)."""
    if not ranges:
        return
    nome = getattr(shape, "Name", "?")
    try:
        try:
            shape.CreateSelection()
        except Exception:
            pass
        story = shape.Text.Story
    except Exception as exc:
        logs.append(f"Aviso: Story indisponível para negrito em '{nome}': {exc}")
        return

    try:
        story_text = str(story.Text or "")
    except Exception:
        story_text = ""
    our_plain = (plain_texto or "").replace("\n", "\r")
    index_map = _map_plain_index_to_story(our_plain, story_text) if story_text else []

    try:
        story_len = int(story.Length)
    except Exception:
        story_len = len(story_text) or len(our_plain)

    aplicados = 0
    for start, end in ranges:
        if end <= start:
            continue
        if index_map and start < len(index_map) and (end - 1) < len(index_map):
            first = index_map[start] + 1
            last = index_map[end - 1] + 1
            count = last - first + 1
        else:
            first = start + 1
            count = end - start
            last = first + count - 1
        if story_len > 0 and first + count - 1 > story_len:
            logs.append(
                f"Aviso: negrito Characters({first},{count}) além do Story "
                f"(len={story_len}) em '{nome}' — ignorado."
            )
            continue
        applied = False
        errors: list[str] = []
        try:
            applied = _set_textrange_bold(story.Characters(first, count))
        except Exception as exc:
            errors.append(f"Characters: {exc}")
        if not applied:
            try:
                applied = _set_textrange_bold(story.Range(first, last))
            except Exception as exc:
                errors.append(f"Range: {exc}")
        if not applied:
            try:
                ok_any = False
                for ci in range(first, first + count):
                    ok_any = _set_textrange_bold(story.Characters(ci, 1)) or ok_any
                applied = ok_any
            except Exception as exc:
                errors.append(f"Characters/loop: {exc}")
        if applied:
            aplicados += 1
        else:
            logs.append(
                f"Aviso: não foi possível aplicar negrito em '{nome}' "
                f"[{start}:{end}] ({'; '.join(errors) or 'Bold ignorado pelo Corel'})"
            )
    if aplicados:
        logs.append(f"Negrito parcial aplicado em '{nome}': {aplicados} intervalo(s).")


def aplicar_texto_modelo(
    shape: Any,
    texto_modelo: Optional[str],
    dados: dict[str, Any],
    logs: list[str],
) -> None:
    styled = substituir_variaveis_com_estilo(texto_modelo, dados)
    if styled is None:
        alterar_texto(shape, "", logs)
        return
    plain, ranges = styled
    if not ranges and _texto_igual(ler_texto_shape(shape), plain):
        # Mesmo texto: não reescreve (preserva negrito/tamanhos mistos do Corel).
        logs.append(f"Texto de '{getattr(shape, 'Name', '?')}' já igual — mantido.")
        return
    if not ranges and _substituir_linhas_preservando_estilo(shape, plain, logs):
        return
    alterar_texto(shape, plain, logs)
    aplicar_negrito_inline(shape, ranges, logs, plain_texto=plain)


def planejar_troca_de_linhas(antigo: str, novo: str) -> Optional[list[tuple[int, int, str]]]:
    """
    Trocas (início, fim, texto) linha a linha — da última para a primeira —
    quando o texto novo tem o mesmo número de linhas do antigo (ignorando linhas
    vazias no fim). Sem correspondência de linhas: None.
    """
    def _quebras(t: str) -> str:
        for q in ("\r\n", "\n", "\x0b", " ", " "):
            t = t.replace(q, "\r")
        return t

    velhas = _quebras(antigo or "").split("\r")
    novas = _quebras(novo or "").split("\r")
    n_velhas = len(velhas)
    while n_velhas and not velhas[n_velhas - 1].strip():
        n_velhas -= 1
    while novas and not novas[-1].strip():
        novas.pop()
    if n_velhas < 2 or len(novas) != n_velhas:
        return None
    trocas: list[tuple[int, int, str]] = []
    pos = 0
    for i in range(n_velhas):
        inicio, fim = pos, pos + len(velhas[i])
        if velhas[i] != novas[i]:
            trocas.append((inicio, fim, novas[i]))
        pos = fim + 1  # \r do parágrafo
    trocas.reverse()
    return trocas


def _substituir_linhas_preservando_estilo(shape: Any, plain: str, logs: list[str]) -> bool:
    """Troca só as linhas que mudaram, mantendo fonte/tamanho/negrito de cada uma."""
    try:
        story = shape.Text.Story
        antigo = str(story.Text or "")
    except Exception:
        return False
    trocas = planejar_troca_de_linhas(antigo, plain)
    if trocas is None:
        return False
    try:
        for inicio, fim, texto in trocas:
            story.Range(int(inicio), int(fim)).Text = texto
    except Exception as exc:
        logs.append(f"Aviso: troca por linha falhou em '{getattr(shape, 'Name', '?')}' ({exc}).")
        return False
    logs.append(
        f"Texto de '{getattr(shape, 'Name', '?')}' trocado linha a linha "
        f"({len(trocas)} linha(s)), formatação preservada."
    )
    return True


def _texto_igual(atual: Optional[str], novo: Optional[str]) -> bool:
    def _n(t: Optional[str]) -> str:
        raw = str(t or "")
        for q in ("\r\n", "\r", "\x0b", "\u2028", "\u2029"):
            raw = raw.replace(q, "\n")
        linhas = [" ".join(l.split()) for l in raw.split("\n")]
        return "\n".join(linhas).strip()

    return atual is not None and _n(atual) == _n(novo)


def aplicar_campo_por_ocorrencia(
    doc: Any,
    nome_campo_corel: str,
    entradas: list[dict[str, Any]],
    dados: dict[str, Any],
    logs: list[str],
    *,
    indice_shapes: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> None:
    """
    Campos do produto real: cada ocorrência do objeto (face + posição) recebe
    o texto do seu campo (``entrada["key"]`` em ``dados``).
    """
    import cdr_formato_legado as legado

    ocorrencias = encontrar_shapes_no_documento(doc, nome_campo_corel, indice=indice_shapes)
    if not ocorrencias:
        logs.append(f"Objeto '{nome_campo_corel}' não existe no Corel — campo do produto ignorado.")
        return
    with legado.unidade_mm(doc):
        localizar = legado.localizador_faces(doc, None)
        posicoes: list[tuple[int, str, float, float]] = []
        for idx, occ in enumerate(ocorrencias):
            pos = localizar(occ["shape"], int(occ.get("pagina") or 1))
            if pos:
                posicoes.append((idx, pos[0], pos[1], pos[2]))
        pares = legado.parear_ocorrencias(posicoes, entradas)
    aplicados = 0
    for idx, occ in enumerate(ocorrencias):
        entrada = pares.get(idx)
        if not entrada:
            continue
        chave = str(entrada.get("key") or "")
        if not chave or chave not in dados:
            continue
        aplicar_texto_modelo(occ["shape"], "{" + chave + "}", dados, logs)
        aplicados += 1
    logs.append(
        f"Campo do produto '{nome_campo_corel}': {aplicados} de {len(ocorrencias)} ocorrência(s)."
    )


def inspecionar_cdr(
    caminho_cdr: str,
    *,
    corel_visible: bool = False,
    modelo_produto_path: Optional[str] = None,
    nomes: Optional[list[str]] = None,
    cache_dir: Optional[str] = None,
    timeout_sec: float = 180.0,
) -> dict[str, Any]:
    """Leitura na thread do Corel (mesma instância da geração seguinte)."""
    try:
        return executar_no_corel(
            _inspecionar_cdr_impl,
            caminho_cdr,
            corel_visible=corel_visible,
            modelo_produto_path=modelo_produto_path,
            nomes=nomes,
            cache_dir=cache_dir,
            timeout=timeout_sec,
        )
    except FuturesTimeoutError as exc:
        encerrar_corel_forcadamente(matar_processo=True)
        raise CorelGenerationError(
            f"Leitura do Corel excedeu {int(timeout_sec)} s — CorelDRAW encerrado."
        ) from exc


def _inspecionar_cdr_impl(
    caminho_cdr: str,
    *,
    corel_visible: bool = False,
    modelo_produto_path: Optional[str] = None,
    nomes: Optional[list[str]] = None,
    cache_dir: Optional[str] = None,
) -> dict[str, Any]:
    """
    Abre o .cdr no CorelDRAW e retorna objetos nomeados com conteúdo textual.
    Usado na criação de modelos (admin) — não altera o arquivo.
    """
    logs: list[str] = []
    if not os.path.isfile(caminho_cdr):
        raise CorelGenerationError(f"Arquivo .cdr não encontrado: {caminho_cdr}")

    _corel_session._ensure_com()
    doc = None
    try:
        corel = _corel_session.get_application(corel_visible, force_new=False)
        _preparar_corel_para_edicao(corel, logs)
        doc = corel.OpenDocument(os.path.abspath(caminho_cdr))
        logs.append(f"Documento aberto para inspeção — {doc.Pages.Count} página(s).")

        # Comparação Corel × formulário: só os objetos do modelo (busca nativa).
        modo_comparacao = bool(nomes)
        if modo_comparacao:
            indice = construir_indice_por_nomes(doc, list(nomes or []))
        else:
            indice = construir_indice_shapes_documento(doc)
        logs.append(f"Objetos nomeados encontrados: {len(indice)}.")

        campos: dict[str, str] = {}
        # Todos os textos por nome (ex.: NomeDep na frente e no verso).
        ocorrencias_texto: dict[str, list[str]] = {}
        for nome, ocorrencias in sorted(indice.items()):
            if not ocorrencias:
                continue
            textos: list[str] = []
            for occ in ocorrencias[:20]:
                texto_occ = ler_texto_shape(occ["shape"])
                if texto_occ is not None:
                    textos.append(texto_occ.strip())
            if not textos:
                continue
            campos[nome] = textos[0]
            ocorrencias_texto[nome] = textos

        vars_set: set[str] = set()
        for texto in campos.values():
            vars_set.update(extrair_variaveis(texto))

        preview_layout: Optional[dict[str, Any]] = None
        if not modo_comparacao:
            preview_layout = extrair_preview_layout_documento(doc, indice, campos)
            logs.append(
                f"Layout prévia: canvas {preview_layout['canvas']['width']}×"
                f"{preview_layout['canvas']['height']}, "
                f"{len(preview_layout.get('elementos') or [])} elemento(s)."
            )

        ocorrencias_faces: dict[str, list[dict[str, Any]]] = {}
        if modelo_produto_path:
            try:
                ocorrencias_faces = _ocorrencias_por_face(
                    corel, doc, indice, modelo_produto_path, logs, cache_dir=cache_dir
                )
            except Exception as exc:
                logs.append(f"Aviso: faces das ocorrências não identificadas: {exc}")

        _release_corel_after_job(logs, completed=True)
        return {
            "campos": campos,
            "ocorrencias": ocorrencias_faces or ocorrencias_texto,
            "variaveis": sorted(vars_set),
            "preview_layout": preview_layout,
            "logs": logs,
        }
    finally:
        if doc is not None:
            try:
                doc.Close()
            except Exception:
                pass


def _ocorrencias_por_face(
    corel: Any,
    doc: Any,
    indice: dict[str, list[dict[str, Any]]],
    modelo_produto_path: str,
    logs: list[str],
    *,
    cache_dir: Optional[str] = None,
) -> dict[str, list[dict[str, Any]]]:
    """Texto, face e posição (no arquivo final) de cada ocorrência nomeada."""
    import cdr_formato_legado as legado

    esperado: Optional[tuple[float, float]] = None
    if os.path.isfile(modelo_produto_path):
        esperado = legado.tamanho_modelo_com_cache(corel, modelo_produto_path, cache_dir)
    out: dict[str, list[dict[str, Any]]] = {}
    with legado.unidade_mm(doc):
        localizar = legado.localizador_faces(doc, esperado)
        for nome, ocorrencias in indice.items():
            for occ in ocorrencias[:20]:
                texto = ler_texto_shape(occ["shape"])
                if texto is None:
                    continue
                pos = localizar(occ["shape"], int(occ.get("pagina") or 1))
                if pos is None:
                    continue  # fora das bordas: não vai para o arquivo final
                out.setdefault(nome, []).append(
                    {"face": pos[0], "x": pos[1], "y": pos[2], "texto": texto.strip()}
                )
    logs.append(f"Ocorrências por face: {sum(len(v) for v in out.values())}.")
    return out


# Objetos do carimbo/template que podem faltar em alguns CDR — não abortam o job.
CAMPOS_COREL_OPCIONAIS = frozenset({"TipoOSint"})


def aplicar_campo(
    doc,
    nome_campo_corel: str,
    texto_modelo: str,
    dados: dict[str, Any],
    logs: list[str],
    *,
    indice_shapes: Optional[dict[str, list[dict[str, Any]]]] = None,
    ignorar_ausente: bool = False,
) -> None:
    ocorrencias = encontrar_shapes_no_documento(
        doc, nome_campo_corel, indice=indice_shapes
    )
    if not ocorrencias:
        if ignorar_ausente:
            # Corel já existente na pasta da OS: o objeto pode ter sido
            # convertido/renomeado na edição manual — mantém a arte como está.
            logs.append(
                f"Objeto '{nome_campo_corel}' não existe no Corel da pasta — mantido sem alteração."
            )
            return
        if nome_campo_corel in CAMPOS_COREL_OPCIONAIS:
            logs.append(
                f"Objeto '{nome_campo_corel}' não encontrado — ignorado."
            )
            return
        raise CorelGenerationError(
            f"Objeto '{nome_campo_corel}' não encontrado em nenhuma página do documento."
        )

    frente_verso = dividir_frente_verso(texto_modelo)
    if frente_verso:
        for ocorrencia in ocorrencias:
            numero_pagina = ocorrencia["pagina"]
            shape = ocorrencia["shape"]
            if numero_pagina == 1:
                aplicar_texto_modelo(shape, frente_verso[1], dados, logs)
            elif numero_pagina == 2:
                aplicar_texto_modelo(shape, frente_verso[2], dados, logs)
            else:
                aplicar_texto_modelo(shape, frente_verso[1], dados, logs)
        logs.append(
            f"Campo '{nome_campo_corel}' aplicado em {len(ocorrencias)} ocorrência(s) (Frente/Verso)."
        )
        return

    for ocorrencia in ocorrencias:
        aplicar_texto_modelo(ocorrencia["shape"], texto_modelo, dados, logs)
    logs.append(
        f"Campo '{nome_campo_corel}' aplicado em {len(ocorrencias)} ocorrência(s)."
    )


def excluir_campo(
    doc,
    nome_campo_corel: str,
    logs: list[str],
    *,
    indice_shapes: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> None:
    ocorrencias = encontrar_shapes_no_documento(
        doc, nome_campo_corel, indice=indice_shapes
    )
    if not ocorrencias:
        logs.append(f"Objeto '{nome_campo_corel}' para exclusão não encontrado no documento.")
        return

    for ocorrencia in ocorrencias:
        shape = ocorrencia["shape"]
        try:
            shape.Delete()
        except Exception as exc:
            logs.append(
                f"Aviso ao tentar excluir shape '{nome_campo_corel}': {exc}. "
                "Limpando texto como fallback."
            )
            try:
                alterar_texto(shape, "", logs)
            except Exception as exc2:
                logs.append(f"Erro ao limpar texto do shape '{nome_campo_corel}': {exc2}")

    logs.append(f"Campo '{nome_campo_corel}' excluído em {len(ocorrencias)} ocorrência(s).")


# --- Campos dinâmicos (criados na prova, replicados no CDR) ---

_SLOT_ANCHORS: dict[str, dict[str, Any]] = {
    "top-left": {"x_pct": 0.08, "y_pct": 0.1, "align": "left", "anchor": "start"},
    "top-center": {"x_pct": 0.5, "y_pct": 0.1, "align": "center", "anchor": "start"},
    "top-right": {"x_pct": 0.92, "y_pct": 0.1, "align": "right", "anchor": "start"},
    "center-left": {"x_pct": 0.08, "y_pct": 0.5, "align": "left", "anchor": "middle"},
    "center": {"x_pct": 0.5, "y_pct": 0.5, "align": "center", "anchor": "middle"},
    "center-right": {"x_pct": 0.92, "y_pct": 0.5, "align": "right", "anchor": "middle"},
    "bottom-left": {"x_pct": 0.08, "y_pct": 0.9, "align": "left", "anchor": "end"},
    "bottom-center": {"x_pct": 0.5, "y_pct": 0.9, "align": "center", "anchor": "end"},
    "bottom-right": {"x_pct": 0.92, "y_pct": 0.9, "align": "right", "anchor": "end"},
}


def _slot_to_preview_rect(
    slot_id: str,
    canvas_w: float,
    canvas_h: float,
    width: float = 400.0,
    height: float = 48.0,
) -> dict[str, float | str]:
    slot = _SLOT_ANCHORS.get(slot_id) or _SLOT_ANCHORS["center"]
    x_pct = float(slot["x_pct"])
    y_pct = float(slot["y_pct"])
    align = str(slot["align"])
    anchor = str(slot["anchor"])

    x_center = canvas_w * x_pct
    y_center = canvas_h * y_pct
    x = x_center - width / 2
    if align == "left":
        x = canvas_w * x_pct
    elif align == "right":
        x = canvas_w * x_pct - width

    y = y_center
    if anchor == "start":
        y = canvas_h * y_pct
    elif anchor == "middle":
        y = y_center - height / 2
    elif anchor == "end":
        y = canvas_h * y_pct - height

    return {
        "x": max(0.0, min(x, canvas_w - width)),
        "y": max(0.0, min(y, canvas_h - height)),
        "width": width,
        "height": height,
        "align": align,
    }


def _preview_px_to_corel_bounds(
    x: float,
    y: float,
    width: float,
    height: float,
    canvas_w: float,
    canvas_h: float,
    page_w: float,
    page_h: float,
) -> tuple[float, float, float, float]:
    """Converte retângulo top-left (prévia SVG) para (Left, Bottom, Right, Top) Corel."""
    scale_x = page_w / canvas_w if canvas_w else 1.0
    scale_y = page_h / canvas_h if canvas_h else 1.0
    left = x * scale_x
    right = (x + width) * scale_x
    top_corel = page_h - y * scale_y
    bottom_corel = page_h - (y + height) * scale_y
    return left, bottom_corel, right, top_corel


def _face_id_to_page(face_id: str, total_pages: int) -> int:
    fid = (face_id or "frente").strip().lower()
    if "verso" in fid and total_pages >= 2:
        return 2
    return 1


def _resolve_layer_prova_sefoc(page: Any) -> Any:
    try:
        for indice in range(1, page.Layers.Count + 1):
            layer = page.Layers.Item(indice)
            if _e_camada_prova_sefoc(str(layer.Name)):
                return layer
    except Exception:
        pass
    return page.ActiveLayer


def _font_name_from_template(raw: Any) -> str:
    text = str(raw or "Arial").split(",")[0].strip().strip("'\"")
    return text or "Arial"


def _set_paragraph_align(shape: Any, align: str) -> None:
    mapping = {"left": 0, "center": 1, "right": 2}
    value = mapping.get((align or "left").lower(), 0)
    try:
        shape.Text.Story.Alignment = value
    except Exception:
        try:
            shape.Text.Story.Paragraphs.First.Alignment = value
        except Exception:
            pass


def criar_campo_dinamico_texto(
    doc: Any,
    *,
    page_num: int,
    left: float,
    bottom: float,
    right: float,
    top: float,
    texto: str,
    font_name: str,
    font_size: float,
    align: str,
    shape_name: str,
    logs: list[str],
    bold_ranges: Optional[list[tuple[int, int]]] = None,
) -> None:
    page = doc.Pages.Item(page_num)
    layer = _resolve_layer_prova_sefoc(page)
    try:
        shape = layer.CreateParagraphText(left, bottom, right, top, normalizar_quebras_para_corel(texto))
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível criar texto dinâmico '{shape_name}': {exc}"
        ) from exc
    try:
        shape.Name = shape_name
    except Exception:
        pass
    try:
        shape.Text.Story.Font = font_name
    except Exception:
        pass
    try:
        shape.Text.Story.Size = float(font_size)
    except Exception:
        pass
    _set_paragraph_align(shape, align)
    if bold_ranges:
        aplicar_negrito_inline(shape, bold_ranges, logs, plain_texto=texto)
    logs.append(f"Campo dinâmico '{shape_name}' criado na página {page_num}.")


def aplicar_campos_dinamicos(
    doc: Any,
    dados: dict[str, Any],
    preview_config: Optional[dict[str, Any]],
    layout: Optional[dict[str, Any]],
    logs: list[str],
) -> None:
    if not preview_config or not layout:
        return
    if not preview_config.get("habilitarCamposDinamicos"):
        return
    templates = preview_config.get("camposDinamicos") or []
    if not isinstance(templates, list) or not templates:
        return
    if not isinstance(layout, dict) or not layout:
        return

    canvas = preview_config.get("canvas") or {}
    canvas_w = float(canvas.get("width") or 1200)
    canvas_h = float(canvas.get("height") or 800)
    tpl_by_id = {
        str(t.get("id") or t.get("variavel")): t
        for t in templates
        if isinstance(t, dict) and (t.get("id") or t.get("variavel"))
    }

    try:
        total_pages = doc.Pages.Count
    except Exception:
        total_pages = 1

    for template_id, placement in layout.items():
        if not isinstance(placement, dict):
            continue
        tpl = tpl_by_id.get(str(template_id))
        if not tpl:
            logs.append(f"Campo dinâmico ignorado (template ausente): {template_id}")
            continue
        slot_id = str(placement.get("posicaoSlot") or "center")
        face_id = str(placement.get("faceId") or "frente")
        page_num = _face_id_to_page(face_id, total_pages)

        try:
            page = doc.Pages.Item(page_num)
            page_w = float(page.SizeWidth)
            page_h = float(page.SizeHeight)
        except Exception as exc:
            logs.append(f"Campo dinâmico {template_id}: página indisponível ({exc})")
            continue

        width = float(tpl.get("width") or 400)
        height = float(tpl.get("height") or 48)
        rect = _slot_to_preview_rect(slot_id, canvas_w, canvas_h, width, height)
        align = str(tpl.get("align") or rect["align"])
        left, bottom, right, top = _preview_px_to_corel_bounds(
            float(rect["x"]),
            float(rect["y"]),
            width,
            height,
            canvas_w,
            canvas_h,
            page_w,
            page_h,
        )

        template_text = tpl.get("template") or f"{{{tpl.get('variavel', template_id)}}}"
        styled = substituir_variaveis_com_estilo(str(template_text), dados)
        texto_final, bold_ranges = styled if styled else ("", [])

        criar_campo_dinamico_texto(
            doc,
            page_num=page_num,
            left=left,
            bottom=bottom,
            right=right,
            top=top,
            texto=texto_final,
            font_name=_font_name_from_template(tpl.get("fontFamily")),
            font_size=float(tpl.get("fontSize") or 32),
            align=align,
            shape_name=f"Dyn_{template_id}",
            logs=logs,
            bold_ranges=bold_ranges,
        )


def montar_carimbo_prova_email(
    *,
    nro: int,
    ano: int,
    prova_numero: int,
    hoje: date | None = None,
    produto_nome: str | None = None,
) -> dict[str, str]:
    """Dados do carimbo SEFOC na folha A4 da Prova e-mail."""
    dia = hoje or date.today()
    numero = int(prova_numero)
    if numero < 1:
        raise CorelGenerationError("Número da prova inválido para o carimbo.")
    out = {
        "TipoOSint": "OS" if int(nro) < 5000 else "SP",
        "OSint": f"{int(nro):05d}/{int(ano):04d}",
        "DataInt": dia.strftime("%d/%m/%Y"),
        "ProvaNroInt": str(numero),
    }
    nome = (produto_nome or "").strip()
    if nome:
        out["ProdutoNome"] = nome
    return out


def resolve_prova_numero(job: dict[str, Any]) -> int:
    """Número da prova já reservado no nome do PDF (próxima sequência da pasta)."""
    bruto = job.get("prova_numero")
    if bruto not in (None, ""):
        try:
            numero = int(bruto)
        except (TypeError, ValueError) as exc:
            raise CorelGenerationError("Número da prova inválido no job.") from exc
        if numero < 1:
            raise CorelGenerationError("Número da prova inválido no job.")
        return numero

    nome = os.path.basename(str(job.get("output_pdf_name") or ""))
    match = re.search(r"ProvaSefoc\s+(\d+)", nome, re.IGNORECASE)
    if not match:
        match = re.search(r"Prova(\d+)_SEFOC", nome, re.IGNORECASE)
    if not match:
        raise CorelGenerationError(
            "Não foi possível determinar o número da prova a partir do PDF."
        )
    return int(match.group(1))


def _manter_somente_primeira_pagina(doc: Any, logs: list[str]) -> None:
    """A prova em PDF da Prova e-mail é a folha A4 (página 1), sem as demais."""
    try:
        total = int(doc.Pages.Count)
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível ler as páginas do documento: {exc}"
        ) from exc
    if total <= 1:
        logs.append("PDF da prova limitado à página 1.")
        return
    removidas = 0
    while True:
        try:
            restante = int(doc.Pages.Count)
        except Exception as exc:
            raise CorelGenerationError(
                f"Não foi possível ler as páginas do documento: {exc}"
            ) from exc
        if restante <= 1:
            break
        try:
            doc.Pages.Item(2).Delete()
        except Exception as exc:
            raise CorelGenerationError(
                "Não foi possível exportar só a primeira página da prova: "
                f"{exc}"
            ) from exc
        removidas += 1
        if removidas > total:
            raise CorelGenerationError(
                "Não foi possível exportar só a primeira página da prova."
            )
    logs.append(
        f"PDF da prova: somente a página 1 ({removidas} página(s) seguinte(s) omitida(s))."
    )


_PASTA_AVULSO_LARGURA_MM = 470.0
_PASTA_AVULSO_ALTURA_MM = 460.0
_A4_PAISAGEM_LARGURA_MM = 297.0
_A4_PAISAGEM_ALTURA_MM = 210.0
_PASTA_AVULSO_TOLERANCIA_MM = 8.0
# cdrUnit (Object Model Corel):
# cdrTenthMicron=0, cdrInch=1, cdrFoot=2, cdrMillimeter=3, cdrCentimeter=4
_CDR_INCH = 1
_CDR_MILLIMETER = 3
_CDR_CENTER = 9  # cdrReferencePoint.cdrCenter
# PrnPlaceType.prnPlaceCenterPage — ImagePlacement=2 no PrintSett_ReduçaoA3_A4.prs
_PRN_PLACE_CENTER_PAGE = 2
_MM_POR_POLEGADA = 25.4


def pagina_e_pasta_avulso_mm(largura_mm: float, altura_mm: float) -> bool:
    """A folha da pasta avulso é 470×460 mm (qualquer ordem)."""
    lados = sorted((abs(float(largura_mm)), abs(float(altura_mm))))
    alvo = sorted((_PASTA_AVULSO_LARGURA_MM, _PASTA_AVULSO_ALTURA_MM))
    return (
        abs(lados[0] - alvo[0]) <= _PASTA_AVULSO_TOLERANCIA_MM
        and abs(lados[1] - alvo[1]) <= _PASTA_AVULSO_TOLERANCIA_MM
    )


def calcular_ajuste_a4_paisagem(
    largura_mm: float, altura_mm: float
) -> dict[str, float]:
    """Escala proporcional para a arte caber em A4 paisagem, centralizada."""
    largura = float(largura_mm)
    altura = float(altura_mm)
    if largura <= 0 or altura <= 0:
        raise CorelGenerationError("Tamanho de página inválido para ajuste A4.")
    escala = min(_A4_PAISAGEM_LARGURA_MM / largura, _A4_PAISAGEM_ALTURA_MM / altura)
    conteudo_l = largura * escala
    conteudo_a = altura * escala
    return {
        "escala": escala,
        "offset_x": (_A4_PAISAGEM_LARGURA_MM - conteudo_l) / 2.0,
        "offset_y": (_A4_PAISAGEM_ALTURA_MM - conteudo_a) / 2.0,
        "pagina_largura": _A4_PAISAGEM_LARGURA_MM,
        "pagina_altura": _A4_PAISAGEM_ALTURA_MM,
    }


def encaixar_retangulo_na_pagina(
    *,
    pagina_esquerda: float,
    pagina_base: float,
    pagina_largura: float,
    pagina_altura: float,
    esquerda: float,
    base: float,
    largura: float,
    altura: float,
    nova_esquerda: float,
    nova_base: float,
    nova_largura: float,
    nova_altura: float,
    escala: float,
) -> tuple[float, float, float, float]:
    """Escala o retângulo em torno do centro da página e o alinha ao centro novo."""
    centro_x = pagina_esquerda + pagina_largura / 2.0
    centro_y = pagina_base + pagina_altura / 2.0
    novo_centro_x = nova_esquerda + nova_largura / 2.0
    novo_centro_y = nova_base + nova_altura / 2.0
    forma_cx = esquerda + largura / 2.0
    forma_cy = base + altura / 2.0
    nova_largura_forma = largura * escala
    nova_altura_forma = altura * escala
    cx = novo_centro_x + (forma_cx - centro_x) * escala
    cy = novo_centro_y + (forma_cy - centro_y) * escala
    return (
        cx - nova_largura_forma / 2.0,
        cy - nova_altura_forma / 2.0,
        nova_largura_forma,
        nova_altura_forma,
    )


def _resolver_constante_corel(nome: str, fallback: int) -> int:
    try:
        import win32com.client

        return int(getattr(win32com.client.constants, nome))
    except Exception:
        return fallback


def _app_do_documento(doc: Any) -> Any | None:
    try:
        return doc.Application
    except Exception:
        return None


def _definir_unidade_documento(
    doc: Any, unidade: int, nome: str, logs: list[str]
) -> int:
    """Força Application+Document.Unit e confere o valor lido (padrão DEPOL/SEFOC)."""
    app = _app_do_documento(doc)
    if app is not None:
        for attr in ("Unit", "Units"):
            try:
                setattr(app, attr, unidade)
            except Exception:
                pass
    try:
        doc.Unit = unidade
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível definir Document.Unit={nome} ({unidade}): {exc}"
        ) from exc
    try:
        atual = int(doc.Unit)
    except Exception:
        atual = -1
    if atual != unidade:
        try:
            doc.Unit = unidade
            atual = int(doc.Unit)
        except Exception:
            pass
    if atual != unidade:
        raise CorelGenerationError(
            f"Document.Unit não ficou em {nome} "
            f"(lido={atual}, esperado={unidade}). "
            "Sem unidade correta o Corel interpreta SizeWidth/SetSize errado."
        )
    logs.append(f"Document.Unit={nome} ({unidade}).")
    return atual


def _tamanho_pagina(page: Any) -> tuple[float, float]:
    try:
        return float(page.SizeWidth), float(page.SizeHeight)
    except Exception:
        pass
    try:
        largura, altura = page.GetSize()
        return float(largura), float(altura)
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível ler o tamanho da página: {exc}"
        ) from exc


def _centro_pagina(page: Any) -> tuple[float, float]:
    try:
        return float(page.CenterX), float(page.CenterY)
    except Exception:
        pass
    largura, altura = _tamanho_pagina(page)
    try:
        return float(page.LeftX) + largura / 2.0, float(page.BottomY) + altura / 2.0
    except Exception:
        return largura / 2.0, altura / 2.0


def _contar_shapes(shapes: Any) -> int:
    try:
        return int(shapes.Count)
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível contar os objetos da pasta avulso: {exc}"
        ) from exc


def _shape_range_utilizavel(shape_range: Any) -> bool:
    """Valida o range por geometria/API — nunca use callable() em COM win32com."""
    if shape_range is None:
        return False
    for attr in ("SizeWidth", "Stretch", "SetSize", "AlignToPageCenter", "Count"):
        try:
            getattr(shape_range, attr)
            return True
        except Exception:
            continue
    return False


def _resolver_shapes_all(shapes: Any) -> Any:
    """Obtém ShapeRange; no Corel 2017 `Shapes.All` é método (`All()`)."""
    erros: list[str] = []

    try:
        shape_range = shapes.All()
        if _shape_range_utilizavel(shape_range):
            return shape_range
        erros.append("All() retornou objeto sem API de ShapeRange")
    except Exception as exc:
        erros.append(f"All(): {exc}")

    total_shapes = _contar_shapes(shapes)
    if total_shapes <= 0:
        raise CorelGenerationError(
            "A pasta avulso não tem objetos para reduzir ao A4."
        )
    indices = list(range(1, total_shapes + 1))
    try:
        shape_range = shapes.Range(indices)
        if _shape_range_utilizavel(shape_range):
            return shape_range
        erros.append("Range(indices) retornou objeto sem API de ShapeRange")
    except Exception as exc:
        erros.append(f"Range(indices): {exc}")

    try:
        shapes.Item(1).CreateSelection()
        for indice in range(2, total_shapes + 1):
            shapes.Item(indice).AddToSelection()
        app = shapes.Application
        shape_range = app.ActiveSelection
        if _shape_range_utilizavel(shape_range):
            return shape_range
        erros.append("ActiveSelection sem API de ShapeRange")
    except Exception as exc:
        erros.append(f"CreateSelection: {exc}")

    raise CorelGenerationError(
        "Não foi possível obter o ShapeRange da pasta avulso ("
        + "; ".join(erros)
        + ")."
    )


def _obter_shape_range_pagina(page: Any) -> Any:
    if _contar_shapes(page.Shapes) == 0:
        raise CorelGenerationError(
            "A pasta avulso não tem objetos para reduzir ao A4."
        )
    return _resolver_shapes_all(page.Shapes)


def _definir_reference_point_centro(doc: Any, logs: list[str]) -> None:
    centro = _resolver_constante_corel("cdrCenter", _CDR_CENTER)
    try:
        doc.ReferencePoint = centro
        logs.append(f"Document.ReferencePoint=cdrCenter ({centro}).")
    except Exception as exc:
        logs.append(f"Aviso ao definir ReferencePoint central: {exc}")


def _reduzir_range_proporcional(shape_range: Any, page: Any, escala: float) -> None:
    """Reduz a composição pelo fator da página (não confia em SizeWidth do range).

    ShapeRange.SizeWidth nesta pasta chega ~45720 enquanto a página está ~470 mm —
    propriedade inconsistente. Stretch(fator) multiplica a geometria real.
    """
    cx, cy = _centro_pagina(page)
    try:
        shape_range.RotationCenterX = cx
        shape_range.RotationCenterY = cy
    except Exception:
        try:
            shape_range.SetRotationCenter(cx, cy)
        except Exception:
            pass

    erros: list[str] = []
    for kwargs in (
        {"SizeCharacters": True},
        {},
    ):
        try:
            if kwargs:
                shape_range.Stretch(escala, escala, True)
            else:
                shape_range.Stretch(escala, escala)
            return
        except Exception as exc:
            erros.append(f"Stretch{kwargs or ''}: {exc}")

    # Fallback: SetSize absoluto a partir do tamanho da PÁGINA (mesma unidade).
    try:
        page_w, page_h = _tamanho_pagina(page)
        shape_range.SetSize(page_w * escala, page_h * escala)
        return
    except Exception as exc:
        erros.append(f"SetSize(page*escala): {exc}")

    raise CorelGenerationError(
        "Não foi possível reduzir a pasta avulso para A4 ("
        + "; ".join(erros)
        + ")."
    )


def _centralizar_range_na_pagina(shape_range: Any, page: Any) -> None:
    """Espelha ImagePlacement=2 / AlignAndDistribute ao centro da página."""
    try:
        shape_range.AlignToPageCenter()
        return
    except Exception:
        pass
    try:
        # Macro SEFOC: AlignAndDistribute 3, 3, 2, 0, False, 2
        shape_range.AlignAndDistribute(3, 3, 2, 0, False, 2)
        return
    except Exception:
        pass
    try:
        cx, cy = _centro_pagina(page)
        shape_range.CenterX = cx
        shape_range.CenterY = cy
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível centralizar a pasta avulso no A4: {exc}"
        ) from exc


def _definir_tamanho_pagina(
    page: Any, largura: float, altura: float, unidade_nome: str
) -> None:
    try:
        page.SetSize(largura, altura)
    except Exception:
        page.SizeWidth = largura
        page.SizeHeight = altura
    lida_l, lida_a = _tamanho_pagina(page)
    if abs(lida_l - largura) > 0.05 or abs(lida_a - altura) > 0.05:
        raise CorelGenerationError(
            f"Página não ficou em A4 paisagem em {unidade_nome} "
            f"(lido {lida_l:.4f}×{lida_a:.4f}, esperado {largura:.4f}×{altura:.4f})."
        )


def _bbox_objetos_pagina(page: Any) -> tuple[float, float, float, float] | None:
    """Tenta GetObjectsBoundingBox — mais confiável que ShapeRange.SizeWidth."""
    for args in ((False, False), (True, False), (False,), tuple()):
        try:
            resultado = page.GetObjectsBoundingBox(*args)
            if resultado is None:
                continue
            if isinstance(resultado, (list, tuple)) and len(resultado) >= 4:
                left, bottom, width, height = (float(resultado[i]) for i in range(4))
                if width > 0 and height > 0:
                    return left, bottom, width, height
        except Exception:
            continue
    return None


def _arte_cabe_na_pagina(
    page: Any, shape_range: Any, tolerancia: float = 0.05
) -> tuple[bool, str]:
    page_w, page_h = _tamanho_pagina(page)
    page_cx, page_cy = _centro_pagina(page)
    page_left = page_cx - page_w / 2.0
    page_bottom = page_cy - page_h / 2.0

    bbox = _bbox_objetos_pagina(page)
    if bbox is None:
        try:
            left = float(shape_range.LeftX)
            bottom = float(shape_range.BottomY)
            width = float(shape_range.SizeWidth)
            height = float(shape_range.SizeHeight)
            # SizeWidth do range nesta pasta já veio ~100× maior que a página.
            if width > page_w * 3 or height > page_h * 3:
                return True, (
                    "bbox do range inconsistente com a unidade da página "
                    f"(range {width:.1f}×{height:.1f}, página {page_w:.2f}×{page_h:.2f}); "
                    "aceitou Stretch pela escala da página"
                )
            bbox = (left, bottom, width, height)
        except Exception as exc:
            return False, f"não foi possível validar a arte: {exc}"

    left, bottom, width, height = bbox
    ok = (
        left >= page_left - tolerancia
        and bottom >= page_bottom - tolerancia
        and left + width <= page_left + page_w + tolerancia
        and bottom + height <= page_bottom + page_h + tolerancia
    )
    detalhe = (
        f"arte {width:.3f}×{height:.3f} em ({left:.3f},{bottom:.3f}); "
        f"página {page_w:.3f}×{page_h:.3f}"
    )
    return ok, detalhe


def _ajustar_pasta_avulso_para_a4(doc: Any, logs: list[str]) -> None:
    """Reduz a folha 470×460 mm para A4 paisagem só no PDF da prova.

    Macros SEFOC leem SizeWidth em polegadas (`* 2.54` → cm) e reduzem na
    impressão via PrintSett_ReduçaoA3_A4.prs (escala ~0.47, ImagePlacement=2).
    Aqui forçamos cdrInch (como o Object Model espera nesses macros), aplicamos
    Stretch pela escala da página e centralizamos — sem confiar no SizeWidth
    mentiroso do ShapeRange.
    """
    unidade_pol = _resolver_constante_corel("cdrInch", _CDR_INCH)
    _definir_unidade_documento(doc, unidade_pol, "cdrInch", logs)
    _definir_reference_point_centro(doc, logs)

    try:
        pagina = doc.Pages.Item(1)
        largura_in, altura_in = _tamanho_pagina(pagina)
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível ler o tamanho da página: {exc}"
        ) from exc

    largura_mm = largura_in * _MM_POR_POLEGADA
    altura_mm = altura_in * _MM_POR_POLEGADA
    logs.append(
        f"Página pasta (cdrInch): {largura_in:.4f}×{altura_in:.4f} in "
        f"(≈ {largura_mm:.1f}×{altura_mm:.1f} mm)."
    )

    if not pagina_e_pasta_avulso_mm(largura_mm, altura_mm):
        logs.append(
            f"Página {largura_mm:.1f}×{altura_mm:.1f} mm — PDF mantém o tamanho do modelo."
        )
        return

    ajuste = calcular_ajuste_a4_paisagem(largura_mm, altura_mm)
    escala = ajuste["escala"]
    a4_w_in = _A4_PAISAGEM_LARGURA_MM / _MM_POR_POLEGADA
    a4_h_in = _A4_PAISAGEM_ALTURA_MM / _MM_POR_POLEGADA

    shape_range = _obter_shape_range_pagina(pagina)
    try:
        sel_w = float(shape_range.SizeWidth)
        sel_h = float(shape_range.SizeHeight)
        logs.append(
            f"ShapeRange.SizeWidth/Height brutos: {sel_w:.1f}×{sel_h:.1f} "
            f"(ignorados se incoerentes com a página {largura_in:.3f}×{altura_in:.3f} in)."
        )
    except Exception:
        pass

    _reduzir_range_proporcional(shape_range, pagina, escala)
    _definir_tamanho_pagina(pagina, a4_w_in, a4_h_in, "cdrInch")
    _centralizar_range_na_pagina(shape_range, pagina)

    ok, detalhe = _arte_cabe_na_pagina(pagina, shape_range)
    if not ok:
        raise CorelGenerationError(
            "A pasta avulso não coube no A4 após a redução "
            f"({detalhe})."
        )
    logs.append(
        "Pasta avulso ajustada para A4 paisagem "
        f"({ajuste['pagina_largura']:.0f}×{ajuste['pagina_altura']:.0f} mm, "
        f"escala {escala:.3f}, Stretch em cdrInch + centro "
        f"ImagePlacement={_PRN_PLACE_CENTER_PAGE}); {detalhe}."
    )


_PDF_CORES_NATIVAS = 3  # pdfColorMode.pdfNative


def configurar_pdf(corel, doc, logs: list[str]) -> None:
    try:
        pdf = doc.PDFSettings
    except Exception:
        try:
            pdf = doc.pdfSettings
        except Exception as exc:
            raise CorelGenerationError("Não foi possível configurar as cores do PDF no CorelDRAW.") from exc

    import win32com.client

    try:
        constantes = win32com.client.constants
    except Exception:
        constantes = None

    for atributo, valor in {
        "Author": os.environ.get("USERNAME", "SAGRA-Worker"),
        "Subject": "Exportação automática SAGRA",
        "Keywords": "PDF, CorelDRAW, SAGRA",
        "JPEGQualityFactor": 90,
        "EmbedFonts": True,
        "SubsetFonts": True,
        "TextAsCurves": False,
    }.items():
        try:
            setattr(pdf, atributo, valor)
        except Exception:
            pass

    try:
        pdf.PublishRange = constantes.pdfWholeDocument
    except Exception:
        try:
            pdf.PublishRange = 0
        except Exception:
            pass

    try:
        if constantes:
            pdf.BitmapCompression = constantes.pdfJPEG
    except Exception:
        pass
    try:
        pdf.ColorMode = _PDF_CORES_NATIVAS
    except Exception as exc:
        raise CorelGenerationError("O CorelDRAW não aceitou a exportação em cores nativas.") from exc

    try:
        total_paginas = doc.Pages.Count
        pdf.PageRange = f"1-{total_paginas}"
    except Exception:
        pass


def _preparar_corel_para_edicao(corel: Any, logs: list[str]) -> None:
    """Optimization=True adia alterações de texto — desliga durante todo o job."""
    for attr, value in (("Optimization", False), ("EventsEnabled", True)):
        try:
            setattr(corel, attr, value)
        except Exception:
            pass
    logs.append("Corel em modo edição (Optimization off).")


def _tamanho_pagina1_cdr(caminho: str) -> int:
    """Tamanho do content/data/page1.dat dentro do .cdr (zip)."""
    try:
        with zipfile.ZipFile(caminho, "r") as arquivo:
            for nome in arquivo.namelist():
                if nome.endswith("page1.dat"):
                    return arquivo.getinfo(nome).file_size
    except Exception:
        pass
    return 0


CAMADA_PROVA_SEFOC = "ProvaSefoc"


def _e_camada_prova_sefoc(nome: str) -> bool:
    return (nome or "").strip().lower() == CAMADA_PROVA_SEFOC.lower()


def _garantir_camada_prova_sefoc_imprimivel(doc: Any, logs: list[str]) -> None:
    """
    Camada ProvaSefoc com Printable=False gera CDR/PDF em branco no Corel.
    Habilita impressão apenas nessa camada; demais camadas não são alteradas.
    """
    paginas_ajustadas = 0
    try:
        total_paginas = doc.Pages.Count
    except Exception:
        return

    for numero_pagina in range(1, total_paginas + 1):
        try:
            page = doc.Pages.Item(numero_pagina)
            total_camadas = page.Layers.Count
        except Exception:
            continue

        for indice_camada in range(1, total_camadas + 1):
            try:
                layer = page.Layers.Item(indice_camada)
                if not _e_camada_prova_sefoc(str(layer.Name)):
                    continue
                if layer.Printable:
                    continue
                layer.Printable = True
                paginas_ajustadas += 1
            except Exception:
                continue

    if paginas_ajustadas:
        logs.append(
            f"Camada {CAMADA_PROVA_SEFOC}: Printable=True em "
            f"{paginas_ajustadas} página(s) (estava desabilitada para impressão)."
        )


def _ativar_pagina_principal(doc: Any, logs: list[str]) -> None:
    """
    Cartões duplos têm várias páginas (imposição); só a página 1 tem arte.
    Ativar a última página antes do Save faz o arquivo abrir 'em branco'.
    """
    try:
        doc.Pages.Item(1).Activate()
        logs.append("Página 1 ativada (conteúdo principal).")
    except Exception:
        pass


def _fechar_documento_corel(doc: Any, logs: list[str]) -> None:
    """Fecha o documento para forçar flush em disco e liberar o .cdr para cópia."""
    try:
        doc.Close()
        logs.append("Documento Corel fechado (flush em disco).")
    except Exception as exc:
        logs.append(f"Aviso ao fechar documento: {exc}")


def _stat_arquivo(path: str) -> tuple[int, float]:
    info = os.stat(path)
    return info.st_size, info.st_mtime


def _caminho_documento_aberto(doc: Any) -> str:
    for attr in ("FullFileName", "FileName"):
        try:
            value = str(getattr(doc, attr) or "").strip()
        except Exception:
            value = ""
        if value:
            return value
    return ""


def _assert_documento_e_copia_temp(
    doc: Any,
    temp_cdr_path: str,
    caminho_origem: str,
    logs: list[str],
) -> None:
    aberto = _caminho_documento_aberto(doc)
    if not aberto:
        logs.append("Aviso: Corel não informou o caminho do documento aberto.")
        return
    aberto_abs = os.path.normcase(os.path.abspath(aberto))
    temp_abs = os.path.normcase(os.path.abspath(temp_cdr_path))
    origem_abs = os.path.normcase(os.path.abspath(caminho_origem))
    if aberto_abs == origem_abs:
        raise CorelGenerationError(
            "Corel abriu o arquivo original da OS em vez da cópia temporária."
        )
    temp_name = os.path.normcase(os.path.basename(temp_abs))
    aberto_name = os.path.normcase(os.path.basename(aberto_abs))
    if aberto_abs != temp_abs and aberto_name != temp_name:
        logs.append(
            f"Aviso: documento aberto em {aberto} (esperado {temp_cdr_path})."
        )


def _fechar_documento_sem_salvar(doc: Any, logs: list[str]) -> None:
    try:
        try:
            doc.Dirty = False
        except Exception:
            pass
        closed = False
        try:
            doc.Close(False)
            closed = True
        except TypeError:
            pass
        if not closed:
            doc.Close()
        logs.append("Documento Corel fechado sem gravar.")
    except Exception as exc:
        logs.append(f"Aviso ao fechar documento: {exc}")


def _copiar_arquivo_final(
    origem: str,
    destino: str,
    logs: list[str],
    *,
    rotulo: str,
    tentativas: int = 4,
) -> None:
    tamanho_origem = os.path.getsize(origem)
    for tentativa in range(1, tentativas + 1):
        try:
            shutil.copy2(origem, destino)
            tamanho_destino = os.path.getsize(destino)
            logs.append(
                f"{rotulo} copiado ({tamanho_destino // 1024} KB, origem {tamanho_origem // 1024} KB)."
            )
            if tamanho_destino < max(1024, tamanho_origem // 2):
                raise CorelGenerationError(
                    f"{rotulo} copiado parece incompleto "
                    f"({tamanho_destino} bytes vs origem {tamanho_origem})."
                )
            return
        except OSError as exc:
            if tentativa >= tentativas:
                raise CorelGenerationError(
                    f"Não foi possível copiar {rotulo} para destino: {exc}"
                ) from exc
            logs.append(f"Retry cópia {rotulo} ({tentativa}/{tentativas}): {exc}")
            time.sleep(0.5)


def _sincronizar_documento_corel(
    corel: Any,
    doc: Any,
    logs: list[str],
    *,
    antes_de_gravar: bool = False,
) -> None:
    """
    Com Optimization=True o Corel pode adiar a persistência do texto.
    Força flush visual e de disco antes do Save/PDF.
    """
    for attr, value in (("Optimization", False), ("EventsEnabled", True)):
        try:
            setattr(corel, attr, value)
        except Exception:
            pass

    for target, method_name in ((doc, "Refresh"), (corel, "Refresh")):
        try:
            getattr(target, method_name)()
        except Exception:
            pass

    try:
        import pythoncom

        pythoncom.PumpWaitingMessages()
    except Exception:
        pass

    time.sleep(0.5 if antes_de_gravar else 0.25)
    if antes_de_gravar:
        logs.append("Corel sincronizado (Optimization off) antes de gravar.")


def salvar_documento(doc, logs: list[str]) -> None:
    try:
        doc.Save()
        logs.append("CDR salvo com doc.Save().")
    except Exception as exc:
        raise CorelGenerationError(f"Não foi possível salvar o CDR: {exc}") from exc


def _ativar_documento_para_exportacao(
    corel: Any,
    doc: Any,
    logs: list[str],
) -> None:
    try:
        corel.ActiveDocument = doc
    except Exception:
        pass
    for method_name in ("Activate", "MakeActive"):
        try:
            getattr(doc, method_name)()
            logs.append(f"Documento ativado ({method_name}) antes do PDF.")
            break
        except Exception:
            pass
    _ativar_pagina_principal(doc, logs)


def _ocultar_shapes_brasao(doc: Any, logs: list[str]) -> int:
    """Oculta shapes cujo nome normalizado é 'brasao' (pré-impresso)."""
    ocultos = 0
    for occ in encontrar_shapes_no_documento(doc, "Brasao"):
        shape = occ.get("shape")
        if shape is None:
            continue
        try:
            shape.Visible = False
            ocultos += 1
        except Exception:
            try:
                shape.Delete()
                ocultos += 1
            except Exception:
                continue
    if ocultos:
        logs.append(f"Pré-impresso: ocultou/removeu {ocultos} objeto(s) Brasao.")
    else:
        logs.append("Pré-impresso: nenhum objeto Brasao encontrado para ocultar.")
    return ocultos


# --- Contornos de referência fora do PDF Base (JDF) ---
#
# Objetos só com contorno nesta cor (sem preenchimento) são guias visuais da
# arte (ex.: limite do cartão). Aparecem na prova do cliente, mas não podem ir
# para o PDF Base enviado no JDF / impressão.
CONTORNO_EXCLUIR_PDF_BASE_CMYK: tuple[int, int, int, int] = (38, 99, 73, 2)
_CDR_NO_FILL = 0  # cdrNoFill
_CDR_NO_OUTLINE = 0  # cdrNoOutline
_CDR_COLOR_CMYK = 2  # cdrColorCMYK
_CDR_GROUP_SHAPE = 7  # cdrGroupShape
_CMYK_TOLERANCIA = 0.5


def _cmyk_da_cor(cor: Any) -> Optional[tuple[float, float, float, float]]:
    """Componentes CMYK da cor; converte uma cópia se a cor não for CMYK."""
    if cor is None:
        return None
    alvo = cor
    try:
        tipo = int(cor.Type)
    except Exception:
        tipo = -1
    if tipo != _CDR_COLOR_CMYK:
        try:
            alvo = cor.GetCopy()
            alvo.ConvertToCMYK()
        except Exception:
            return None
    try:
        return (
            float(alvo.CMYKCyan),
            float(alvo.CMYKMagenta),
            float(alvo.CMYKYellow),
            float(alvo.CMYKBlack),
        )
    except Exception:
        return None


def shape_e_contorno_referencia(
    shape: Any,
    cmyk: tuple[int, int, int, int] = CONTORNO_EXCLUIR_PDF_BASE_CMYK,
) -> bool:
    """True se o shape não tem preenchimento e tem contorno exatamente em ``cmyk``."""
    try:
        if int(shape.Type) == _CDR_GROUP_SHAPE:
            return False
    except Exception:
        pass
    try:
        if int(shape.Fill.Type) != _CDR_NO_FILL:
            return False
    except Exception:
        return False
    try:
        outline = shape.Outline
        if int(outline.Type) == _CDR_NO_OUTLINE:
            return False
        try:
            if float(outline.Width) <= 0:
                return False
        except Exception:
            pass
        componentes = _cmyk_da_cor(outline.Color)
    except Exception:
        return False
    if componentes is None:
        return False
    return all(abs(a - b) <= _CMYK_TOLERANCIA for a, b in zip(componentes, cmyk))


def _coletar_contornos_referencia(shapes: Any, out: list[Any]) -> None:
    try:
        total = int(shapes.Count)
    except Exception:
        return
    for i in range(1, total + 1):
        try:
            shape = shapes.Item(i)
        except Exception:
            continue
        if shape_e_contorno_referencia(shape):
            out.append(shape)
            continue
        try:
            if shape.Shapes.Count > 0:
                _coletar_contornos_referencia(shape.Shapes, out)
        except Exception:
            pass
        try:
            pc = shape.PowerClip
            if pc is not None and pc.Shapes.Count > 0:
                _coletar_contornos_referencia(pc.Shapes, out)
        except Exception:
            pass


def encontrar_contornos_referencia(doc: Any) -> list[Any]:
    """Todos os shapes só-contorno na cor de referência, em todas as páginas."""
    out: list[Any] = []
    try:
        total_paginas = int(doc.Pages.Count)
    except Exception:
        return out
    for p in range(1, total_paginas + 1):
        try:
            page = doc.Pages.Item(p)
            total_camadas = int(page.Layers.Count)
        except Exception:
            continue
        for l in range(1, total_camadas + 1):
            try:
                _coletar_contornos_referencia(page.Layers.Item(l).Shapes, out)
            except Exception:
                continue
    return out


def ocultar_contornos_referencia(doc: Any, logs: list[str]) -> list[Any]:
    """Oculta os contornos de referência; retorna os shapes ocultados."""
    ocultos: list[Any] = []
    removidos = 0
    for shape in encontrar_contornos_referencia(doc):
        try:
            shape.Visible = False
            ocultos.append(shape)
        except Exception:
            # Só chamado em cópias temporárias que não são gravadas.
            try:
                shape.Delete()
                removidos += 1
            except Exception:
                continue
    c, m, y, k = CONTORNO_EXCLUIR_PDF_BASE_CMYK
    if ocultos or removidos:
        logs.append(
            f"PDF Base: {len(ocultos) + removidos} objeto(s) só com contorno "
            f"CMYK({c},{m},{y},{k}) fora do PDF."
        )
    return ocultos


def _reexibir_shapes(shapes: list[Any]) -> None:
    for shape in shapes:
        try:
            shape.Visible = True
        except Exception:
            continue


def exportar_pdf_base_e_prova(
    corel: Any,
    doc: Any,
    caminho_pdf_base: str,
    caminho_pdf_prova: str,
    logs: list[str],
) -> bool:
    """
    Exporta o PDF Base (JDF) sem os contornos de referência. Se o documento
    tiver esses contornos, exporta antes o PDF completo em ``caminho_pdf_prova``
    (fonte da prova do cliente) e retorna True; senão um único PDF serve aos dois.
    """
    if not encontrar_contornos_referencia(doc):
        exportar_pdf(corel, doc, caminho_pdf_base, logs)
        return False
    exportar_pdf(corel, doc, caminho_pdf_prova, logs)
    ocultos = ocultar_contornos_referencia(doc, logs)
    try:
        exportar_pdf(corel, doc, caminho_pdf_base, logs)
    finally:
        _reexibir_shapes(ocultos)
    return True


def exportar_pdf_pre_impresso(
    caminho_cdr: str,
    output_pdf_path: str,
    *,
    temp_dir: str,
    corel_visible: bool = False,
    reuse_corel_session: bool = True,
) -> list[str]:
    """
    Abre o CDR, oculta Brasao e exporta PDF (textos pretos / sem brasão).
    Não altera o CDR original da OS.
    """
    logs: list[str] = []
    if not os.path.isfile(caminho_cdr):
        raise CorelGenerationError(f"CDR não encontrado: {caminho_cdr}")

    os.makedirs(temp_dir, exist_ok=True)
    temp_cdr = os.path.join(
        temp_dir,
        f"preimp_{os.path.splitext(os.path.basename(caminho_cdr))[0]}.cdr",
    )
    if os.path.exists(temp_cdr):
        os.remove(temp_cdr)
    shutil.copy2(caminho_cdr, temp_cdr)
    logs.append(f"Cópia temp pré-impresso: {os.path.basename(temp_cdr)}")

    _corel_session._ensure_com()
    doc = None
    try:
        for attempt in range(2):
            force_new = attempt > 0
            try:
                if reuse_corel_session:
                    corel = _corel_session.get_application(
                        corel_visible, force_new=force_new
                    )
                else:
                    _ensure_com_in_current_thread()
                    corel = dispatch_corel_application()
                    corel.Visible = corel_visible
                doc = corel.OpenDocument(os.path.abspath(temp_cdr))
                _ocultar_shapes_brasao(doc, logs)
                ocultar_contornos_referencia(doc, logs)
                exportar_pdf(corel, doc, output_pdf_path, logs)
                break
            except Exception as exc:
                if (
                    attempt == 0
                    and reuse_corel_session
                    and _is_com_disconnect_error(exc)
                ):
                    logs.append("COM desconectou — reiniciando Corel (pré-impresso).")
                    encerrar_corel_forcadamente(matar_processo=True)
                    continue
                raise
            finally:
                if doc is not None:
                    try:
                        doc.Close()
                    except Exception:
                        pass
                    doc = None
                if not reuse_corel_session:
                    try:
                        corel.Quit()
                    except Exception:
                        pass
    finally:
        try:
            if os.path.isfile(temp_cdr):
                os.remove(temp_cdr)
        except OSError:
            pass
    return logs


def exportar_pdf(corel, doc, caminho_pdf: str, logs: list[str]) -> None:
    caminho_pdf = os.path.abspath(caminho_pdf)
    os.makedirs(os.path.dirname(caminho_pdf), exist_ok=True)

    _garantir_camada_prova_sefoc_imprimivel(doc, logs)
    _sincronizar_documento_corel(corel, doc, logs, antes_de_gravar=True)
    _ativar_documento_para_exportacao(corel, doc, logs)
    configurar_pdf(corel, doc, logs)

    if os.path.exists(caminho_pdf):
        try:
            os.remove(caminho_pdf)
        except Exception:
            pass

    try:
        doc.PublishToPDF(caminho_pdf)
    except Exception as exc:
        raise CorelGenerationError(f"Não foi possível exportar PDF: {exc}") from exc

    try:
        tamanho = os.path.getsize(caminho_pdf)
    except OSError as exc:
        raise CorelGenerationError(f"PDF não encontrado após exportação: {exc}") from exc

    if tamanho < 1024:
        raise CorelGenerationError(
            f"PDF exportado inválido ou vazio ({tamanho} bytes): {caminho_pdf}"
        )

    logs.append(
        f"PDF exportado: {os.path.basename(caminho_pdf)} ({tamanho // 1024} KB)"
    )


def resolver_modelo_em_cache(caminho_modelo: str, cache_dir: str) -> str:
    """
    Mantém cópia local dos .cdr (UNC → disco local) para abrir/copiar mais rápido.
    Invalida cache quando o modelo na rede é mais novo.
    """
    if not caminho_modelo or not os.path.isfile(caminho_modelo):
        return caminho_modelo

    os.makedirs(cache_dir, exist_ok=True)
    nome = os.path.basename(caminho_modelo)
    cached = os.path.join(cache_dir, nome)

    try:
        src_mtime = os.path.getmtime(caminho_modelo)
    except OSError:
        return caminho_modelo

    if os.path.isfile(cached):
        try:
            if os.path.getmtime(cached) >= src_mtime:
                return cached
        except OSError:
            pass

    shutil.copy2(caminho_modelo, cached)
    return cached


_COM_TLS = threading.local()


def _ensure_com_in_current_thread() -> None:
    """CoInitialize é por thread — obrigatório em cada thread do ThreadPoolExecutor."""
    if getattr(_COM_TLS, "initialized", False):
        return
    import pythoncom

    pythoncom.CoInitialize()
    _COM_TLS.initialized = True


def _reset_com_in_current_thread() -> None:
    import pythoncom

    if getattr(_COM_TLS, "initialized", False):
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass
    _COM_TLS.initialized = False
    pythoncom.CoInitialize()
    _COM_TLS.initialized = True


def _is_com_disconnect_error(exc: BaseException) -> bool:
    """Detecta RPC/COM perdido (ex.: Corel encerrado após fechar o documento)."""
    try:
        import pywintypes

        if isinstance(exc, pywintypes.com_error):
            hr = exc.args[0] if exc.args else None
            if hr in (-2147220995, -2147023174, -2147417848, -2147221008):
                return True
    except Exception:
        pass
    msg = str(exc).lower()
    return (
        "não conectado" in msg
        or "not connected" in msg
        or "rpc server" in msg
        or "coinitialize" in msg
    )


def _ping_corel_application(corel: Any) -> bool:
    try:
        _ = corel.Version
        return True
    except Exception:
        return False


COREL_PROCESS_IMAGE_NAMES = ("CorelDRW.exe",)


def _tasklist_contem_processo(image_name: str) -> bool:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        resultado = subprocess.run(
            ["tasklist", "/FI", f"IMAGENAME eq {image_name}", "/NH"],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=flags,
        )
    except Exception:
        return False
    saida = (resultado.stdout or "").lower()
    return image_name.lower() in saida and "nenhuma tarefa" not in saida


def corel_processo_em_execucao() -> bool:
    """True se algum processo CorelDRAW estiver rodando nesta máquina."""
    return any(_tasklist_contem_processo(nome) for nome in COREL_PROCESS_IMAGE_NAMES)


def corel_em_uso_externamente() -> bool:
    """
    True se o Corel está aberto fora da sessão COM do worker
    (ex.: designer usando o Corel manualmente).
    """
    if not corel_processo_em_execucao():
        return False
    return not _corel_session.possui_instancia()


def aguardar_corel_disponivel(
    poll_interval_sec: float = 5.0,
    *,
    should_stop: Optional[Callable[[], bool]] = None,
    on_waiting: Optional[Callable[[], None]] = None,
) -> bool:
    """
    Aguarda até não haver Corel externo. Retorna False se should_stop() durante a espera.
    """
    while corel_em_uso_externamente():
        if should_stop and should_stop():
            return False
        if on_waiting:
            on_waiting()
        time.sleep(max(1.0, poll_interval_sec))
    return True


class CorelTomadoPeloUsuarioError(CorelGenerationError):
    """O CorelDRAW mantido aberto pelo worker passou a ser usado por alguém."""


class _CorelThread:
    """
    Thread única para todo trabalho COM com o CorelDRAW (leitura e gerações).

    Objetos COM ficam presos à thread que os criou; com uma thread fixa o
    Corel aberto numa leitura é reaproveitado na geração seguinte (sem os ~4 s
    de abrir o CorelDRAW de novo).
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._executor: Optional[ThreadPoolExecutor] = None
        self._ident: Optional[int] = None

    def _marcar(self) -> None:
        self._ident = threading.get_ident()

    def _obter(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="corel-com"
                )
                self._executor.submit(self._marcar).result()
            return self._executor

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        return self._obter().submit(fn, *args, **kwargs)

    def executar(self, fn: Callable[..., Any], *args: Any, timeout: float = 60.0, **kwargs: Any) -> Any:
        if self.na_thread():
            return fn(*args, **kwargs)
        return self.submit(fn, *args, **kwargs).result(timeout=timeout)

    def na_thread(self) -> bool:
        return self._ident is not None and threading.get_ident() == self._ident

    def reiniciar(self) -> None:
        """Abandona a thread atual (ex.: presa num COM que não volta) e cria outra."""
        with self._lock:
            antigo = self._executor
            self._executor = None
            self._ident = None
        if antigo is not None:
            try:
                antigo.shutdown(wait=False, cancel_futures=True)
            except TypeError:
                antigo.shutdown(wait=False)


_corel_thread = _CorelThread()


def executar_no_corel(fn: Callable[..., Any], *args: Any, timeout: float = 60.0, **kwargs: Any) -> Any:
    """Roda ``fn`` na thread do Corel (direto, se já estiver nela)."""
    return _corel_thread.executar(fn, *args, timeout=timeout, **kwargs)


class _CorelSession:
    """
    Instância CorelDRAW COM do worker (sempre oculta).

    Após uma leitura/geração bem-sucedida pode ficar aberta por alguns segundos
    (``corel_keep_warm_sec``) para o próximo trabalho; se nesse intervalo o
    Corel ficar visível ou ganhar documentos que não são do worker, alguém
    passou a usá-lo: o worker solta a instância sem fechar.
    """

    def __init__(self) -> None:
        self._corel: Any = None
        self._owner_thread: Optional[int] = None
        self._ocioso_desde: Optional[float] = None

    def _ensure_com(self) -> None:
        _ensure_com_in_current_thread()

    def _bind_current_thread(self) -> None:
        tid = threading.get_ident()
        if self._owner_thread is not None and self._owner_thread != tid:
            self.reset()
        self._owner_thread = tid

    def _apply_perf_settings(self, corel: Any) -> None:
        for attr, value in (("Optimization", True), ("EventsEnabled", False)):
            try:
                setattr(corel, attr, value)
            except Exception:
                pass

    def _create_application(self) -> Any:
        try:
            corel = dispatch_corel_application()
        except Exception as exc:
            raise CorelGenerationError(
                humanizar_erro_corel(exc, contexto="Falha ao iniciar CorelDRAW")
            ) from exc
        self._apply_perf_settings(corel)
        return corel

    def possui_instancia(self) -> bool:
        """O worker tem um CorelDRAW aberto (em qualquer thread)."""
        return self._corel is not None

    def has_application(self) -> bool:
        if self._corel is None or self._owner_thread != threading.get_ident():
            return False
        self._ensure_com()
        return _ping_corel_application(self._corel)

    def tomada_pelo_usuario(self) -> bool:
        """Instância ociosa do worker ficou visível ou com documento aberto."""
        corel = self._corel
        if corel is None or self._ocioso_desde is None:
            return False
        if self._owner_thread != threading.get_ident():
            return False
        try:
            if bool(corel.Visible):
                return True
            return int(corel.Documents.Count) > 0
        except Exception:
            return False

    def marcar_ocioso(self) -> None:
        self._ocioso_desde = time.monotonic() if self._corel is not None else None

    def segundos_ocioso(self) -> Optional[float]:
        if self._corel is None or self._ocioso_desde is None:
            return None
        return time.monotonic() - self._ocioso_desde

    def get_application(self, visible: bool, *, force_new: bool = False) -> Any:
        self._ensure_com()
        self._bind_current_thread()
        if self._corel is not None and self.tomada_pelo_usuario():
            self.descartar()
            raise CorelTomadoPeloUsuarioError(
                "CorelDRAW passou a ser usado nesta máquina — o job volta para a fila."
            )
        if force_new or self._corel is None or not _ping_corel_application(self._corel):
            if self._corel is not None:
                try:
                    self._corel.Quit()
                except Exception:
                    pass
            self._corel = self._create_application()
        self._ocioso_desde = None
        # Frota de workers: Corel sempre oculto (visible ignorado em produção).
        try:
            self._corel.Visible = False
        except Exception:
            if not _ping_corel_application(self._corel):
                self._corel = self._create_application()
                self._corel.Visible = False
        return self._corel

    def descartar(self) -> None:
        """Esquece a instância sem fechá-la (ex.: o designer passou a usá-la)."""
        self._corel = None
        self._ocioso_desde = None
        self._owner_thread = None

    def reset(self) -> None:
        if self._corel is not None:
            try:
                self._corel.Quit()
            except Exception:
                pass
            self._corel = None
        self._ocioso_desde = None
        self._owner_thread = None


_corel_session = _CorelSession()

# Segundos que o CorelDRAW fica aberto após um trabalho (0 = fecha na hora).
_keep_warm_sec = 0.0


def configurar_keep_warm(segundos: float) -> None:
    global _keep_warm_sec
    _keep_warm_sec = max(0.0, float(segundos or 0))


def reset_corel_session() -> None:
    """Encerra Corel COM (na thread do Corel — o COM é preso à thread que o criou)."""
    if _corel_session._corel is None:
        _corel_session.descartar()
        return
    if _corel_thread.na_thread() or _corel_session._owner_thread == threading.get_ident():
        _corel_session.reset()
        return
    try:
        executar_no_corel(_corel_session.reset, timeout=20)
    except Exception:
        _corel_session.descartar()


def _verificar_corel_ocioso_impl() -> str:
    if not _corel_session.possui_instancia():
        return "sem_corel"
    if _corel_session.tomada_pelo_usuario():
        _corel_session.descartar()
        return "tomado"
    ocioso = _corel_session.segundos_ocioso()
    if ocioso is None:
        return "em_uso"
    if ocioso >= _keep_warm_sec:
        _corel_session.reset()
        return "fechado"
    if not _ping_corel_application(_corel_session._corel):
        _corel_session.descartar()
        return "perdido"
    return "aberto"


def verificar_corel_ocioso() -> str:
    """
    Chamado a cada volta do loop: fecha o Corel ocioso após o keep-warm ou o
    solta (sem fechar) se alguém passou a usá-lo. Retorna o estado.
    """
    if not _corel_session.possui_instancia():
        return "sem_corel"
    try:
        return executar_no_corel(_verificar_corel_ocioso_impl, timeout=15)
    except Exception:
        return "erro"


def _release_corel_after_job(logs: list[str], *, completed: bool) -> None:
    if _corel_session._corel is None:
        return
    if completed and _keep_warm_sec > 0:
        _corel_session.marcar_ocioso()
        logs.append(
            f"CorelDRAW mantido aberto por até {int(_keep_warm_sec)} s para o próximo trabalho."
        )
        return
    reset_corel_session()
    if completed:
        logs.append("CorelDRAW encerrado após exportação.")
    else:
        logs.append("CorelDRAW encerrado.")


def finalizar_trabalho_corel() -> None:
    """Fim de job/leitura no loop: mantém o Corel ocioso (keep-warm) ou encerra."""
    if _keep_warm_sec > 0 and _corel_session.segundos_ocioso() is not None:
        return
    reset_corel_session()


def nome_saida(modelo: dict[str, Any], dados: dict[str, Any]) -> str:
    produto = limpar_nome_arquivo(modelo.get("produto") or "Papelaria")
    cores = limpar_nome_arquivo(modelo.get("cores") or "")
    nome = limpar_nome_arquivo(dados.get("nome_deputado", "sem_nome"))
    gabinete = limpar_nome_arquivo(dados.get("gabinete", ""))

    partes = [produto, nome]
    if gabinete:
        partes.append(f"Gab{gabinete}")
    if cores:
        partes.append(cores)
    return "_".join(partes)


def _preparar_corel_da_os(
    corel: Any,
    doc: Any,
    *,
    temp_cdr_path: str,
    modelo_produto_path: Optional[str],
    logs: list[str],
    meta: dict[str, Any],
) -> tuple[Any, bool, bool]:
    """
    Corel da pasta fora do formato do produto (ou com BordaF/BordaV): recria
    num documento novo no tamanho do modelo. Retorna (doc, reconstruido, usou_modelo).
    """
    import cdr_formato_legado as legado

    esperado: Optional[tuple[float, float]] = None
    if modelo_produto_path and os.path.isfile(modelo_produto_path):
        try:
            esperado = legado.tamanho_modelo_com_cache(
                corel, modelo_produto_path, os.path.dirname(modelo_produto_path)
            )
        except Exception as exc:
            logs.append(f"Aviso: não foi possível ler o formato do modelo: {exc}")
    precisa, tamanho = legado.precisa_reconstruir(doc, esperado)
    if not precisa:
        if esperado:
            logs.append(
                f"Corel da pasta já no formato do produto ({tamanho[0]:.1f}×{tamanho[1]:.1f} mm)."
            )
        return doc, False, False

    logs.append(
        f"Corel da pasta com página {tamanho[0]:.1f}×{tamanho[1]:.1f} mm"
        + (
            f" (produto: {esperado[0]:.1f}×{esperado[1]:.1f} mm)"
            if esperado
            else " (padrão antigo com BordaF)"
        )
        + " — criando novo .cdr no formato correto."
    )
    try:
        novo = legado.reconstruir_documento_no_formato(corel, doc, esperado, logs)
    except legado.FormatoLegadoError as exc:
        if not (modelo_produto_path and os.path.isfile(modelo_produto_path)):
            raise CorelGenerationError(str(exc)) from exc
        logs.append(f"Aviso: {exc} Usando o modelo do produto.")
        _fechar_documento_sem_salvar(doc, logs)
        shutil.copy(modelo_produto_path, temp_cdr_path)
        meta["usou_modelo_produto"] = True
        return corel.OpenDocument(os.path.abspath(temp_cdr_path)), False, True

    _fechar_documento_sem_salvar(doc, logs)
    legado.salvar_documento_como(novo, temp_cdr_path, logs, corel)
    meta["converted_legacy"] = True
    meta["formato_reconstruido"] = True
    return novo, True, False


def _gravar_cdr_reconstruido(
    temp_cdr_path: str,
    output_cdr_path: str,
    *,
    corel_antigo: str,
    logs: list[str],
    meta: dict[str, Any],
) -> None:
    """Grava o CDR novo e move o antigo para AdminDocs (mesma pasta do antigo)."""
    import cdr_formato_legado as legado

    mesmo_arquivo = False
    try:
        mesmo_arquivo = os.path.normcase(os.path.realpath(corel_antigo)) == os.path.normcase(
            os.path.realpath(output_cdr_path)
        )
    except OSError:
        pass

    movido: Optional[str] = None
    if mesmo_arquivo and os.path.isfile(corel_antigo):
        # O antigo é o próprio BaseSefoc: precisa sair antes de ser sobrescrito.
        try:
            movido = legado.mover_para_admin_docs(corel_antigo)
        except OSError as exc:
            raise CorelGenerationError(
                f"Não foi possível mover o Corel antigo para AdminDocs: {exc}"
            ) from exc

    _copiar_arquivo_final(temp_cdr_path, output_cdr_path, logs, rotulo="CDR")

    if not mesmo_arquivo and os.path.isfile(corel_antigo):
        try:
            movido = legado.mover_para_admin_docs(corel_antigo)
        except OSError as exc:
            logs.append(f"Aviso: Corel antigo não foi movido para AdminDocs: {exc}")
    if movido:
        meta["corel_antigo_movido_para"] = movido
        logs.append(
            f"Corel antigo movido para AdminDocs: {os.path.basename(movido)}."
        )


def _gerar_arquivo_corel_impl(
    modelo: dict[str, Any],
    dados: dict[str, Any],
    caminho_modelo: str,
    temp_cdr_path: str,
    output_cdr_path: str,
    output_pdf_path: str,
    corel_visible: bool,
    logs: list[str],
    *,
    models_cache_dir: str = "",
    reuse_corel_session: bool = True,
    preview_config: Optional[dict[str, Any]] = None,
    campos_dinamicos_layout: Optional[dict[str, Any]] = None,
    exclusoes: Optional[list[str]] = None,
    carimbo: Optional[dict[str, str]] = None,
    pdf_somente_primeira_pagina: bool = False,
    result_meta: Optional[dict[str, Any]] = None,
    base_cdr_da_os: bool = False,
    modelo_produto_path: Optional[str] = None,
    aplicar_campos: bool = True,
    objetos_produto: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> None:
    t0 = time.perf_counter()
    _corel_session._ensure_com()
    meta = result_meta if result_meta is not None else {}

    if not os.path.isfile(caminho_modelo):
        raise CorelGenerationError(f"Modelo não encontrado: {caminho_modelo}")

    fonte_modelo = caminho_modelo
    if models_cache_dir and not base_cdr_da_os:
        fonte_modelo = resolver_modelo_em_cache(caminho_modelo, models_cache_dir)
        if fonte_modelo != caminho_modelo:
            logs.append(f"Modelo em cache local: {os.path.basename(fonte_modelo)}.")

    modelo_page1_bytes = _tamanho_pagina1_cdr(fonte_modelo)
    if modelo_page1_bytes:
        logs.append(f"Modelo page1.dat: {modelo_page1_bytes // 1024} KB.")

    os.makedirs(os.path.dirname(temp_cdr_path), exist_ok=True)
    if os.path.exists(temp_cdr_path):
        os.remove(temp_cdr_path)
    shutil.copy(fonte_modelo, temp_cdr_path)
    if base_cdr_da_os:
        logs.append(
            f"Cópia do Corel da pasta da OS criada em temp ({os.path.basename(fonte_modelo)}) "
            "— campos do formulário aplicados sobre ele."
        )
    else:
        logs.append("Cópia do modelo criada em temp.")
    convertido_legado = False

    corel_reused = reuse_corel_session and _corel_session.has_application()

    job_completed = False
    try:
        for attempt in range(2):
            doc = None
            force_new_corel = attempt > 0
            try:
                if reuse_corel_session:
                    corel = _corel_session.get_application(
                        corel_visible,
                        force_new=force_new_corel,
                    )
                    if force_new_corel:
                        logs.append("CorelDRAW reiniciado após desconexão COM.")
                    else:
                        logs.append(
                            f"CorelDRAW {'reutilizado' if corel_reused else 'iniciado'} "
                            f"(Visible={corel_visible})."
                        )
                else:
                    _ensure_com_in_current_thread()
                    corel = dispatch_corel_application()
                    corel.Visible = corel_visible
                    logs.append(f"CorelDRAW aberto (Visible={corel_visible}).")

                _preparar_corel_para_edicao(corel, logs)

                doc = corel.OpenDocument(os.path.abspath(temp_cdr_path))
                logs.append(f"Documento aberto — {doc.Pages.Count} página(s).")

                usou_modelo = False
                if base_cdr_da_os:
                    doc, convertido_legado, usou_modelo = _preparar_corel_da_os(
                        corel,
                        doc,
                        temp_cdr_path=temp_cdr_path,
                        modelo_produto_path=modelo_produto_path,
                        logs=logs,
                        meta=meta,
                    )
                    # Nova tentativa (COM caiu) reabre o temp já reconstruído.
                    convertido_legado = convertido_legado or bool(
                        meta.get("formato_reconstruido")
                    )
                ignorar_ausentes = base_cdr_da_os and not usou_modelo

                campos = overlay_campos_com_templates_preview(
                    modelo.get("campos") or {},
                    preview_config,
                )
                if not aplicar_campos:
                    # Usuário optou por manter os dados originais do Corel da pasta.
                    logs.append("Mantendo os dados originais do Corel — campos do formulário não aplicados.")
                    campos = {}
                elif not campos and not objetos_produto:
                    raise CorelGenerationError("Modelo sem campos configurados.")

                nomes_usados = (
                    list(campos)
                    + list(exclusoes or [])
                    + list((carimbo or {}).keys())
                    + list((objetos_produto or {}).keys())
                )
                indice_shapes = construir_indice_por_nomes(doc, nomes_usados)
                logs.append(f"Índice de shapes: {len(indice_shapes)} nome(s) únicos.")

                for nome_campo, texto_modelo in campos.items():
                    if exclusoes and nome_campo in exclusoes:
                        logs.append(f"Excluindo campo do modelo: {nome_campo}")
                        excluir_campo(
                            doc,
                            nome_campo,
                            logs,
                            indice_shapes=indice_shapes,
                        )
                        continue

                    logs.append(f"Aplicando campo: {nome_campo}")
                    aplicar_campo(
                        doc,
                        nome_campo,
                        texto_modelo,
                        dados,
                        logs,
                        indice_shapes=indice_shapes,
                        ignorar_ausente=ignorar_ausentes,
                    )

                if aplicar_campos and objetos_produto:
                    for nome_obj, entradas in objetos_produto.items():
                        if not isinstance(entradas, list):
                            continue
                        aplicar_campo_por_ocorrencia(
                            doc,
                            nome_obj,
                            entradas,
                            dados,
                            logs,
                            indice_shapes=indice_shapes,
                        )

                try:
                    if aplicar_campos:
                        aplicar_campos_dinamicos(
                            doc,
                            dados,
                            preview_config,
                            campos_dinamicos_layout,
                            logs,
                        )
                except CorelGenerationError:
                    raise
                except Exception as exc:
                    logs.append(f"Aviso campos dinâmicos: {exc}")

                if carimbo:
                    for nome_carimbo, texto_carimbo in carimbo.items():
                        logs.append(f"Carimbo {nome_carimbo}: {texto_carimbo}")
                        aplicar_campo(
                            doc,
                            nome_carimbo,
                            str(texto_carimbo),
                            {},
                            logs,
                            indice_shapes=indice_shapes,
                        )

                temp_pdf_path = os.path.join(os.path.dirname(temp_cdr_path), "working.pdf")

                # sync → Save → fechar → copiar CDR (antes do PDF).
                # PublishToPDF em cartões duplos pode corromper o .cdr aberto (page1 encolhe).
                _sincronizar_documento_corel(corel, doc, logs, antes_de_gravar=True)
                _garantir_camada_prova_sefoc_imprimivel(doc, logs)
                _ativar_pagina_principal(doc, logs)
                salvar_documento(doc, logs)
                _fechar_documento_corel(doc, logs)
                doc = None

                os.makedirs(os.path.dirname(output_cdr_path), exist_ok=True)
                os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
                if convertido_legado:
                    _gravar_cdr_reconstruido(
                        temp_cdr_path,
                        output_cdr_path,
                        corel_antigo=caminho_modelo,
                        logs=logs,
                        meta=meta,
                    )
                else:
                    _copiar_arquivo_final(
                        temp_cdr_path, output_cdr_path, logs, rotulo="CDR"
                    )

                if modelo_page1_bytes and not convertido_legado:
                    saida_p1 = _tamanho_pagina1_cdr(output_cdr_path)
                    logs.append(f"Saída page1.dat: {saida_p1 // 1024} KB.")
                    if saida_p1 < int(modelo_page1_bytes * 0.6):
                        raise CorelGenerationError(
                            f"CDR corrompido após gravação: page1.dat {saida_p1} bytes "
                            f"(modelo {modelo_page1_bytes} bytes)."
                        )

                doc_pdf = corel.OpenDocument(os.path.abspath(temp_cdr_path))
                try:
                    logs.append(
                        f"Documento reaberto para PDF — {doc_pdf.Pages.Count} página(s)."
                    )
                    if pdf_somente_primeira_pagina:
                        _manter_somente_primeira_pagina(doc_pdf, logs)
                        _ajustar_pasta_avulso_para_a4(doc_pdf, logs)
                    temp_prova_pdf = os.path.join(
                        os.path.dirname(temp_cdr_path), "working_prova.pdf"
                    )
                    if exportar_pdf_base_e_prova(
                        corel, doc_pdf, temp_pdf_path, temp_prova_pdf, logs
                    ):
                        meta["prova_pdf_path"] = temp_prova_pdf
                finally:
                    _fechar_documento_corel(doc_pdf, logs)
                    doc_pdf = None

                _copiar_arquivo_final(
                    temp_pdf_path, output_pdf_path, logs, rotulo="PDF"
                )

                try:
                    _corel_session._apply_perf_settings(corel)
                except Exception:
                    pass

                elapsed = time.perf_counter() - t0
                logs.append(f"Geração Corel/PDF em {elapsed:.1f}s.")
                job_completed = True
                return

            except Exception as exc:
                if attempt == 0 and reuse_corel_session and _is_com_disconnect_error(exc):
                    reset_corel_session()
                    _reset_com_in_current_thread()
                    logs.append(
                        "Conexão CorelDRAW perdida — nova tentativa com instância limpa."
                    )
                    continue
                if isinstance(exc, CorelGenerationError):
                    if _is_com_disconnect_error(exc):
                        reset_corel_session()
                    raise
                if _is_com_disconnect_error(exc):
                    reset_corel_session()
                    raise CorelGenerationError(
                        humanizar_erro_corel(exc, contexto="CorelDRAW desconectado")
                    ) from exc
                raise CorelGenerationError(humanizar_erro_corel(exc)) from exc
            finally:
                if doc is not None:
                    try:
                        doc.Close()
                        logs.append("Documento Corel fechado.")
                    except Exception as close_exc:
                        logs.append(f"Aviso ao fechar documento: {close_exc}")
                if not reuse_corel_session:
                    try:
                        import pythoncom

                        pythoncom.CoUninitialize()
                    except Exception:
                        pass
    finally:
        if reuse_corel_session:
            _release_corel_after_job(logs, completed=job_completed)


def gerar_arquivo_corel(
    modelo: dict[str, Any],
    dados: dict[str, Any],
    caminho_modelo: str,
    temp_dir: str,
    output_cdr_path: str,
    output_pdf_path: str,
    *,
    corel_visible: bool = False,
    job_timeout_sec: int = 300,
    job_id: Optional[int] = None,
    preview_config: Optional[dict[str, Any]] = None,
    campos_dinamicos_layout: Optional[dict[str, Any]] = None,
    exclusoes: Optional[list[str]] = None,
    carimbo: Optional[dict[str, str]] = None,
    pdf_somente_primeira_pagina: bool = False,
    base_cdr_da_os: bool = False,
    modelo_produto_path: Optional[str] = None,
    aplicar_campos: bool = True,
    objetos_produto: Optional[dict[str, list[dict[str, Any]]]] = None,
) -> GenerationResult:
    """
    Gera CDR e PDF a partir de cópia temporária do modelo.

    Com ``base_cdr_da_os`` o ``caminho_modelo`` é o .cdr já existente na pasta
    da OS: os campos do formulário são aplicados sobre ele (objetos ausentes
    ficam como estão) e o original não é alterado — a saída é o BaseSefoc.
    Retorna caminhos absolutos dos arquivos finais.
    """
    logs: list[str] = []
    job_tag = f"job_{job_id}" if job_id else "job"
    temp_job_dir = os.path.join(temp_dir, job_tag)
    os.makedirs(temp_job_dir, exist_ok=True)
    temp_cdr_path = os.path.join(temp_job_dir, "working.cdr")

    dados_norm = dict(dados)
    if dados_norm.get("gabinete"):
        dados_norm["gabinete"] = normalizar_gabinete(str(dados_norm["gabinete"]))
    if dados_norm.get("uf"):
        dados_norm["uf"] = str(dados_norm["uf"]).upper()
    if "anexo" in extrair_variaveis(" ".join((modelo.get("campos") or {}).values())):
        if not dados_norm.get("anexo"):
            dados_norm["anexo"] = "IV"

    models_cache_dir = "" if base_cdr_da_os else os.path.join(temp_dir, "_models_cache")
    result_meta: dict[str, Any] = {}
    modelo_produto_local: Optional[str] = None
    if base_cdr_da_os and modelo_produto_path:
        try:
            modelo_produto_local = resolver_modelo_em_cache(
                modelo_produto_path, os.path.join(temp_dir, "_models_cache")
            )
        except Exception as exc:
            logs.append(f"Aviso: modelo do produto indisponível ({exc}).")
    validar_acesso_job(
        caminho_modelo,
        os.path.dirname(output_cdr_path) or output_cdr_path,
        models_cache_dir=models_cache_dir,
    )

    if True:  # thread única do Corel (reaproveita a instância aberta)
        future = _corel_thread.submit(
            _gerar_arquivo_corel_impl,
            modelo,
            dados_norm,
            caminho_modelo,
            temp_cdr_path,
            output_cdr_path,
            output_pdf_path,
            corel_visible,
            logs,
            models_cache_dir=models_cache_dir,
            reuse_corel_session=True,
            preview_config=preview_config,
            campos_dinamicos_layout=campos_dinamicos_layout,
            exclusoes=exclusoes,
            carimbo=carimbo,
            pdf_somente_primeira_pagina=pdf_somente_primeira_pagina,
            result_meta=result_meta,
            base_cdr_da_os=base_cdr_da_os,
            modelo_produto_path=modelo_produto_local,
            aplicar_campos=aplicar_campos or not base_cdr_da_os,
            objetos_produto=objetos_produto,
        )
        try:
            future.result(timeout=max(30, job_timeout_sec))
        except FuturesTimeoutError as exc:
            encerrar_corel_forcadamente(matar_processo=True)
            raise CorelGenerationError(
                f"Geração excedeu o tempo limite de {job_timeout_sec}s — "
                "CorelDRAW encerrado. O job pode ser reprocessado por outro worker."
            ) from exc
        except Exception as exc:
            if _is_com_disconnect_error(exc):
                reset_corel_session()
                raise CorelGenerationError(
                    humanizar_erro_corel(exc, contexto="CorelDRAW desconectado")
                ) from exc
            if isinstance(exc, CorelGenerationError):
                raise
            raise CorelGenerationError(humanizar_erro_corel(exc)) from exc

    if not os.path.isfile(output_cdr_path):
        raise CorelGenerationError("CDR final não foi gerado.")
    if not os.path.isfile(output_pdf_path):
        raise CorelGenerationError("PDF final não foi gerado.")

    return GenerationResult(
        cdr_path=output_cdr_path,
        pdf_path=output_pdf_path,
        logs=logs,
        prova_pdf_path=result_meta.get("prova_pdf_path"),
    )


def documento_tem_borda_f(doc: Any) -> bool:
    """True se o documento tem objeto BordaF (padrão antigo de arte)."""
    try:
        return bool(encontrar_shapes_no_documento(doc, "BordaF"))
    except Exception:
        return False


def _amostrar_nomes_com_borda(doc: Any, *, max_paginas: int = 3) -> list[str]:
    """Lista 'camada/nome' de shapes cujo nome contém 'borda' (diagnóstico)."""
    amostra: list[str] = []

    def _coletar(shapes_coll: Any, camada: str) -> None:
        for shape in _shapes_from_collection(shapes_coll):
            sname = str(getattr(shape, "Name", "") or "")
            if sname and "borda" in sname.lower():
                amostra.append(f"{camada}/{sname}" if camada else sname)
            try:
                nested = getattr(shape, "Shapes", None)
                if nested is not None and int(getattr(nested, "Count", 0) or 0) > 0:
                    _coletar(nested, camada)
            except Exception:
                pass

    total = int(doc.Pages.Count)
    for p in range(1, min(total, max_paginas) + 1):
        page = doc.Pages.Item(p)
        for layer in _shapes_from_collection(getattr(page, "Layers", None)):
            lname = str(getattr(layer, "Name", "") or "")
            _coletar(getattr(layer, "Shapes", None), lname)
    return amostra


def _exportar_prova_cdr_existente_impl(
    caminho_cdr: str,
    temp_cdr_path: str,
    output_pdf_path: str,
    corel_visible: bool,
    logs: list[str],
    *,
    output_cdr_path: Optional[str] = None,
    result_meta: Optional[dict[str, Any]] = None,
    reuse_corel_session: bool = True,
) -> None:
    t0 = time.perf_counter()
    _corel_session._ensure_com()
    meta = result_meta if result_meta is not None else {}

    if not os.path.isfile(caminho_cdr):
        raise CorelGenerationError(f"Corel da OS não encontrado: {caminho_cdr}")

    origem_stat = _stat_arquivo(caminho_cdr)

    os.makedirs(os.path.dirname(temp_cdr_path), exist_ok=True)
    if os.path.exists(temp_cdr_path):
        os.remove(temp_cdr_path)
    shutil.copy(caminho_cdr, temp_cdr_path)
    logs.append(f"Cópia do Corel da OS criada em temp ({os.path.basename(caminho_cdr)}).")

    corel_reused = reuse_corel_session and _corel_session.has_application()
    job_completed = False

    try:
        for attempt in range(2):
            doc = None
            force_new_corel = attempt > 0
            try:
                if reuse_corel_session:
                    corel = _corel_session.get_application(
                        corel_visible,
                        force_new=force_new_corel,
                    )
                    if force_new_corel:
                        logs.append("CorelDRAW reiniciado após desconexão COM.")
                    else:
                        logs.append(
                            f"CorelDRAW {'reutilizado' if corel_reused else 'iniciado'} "
                            f"(Visible={corel_visible})."
                        )
                else:
                    _ensure_com_in_current_thread()
                    corel = dispatch_corel_application()
                    corel.Visible = corel_visible
                    logs.append(f"CorelDRAW aberto (Visible={corel_visible}).")

                temp_abs = os.path.abspath(temp_cdr_path)
                doc = corel.OpenDocument(temp_abs)
                logs.append(f"Documento aberto — {doc.Pages.Count} página(s).")
                _assert_documento_e_copia_temp(doc, temp_abs, caminho_cdr, logs)

                converted = False
                if documento_tem_borda_f(doc):
                    logs.append(
                        "Padrão antigo detectado (BordaF) — convertendo arte "
                        "para páginas Frente/Verso (BaseSefoc)."
                    )
                    _montar_imposicao_no_documento(corel, doc, logs)
                    converted = True
                    meta["converted_legacy"] = True
                else:
                    # Ajuda diagnóstico quando BordaF existe com nome/camada atípicos.
                    try:
                        amostra = _amostrar_nomes_com_borda(doc, max_paginas=3)
                        if amostra:
                            logs.append(
                                "CDR sem BordaF reconhecido — objetos com 'borda' "
                                f"vistos: {', '.join(amostra[:12])}."
                            )
                        else:
                            logs.append(
                                "CDR sem BordaF — exportação direta "
                                "(já no padrão de páginas)."
                            )
                    except Exception:
                        logs.append(
                            "CDR sem BordaF — exportação direta "
                            "(já no padrão de páginas)."
                        )
                    meta["converted_legacy"] = False

                temp_pdf_path = os.path.join(os.path.dirname(temp_cdr_path), "working.pdf")
                temp_prova_pdf = os.path.join(
                    os.path.dirname(temp_cdr_path), "working_prova.pdf"
                )

                if converted and output_cdr_path:
                    # Grava o novo CDR normalizado e só então exporta o PDF.
                    _sincronizar_documento_corel(corel, doc, logs, antes_de_gravar=True)
                    _garantir_camada_prova_sefoc_imprimivel(doc, logs)
                    _ativar_pagina_principal(doc, logs)
                    salvar_documento(doc, logs)
                    _fechar_documento_corel(doc, logs)
                    doc = None

                    os.makedirs(os.path.dirname(output_cdr_path), exist_ok=True)
                    os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
                    _copiar_arquivo_final(
                        temp_cdr_path, output_cdr_path, logs, rotulo="CDR BaseSefoc"
                    )
                    meta["output_cdr_path"] = os.path.abspath(output_cdr_path)
                    logs.append(
                        f"Novo CDR no padrão prova web: {os.path.basename(output_cdr_path)}"
                    )

                    doc_pdf = corel.OpenDocument(os.path.abspath(temp_cdr_path))
                    try:
                        logs.append(
                            f"Documento convertido reaberto para PDF — "
                            f"{doc_pdf.Pages.Count} página(s)."
                        )
                        if exportar_pdf_base_e_prova(
                            corel, doc_pdf, temp_pdf_path, temp_prova_pdf, logs
                        ):
                            meta["prova_pdf_path"] = temp_prova_pdf
                    finally:
                        _fechar_documento_corel(doc_pdf, logs)
                        doc_pdf = None
                else:
                    if exportar_pdf_base_e_prova(
                        corel, doc, temp_pdf_path, temp_prova_pdf, logs
                    ):
                        meta["prova_pdf_path"] = temp_prova_pdf
                    os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)

                _copiar_arquivo_final(
                    temp_pdf_path, output_pdf_path, logs, rotulo="PDF"
                )

                try:
                    _corel_session._apply_perf_settings(corel)
                except Exception:
                    pass

                elapsed = time.perf_counter() - t0
                logs.append(f"Exportação PDF em {elapsed:.1f}s.")
                job_completed = True
                return

            except Exception as exc:
                if attempt == 0 and reuse_corel_session and _is_com_disconnect_error(exc):
                    reset_corel_session()
                    _reset_com_in_current_thread()
                    logs.append(
                        "Conexão CorelDRAW perdida — nova tentativa com instância limpa."
                    )
                    continue
                if isinstance(exc, CorelGenerationError):
                    if _is_com_disconnect_error(exc):
                        reset_corel_session()
                    raise
                if _is_com_disconnect_error(exc):
                    reset_corel_session()
                    raise CorelGenerationError(
                        humanizar_erro_corel(exc, contexto="CorelDRAW desconectado")
                    ) from exc
                raise CorelGenerationError(humanizar_erro_corel(exc)) from exc
            finally:
                if doc is not None:
                    _fechar_documento_sem_salvar(doc, logs)
                if not reuse_corel_session:
                    try:
                        import pythoncom

                        pythoncom.CoUninitialize()
                    except Exception:
                        pass
    finally:
        if reuse_corel_session:
            _release_corel_after_job(logs, completed=job_completed)
        try:
            if _stat_arquivo(caminho_cdr) != origem_stat:
                logs.append(
                    "ERRO: o Corel original da OS foi modificado na exportação."
                )
        except OSError:
            logs.append("ERRO: não foi possível conferir o Corel original após a exportação.")


def exportar_prova_de_cdr_existente(
    caminho_cdr: str,
    temp_dir: str,
    output_pdf_path: str,
    *,
    output_cdr_path: Optional[str] = None,
    corel_visible: bool = False,
    job_timeout_sec: int = 300,
    job_id: Optional[int] = None,
) -> GenerationResult:
    """
    Exporta PDF de prova a partir de um .cdr existente na pasta Sefoc.

    Se o CDR tiver padrão antigo (BordaF/BordaV), converte a arte para páginas
    Frente/Verso, grava ``output_cdr_path`` (BaseSefoc.cdr) e gera o PDF a partir
    desse novo documento. O CDR de origem não é alterado.
    """
    logs: list[str] = []
    job_tag = f"job_{job_id}" if job_id else "job"
    temp_job_dir = os.path.join(temp_dir, job_tag)
    os.makedirs(temp_job_dir, exist_ok=True)
    temp_cdr_path = os.path.join(temp_job_dir, "working.cdr")
    result_meta: dict[str, Any] = {
        "converted_legacy": False,
        "output_cdr_path": None,
    }

    output_dir = os.path.dirname(output_pdf_path) or output_pdf_path
    validar_acesso_export_cdr(caminho_cdr, output_dir)
    if output_cdr_path:
        os.makedirs(os.path.dirname(output_cdr_path) or output_dir, exist_ok=True)

    if True:  # thread única do Corel (reaproveita a instância aberta)
        future = _corel_thread.submit(
            _exportar_prova_cdr_existente_impl,
            caminho_cdr,
            temp_cdr_path,
            output_pdf_path,
            corel_visible,
            logs,
            output_cdr_path=output_cdr_path,
            result_meta=result_meta,
            reuse_corel_session=True,
        )
        try:
            future.result(timeout=max(30, job_timeout_sec))
        except FuturesTimeoutError as exc:
            encerrar_corel_forcadamente(matar_processo=True)
            raise CorelGenerationError(
                f"Exportação excedeu o tempo limite de {job_timeout_sec}s — "
                "CorelDRAW encerrado. O job pode ser reprocessado por outro worker."
            ) from exc
        except Exception as exc:
            if _is_com_disconnect_error(exc):
                reset_corel_session()
                raise CorelGenerationError(
                    humanizar_erro_corel(exc, contexto="CorelDRAW desconectado")
                ) from exc
            if isinstance(exc, CorelGenerationError):
                raise
            raise CorelGenerationError(humanizar_erro_corel(exc)) from exc

    if not os.path.isfile(output_pdf_path):
        raise CorelGenerationError("PDF final não foi gerado.")

    written_cdr = result_meta.get("output_cdr_path")
    if written_cdr and os.path.isfile(str(written_cdr)):
        cdr_path = os.path.abspath(str(written_cdr))
    else:
        cdr_path = os.path.abspath(caminho_cdr)
    return GenerationResult(
        cdr_path=cdr_path,
        pdf_path=output_pdf_path,
        logs=logs,
        prova_pdf_path=result_meta.get("prova_pdf_path"),
    )


def offset_relativo_borda(
    shape_left: float,
    shape_bottom: float,
    borda_left: float,
    borda_bottom: float,
) -> tuple[float, float]:
    """Posição do shape relativa à origem inferior-esquerda da borda."""
    return shape_left - borda_left, shape_bottom - borda_bottom


def _nome_igual(a: str, b: str) -> bool:
    return _normalizar_nome_shape(a) == _normalizar_nome_shape(b)


def _shapes_from_collection(shapes_coll: Any) -> list[Any]:
    encontrados: list[Any] = []
    if shapes_coll is None:
        return encontrados
    try:
        count = int(shapes_coll.Count)
    except Exception:
        return encontrados
    for i in range(1, count + 1):
        try:
            encontrados.append(shapes_coll.Item(i))
        except Exception:
            continue
    return encontrados


def _eh_shape_borda_referencia(shape: Any) -> bool:
    """BordaF/BordaV são só referência — nunca copiar para a página de imposição."""
    nome = str(getattr(shape, "Name", "") or "")
    return _nome_igual(nome, "BordaF") or _nome_igual(nome, "BordaV")


def shape_centro_dentro_borda(
    shape_bounds: tuple[float, float, float, float],
    borda_bounds: tuple[float, float, float, float],
) -> bool:
    """True se o centro do shape está dentro do retângulo da borda (left,bottom,right,top)."""
    sl, sb, sr, st = shape_bounds
    bl, bb, br, bt = borda_bounds
    cx = (sl + sr) / 2.0
    cy = (sb + st) / 2.0
    return bl <= cx <= br and bb <= cy <= bt


def _listar_shapes_camada_arte_na_pagina(page: Any, logs: list[str]) -> list[Any]:
    """Shapes da camada 'arte' na página (não inclui BordaF/BordaV)."""
    camadas: list[str] = []
    arte_shapes: list[Any] = []
    try:
        layers = getattr(page, "Layers", None)
    except Exception:
        layers = None
    for layer in _shapes_from_collection(layers):
        lname = str(getattr(layer, "Name", "") or "")
        if lname:
            camadas.append(lname)
        if not _nome_igual(lname, "arte"):
            continue
        for shape in _shapes_from_collection(getattr(layer, "Shapes", None)):
            if _eh_shape_borda_referencia(shape):
                continue
            arte_shapes.append(shape)
    if not any(_nome_igual(c, "arte") for c in camadas):
        logs.append(
            "Camada 'arte' não encontrada na página "
            f"(camadas: {', '.join(camadas) or 'nenhuma'})."
        )
    return arte_shapes


def _listar_shapes_conteudo_na_pagina(page: Any, logs: list[str]) -> list[Any]:
    """
    Conteúdo candidata à prova/imposição: preferir camada 'arte';
    se vazia, usar todas as camadas (ex.: arte fora de 'arte' com BordaF em 'linhas'),
    sempre excluindo BordaF/BordaV.
    """
    arte = _listar_shapes_camada_arte_na_pagina(page, logs)
    if arte:
        return arte

    camadas: list[str] = []
    outros: list[Any] = []
    try:
        layers = getattr(page, "Layers", None)
    except Exception:
        layers = None
    for layer in _shapes_from_collection(layers):
        lname = str(getattr(layer, "Name", "") or "")
        if lname:
            camadas.append(lname)
        for shape in _shapes_from_collection(getattr(layer, "Shapes", None)):
            if _eh_shape_borda_referencia(shape):
                continue
            # Descer um nível em grupos/PowerClip
            try:
                nested = int(getattr(getattr(shape, "Shapes", None), "Count", 0) or 0)
            except Exception:
                nested = 0
            if nested > 0:
                for child in _shapes_from_collection(getattr(shape, "Shapes", None)):
                    if not _eh_shape_borda_referencia(child):
                        outros.append(child)
            else:
                outros.append(shape)

    if outros:
        logs.append(
            "Usando conteúdo de todas as camadas "
            f"(sem BordaF/BordaV; camadas: {', '.join(camadas) or 'nenhuma'})."
        )
    return outros


def _coletar_arte_na_area_borda(
    doc: Any,
    borda_shape: Any,
    pagina_num: int,
    logs: list[str],
) -> list[Any]:
    """
    Usa BordaF/BordaV só como área/tamanho: pega objetos de conteúdo
    cujo centro está dentro da borda. Não copia a própria borda.
    """
    nome_borda = str(getattr(borda_shape, "Name", "") or "borda")
    borda_bounds = _extrair_bounds_shape(borda_shape)
    if not borda_bounds:
        raise CorelGenerationError(
            f"Não foi possível ler a área de '{nome_borda}'."
        )

    try:
        page = doc.Pages.Item(int(pagina_num))
    except Exception as exc:
        raise CorelGenerationError(
            f"Página {pagina_num} de '{nome_borda}' inacessível: {exc}"
        ) from exc

    arte_na_pagina = _listar_shapes_conteudo_na_pagina(page, logs)
    if not arte_na_pagina:
        # Algumas artes ficam em outra página do mesmo doc — varre todas
        for p in range(1, int(doc.Pages.Count) + 1):
            if p == int(pagina_num):
                continue
            try:
                arte_na_pagina.extend(
                    _listar_shapes_conteudo_na_pagina(doc.Pages.Item(p), logs)
                )
            except Exception:
                continue

    if not arte_na_pagina:
        logs.append(
            f"Sem objetos de conteúdo — '{nome_borda}' gera página em branco."
        )
        return []

    dentro: list[Any] = []
    for shape in arte_na_pagina:
        if _eh_shape_borda_referencia(shape):
            continue
        sb = _extrair_bounds_shape(shape)
        if not sb:
            continue
        if shape_centro_dentro_borda(sb, borda_bounds):
            dentro.append(shape)

    if not dentro:
        # Verso (ou face) sem arte na área da borda = página em branco, não é erro
        logs.append(
            f"Nenhum objeto de conteúdo dentro de '{nome_borda}' — página em branco."
        )
        return []

    logs.append(
        f"Conteúdo dentro de '{nome_borda}': {len(dentro)} objeto(s) "
        f"(de {len(arte_na_pagina)} candidatos)."
    )
    return dentro


def _borda_size(borda_shape: Any) -> tuple[float, float]:
    bounds = _extrair_bounds_shape(borda_shape)
    if bounds:
        left, bottom, right, top = bounds
        w, h = right - left, top - bottom
        if w > 0 and h > 0:
            return w, h
    sw = _ler_float_shape(borda_shape, "SizeWidth", "Width")
    sh = _ler_float_shape(borda_shape, "SizeHeight", "Height")
    if sw and sh and sw > 0 and sh > 0:
        return float(sw), float(sh)
    raise CorelGenerationError("Não foi possível ler as dimensões da borda.")


def _set_page_size(page: Any, width: float, height: float, logs: list[str]) -> None:
    try:
        page.SetSize(width, height)
        return
    except Exception as exc:
        logs.append(f"Aviso SetSize página: {exc}")
    try:
        page.SizeWidth = width
        page.SizeHeight = height
    except Exception as exc:
        raise CorelGenerationError(
            f"Não foi possível definir o tamanho da página: {exc}"
        ) from exc


def _criar_pagina_nomeada(doc: Any, nome: str, width: float, height: float, logs: list[str]) -> Any:
    before = int(doc.Pages.Count)
    try:
        doc.AddPages(1)
    except Exception:
        try:
            doc.InsertPages(1, False, before)
        except Exception as exc:
            raise CorelGenerationError(f"Falha ao criar página '{nome}': {exc}") from exc
    page = doc.Pages.Item(int(doc.Pages.Count))
    try:
        page.Name = nome
    except Exception as exc:
        logs.append(f"Aviso ao nomear página '{nome}': {exc}")
    _set_page_size(page, width, height, logs)
    logs.append(f"Página '{nome}' criada ({width:.2f}×{height:.2f}).")
    return page


def _ativar_pagina_doc(doc: Any, page_or_num: Any, logs: list[str]) -> None:
    try:
        if hasattr(page_or_num, "Activate"):
            page_or_num.Activate()
            return
        doc.Pages.Item(int(page_or_num)).Activate()
    except Exception:
        try:
            doc.ActivePage = (
                page_or_num
                if hasattr(page_or_num, "Shapes")
                else doc.Pages.Item(int(page_or_num))
            )
        except Exception as exc:
            logs.append(f"Aviso ao ativar página: {exc}")


def _copiar_selection_via_app(corel: Any, doc: Any) -> None:
    """Copia a seleção ativa — ActiveSelection é da Application, não do Document."""
    erros: list[str] = []
    for getter in (
        lambda: corel.ActiveSelection,
        lambda: doc.Application.ActiveSelection,
        lambda: getattr(doc, "ActiveSelection", None),
    ):
        try:
            sel = getter()
            if sel is None:
                continue
            sel.Copy()
            return
        except Exception as exc:
            erros.append(str(exc))
    raise CorelGenerationError(
        "Falha ao copiar seleção ativa: " + "; ".join(erros[:3])
    )


def _posicionar_shape(
    shape: Any, rel_left: float, rel_bottom: float, logs: list[str]
) -> bool:
    try:
        shape.LeftX = rel_left
        shape.BottomY = rel_bottom
        return True
    except Exception:
        pass
    try:
        shape.SetPosition(rel_left, rel_bottom)
        return True
    except Exception as exc:
        logs.append(f"Aviso ao posicionar shape: {exc}")
        return False


def _copiar_um_shape_para_pagina(
    corel: Any,
    doc: Any,
    shape: Any,
    pagina_origem: int,
    page_dest: Any,
    rel_left: float,
    rel_bottom: float,
    logs: list[str],
) -> bool:
    """Copia um shape (CreateSelection/Copy/Paste ou Duplicate). Não usa doc.ActiveSelection."""
    nome = str(getattr(shape, "Name", "") or "?")

    # 1) Duplicate + MoveToLayer (mesmo documento)
    try:
        dup = shape.Duplicate()
        moved = False
        dest_layer = page_dest.ActiveLayer
        for mover in (
            lambda: dup.MoveToLayer(dest_layer),
            lambda: dup.Order.MoveToLayer(dest_layer),
        ):
            try:
                mover()
                moved = True
                break
            except Exception:
                continue
        if moved:
            _posicionar_shape(dup, rel_left, rel_bottom, logs)
            return True
        # Duplicate ficou na página origem — remove e cai no Copy/Paste
        try:
            dup.Delete()
        except Exception:
            pass
    except Exception as exc:
        logs.append(f"Duplicate '{nome}': {exc}")

    # 2) CreateSelection + Application.ActiveSelection.Copy + Paste
    _ativar_pagina_doc(doc, pagina_origem, logs)
    try:
        doc.ClearSelection()
    except Exception:
        pass
    try:
        shape.CreateSelection()
    except Exception as exc:
        logs.append(f"CreateSelection '{nome}': {exc}")
        try:
            shape.Copy()
        except Exception as exc2:
            logs.append(f"Copy direto '{nome}' falhou: {exc2}")
            return False
    else:
        try:
            _copiar_selection_via_app(corel, doc)
        except Exception:
            try:
                shape.Copy()
            except Exception as exc:
                logs.append(f"Copy '{nome}' falhou: {exc}")
                return False

    _ativar_pagina_doc(doc, page_dest, logs)
    try:
        page_dest.ActiveLayer.Paste()
    except Exception:
        try:
            corel.ActiveDocument.ActiveLayer.Paste()
        except Exception as exc:
            logs.append(f"Paste '{nome}' falhou: {exc}")
            return False

    colado = None
    try:
        colado = doc.ActiveShape
    except Exception:
        pasted = _shapes_from_collection(
            getattr(page_dest.ActiveLayer, "Shapes", None)
        )
        if pasted:
            colado = pasted[-1]
    if colado is not None and not _eh_shape_borda_referencia(colado):
        _posicionar_shape(colado, rel_left, rel_bottom, logs)
        return True
    return False


def _copiar_arte_para_pagina(
    corel: Any,
    doc: Any,
    borda_shape: Any,
    pagina_borda: int,
    page: Any,
    logs: list[str],
) -> int:
    """
    Copia objetos da camada 'arte' que estão na área de BordaF/BordaV
    para a página de imposição, nas posições relativas à borda.
    A borda em si não é copiada.
    """
    borda_bounds = _extrair_bounds_shape(borda_shape)
    if not borda_bounds:
        raise CorelGenerationError("Não foi possível ler a posição da borda.")
    borda_left, borda_bottom, _, _ = borda_bounds

    arte_shapes = _coletar_arte_na_area_borda(
        doc, borda_shape, pagina_borda, logs
    )

    pares: list[tuple[Any, float, float]] = []
    for shape in arte_shapes:
        sb = _extrair_bounds_shape(shape)
        if not sb:
            continue
        rel_left, rel_bottom = offset_relativo_borda(
            sb[0], sb[1], borda_left, borda_bottom
        )
        pares.append((shape, rel_left, rel_bottom))

    if not pares:
        nome_borda = str(getattr(borda_shape, "Name", "") or "borda")
        logs.append(
            f"Página de imposição de '{nome_borda}' permanece em branco."
        )
        return 0

    copiados = 0
    for shape, rel_left, rel_bottom in pares:
        if _copiar_um_shape_para_pagina(
            corel,
            doc,
            shape,
            pagina_borda,
            page,
            rel_left,
            rel_bottom,
            logs,
        ):
            copiados += 1

    if copiados == 0 and pares:
        raise CorelGenerationError(
            "Havia arte na área da borda, mas nenhum objeto pôde ser copiado."
        )

    logs.append(
        f"{copiados} objeto(s) da camada 'arte' posicionados na página."
    )
    return copiados


def _remover_paginas_exceto(doc: Any, nomes_manter: set[str], logs: list[str]) -> None:
    manter = {n.strip().lower() for n in nomes_manter}
    # Remove do fim para o início
    for i in range(int(doc.Pages.Count), 0, -1):
        page = doc.Pages.Item(i)
        nome = str(getattr(page, "Name", "") or "").strip().lower()
        if nome in manter:
            continue
        if int(doc.Pages.Count) <= len(manter):
            break
        try:
            page.Delete()
        except Exception as exc:
            logs.append(f"Aviso ao excluir página '{nome}': {exc}")


def _montar_imposicao_no_documento(corel: Any, doc: Any, logs: list[str]) -> list[str]:
    """
    Cria páginas Frente/Verso com o tamanho de BordaF/BordaV e a arte
    da camada 'arte' que está dentro dessas áreas (bordas não são copiadas).
    """
    bordas_f = encontrar_shapes_no_documento(doc, "BordaF")
    if not bordas_f:
        raise CorelGenerationError(
            "Objeto 'BordaF' não encontrado no documento — necessário para imposição."
        )
    occ_f = bordas_f[0]
    borda_f = occ_f["shape"]
    pagina_f = int(occ_f.get("pagina") or 1)
    w_f, h_f = _borda_size(borda_f)
    page_f = _criar_pagina_nomeada(doc, "Frente", w_f, h_f, logs)
    _copiar_arte_para_pagina(corel, doc, borda_f, pagina_f, page_f, logs)

    criadas = ["Frente"]
    bordas_v = encontrar_shapes_no_documento(doc, "BordaV")
    if bordas_v:
        occ_v = bordas_v[0]
        borda_v = occ_v["shape"]
        pagina_v = int(occ_v.get("pagina") or 1)
        w_v, h_v = _borda_size(borda_v)
        page_v = _criar_pagina_nomeada(doc, "Verso", w_v, h_v, logs)
        _copiar_arte_para_pagina(corel, doc, borda_v, pagina_v, page_v, logs)
        criadas.append("Verso")
    else:
        logs.append("Objeto 'BordaV' não encontrado — imposição somente Frente.")

    _remover_paginas_exceto(doc, set(criadas), logs)
    logs.append(
        f"Documento preparado para PDF com página(s): {', '.join(criadas)}."
    )
    return criadas


def _gerar_imposicao_impl(
    caminho_cdr: str,
    temp_cdr_path: str,
    output_pdf_path: str,
    corel_visible: bool,
    logs: list[str],
    *,
    reuse_corel_session: bool = True,
) -> None:
    t0 = time.perf_counter()
    _corel_session._ensure_com()

    if not os.path.isfile(caminho_cdr):
        raise CorelGenerationError(f"Corel da OS não encontrado: {caminho_cdr}")

    os.makedirs(os.path.dirname(temp_cdr_path), exist_ok=True)
    if os.path.exists(temp_cdr_path):
        os.remove(temp_cdr_path)
    shutil.copy(caminho_cdr, temp_cdr_path)
    logs.append(f"Cópia temp para imposição ({os.path.basename(caminho_cdr)}).")

    corel_reused = reuse_corel_session and _corel_session.has_application()
    job_completed = False

    try:
        for attempt in range(2):
            doc = None
            force_new_corel = attempt > 0
            try:
                if reuse_corel_session:
                    corel = _corel_session.get_application(
                        corel_visible,
                        force_new=force_new_corel,
                    )
                    logs.append(
                        f"CorelDRAW {'reutilizado' if corel_reused and not force_new_corel else 'iniciado'} "
                        f"(Visible={corel_visible})."
                    )
                else:
                    _ensure_com_in_current_thread()
                    corel = dispatch_corel_application()
                    corel.Visible = corel_visible

                temp_abs = os.path.abspath(temp_cdr_path)
                doc = corel.OpenDocument(temp_abs)
                logs.append(f"Documento aberto — {doc.Pages.Count} página(s).")
                _assert_documento_e_copia_temp(doc, temp_abs, caminho_cdr, logs)

                _montar_imposicao_no_documento(corel, doc, logs)

                temp_pdf_path = os.path.join(os.path.dirname(temp_cdr_path), "imposicao.pdf")
                exportar_pdf(corel, doc, temp_pdf_path, logs)

                os.makedirs(os.path.dirname(output_pdf_path), exist_ok=True)
                if os.path.exists(output_pdf_path):
                    os.remove(output_pdf_path)
                shutil.copy2(temp_pdf_path, output_pdf_path)
                logs.append(
                    f"PDF imposição salvo: {os.path.basename(output_pdf_path)} "
                    f"({(time.perf_counter() - t0):.1f}s)."
                )
                job_completed = True
                break
            except Exception as exc:
                if attempt == 0 and reuse_corel_session and _is_com_disconnect_error(exc):
                    logs.append("COM desconectou — reiniciando Corel e tentando de novo.")
                    encerrar_corel_forcadamente(matar_processo=True)
                    continue
                raise
            finally:
                if doc is not None:
                    try:
                        doc.Close()
                    except Exception:
                        pass
                if not reuse_corel_session:
                    try:
                        corel.Quit()
                    except Exception:
                        pass
    finally:
        # Sucesso: encerra sessão COM. Falha: mata CorelDRW para não travar a fila.
        if job_completed:
            _release_corel_after_job(logs, completed=True)
        else:
            encerrar_corel_forcadamente(matar_processo=True)
            logs.append("CorelDRAW encerrado à força após falha na imposição.")


def gerar_imposicao_de_cdr(
    caminho_cdr: str,
    temp_dir: str,
    output_pdf_path: str,
    *,
    corel_visible: bool = False,
    job_timeout_sec: int = 300,
    job_id: Optional[int] = None,
) -> GenerationResult:
    """
    Extrai arte de BordaF/BordaV para páginas Frente/Verso e gera PDF *_Imposição.
    Não altera o CDR original na pasta da OS.
    """
    logs: list[str] = []
    job_tag = f"job_{job_id}" if job_id else "job"
    temp_job_dir = os.path.join(temp_dir, job_tag)
    os.makedirs(temp_job_dir, exist_ok=True)
    temp_cdr_path = os.path.join(temp_job_dir, "imposicao_working.cdr")

    output_dir = os.path.dirname(output_pdf_path) or output_pdf_path
    validar_acesso_export_cdr(caminho_cdr, output_dir)

    if True:  # thread única do Corel (reaproveita a instância aberta)
        future = _corel_thread.submit(
            _gerar_imposicao_impl,
            caminho_cdr,
            temp_cdr_path,
            output_pdf_path,
            corel_visible,
            logs,
            reuse_corel_session=True,
        )
        try:
            future.result(timeout=max(30, job_timeout_sec))
        except FuturesTimeoutError as exc:
            encerrar_corel_forcadamente(matar_processo=True)
            raise CorelGenerationError(
                f"Imposição excedeu o tempo limite de {job_timeout_sec}s — "
                "CorelDRAW encerrado. O job pode ser reprocessado por outro worker."
            ) from exc
        except Exception as exc:
            encerrar_corel_forcadamente(matar_processo=True)
            if _is_com_disconnect_error(exc):
                raise CorelGenerationError(
                    humanizar_erro_corel(exc, contexto="CorelDRAW desconectado")
                ) from exc
            if isinstance(exc, CorelGenerationError):
                raise
            raise CorelGenerationError(humanizar_erro_corel(exc)) from exc

    if not os.path.isfile(output_pdf_path):
        encerrar_corel_forcadamente(matar_processo=True)
        raise CorelGenerationError("PDF de imposição não foi gerado.")

    return GenerationResult(
        cdr_path=os.path.abspath(caminho_cdr),
        pdf_path=output_pdf_path,
        logs=logs,
    )


def cleanup_temp_dir(temp_dir: str, job_id: Optional[int] = None) -> None:
    if job_id is not None:
        path = os.path.join(temp_dir, f"job_{job_id}")
    else:
        path = temp_dir
    if os.path.isdir(path):
        try:
            shutil.rmtree(path, ignore_errors=True)
        except Exception as exc:
            logger.warning("Falha ao limpar temp %s: %s", path, exc)
