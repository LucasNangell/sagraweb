"""Monta as faces do JDF em PDF, mantendo a arte original como Form XObjects."""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
from math import isfinite
from typing import Any

import fitz
from pymupdf import mupdf

from services import papelaria_jdf_service as jdf
from services.papelaria_pdf_preto_k import normalizar_arquivo
from services.papelaria_repeticao_service import apagar_moldura_da_pagina

_TOLERANCIA_PT = 0.02


@dataclass
class _Pagina:
    area: fitz.Rect
    corte: fitz.Rect
    desrotacao: fitz.Matrix
    rotacao: int
    tem_conteudo: bool


def _ler_pagina(doc: fitz.Document, indice: int, *, retirar_moldura: bool = False) -> _Pagina:
    pagina = doc[indice]
    area = pagina.rect
    recorte = pagina.cropbox
    corte = pagina.trimbox - (recorte.x0, recorte.y0, recorte.x0, recorte.y0)
    corte = corte * pagina.rotation_matrix
    rotacao = pagina.rotation
    desrotacao = pagina.derotation_matrix
    if rotacao:
        # show_pdf_page recebe o recorte no sistema sem /Rotate.
        pagina.set_rotation(0)
    if retirar_moldura:
        apagar_moldura_da_pagina(doc, pagina, exigir_perimetro=True)
    return _Pagina(area, corte, desrotacao, rotacao, bool(pagina.get_contents()))


def _abrir_pdf(stack: ExitStack, caminho: str, tipo: str) -> fitz.Document:
    try:
        doc = stack.enter_context(fitz.open(caminho))
    except fitz.FileNotFoundError as exc:
        raise FileNotFoundError(f"PDF {tipo} não encontrado pelo servidor.") from exc
    except (fitz.FileDataError, RuntimeError) as exc:
        raise ValueError(f"PDF {tipo} inválido ou ilegível.") from exc
    if not doc.is_pdf or doc.needs_pass or doc.is_repaired or not doc.page_count:
        raise ValueError(f"PDF {tipo} vazio, protegido ou danificado.")
    return doc


def _copiar_recurso_pdf(
    src: fitz.Document, src_xref: int, dst: fitz.Document, dst_xref: int, chave: str
) -> None:
    """Copia o recurso e as referências que ele usa, incluindo perfis ICC."""
    if src.xref_get_key(src_xref, chave)[0] == "null" or dst.xref_get_key(dst_xref, chave)[0] != "null":
        return
    src_pdf = mupdf.pdf_document_from_fz_document(src.this)
    dst_pdf = mupdf.pdf_document_from_fz_document(dst.this)
    src_obj = mupdf.pdf_new_indirect(src_pdf, src_xref, 0)
    dst_obj = mupdf.pdf_new_indirect(dst_pdf, dst_xref, 0)
    recurso = mupdf.pdf_dict_gets(src_obj, chave)
    mupdf.pdf_dict_puts(dst_obj, chave, mupdf.pdf_graft_object(dst_pdf, recurso))


def _posicionar(
    face: fitz.Page,
    doc: fitz.Document,
    indice: int,
    origem: _Pagina,
    corte: fitz.Rect,
    destino: fitz.Rect,
    rotacao: int,
    sangria: float,
) -> None:
    clip = fitz.Rect(
        corte.x0 - sangria, corte.y0 - sangria,
        corte.x1 + sangria, corte.y1 + sangria,
    ) & origem.area
    if clip.is_empty:
        raise ValueError(f"A página {indice + 1} não tem área para imposição.")
    if not origem.tem_conteudo:
        return
    matriz = fitz.Matrix(-rotacao)
    rot_corte = corte * matriz
    rot_clip = clip * matriz
    # O recorte pode conter sangria ou ser menor que o formato fixo. Usa
    # o mesmo deslocamento da área de corte, sem redimensionar a arte.
    dx, dy = destino.x0 - rot_corte.x0, destino.y0 - rot_corte.y0
    xref_form = face.show_pdf_page(
        rot_clip + (dx, dy, dx, dy),
        doc,
        indice,
        rotate=(rotacao - origem.rotacao) % 360,
        clip=clip * origem.desrotacao,
    )
    _copiar_recurso_pdf(doc, doc.page_xref(indice), face.parent, xref_form, "Group")


def gerar_pdf_imposicao(
    *, config: dict[str, Any], base_pdf_path: str, output_path: str
) -> None:
    """Gera frente e, quando configurado, verso em escala real."""
    mm = jdf.mm_to_pt
    folha = config["folha_mm"]
    largura, altura = mm(folha["largura"]), mm(folha["altura"])
    sangria = mm(config.get("sangria_mm") or 0)
    if not all(isfinite(n) for n in (largura, altura, sangria)):
        raise ValueError("Dimensões da folha ou sangria inválidas.")
    faces = ("frente", "verso") if config.get("work_style") == "Duplex" else ("frente",)
    fixa = config["pagina"]["origem"] == "fixixa"
    with ExitStack() as stack:
        base = _abrir_pdf(stack, base_pdf_path, "de arte")
        marcas = None
        if config.get("marcas_corte"):
            caminho = config.get("marcas_pdf_path")
            if not caminho:
                raise ValueError("Informe o PDF de marcas de corte.")
            marcas = _abrir_pdf(stack, caminho, "de marcas")
        saida = stack.enter_context(fitz.open())
        _copiar_recurso_pdf(base, base.pdf_catalog(), saida, saida.pdf_catalog(), "OutputIntents")
        primeira = base[0].rect
        pag_w_mm, pag_h_mm = jdf.resolve_pagina_mm(
            config,
            pdf_width_mm=primeira.width / jdf.MM_TO_PT,
            pdf_height_mm=primeira.height / jdf.MM_TO_PT,
        )
        pag_w, pag_h = mm(pag_w_mm), mm(pag_h_mm)
        if not all(isfinite(n) for n in (pag_w, pag_h)):
            raise ValueError("Dimensões da página inválidas.")
        origem_por_indice: dict[int, _Pagina] = {}
        marcas_por_indice: dict[int, _Pagina] = {}
        for face_idx, face in enumerate(faces):
            pagina = saida.new_page(width=largura, height=altura)
            lado = "na frente" if face == "frente" else "no verso"
            for x_mm, y_mm, numero, rotacao in jdf.resolve_content_positions(
                config, pag_w_mm, pag_h_mm, face=face
            ):
                if numero > len(base):
                    raise ValueError(
                        f"A configuração usa a página {numero} {lado}, mas o PDF tem {len(base)}."
                    )
                indice = numero - 1
                if indice not in origem_por_indice:
                    origem_por_indice[indice] = _ler_pagina(base, indice, retirar_moldura=True)
                origem = origem_por_indice[indice]
                x, y = mm(x_mm), mm(y_mm)
                _, w, h = jdf.content_ctm_and_trim(
                    x_pt=x, y_pt=y, page_w_pt=pag_w, page_h_pt=pag_h, rotacao=rotacao,
                )
                if not all(isfinite(n) for n in (x, y)) or (
                    x < -_TOLERANCIA_PT or y < -_TOLERANCIA_PT
                    or x + w > largura + _TOLERANCIA_PT or y + h > altura + _TOLERANCIA_PT
                ):
                    raise ValueError(f"A área da página {numero} {lado} sai da folha de impressão.")
                destino = fitz.Rect(x, altura - y - h, x + w, altura - y)
                ref = origem.corte if fixa else origem.area
                corte = fitz.Rect(ref.x0, ref.y1 - pag_h, ref.x0 + pag_w, ref.y1)
                _posicionar(pagina, base, indice, origem, corte, destino, rotacao, sangria)
            if marcas is not None:
                indice = min(face_idx, len(marcas) - 1)
                if indice not in marcas_por_indice:
                    marcas_por_indice[indice] = _ler_pagina(marcas, indice)
                origem = marcas_por_indice[indice]
                destino = fitz.Rect(0, altura - origem.area.height, origem.area.width, altura)
                _posicionar(pagina, marcas, indice, origem, origem.area, destino, 0, 0)
        saida.save(output_path, deflate=True, garbage=3)
    normalizar_arquivo(output_path)  # preto/cinza só em K
    with fitz.open(output_path) as pdf:
        if pdf.is_repaired or len(pdf) != len(faces):
            raise ValueError("O PDF de imposição gerado está incompleto.")
