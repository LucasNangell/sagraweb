"""
PapelDescricao / CoresDescricao no padrão do Access, editando o texto no lugar.

Padrão medido nas MDBs de produção (6.635 OS de 2024–2026):
- uma linha por componente, ``Rótulo: valor``, CRLF, na ordem dos componentes
  ("Capa: CF 250g\\r\\nMiolo: AP 90g");
- mais de uma variação no mesmo componente: ``valor + valor`` ("AP 120g + 1 folha CF 170g");
- ``PapelLink``/``Cores`` com o valor único ou "Diversos"/"Diversas"; com papel único o
  ``PapelDescricao`` não repete o papel (só anotações livres); ``CoresDescricao`` só tem linhas
  quando há mais de uma cor (a impressão N/M é só da Web e nunca vai ao Access);
- linhas livres ("Imprimir em A4>", "1ª e 4ª capas em Policromia") são do usuário do Access.

Garantias (o Access é a referência; a Web só muda o que o usuário mudou):
1. Papel/cores sem alteração em relação ao que a Web mostrou ao abrir a OS (``antes``):
   os quatro campos voltam exatamente como estão gravados.
2. Componente alterado: só a linha dele é reescrita, no mesmo lugar. As demais linhas
   (anotações, rótulos como "1ª e 4ª capa", ordem, espaços) ficam como estão.
3. Componente novo: linha inserida na posição do componente; componente removido: linha removida.
4. Texto livre do componente genérico ("Arquivo") é tratado como anotação: sem rótulo,
   nunca duplicado.
5. Valor que não cabe em PapelLink (20) / Cores (16) vira "Diversos"/"Diversas".
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from services.os_legacy_format import (
    CORES_MAX,
    PAPEL_LINK_MAX,
    _comp_cores,
    _comp_papeis,
    _is_generico,
    _single_link,
    _unique,
    componente_label,
    techspec_to_dict,
)
from services.os_legacy_parse import (
    COMPONENTE_VALORES_SEP,
    CORES_DIVERSAS,
    CRLF,
    DEFAULT_CATALOGS,
    PAPEL_DIVERSOS,
    LegacyCatalogs,
    _IMPRESSAO_RE,
    _match_label,
    cor_do_catalogo,
    is_diversos,
    norm_key,
    normalize_crlf,
    papel_do_catalogo,
    papel_key,
    parse_cores_value,
    parse_impressao,
    split_component_values,
    split_memo_lines,
    techspec_from_legacy,
)

CAMPOS_DESCRICOES = ("PapelLink", "PapelDescricao", "Cores", "CoresDescricao")
GENERICO = ""  # chave do componente genérico (linhas sem rótulo)


_SLOT = {"CAPA": 0, "MIOLO": 1, "ENCARTE": 2}


def _cores_textos(comp: Dict[str, Any], cat: LegacyCatalogs) -> List[str]:
    """Cores de um componente para o CoresDescricao, sem a impressão (N/M), que é só da Web:
    cor do catálogo; senão o texto livre de cor; senão a cor deduzida da impressão."""
    out: List[str] = []
    for lote in comp.get("lotes") or []:
        link = str(lote.get("cores_link") or "").strip()
        desc = str(lote.get("cores_desc") or "").strip()
        if link and not is_diversos(link):
            out.append(cat.cor_canonica(link) or link)
        elif desc and not is_diversos(desc):
            out.append(desc)
        else:
            imp = parse_impressao(lote.get("impressao"))
            if imp:
                cor = "Policromia" if imp[0] >= 4 or imp[1] >= 4 else "Preto" if imp[0] == 1 else ""
                if cor:
                    out.append(cat.cor_canonica(cor) or cor)
    return _unique(out)


class _Comp:
    """Valores de um componente para um dos memos."""

    __slots__ = ("key", "label", "valores", "sig", "desconhecido", "ordem")

    def __init__(self, key: str, label: str, valores: List[str], sig: Any, desconhecido: bool, ordem: Tuple[int, int]) -> None:
        self.key = key
        self.label = label
        self.valores = valores
        self.sig = sig
        self.desconhecido = desconhecido  # tem variação sem valor (o valor só existe no texto do Access)
        self.ordem = ordem


class _Tipo:
    """Papel ou cores: como extrair os valores de um componente e comparar um valor."""

    def __init__(self, cat: LegacyCatalogs, papel: bool) -> None:
        self.cat = cat
        self.papel = papel

    def valores(self, comp: Dict[str, Any]) -> List[str]:
        if self.papel:
            return _comp_papeis(comp, self.cat)
        return _cores_textos(comp, self.cat)

    def valor_sig(self, texto: str) -> Any:
        if self.papel:
            return papel_key(self.cat.papel_canonico(texto) or texto)
        # A impressão (N/M) é só da Web: não diferencia nem altera a cor gravada no Access.
        p = parse_cores_value(texto, self.cat)
        if p["cores_link"]:
            return norm_key(p["cores_link"])
        return norm_key(_IMPRESSAO_RE.sub(" ", p["cores_desc"] or texto))

    def conhecido(self, texto: str) -> bool:
        """Item do catálogo (o nome pode ter " + ", como a cor "PB + Pantone")."""
        return papel_do_catalogo(texto, self.cat) if self.papel else cor_do_catalogo(texto, self.cat)

    def comp_sig(self, valores: List[str]) -> Any:
        sigs = [self.valor_sig(v) for v in valores]
        return frozenset(sigs) if self.papel else tuple(sigs)

    def link_values(self, spec: Dict[str, Any]) -> List[str]:
        if self.papel:
            return _unique((p for c in spec["componentes"] for p in _comp_papeis(c, self.cat)), key=papel_key)
        return _unique(cor for c in spec["componentes"] for _, cor, _ in _comp_cores(c, self.cat))

    def comps(self, spec: Dict[str, Any]) -> Dict[str, _Comp]:
        out: Dict[str, _Comp] = {}
        for idx, comp in enumerate(spec["componentes"]):
            generico = _is_generico(comp)
            key = GENERICO if generico else norm_key(componente_label(comp))
            vals = self.valores(comp)
            lotes = comp.get("lotes") or []
            desconhecido = len(vals) < len(lotes) and any(
                not self.valores({"lotes": [l]}) for l in lotes
            )
            if not vals and not (desconhecido and not generico):
                continue
            if key in out:
                vals = _unique(out[key].valores + vals, key=self.valor_sig)
                desconhecido = desconhecido or out[key].desconhecido
                label, ordem = out[key].label, out[key].ordem
            else:
                label = componente_label(comp)
                tipo = str(comp.get("tipo") or "").upper() or {"capa": "CAPA", "miolo": "MIOLO", "encarte": "ENCARTE"}.get(key, "")
                ordem = (_SLOT.get(tipo, 3), idx)
            out[key] = _Comp(key, label, vals, self.comp_sig(vals), desconhecido, ordem)
        return out


def _line_key(text: str) -> str:
    return norm_key(str(text or "").lstrip("-•* "))


def _raw_lines(value: Any) -> List[str]:
    """Linhas do memo como estão (inclusive espaços finais); só tira linhas vazias das bordas."""
    if value is None:
        return []
    lines = re.split(r"\r\n|\n|\r", str(value))
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def _sem_valor(comps: Dict[str, _Comp]) -> bool:
    """Algum componente nomeado sem o valor na Web (papel/cor só em texto livre do Access)."""
    return any(c.desconhecido and not c.valores and c.key != GENERICO for c in comps.values())


def _link(valores: List[str], diversos: str, max_len: int, canon, *, incompleto: bool, atual: Any) -> Optional[str]:
    """Valor único ou "Diversos"/"Diversas". Se a Web não conhece o valor de algum componente e o
    Access já dizia "Diversos"/"Diversas", continua assim (nunca afirma um valor único falso)."""
    link = _single_link(valores, diversos, max_len, canon)
    if incompleto and link != diversos and norm_key(atual) == norm_key(diversos):
        return diversos
    return link


def _linhas_genericas(comp: _Comp) -> List[str]:
    if all("\r" not in v and "\n" not in v for v in comp.valores):
        return [COMPONENTE_VALORES_SEP.join(comp.valores)] if comp.valores else []
    out: List[str] = []
    for v in comp.valores:
        out.extend(ln.rstrip() for ln in split_memo_lines(v) if ln.strip())
    return out


def _linha_nomeada(comp: _Comp, tipo: _Tipo, tokens_old: List[str], prefixo: Optional[str]) -> Optional[str]:
    """ "Rótulo: a + b" reaproveitando a grafia e o rótulo do Access para o que não mudou."""
    conhecidos = {tipo.valor_sig(v) for v in comp.valores}
    vals: List[str] = []
    vistos: set = set()
    for t in tokens_old:
        sig = tipo.valor_sig(t)
        if sig in vistos:
            continue
        if sig in conhecidos or comp.desconhecido:
            vals.append(t)  # mesma variação (grafia do Access) ou variação que a Web não detalha
            vistos.add(sig)
    for v in comp.valores:
        sig = tipo.valor_sig(v)
        if sig not in vistos:
            vals.append(v)
            vistos.add(sig)
    if not vals:
        return None
    return f"{prefixo if prefixo is not None else comp.label + ': '}{COMPONENTE_VALORES_SEP.join(vals)}"


def _patch_memo(
    atual: Any,
    novos: Dict[str, _Comp],
    antigos: Dict[str, _Comp],
    tipo: _Tipo,
    *,
    precisa: bool,
    labels: Sequence[str],
) -> str:
    """Reescreve no memo só as linhas dos componentes que mudaram (ver garantias no módulo)."""
    alterados = {
        k for k in set(novos) | set(antigos)
        if (novos[k].sig if k in novos else None) != (antigos[k].sig if k in antigos else None)
    }
    componentes = set(novos) | set(antigos)
    ordem = sorted(novos, key=lambda k: novos[k].ordem)
    gen_antigo = {_line_key(ln) for ln in (_linhas_genericas(antigos[GENERICO]) if GENERICO in antigos else [])}

    linhas = _raw_lines(atual)
    # Pré-leitura: rótulo e valores que o Access escreveu para cada componente.
    hits: List[Optional[str]] = []
    tokens: Dict[str, List[str]] = {}
    prefixos: Dict[str, str] = {}
    for line in linhas:
        hit = _match_label(line, labels) if line.strip() else None
        key = norm_key(hit.label) if hit is not None and hit.tipo != "GENERICO" else None
        hits.append(key)
        if key is None:
            continue
        tokens.setdefault(key, []).extend(split_component_values(hit.value, tipo.conhecido))
        if key not in prefixos and hit.value:
            pos = line.rfind(hit.value)
            if pos > 0:
                prefixos[key] = line[:pos]

    out: List[Tuple[Optional[str], str]] = []  # (componente da linha ou None, texto)
    feitos: set = set()

    def _emitir(key: str) -> None:
        if key in feitos or key not in novos or not precisa:
            return
        feitos.add(key)
        if key == GENERICO:
            out.extend((key, ln) for ln in _linhas_genericas(novos[key]))
            return
        ln = _linha_nomeada(novos[key], tipo, tokens.get(key, []), prefixos.get(key))
        if ln:
            out.append((key, ln))

    for line, key in zip(linhas, hits):
        if not line.strip():
            out.append((None, line))
            continue
        if key is not None:
            if key not in componentes:
                out.append((None, line))  # rótulo que a Web não modela: fica como está
            elif key in alterados or not precisa:
                _emitir(key)  # 1ª linha do componente vira a nova; as demais saem
            else:
                feitos.add(key)
                out.append((key, line))
            continue
        if GENERICO in alterados and _line_key(line) in gen_antigo:
            _emitir(GENERICO)
            continue
        out.append((None, line))

    # Componentes que ainda não têm linha: antes do próximo componente já presente
    # (Capa, Miolo, Encarte, depois os demais) ou logo depois da última linha de componente.
    if precisa:
        for idx, key in enumerate(ordem):
            if key in feitos:
                continue
            feitos.add(key)
            if key == GENERICO:
                if GENERICO not in alterados:
                    continue  # texto livre que não mudou fica como o usuário deixou
                novas = _linhas_genericas(novos[key])
            else:
                ln = _linha_nomeada(novos[key], tipo, [], None)
                novas = [ln] if ln else []
            existentes = {_line_key(t) for _, t in out}
            novas = [ln for ln in novas if _line_key(ln) not in existentes]
            if not novas:
                continue
            seguintes = set(ordem[idx + 1:])
            pos = next((i for i, (k, _) in enumerate(out) if k in seguintes), None)
            if pos is None:
                ultimos = [i for i, (k, _) in enumerate(out) if k is not None]
                pos = (ultimos[-1] + 1) if ultimos else 0
            out[pos:pos] = [(key, ln) for ln in novas]

    final: List[str] = []
    vistos: set = set()
    for _, ln in out:
        k = _line_key(ln)
        if k and k in vistos:
            continue
        if k:
            vistos.add(k)
        final.append(ln)
    return CRLF.join(_raw_lines(CRLF.join(final)))


def _labels(*specs: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for spec in specs:
        for comp in spec.get("componentes") or []:
            label = componente_label(comp)
            if label not in out:
                out.append(label)
    return out


def _igual(a: Any, b: Any) -> bool:
    return normalize_crlf(a) == normalize_crlf(b)


def build_legacy_descricoes(
    techspec: Any,
    *,
    antes: Any = None,
    atual: Optional[Dict[str, Any]] = None,
    catalogs: Optional[LegacyCatalogs] = None,
) -> Dict[str, Any]:
    """
    PapelLink, PapelDescricao, Cores e CoresDescricao para gravar.

    ``techspec``: componentes que estão sendo salvos.
    ``antes``: componentes como o editor abriu a OS (``TechSpecOriginal`` do save).
        Sem ``antes``: lidos do próprio texto gravado.
    ``atual``: linha gravada (tabDetalhesServico) — ou, numa OS nova, os valores da tela.
    Valor ``None`` = sem informação (quem chama mantém o que veio da tela).
    """
    cat = catalogs or DEFAULT_CATALOGS
    spec = techspec_to_dict(techspec)
    atual = atual or {}
    if not spec["componentes"]:
        return {c: None for c in CAMPOS_DESCRICOES}
    labels = _labels(spec)
    if antes is None:
        antes_spec = techspec_to_dict(
            techspec_from_legacy(atual, catalogs=cat, known_labels=labels).techspec
        )
    else:
        antes_spec = techspec_to_dict(antes)
    labels = _labels(spec, antes_spec)
    out: Dict[str, Any] = {}

    for campo_link, campo_desc, papel, diversos, max_len in (
        ("PapelLink", "PapelDescricao", True, PAPEL_DIVERSOS, PAPEL_LINK_MAX),
        ("Cores", "CoresDescricao", False, CORES_DIVERSAS, CORES_MAX),
    ):
        tipo = _Tipo(cat, papel)
        novos = tipo.comps(spec)
        antigos = tipo.comps(antes_spec)
        valores = tipo.link_values(spec)
        sem_mudanca = {k: c.sig for k, c in novos.items()} == {k: c.sig for k, c in antigos.items()}
        if sem_mudanca and (atual.get(campo_link) or atual.get(campo_desc)):
            # Nada mudou: grava exatamente o que está lá (inclusive "Diversos" cujo papel
            # só existe no texto do Access e não nos componentes).
            out[campo_link] = atual.get(campo_link)
            out[campo_desc] = atual.get(campo_desc)
            continue
        if not valores:
            out[campo_link] = None
            out[campo_desc] = None
            continue
        canon = cat.papel_canonico if papel else cat.cor_canonica
        link = _link(valores, diversos, max_len, canon, incompleto=_sem_valor(novos), atual=atual.get(campo_link))
        if papel:
            precisa = link == diversos
        else:
            nomeados = [c for c in novos.values() if c.key != GENERICO and c.valores]
            precisa = link == diversos or (len(nomeados) > 1 and len({c.sig for c in nomeados}) > 1)
        desc = _patch_memo(atual.get(campo_desc), novos, antigos, tipo, precisa=precisa, labels=labels)
        if papel and link == diversos and len(valores) == 1 and not desc:
            desc = valores[0]  # papel único que não cabe em PapelLink: vai inteiro na descrição
        out[campo_link] = link
        out[campo_desc] = atual.get(campo_desc) if _igual(desc, atual.get(campo_desc)) else desc
    return out
