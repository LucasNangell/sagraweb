"""Saneamento dos campos legados de tabDetalhesServico (regras puras, sem banco).

Correções conservadoras — só o que é inequivocamente resíduo da Web antiga:
  1. quebras de linha soltas (LF/CR) → CRLF, em todos os memos (o Access não exibe LF sozinho);
  2. prefixo "Arquivo:" / "Genérico:" no início de linha de PapelDescricao/CoresDescricao
     e o invólucro "Arquivo:" do DescAcabamento;
  3. linhas repetidas em DescAcabamento quando o memo é uma lista simples.

Memos com blocos por componente ("Capa:" + itens recuados) não são reescritos aqui:
ficam como "revisar" no relatório (a Web os regrava no padrão novo ao salvar a OS).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from services.os_legacy_format import CR, LF, normalize_line_endings
from services.os_legacy_parse import CRLF, norm_key

MEMO_FIELDS = ("PapelDescricao", "CoresDescricao", "DescAcabamento", "Observ")
PREFIXO_FIELDS = ("PapelDescricao", "CoresDescricao")

_PREFIXO_GENERICO = re.compile(r"^(\s*)(?:arquivo|gen[eé]rico)\s*:\s*", re.IGNORECASE)
_CABECALHO = re.compile(r"^\S[^:]{0,40}:\s*$")


def _lines(value: str) -> List[str]:
    return value.replace(CRLF, LF).replace(CR, LF).split(LF)


def remover_prefixo_generico(value: Any) -> Any:
    """'Arquivo: ap 240gr' → 'ap 240gr' (linha a linha; o resto fica igual)."""
    if not isinstance(value, str) or not _PREFIXO_GENERICO.search(value.replace(CRLF, LF).replace(CR, LF)):
        return value
    sep = CRLF if CRLF in value else (LF if LF in value else CRLF)
    out = [_PREFIXO_GENERICO.sub(r"\1", ln) for ln in _lines(value)]
    return sep.join(out)


def desembrulhar_acabamento(value: Any) -> Any:
    """Invólucro antigo 'Arquivo:\\n  item\\n  item' → 'item\\nitem'."""
    if not isinstance(value, str):
        return value
    linhas = _lines(value)
    idx = next((i for i, ln in enumerate(linhas) if ln.strip()), None)
    if idx is None or not _PREFIXO_GENERICO.match(linhas[idx]):
        return value
    # Só desembrulha se não houver outros blocos (Capa:/Miolo:) no memo.
    if any(_CABECALHO.match(ln) for ln in linhas[idx + 1:]):
        return value
    primeira = _PREFIXO_GENERICO.sub("", linhas[idx]).strip()
    resto = [ln.lstrip(" \t") for ln in linhas[idx + 1:]]
    novas = ([primeira] if primeira else []) + resto
    while novas and not novas[0].strip():
        novas.pop(0)
    sep = CRLF if CRLF in value else LF
    return sep.join(linhas[:idx] + novas)


def tem_blocos_por_componente(value: Any) -> bool:
    """Memo no formato antigo da Web: cabeçalho 'Capa:' seguido de itens recuados."""
    if not isinstance(value, str):
        return False
    linhas = _lines(value)
    for i, ln in enumerate(linhas[:-1]):
        if _CABECALHO.match(ln) and linhas[i + 1][:1] in (" ", "\t"):
            return True
    return False


def desduplicar_lista(value: Any) -> Any:
    """Remove itens repetidos de uma lista simples (mantém a 1ª ocorrência e a ordem)."""
    if not isinstance(value, str) or tem_blocos_por_componente(value):
        return value
    linhas = _lines(value)
    vistos = set()
    out: List[str] = []
    for ln in linhas:
        chave = norm_key(ln.lstrip("-•* \t"))
        if chave:
            if chave in vistos:
                continue
            vistos.add(chave)
        out.append(ln)
    if len(out) == len(linhas):
        return value
    sep = CRLF if CRLF in value else LF
    return sep.join(out)


def sanear_detalhes(row: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """Devolve (campos_alterados {campo: novo}, motivos, revisar)."""
    novos: Dict[str, Any] = {}
    motivos: List[str] = []
    revisar: List[str] = []

    for campo in PREFIXO_FIELDS:
        atual = row.get(campo)
        novo = remover_prefixo_generico(atual)
        if novo != atual:
            novos[campo] = novo
            motivos.append(f"prefixo_arquivo:{campo}")

    acab = row.get("DescAcabamento")
    novo = desembrulhar_acabamento(acab)
    if novo != acab:
        motivos.append("prefixo_arquivo:DescAcabamento")
    novo2 = desduplicar_lista(novo)
    if novo2 != novo:
        motivos.append("acabamento_repetido")
    if novo2 != acab:
        novos["DescAcabamento"] = novo2
    if tem_blocos_por_componente(novo2):
        revisar.append("DescAcabamento em blocos por componente")

    for campo in MEMO_FIELDS:
        base = novos.get(campo, row.get(campo))
        fixo = normalize_line_endings(base)
        if fixo != base:
            novos[campo] = fixo
            motivos.append(f"lf_solto:{campo}")

    return {k: v for k, v in novos.items() if v != row.get(k)}, motivos, revisar


def snapshot_deve_acompanhar(snapshot: Optional[Dict[str, Any]], antes: Dict[str, Any]) -> bool:
    """O snapshot só acompanha o saneamento se ainda refletia o legado (não era edição do Access)."""
    if not snapshot:
        return False
    from services.os_especificacao_service import legacy_hash

    return snapshot.get("hash") == legacy_hash(antes)
