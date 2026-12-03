"""Retira as guias vetoriais do clichê na cópia de impressão."""
from __future__ import annotations

import logging
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pikepdf

logger = logging.getLogger(__name__)

# A mesma referência usada no worker CorelDRAW. Exportações Corel gravam
# 38/99/73/2 como 0.3804/0.9882/0.7294/0.0196 em algumas versões.
_COR_GUIA = (0.38, 0.99, 0.73, 0.02)
_TOLERANCIA = 0.005
_MODOS_TEXTO_SEM_CONTORNO = {1: 3, 5: 7}
_OPERADORES_TEXTO = frozenset({"Tj", "TJ", "'", '"'})
_ATRIBUTOS_DE_STREAM = frozenset({"/Filter", "/DecodeParms", "/Length", "/Resources"})


@dataclass
class _Estado:
    cmyk: bool = False
    guia: bool = False
    modo_texto: int = 0


def _cmyk_no_recurso(nome, recursos) -> bool:
    if nome == pikepdf.Name.DeviceCMYK:
        return True
    espacos = recursos.get("/ColorSpace", {})
    espaco = espacos.get(nome)
    return espaco == pikepdf.Name.DeviceCMYK or (
        isinstance(espaco, pikepdf.Array)
        and len(espaco) == 2
        and espaco[0] == pikepdf.Name.ICCBased
        and espaco[1].get("/N") == 4
    )


def _eh_cor_da_guia(operandos) -> bool:
    return len(operandos) == 4 and all(
        abs(float(atual) - alvo) <= _TOLERANCIA for atual, alvo in zip(operandos, _COR_GUIA)
    )


def _instrucao(ops, nome: str):
    return pikepdf.ContentStreamInstruction(ops, pikepdf.Operator(nome))


def _limpar_conteudo(pdf, stream, recursos, inicial, ancestrais):
    estado = _Estado(inicial.cmyk, inicial.guia, inicial.modo_texto)
    pilha: list[_Estado] = []
    instrucoes = []
    n_guias = 0
    recursos_novos = recursos
    forms = recursos.get("/XObject", {})
    for instr in pikepdf.parse_content_stream(stream):
        op, args = str(instr.operator), instr.operands
        if op == "q":
            pilha.append(_Estado(estado.cmyk, estado.guia, estado.modo_texto))
        elif op == "Q" and pilha:
            estado = pilha.pop()
        elif op == "K":
            estado.cmyk, estado.guia = True, _eh_cor_da_guia(args)
        elif op in ("G", "RG", "CS"):
            estado.cmyk = op == "CS" and _cmyk_no_recurso(args[0], recursos)
            estado.guia = False
        elif op in ("SC", "SCN"):
            estado.guia = estado.cmyk and _eh_cor_da_guia(args)
        elif op == "Tr":
            estado.modo_texto = int(args[0])
        elif op in ("S", "s") and estado.guia:
            # Finaliza o caminho (incluindo o clip, se existir) sem pintar.
            if op == "s":
                instrucoes.append(_instrucao([], "h"))
            instr = _instrucao([], "n")
            n_guias += 1
        elif op in _OPERADORES_TEXTO and estado.guia and estado.modo_texto in _MODOS_TEXTO_SEM_CONTORNO:
            # O modo invisível mantém o avanço da fonte e a posição dos
            # próximos elementos; o modo de clip continua fazendo o recorte.
            invisivel = _MODOS_TEXTO_SEM_CONTORNO[estado.modo_texto]
            instrucoes.extend(
                (_instrucao([invisivel], "Tr"), instr, _instrucao([estado.modo_texto], "Tr"))
            )
            n_guias += 1
            continue
        elif op == "Do":
            form = forms.get(args[0])
            if form is not None and form.get("/Subtype") == pikepdf.Name.Form and form.objgen not in ancestrais:
                instrs_form, rec_form, n_form = _limpar_conteudo(
                    pdf, form, form.get("/Resources", recursos), estado, ancestrais | {form.objgen}
                )
                if n_form:
                    # Cada uso pode herdar uma cor diferente. Clona só o uso
                    # alterado sem mudar o original ou outras referências.
                    copia = pdf.make_stream(pikepdf.unparse_content_stream(instrs_form))
                    for chave, valor in form.items():
                        if chave not in _ATRIBUTOS_DE_STREAM:
                            copia[chave] = valor
                    copia["/Resources"] = rec_form
                    if recursos_novos is recursos:
                        recursos_novos = pikepdf.Dictionary(recursos)
                        recursos_novos["/XObject"] = pikepdf.Dictionary(forms)
                    xobjects = recursos_novos["/XObject"]
                    nome = f"/SagraSemGuia{copia.objgen[0]}"
                    while nome in xobjects:
                        nome += "_"
                    xobjects[nome] = copia
                    instr = _instrucao([pikepdf.Name(nome)], "Do")
                    n_guias += n_form
        instrucoes.append(instr)
    return instrucoes, recursos_novos, n_guias


def arte_sem_guias(origem: str) -> str:
    """Retorna a arte sem guias para os dois motores de imposição."""
    fonte = Path(origem)
    destino = fonte.with_name(f"{fonte.stem}-SemGuiasRelevo.pdf")
    total = 0
    try:
        with pikepdf.open(fonte) as pdf:
            for page in pdf.pages:
                if "/Contents" not in page.obj:
                    continue
                instrucoes, recursos, n_guias = _limpar_conteudo(pdf, page, page.resources, _Estado(), set())
                if n_guias:
                    page.obj["/Contents"] = pdf.make_stream(pikepdf.unparse_content_stream(instrucoes))
                    page.obj["/Resources"] = recursos
                    total += n_guias
            if not total:
                return origem
            with tempfile.TemporaryDirectory(prefix=".relevo-", dir=fonte.parent) as tmp:
                pendente = Path(tmp, destino.name)
                pdf.save(pendente, fix_metadata_version=False)
                os.replace(pendente, destino)
    except pikepdf.PdfError as exc:
        raise ValueError("O PDF de relevo seco está ilegível para remover as guias do clichê.") from exc
    logger.info("Relevo seco: %d guia(s) retirada(s) da arte %s", total, fonte.name)
    return str(destino)
