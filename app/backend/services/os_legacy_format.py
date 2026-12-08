"""
Gera os campos legados de tabDetalhesServico (padrão do Access) a partir do TechSpec da Web.

Um único lugar decide o que o Access vê para papel, cores e acabamentos de uma OS com
componentes. Regras (medidas no MDB de produção):

- ``PapelLink`` (Texto 20): papel único → ele (nome do catálogo quando casar); vários ou
  > 20 caracteres → "Diversos". Sem papel na Web → ``None`` (preserva o que está gravado).
- ``Cores`` (Texto 16): idem com "Diversas".
- ``PapelDescricao``: "Capa: <papel>\\r\\nMiolo: <papel>" quando há mais de um papel; as linhas
  livres que o usuário escreveu são preservadas abaixo.
- ``CoresDescricao``: vazio quando uniforme (como o Access); senão uma linha por componente.
- ``DescAcabamento``: "- item" (gerais primeiro); itens de componente com prefixo
  "- Capa: item" quando há mais de um componente. Nunca repete os gerais por componente.
- ``FrenteVerso``: algum lote com verso impresso.

Estabilidade: se o texto gravado (``atual``) já descreve o mesmo conteúdo, ele é mantido
como está — salvar na Web sem mudar papel/cores/acabamentos não reescreve o que o Access
digitou. Tudo sai com CRLF.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from services.os_legacy_parse import (
    COMPONENTE_VALORES_SEP,
    CORES_DIVERSAS,
    CRLF,
    DEFAULT_CATALOGS,
    LegacyCatalogs,
    PAPEL_DIVERSOS,
    acabamento_line_key,
    is_diversos,
    is_generico_nome,
    lote_cores_value,
    lote_papel_value,
    norm_key,
    normalize_crlf,
    papel_key,
    parse_cores_value,
    parse_impressao,
    parse_papel_value,
    split_component_values,
    split_labeled_lines,
    split_memo_lines,
    techspec_from_legacy,
    tipo_label,
)

LF = chr(10)
CR = chr(13)
PAPEL_LINK_MAX = 20
CORES_MAX = 16
LEGACY_TECH_FIELDS = (
    "PapelLink",
    "PapelDescricao",
    "Cores",
    "CoresDescricao",
    "DescAcabamento",
    "FrenteVerso",
)
MEMO_FIELDS = ("PapelDescricao", "CoresDescricao", "DescAcabamento", "Observ")


# ---------------------------------------------------------------------------
# Acesso tolerante a Pydantic / dict
# ---------------------------------------------------------------------------

def _dump(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    return obj


def techspec_to_dict(techspec: Any) -> Dict[str, Any]:
    raw = _dump(techspec) or {}
    if not isinstance(raw, dict):
        return {"componentes": [], "acabamentosGerais": []}
    comps = []
    for comp in raw.get("componentes") or []:
        comp = _dump(comp) or {}
        lotes = [_dump(l) or {} for l in (comp.get("lotes") or [])]
        for lote in lotes:
            lote["acabamentos"] = [_dump(a) or {} for a in (lote.get("acabamentos") or [])]
        comps.append({
            **comp,
            "lotes": lotes,
            "acabamentos": [_dump(a) or {} for a in (comp.get("acabamentos") or [])],
        })
    gerais = raw.get("acabamentosGerais")
    if gerais is None:
        gerais = raw.get("acabamentos_gerais")
    return {
        "componentes": comps,
        "acabamentosGerais": [_dump(a) or {} for a in (gerais or [])],
    }


def componente_label(comp: Dict[str, Any]) -> str:
    nome = str(comp.get("nome") or "").strip()
    if nome:
        return nome
    return tipo_label(comp.get("tipo")) or "Componente"


def _is_generico(comp: Dict[str, Any]) -> bool:
    return is_generico_nome(componente_label(comp))


def _unique(values: Iterable[str], key=norm_key) -> List[str]:
    out: List[str] = []
    seen = set()
    for v in values:
        v = (v or "").strip()
        k = key(v)
        if not v or k in seen:
            continue
        seen.add(k)
        out.append(v)
    return out


def format_acabamento_label(item: Dict[str, Any]) -> str:
    """Igual a ``formatAcabamentoLabel`` do frontend: a descrição segue o nome ("Orelhas 30mm")."""
    base = str(item.get("label") or "").strip()
    variacao = str(item.get("variacao_label") or "").strip()
    name = base or variacao
    if base and variacao:
        name = variacao if base.lower() in variacao.lower() else f"{base} {variacao}"
    obs = str(item.get("obs") or "").strip()
    return f"{name} {obs}" if obs else name


def _acabamento_identity(item: Dict[str, Any]) -> str:
    if item.get("variacao_id") is not None:
        return f"v:{item['variacao_id']}"
    if item.get("catalog_id") is not None:
        return f"c:{item['catalog_id']}"
    return f"l:{norm_key(format_acabamento_label(item))}"


# ---------------------------------------------------------------------------
# Papel
# ---------------------------------------------------------------------------

def _comp_papeis(comp: Dict[str, Any], cat: LegacyCatalogs) -> List[str]:
    vals = []
    for lote in comp.get("lotes") or []:
        v = lote_papel_value(lote)
        if v:
            vals.append(cat.papel_canonico(v) or v)
    return _unique(vals, key=papel_key)


def _comp_cores(comp: Dict[str, Any], cat: LegacyCatalogs) -> List[Tuple[str, str, bool]]:
    """[(texto da linha, cor para o campo Cores, veio de texto livre)] por lote."""
    out: List[Tuple[str, str, bool]] = []
    for lote in comp.get("lotes") or []:
        link = str(lote.get("cores_link") or "").strip()
        desc = str(lote.get("cores_desc") or "").strip()
        imp = parse_impressao(lote.get("impressao"))
        if link and not is_diversos(link):
            cor = cat.cor_canonica(link) or link
            texto = f"{cor} {imp[0]}/{imp[1]}" if imp else cor
            out.append((texto, cor, False))
        elif desc and not is_diversos(desc):
            parsed = parse_cores_value(desc, cat)
            out.append((desc, parsed["cores_link"] or desc, not parsed["cores_link"]))
        elif imp:
            cor = "Policromia" if imp[0] >= 4 or imp[1] >= 4 else "Preto" if imp[0] == 1 else ""
            if cor:
                out.append((f"{cor} {imp[0]}/{imp[1]}", cor, False))
    return out


def _single_link(values: List[str], diversos: str, max_len: int, canon) -> Optional[str]:
    if not values:
        return None
    if len(values) > 1:
        return diversos
    value = canon(values[0]) or values[0]
    return value if len(value) <= max_len else diversos


def _obs_lines(memo: Any, known_labels: Sequence[str], value_keys: set, key=norm_key) -> List[str]:
    """Linhas livres do memo: sem rótulo de componente e que não repetem um valor dos lotes."""
    _, rest = split_labeled_lines(memo, known_labels)
    out = []
    for line in rest:
        k = key(line.lstrip("-•* "))
        if k and k in value_keys:
            continue
        out.append(line.rstrip())
    return out


def _labeled_map(memo: Any, known_labels: Sequence[str], parse_value) -> Dict[str, List[Any]]:
    labeled, _ = split_labeled_lines(memo, known_labels)
    out: Dict[str, List[Any]] = {}
    for ln in labeled:
        if ln.tipo == "GENERICO":
            continue
        out.setdefault(norm_key(ln.label), []).append(parse_value(ln))
    return out


# ---------------------------------------------------------------------------
# DescAcabamento
# ---------------------------------------------------------------------------

def _desc_acabamento_lines(spec: Dict[str, Any]) -> List[str]:
    comps = spec["componentes"]
    gerais = spec["acabamentosGerais"]
    lines: List[str] = []
    gerais_ids = set()
    do_produto: List[str] = []
    texto_livre: List[str] = []
    for item in gerais:
        text = format_acabamento_label(item)
        if not text:
            continue
        gerais_ids.add(_acabamento_identity(item))
        if item.get("catalog_id") is None:
            # Texto livre (memo do Access ou digitado na tela): literal, com as linhas como estão.
            texto_livre.append(CRLF.join(split_memo_lines(text)))
        else:
            do_produto.append(f"- {text}")
    nomeados = [c for c in comps if not _is_generico(c)]
    prefixar = len(nomeados) > 1
    for comp in comps:
        label = componente_label(comp)
        itens = list(comp.get("acabamentos") or [])
        for lote in comp.get("lotes") or []:
            itens.extend(lote.get("acabamentos") or [])
        seen = set()
        for item in itens:
            ident = _acabamento_identity(item)
            if ident in seen or ident in gerais_ids:
                continue
            seen.add(ident)
            text = format_acabamento_label(item)
            if not text:
                continue
            if prefixar and not _is_generico(comp):
                lines.append(f"- {label}: {text}")
            else:
                lines.append(f"- {text}")
    # Ordem: componentes (como na lista), produto como um todo, texto já existente no banco.
    lines.extend(do_produto)
    lines.extend(texto_livre)
    return _unique(lines, key=lambda ln: norm_key(ln.lstrip("-•* ")))


def _flatten_lines(lines: List[str]) -> List[str]:
    out: List[str] = []
    for ln in lines:
        out.extend(ln.split(CRLF))
    return out


def _acabamento_keys(memo_or_lines: Any, known_labels: Sequence[str]) -> set:
    lines = _flatten_lines(memo_or_lines) if isinstance(memo_or_lines, list) else split_memo_lines(memo_or_lines)
    keys = set()
    for line in lines:
        if not line.strip():
            continue
        label, key = acabamento_line_key(line, known_labels)
        if not key:
            continue
        keys.add((norm_key(label) if label else "", key))
    return keys


def _acabamento_item_keys(memo_or_lines: Any, known_labels: Sequence[str]) -> set:
    return {k for _, k in _acabamento_keys(memo_or_lines, known_labels)}



# ---------------------------------------------------------------------------
# Assinaturas (mesmo conteúdo técnico?)
# ---------------------------------------------------------------------------

def _sig_label(comp: Dict[str, Any], total: int) -> str:
    if _is_generico(comp) or total <= 1:
        return ""
    return norm_key(componente_label(comp))


def _papel_sig(spec: Dict[str, Any], cat: LegacyCatalogs) -> Dict[str, Tuple[str, ...]]:
    comps = spec.get("componentes") or []
    com = [(c, _comp_papeis(c, cat)) for c in comps]
    com = [(c, ps) for c, ps in com if ps]
    sig: Dict[str, Tuple[str, ...]] = {}
    for comp, ps in com:
        key = _sig_label(comp, len(com))
        sig[key] = tuple(sorted(set(sig.get(key, ())) | {papel_key(p) for p in ps}))
    if len({v for v in sig.values()}) == 1 and len(sig) > 1:
        return {"*": next(iter(sig.values()))}
    return sig


def _cores_entries(spec: Dict[str, Any], cat: LegacyCatalogs) -> Dict[str, List[Tuple[str, str]]]:
    comps = spec.get("componentes") or []
    com = []
    for comp in comps:
        entries = []
        for lote in comp.get("lotes") or []:
            cs = _comp_cores({"lotes": [lote]}, cat)
            if cs:
                imp = parse_impressao(lote.get("impressao"))
                entries.append((norm_key(cs[0][1]), f"{imp[0]}/{imp[1]}" if imp else ""))
        if entries:
            com.append((comp, entries))
    out: Dict[str, List[Tuple[str, str]]] = {}
    for comp, entries in com:
        out.setdefault(_sig_label(comp, len(com)), []).extend(entries)
    return out


def _cores_diferem_por_componente(textos_por_comp: Sequence[Tuple[Dict[str, Any], List[str]]]) -> bool:
    """Componentes nomeados com cor/impressão diferentes ("Capa: Policromia 4/0" x "Miolo:
    Policromia 4/4"). Com uma cor só, o Access escreve uma linha por componente nesse caso."""
    assinaturas = {
        tuple(norm_key(t) for t in ts)
        for comp, ts in textos_por_comp
        if ts and not _is_generico(comp)
    }
    return len(assinaturas) > 1


def _cores_sig_match(atual_spec: Dict[str, Any], spec: Dict[str, Any], cat: LegacyCatalogs) -> bool:
    old = _cores_entries(atual_spec, cat)
    new = _cores_entries(spec, cat)
    old_set = {c for es in old.values() for c, _ in es}
    new_set = {c for es in new.values() for c, _ in es}
    if len(old_set) == 1 and old_set == new_set and len(old) <= 1 and not _impressoes_por_componente(new):
        # Access com uma cor só para a OS: impressões por componente não estão no texto.
        return True
    if set(old) != set(new):
        return False
    for key, es_old in old.items():
        es_new = new[key]
        if len(es_old) != len(es_new):
            return False
        for (c_old, i_old), (c_new, i_new) in zip(es_old, es_new):
            if c_old != c_new or (i_old and i_old != i_new):
                return False
    return True


def _impressoes_por_componente(entries: Dict[str, List[Tuple[str, str]]]) -> bool:
    """A Web tem impressões diferentes entre componentes (texto do Access sem linhas não as tem)."""
    if len(entries) < 2:
        return False
    return len({tuple(i for _, i in es) for es in entries.values()}) > 1


def _same_obs(entrada_memo: Any, atual_memo: Any, labels: Sequence[str]) -> bool:
    if entrada_memo is None:
        return True
    return _obs_lines(entrada_memo, labels, set()) == _obs_lines(atual_memo, labels, set())


# ---------------------------------------------------------------------------
# API principal
# ---------------------------------------------------------------------------

def techspec_has_componentes(techspec: Any) -> bool:
    return bool(techspec_to_dict(techspec)["componentes"])


def build_legacy_detalhes(
    techspec: Any,
    *,
    entrada: Optional[Dict[str, Any]] = None,
    atual: Optional[Dict[str, Any]] = None,
    catalogs: Optional[LegacyCatalogs] = None,
) -> Dict[str, Any]:
    """
    Campos legados (``LEGACY_TECH_FIELDS``) a partir do TechSpec.

    ``entrada``: valores enviados pela tela (fonte das observações livres).
    ``atual``: linha gravada em tabDetalhesServico (mantida quando o conteúdo é o mesmo).
    Valor ``None`` no retorno = sem informação na Web; quem chama preserva o valor de entrada.
    """
    cat = catalogs or DEFAULT_CATALOGS
    spec = techspec_to_dict(techspec)
    comps = spec["componentes"]
    entrada = entrada or {}
    atual = atual or {}
    if not comps:
        return {f: None for f in LEGACY_TECH_FIELDS}

    labels = [componente_label(c) for c in comps]
    nomeados = [c for c in comps if not _is_generico(c)]
    out: Dict[str, Any] = {}

    # ---------------- Papel ----------------
    papeis_por_comp = [(c, _comp_papeis(c, cat)) for c in comps]
    todos_papeis = _unique((p for _, ps in papeis_por_comp for p in ps), key=papel_key)
    papel_link = _single_link(todos_papeis, PAPEL_DIVERSOS, PAPEL_LINK_MAX, cat.papel_canonico)
    papel_value_keys = {papel_key(p) for p in todos_papeis}
    papel_obs = _obs_lines(
        entrada.get("PapelDescricao", atual.get("PapelDescricao")), labels, papel_value_keys, key=papel_key
    )
    papel_lines: List[str] = []
    if papel_link == PAPEL_DIVERSOS:
        com_papel = [(c, ps) for c, ps in papeis_por_comp if ps]
        atual_map = _labeled_map(
            atual.get("PapelDescricao"), labels,
            lambda ln: (ln.raw, {papel_key(v) for v in split_component_values(ln.value)}),
        )
        for comp, ps in com_papel:
            reuse = None
            for raw, keys in atual_map.get(norm_key(componente_label(comp)), []):
                if keys == {papel_key(p) for p in ps}:
                    reuse = raw
                    break
            if reuse is not None:
                papel_lines.append(reuse)
            elif _is_generico(comp) or (len(com_papel) == 1 and not nomeados):
                papel_lines.append(COMPONENTE_VALORES_SEP.join(ps))
            else:
                papel_lines.append(f"{componente_label(comp)}: {COMPONENTE_VALORES_SEP.join(ps)}")
        if papel_link is not None and len(todos_papeis) == 1 and not papel_lines:
            papel_lines.append(todos_papeis[0])
    if papel_link is None:
        out["PapelLink"] = None
        out["PapelDescricao"] = None
    else:
        out["PapelLink"] = papel_link
        out["PapelDescricao"] = CRLF.join(_unique(papel_lines + papel_obs, key=lambda s: s.strip())) or ""

    # ---------------- Cores ----------------
    cores_por_comp = [(c, _comp_cores(c, cat)) for c in comps]
    todas_cores = _unique((cor for _, cs in cores_por_comp for _, cor, _ in cs))
    cores_link = _single_link(todas_cores, CORES_DIVERSAS, CORES_MAX, cat.cor_canonica)
    textos_por_comp = [(c, _unique(t for t, _, _ in cs)) for c, cs in cores_por_comp]
    impressoes = {
        norm_key(lote.get("impressao"))
        for c in comps
        for lote in (c.get("lotes") or [])
        if parse_impressao(lote.get("impressao"))
    }
    cores_value_keys = {norm_key(t) for _, ts in textos_por_comp for t in ts} | {
        norm_key(c) for c in todas_cores
    }
    cores_obs = _obs_lines(
        entrada.get("CoresDescricao", atual.get("CoresDescricao")), labels, cores_value_keys
    )
    cores_lines: List[str] = []
    precisa_linhas = cores_link == CORES_DIVERSAS or (
        len(nomeados) > 1 and _cores_diferem_por_componente(textos_por_comp)
    )
    if cores_link is not None and precisa_linhas:
        com_cor = [(c, ts) for c, ts in textos_por_comp if ts]

        def _cores_sig(text: str) -> Tuple[str, str]:
            p = parse_cores_value(text, cat)
            return (norm_key(p["cores_link"] or p["cores_desc"]), p["impressao"])

        atual_map = _labeled_map(
            atual.get("CoresDescricao"), labels,
            lambda ln: (ln.raw, [_cores_sig(v) for v in split_component_values(ln.value)]),
        )
        for comp, ts in com_cor:
            reuse = None
            sig_new = [_cores_sig(t) for t in ts]
            for raw, sig_old in atual_map.get(norm_key(componente_label(comp)), []):
                if len(sig_old) == len(sig_new) and all(
                    o[0] == n[0] and (not o[1] or o[1] == n[1]) for o, n in zip(sig_old, sig_new)
                ):
                    reuse = raw
                    break
            if reuse is not None:
                cores_lines.append(reuse)
            elif _is_generico(comp) or not nomeados:
                cores_lines.append(COMPONENTE_VALORES_SEP.join(ts))
            else:
                cores_lines.append(f"{componente_label(comp)}: {COMPONENTE_VALORES_SEP.join(ts)}")
    if cores_link is None:
        out["Cores"] = None
        out["CoresDescricao"] = None
    else:
        out["Cores"] = cores_link
        out["CoresDescricao"] = CRLF.join(_unique(cores_lines + cores_obs, key=lambda s: s.strip())) or ""

    # ---------------- Estabilidade: conteúdo igual ao gravado → mantém o texto do Access ----
    if atual and (atual.get("PapelLink") or atual.get("PapelDescricao") or atual.get("Cores") or atual.get("CoresDescricao")):
        parsed_atual = techspec_from_legacy(atual, catalogs=cat, known_labels=labels).techspec
        if out["PapelLink"] is not None and _papel_sig(parsed_atual, cat) == _papel_sig(spec, cat) and _same_obs(
            entrada.get("PapelDescricao"), atual.get("PapelDescricao"), labels
        ):
            out["PapelLink"] = str(atual.get("PapelLink") or "").strip() or out["PapelLink"]
            out["PapelDescricao"] = normalize_crlf(atual.get("PapelDescricao"))
        if out["Cores"] is not None and _cores_sig_match(parsed_atual, spec, cat) and _same_obs(
            entrada.get("CoresDescricao"), atual.get("CoresDescricao"), labels
        ):
            out["Cores"] = str(atual.get("Cores") or "").strip() or out["Cores"]
            out["CoresDescricao"] = normalize_crlf(atual.get("CoresDescricao"))

    # ---------------- Acabamentos ----------------
    gerados = _desc_acabamento_lines(spec)
    gerados_keys = _acabamento_item_keys(gerados, labels)
    entrada_acab = entrada.get("DescAcabamento")
    extras: List[str] = []
    for line in split_memo_lines(entrada_acab):
        if not line.strip():
            continue
        label, key = acabamento_line_key(line, labels)
        if not key or key in gerados_keys:
            continue
        extras.append(line.strip())
    desc = CRLF.join(_unique(gerados + extras, key=lambda ln: norm_key(ln.lstrip("-•* "))))
    atual_acab = atual.get("DescAcabamento")
    if atual_acab is not None and _acabamento_keys(atual_acab, labels) == _acabamento_keys(desc, labels):
        desc = normalize_crlf(atual_acab)
    elif atual_acab is not None and _acabamento_item_keys(atual_acab, labels) == _acabamento_item_keys(desc, labels) and len(nomeados) <= 1:
        desc = normalize_crlf(atual_acab)
    out["DescAcabamento"] = desc

    # ---------------- Frente e verso ----------------
    fv: Optional[bool] = None
    for comp in comps:
        for lote in comp.get("lotes") or []:
            imp = parse_impressao(lote.get("impressao"))
            if imp:
                fv = bool(fv) or imp[1] > 0
            elif lote.get("frente_verso") is not None:
                fv = bool(fv) or bool(lote.get("frente_verso"))
    out["FrenteVerso"] = fv
    return out


def legacy_preview_text(campos: Dict[str, Any]) -> Dict[str, str]:
    """Versão para exibir na tela ("Como o Access verá")."""
    return {k: ("" if v is None else ("Sim" if v is True else "Não" if v is False else str(v))) for k, v in campos.items()}


def fit_legacy_link(value: Any, *, max_len: int, diversos: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Guarda de tamanho para PapelLink/Cores: valor que não cabe vira "Diversos"/"Diversas"
    e o texto original vai para a descrição. Retorna (valor_campo, texto_para_descricao).
    """
    if value is None:
        return None, None
    text = str(value).strip()
    if len(text) <= max_len:
        return text, None
    return diversos, text


def normalize_line_endings(value: Any) -> Any:
    """Só troca LF/CR soltos por CRLF (o Access não exibe LF sozinho). Não mexe no conteúdo."""
    if not isinstance(value, str) or (LF not in value and CR not in value):
        return value
    return value.replace(CRLF, LF).replace(CR, LF).replace(LF, CRLF)


def legacy_detalhes_updates(
    techspec: Any,
    *,
    entrada: Dict[str, Any],
    atual: Optional[Dict[str, Any]],
    enabled: bool,
    catalogs: Optional[LegacyCatalogs] = None,
) -> Dict[str, Any]:
    """
    Valores a aplicar no payload de gravação de tabDetalhesServico.

    - Sempre: memos com CRLF.
    - Com ``enabled`` e componentes no TechSpec: campos técnicos gerados no padrão do Access.
    Falha no formatador nunca impede a gravação (mantém o que veio da tela).
    """
    updates: Dict[str, Any] = {}
    if enabled and techspec_has_componentes(techspec):
        try:
            legacy = build_legacy_detalhes(
                techspec, entrada=entrada, atual=atual or None, catalogs=catalogs
            )
            updates.update({k: v for k, v in legacy.items() if v is not None})
        except Exception:  # pragma: no cover - proteção
            import logging

            logging.getLogger(__name__).exception("Falha ao gerar campos legados; mantendo payload")
            updates = {}
    for field in MEMO_FIELDS:
        value = updates.get(field, entrada.get(field))
        fixed = normalize_line_endings(value)
        if fixed is not value and fixed != value:
            updates[field] = fixed
    return updates
