"""
Campos de texto/redes/logo do partido extras na prévia PDF (só operador).

Gravados em ``dados.__campos_extras``: posicionados relativos a um campo
âncora (acima/abaixo/esquerda/direita), com offsets absolutos, alinhamento
de conteúdo, tamanho e negrito opcionais.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

logger = logging.getLogger(__name__)

CAMPOS_EXTRAS_DADOS_KEY = "__campos_extras"
DIRECOES = frozenset({"acima", "abaixo", "esquerda", "direita"})
TIPOS = frozenset({"texto", "rede", "partido"})
# Logo do partido: altura em pt (padrão ≈ 10 mm) — no máximo uma por prova.
LOGO_ALTURA_MIN = 4.0
LOGO_ALTURA_MAX = 340.0
LOGO_ALTURA_PADRAO = 28.35
LOGO_ID_RE = re.compile(r"^[a-zA-Z0-9]{1,32}$")
ALIGN_H = frozenset({"esquerda", "centro", "direita"})
ALIGN_V = frozenset({"topo", "meio", "base"})
EXTRAS_MAX = 40
REDES_POR_EXTRA_MAX = 8
TEXTO_MAX = 2000
GAP_PT = 5.0
TAMANHO_MIN = 4.0
TAMANHO_MAX = 72.0
ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
ANCORA_RE = re.compile(r"^(\d+):(\d+):(.+)$")


class CamposExtrasError(ValueError):
    """JSON / formato inválido de ``__campos_extras``."""


def _float_or_none(raw: Any) -> Optional[float]:
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _normalizar_negrito(raw: Any, texto_len: int) -> list[list[int]]:
    if not isinstance(raw, list):
        return []
    out: list[list[int]] = []
    for item in raw:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            a = max(0, min(texto_len, int(item[0])))
            b = max(0, min(texto_len, int(item[1])))
        except (TypeError, ValueError):
            continue
        if b > a:
            out.append([a, b])
    return out


def _normalizar_redes_lista(
    raw: Any,
    *,
    fallback_chave: str = "",
    fallback_valor: str = "",
) -> list[dict[str, str]]:
    """Lista ``[{chave, valor}]``; cai no par legado se ``raw`` estiver vazio."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, dict):
                continue
            chave = str(item.get("chave") or "").strip().lower()
            valor = str(item.get("valor") or "").strip()
            if not chave or len(chave) > 64 or chave in seen:
                continue
            if len(valor) > 200:
                raise CamposExtrasError("Handle da rede extra longo demais.")
            seen.add(chave)
            out.append({"chave": chave, "valor": valor})
            if len(out) >= REDES_POR_EXTRA_MAX:
                break
    if not out:
        chave = str(fallback_chave or "").strip().lower()
        valor = str(fallback_valor or "").strip()
        if chave and len(chave) <= 64:
            if len(valor) > 200:
                raise CamposExtrasError("Handle da rede extra longo demais.")
            out.append({"chave": chave, "valor": valor})
    return out


def normalizar_campos_extras(raw: Any) -> list[dict[str, Any]]:
    """Valida e normaliza a lista de extras (ou [])."""
    if raw in (None, ""):
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise CamposExtrasError("Campos extras: JSON inválido.") from exc
    if not isinstance(raw, list):
        raise CamposExtrasError("Campos extras devem ser uma lista.")
    if len(raw) > EXTRAS_MAX:
        raise CamposExtrasError("Campos extras demais.")
    out: list[dict[str, Any]] = []
    ids: set[str] = set()
    partidos = 0
    for item in raw:
        if not isinstance(item, dict):
            raise CamposExtrasError("Item de campo extra inválido.")
        eid = str(item.get("id") or "").strip()
        if not ID_RE.match(eid) or eid in ids:
            raise CamposExtrasError("Id de campo extra inválido ou duplicado.")
        ids.add(eid)
        tipo = str(item.get("tipo") or "").strip().lower()
        if tipo not in TIPOS:
            raise CamposExtrasError("Tipo de campo extra inválido.")
        direcao = str(item.get("direcao") or "").strip().lower()
        if direcao not in DIRECOES:
            raise CamposExtrasError("Direção de campo extra inválida.")
        ancora = str(item.get("ancora_chave") or "").strip()
        if not ANCORA_RE.match(ancora) and not ancora.startswith("extra:"):
            raise CamposExtrasError("Âncora de campo extra inválida.")
        align_h = str(item.get("align_h") or "esquerda").strip().lower()
        align_v = str(item.get("align_v") or "topo").strip().lower()
        if align_h not in ALIGN_H:
            raise CamposExtrasError("Alinhamento horizontal inválido.")
        if align_v not in ALIGN_V:
            raise CamposExtrasError("Alinhamento vertical inválido.")
        x_pt = _float_or_none(item.get("x_pt"))
        y_pt = _float_or_none(item.get("y_pt"))
        try:
            offset_x = float(item.get("offset_x_pt") or 0)
            offset_y = float(item.get("offset_y_pt") or 0)
        except (TypeError, ValueError) as exc:
            raise CamposExtrasError("Offset de campo extra inválido.") from exc
        tamanho = _float_or_none(item.get("tamanho_pt"))
        if tamanho is not None and not (TAMANHO_MIN <= tamanho <= TAMANHO_MAX):
            raise CamposExtrasError("Tamanho de fonte do campo extra inválido.")
        icone_pt = _float_or_none(item.get("icone_pt"))
        if icone_pt is not None and not (TAMANHO_MIN <= icone_pt <= TAMANHO_MAX):
            raise CamposExtrasError("Tamanho da logo do campo extra inválido.")
        entry: dict[str, Any] = {
            "id": eid,
            "tipo": tipo,
            "ancora_chave": ancora,
            "direcao": direcao,
            "texto": "",
            "rede_chave": "",
            "rede_valor": "",
            "redes": [],
            "estilo": None,
            "icone_pt": None,
            "x_pt": x_pt,
            "y_pt": y_pt,
            "offset_x_pt": offset_x,
            "offset_y_pt": offset_y,
            "align_h": align_h,
            "align_v": align_v,
            "tamanho_pt": tamanho,
            "negrito": [],
        }
        if tipo == "partido":
            partidos += 1
            if partidos > 1:
                raise CamposExtrasError("A prova só pode ter uma logo de partido.")
            logo_id = str(item.get("logo_id") or "").strip()
            if logo_id and not LOGO_ID_RE.match(logo_id):
                raise CamposExtrasError("Logo do partido inválida.")
            altura = _float_or_none(item.get("logo_altura_pt"))
            if altura is not None and not (LOGO_ALTURA_MIN <= altura <= LOGO_ALTURA_MAX):
                raise CamposExtrasError("Tamanho da logo do partido inválido.")
            entry["logo_id"] = logo_id or None
            entry["logo_altura_pt"] = altura
        elif tipo == "texto":
            texto = str(item.get("texto") or "")
            if len(texto) > TEXTO_MAX:
                raise CamposExtrasError("Texto de campo extra longo demais.")
            entry["texto"] = texto
            entry["negrito"] = _normalizar_negrito(item.get("negrito"), len(texto))
        else:
            from services import papelaria_redes_service as redes_svc

            redes = _normalizar_redes_lista(
                item.get("redes"),
                fallback_chave=str(item.get("rede_chave") or ""),
                fallback_valor=str(item.get("rede_valor") or ""),
            )
            if not redes:
                raise CamposExtrasError("Rede do campo extra inválida.")
            estilo_raw = str(item.get("estilo") or "").strip().lower()
            estilo = estilo_raw if estilo_raw in redes_svc.ESTILOS_IDS else None
            entry["redes"] = redes
            entry["rede_chave"] = redes[0]["chave"]
            entry["rede_valor"] = redes[0]["valor"]
            entry["estilo"] = estilo
            entry["icone_pt"] = icone_pt
        out.append(entry)
    return out


def campos_extras_dos_dados(dados: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        return normalizar_campos_extras((dados or {}).get(CAMPOS_EXTRAS_DADOS_KEY))
    except CamposExtrasError:
        return []


def _area_abs(regiao: dict[str, Any], page_rect: Any) -> Any:
    import fitz

    area = regiao.get("area") or [0, 0, 0, 0]
    if len(area) != 4:
        return fitz.Rect(0, 0, 0, 0)
    x0, y0, x1, y1 = (float(v) for v in area)
    return fitz.Rect(
        x0 * page_rect.width,
        y0 * page_rect.height,
        x1 * page_rect.width,
        y1 * page_rect.height,
    )


def _ponto_ancora(box: Any, align_h: str, align_v: str) -> tuple[float, float]:
    """Ponto fixo da caixa conforme o alinhamento 3×3 (canto/centro)."""
    if align_h == "direita":
        x = float(box.x1)
    elif align_h == "centro":
        x = (float(box.x0) + float(box.x1)) / 2.0
    else:
        x = float(box.x0)
    if align_v == "base":
        y = float(box.y1)
    elif align_v == "meio":
        y = (float(box.y0) + float(box.y1)) / 2.0
    else:
        y = float(box.y0)
    return x, y


def _box_from_ancora(
    ax: float,
    ay: float,
    w: float,
    h: float,
    align_h: str,
    align_v: str,
    largura: float,
    altura: float,
) -> Any:
    """Monta a caixa a partir do ponto âncora (cresce para o lado oposto ao align)."""
    import fitz

    w = max(2.0, float(w))
    h = max(2.0, float(h))
    if align_h == "direita":
        x0, x1 = ax - w, ax
    elif align_h == "centro":
        x0, x1 = ax - w / 2.0, ax + w / 2.0
    else:
        x0, x1 = ax, ax + w
    if align_v == "base":
        y0, y1 = ay - h, ay
    elif align_v == "meio":
        y0, y1 = ay - h / 2.0, ay + h / 2.0
    else:
        y0, y1 = ay, ay + h
    page = fitz.Rect(0, 0, largura, altura)
    box = fitz.Rect(x0, y0, x1, y1) & page
    if box.is_empty or box.width < 2 or box.height < 2:
        box = fitz.Rect(
            max(0.0, min(x0, largura - w)),
            max(0.0, min(y0, altura - h)),
            max(0.0, min(x0, largura - w)) + w,
            max(0.0, min(y0, altura - h)) + h,
        ) & page
    return box


def _bbox_relativo(
    ancora: Any,
    direcao: str,
    largura: float,
    altura: float,
    *,
    linha_h: float,
    largura_conteudo: float,
    align_h: str,
    align_v: str = "topo",
) -> Any:
    """
    Caixa do extra relativa à âncora.

    Calcula a caixa “natural” colada na direção pedida e depois a reconstrói
    a partir do ponto âncora do align 3×3 — assim, ao mudar o tamanho, o canto
    escolhido permanece fixo em relação à âncora.
    """
    gap = GAP_PT
    h = max(8.0, float(linha_h))
    w = max(8.0, float(largura_conteudo), float(ancora.width) * 0.35)

    # Caixa base (topo-esquerda), só para obter o ponto âncora desejado.
    if direcao == "acima":
        x0 = float(ancora.x0)
        if align_h == "direita":
            x0 = float(ancora.x1) - w
        elif align_h == "centro":
            x0 = (float(ancora.x0) + float(ancora.x1)) / 2.0 - w / 2.0
        y1 = float(ancora.y0) - gap
        y0 = y1 - h
    elif direcao == "abaixo":
        x0 = float(ancora.x0)
        if align_h == "direita":
            x0 = float(ancora.x1) - w
        elif align_h == "centro":
            x0 = (float(ancora.x0) + float(ancora.x1)) / 2.0 - w / 2.0
        y0 = float(ancora.y1) + gap
        y1 = y0 + h
    elif direcao == "esquerda":
        x1 = float(ancora.x0) - gap
        x0 = x1 - w
        y0 = float(ancora.y0)
        if align_v == "base":
            y0 = float(ancora.y1) - h
        elif align_v == "meio":
            y0 = (float(ancora.y0) + float(ancora.y1)) / 2.0 - h / 2.0
        y1 = y0 + h
    else:
        x0 = float(ancora.x1) + gap
        y0 = float(ancora.y0)
        if align_v == "base":
            y0 = float(ancora.y1) - h
        elif align_v == "meio":
            y0 = (float(ancora.y0) + float(ancora.y1)) / 2.0 - h / 2.0
        y1 = y0 + h

    import fitz

    base = fitz.Rect(x0, y0, x0 + w, y1)
    ax, ay = _ponto_ancora(base, align_h, align_v)
    return _box_from_ancora(ax, ay, w, h, align_h, align_v, largura, altura)


def _aplicar_offsets(
    box: Any,
    extra: dict[str, Any],
    largura: float,
    altura: float,
    *,
    align_h: str,
    align_v: str,
) -> Any:
    """
    ``x_pt``/``y_pt`` são o ponto âncora do align 3×3 (não o canto superior-esquerdo).
    Assim, ao mudar o tamanho, a caixa cresce para o lado oposto ao alinhamento.
    """
    import fitz

    if extra.get("x_pt") is not None and extra.get("y_pt") is not None:
        return _box_from_ancora(
            float(extra["x_pt"]),
            float(extra["y_pt"]),
            box.width,
            box.height,
            align_h,
            align_v,
            largura,
            altura,
        )
    dx = float(extra.get("offset_x_pt") or 0)
    dy = float(extra.get("offset_y_pt") or 0)
    if dx == 0 and dy == 0:
        return box
    moved = fitz.Rect(box.x0 + dx, box.y0 + dy, box.x1 + dx, box.y1 + dy)
    return moved & fitz.Rect(0, 0, largura, altura)


def _estilo_proximo(doc: Any, page: Any, area: Any) -> Optional[dict[str, Any]]:
    """Fonte/tamanho/cor de um span próximo à área âncora."""
    from services import papelaria_prova_pdf_service as pdf_svc

    import fitz

    fontes_pg = {
        pdf_svc._nome_sem_subconjunto(f[3]): (f[0], f[4]) for f in page.get_fonts(full=True)
    }
    originais = pdf_svc.cores_originais_por_texto(doc, page)
    cores = pdf_svc._cores_por_trecho(page)
    melhor = None
    melhor_dist = 1e18
    centro = fitz.Point((area.x0 + area.x1) / 2, (area.y0 + area.y1) / 2)
    for b in page.get_text("rawdict")["blocks"]:
        for l in b.get("lines", []):
            for g in pdf_svc.agrupar_spans_da_linha(l["spans"]):
                texto = pdf_svc._texto_do_grupo(g)
                if not texto.strip():
                    continue
                base = pdf_svc._span_base(g)
                bb = fitz.Rect(base["bbox"])
                dist = abs(bb.x0 - centro.x) + abs(bb.y0 - centro.y)
                if dist >= melhor_dist:
                    continue
                achada = pdf_svc._fonte_do_span(fontes_pg, base["font"])
                if not achada:
                    continue
                fonte = pdf_svc.ler_fonte_embutida(doc, achada[0])
                if fonte is None:
                    continue
                melhor_dist = dist
                melhor = {
                    "fonte": fonte,
                    "xref": achada[0],
                    "recurso": achada[1],
                    "tamanho": float(base["size"]),
                    "cor": originais.get(texto.strip())
                    or originais.get(pdf_svc._texto_span(base).strip())
                    or pdf_svc._cor_do_span(cores, base["bbox"]),
                    "bbox": bb,
                    "fontes_pg": fontes_pg,
                }
    return melhor


def _append_ops(doc: Any, page: Any, ops: list[str]) -> None:
    page.wrap_contents()
    novo = doc.get_new_xref()
    doc.update_object(novo, "<<>>")
    doc.update_stream(novo, ("\n".join(ops) + "\n").encode("latin-1"))
    conteudos = page.get_contents() + [novo]
    doc.xref_set_key(
        page.xref, "Contents", "[" + " ".join(f"{c} 0 R" for c in conteudos) + "]"
    )


def _pos_conteudo(
    box: Any,
    tw: float,
    th: float,
    align_h: str,
    align_v: str,
) -> tuple[float, float]:
    """Canto superior-esquerdo do conteúdo dentro da caixa."""
    if align_h == "direita":
        x = box.x1 - tw
    elif align_h == "centro":
        x = (box.x0 + box.x1) / 2.0 - tw / 2.0
    else:
        x = box.x0
    if align_v == "base":
        y = box.y1 - th
    elif align_v == "meio":
        y = (box.y0 + box.y1) / 2.0 - th / 2.0
    else:
        y = box.y0
    return x, y


def aplicar_campos_extras(
    pdf_bytes: bytes,
    extras: list[dict[str, Any]],
    regioes: list[dict[str, Any]],
    *,
    modelo_id: int,
    estilo_redes: Optional[str] = None,
    avisos: Optional[list[str]] = None,
    partido: Optional[str] = None,
) -> bytes:
    """
    Desenha extras sobre o PDF já renderizado e acrescenta regiões clicáveis
    (``tipo`` = ``campo_extra`` | ``rede_extra`` | ``partido_extra``).

    ``partido`` é o valor do campo «partido» do solicitante: define de qual
    partido é a logo do extra ``partido``.
    """
    if not extras:
        return pdf_bytes

    import fitz

    from services import papelaria_prova_pdf_service as pdf_svc
    from services import papelaria_redes_service as redes_svc

    por_chave = {str(r.get("chave") or ""): r for r in regioes if r.get("chave")}
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    biblioteca: dict[str, Any] = {}
    try:
        for extra in extras:
            ancora = por_chave.get(extra["ancora_chave"])
            if not ancora:
                if avisos is not None:
                    avisos.append(
                        f"Campo extra «{extra['id']}»: âncora "
                        f"{extra['ancora_chave']} não encontrada — ignorado."
                    )
                continue
            pidx = int(ancora.get("pagina_saida", int(ancora.get("pagina", 1)) - 1))
            if not 0 <= pidx < doc.page_count:
                continue
            page = doc[pidx]
            page_rect = page.rect
            largura_pg, altura_pg = page_rect.width, page_rect.height
            ancora_box = _area_abs(ancora, page_rect)
            if ancora_box.is_empty:
                continue

            if extra["tipo"] == "partido":
                reg = _aplicar_logo_partido(
                    doc, page, extra, ancora_box, partido, pidx=pidx, modelo_id=modelo_id, avisos=avisos
                )
                if reg is not None:
                    regioes.append(reg)
                    por_chave[reg["chave"]] = reg
                continue

            estilo = _estilo_proximo(doc, page, ancora_box)
            fonte = estilo["fonte"] if estilo else None
            recurso = estilo["recurso"] if estilo else None
            xref = estilo["xref"] if estilo else None
            tam_base = float(estilo["tamanho"]) if estilo else 11.0
            cor = estilo["cor"] if estilo else pdf_svc.PRETO_K
            tam = float(extra["tamanho_pt"]) if extra.get("tamanho_pt") is not None else tam_base
            tam = max(TAMANHO_MIN, min(TAMANHO_MAX, tam))
            align_h = str(extra.get("align_h") or "esquerda")
            align_v = str(extra.get("align_v") or "topo")
            linha_h = tam * 1.2

            if fonte is not None and recurso is not None and xref is not None:
                pdf_svc.garantir_recurso_fonte(doc, page, recurso, xref)

            if extra["tipo"] == "texto":
                texto = str(extra.get("texto") or "")
                ranges = [
                    (int(a), int(b)) for a, b in (extra.get("negrito") or []) if b > a
                ]
                fonte_bold = None
                bold_recurso = None
                engrossar = False
                if texto and fonte is not None:
                    # A âncora pode ser negrito ou não: o extra usa a versão que cada trecho pede.
                    fontes_pg, cache_f = estilo["fontes_pg"], {xref: fonte}
                    base_negrito = pdf_svc._eh_fonte_negrito(fonte.nome)
                    outro_txt = pdf_svc._texto_dos_intervalos(texto, ranges, not base_negrito)
                    outra = (
                        pdf_svc._resolver_variante(
                            doc, page, fontes_pg, fonte, outro_txt, cache_f, biblioteca, negrito=not base_negrito
                        )
                        if outro_txt.strip()
                        else None
                    )
                    if outra is not None:
                        pdf_svc.garantir_recurso_fonte(doc, page, outra[1], outra[0])
                        if base_negrito:
                            fonte_bold, bold_recurso = fonte, recurso
                            fonte, recurso = outra[2], outra[1]
                        else:
                            fonte_bold, bold_recurso = outra[2], outra[1]
                    elif outro_txt.strip():
                        engrossar = not base_negrito
                        if avisos is not None:
                            avisos.append(
                                f"Campo extra «{extra['id']}»: falta a versão "
                                f"{'normal' if base_negrito else 'negrito'} da fonte {fonte.nome}"
                                + ("." if base_negrito else " — negrito simulado.")
                            )
                        if base_negrito:
                            ranges = [(0, len(texto))]
                usado = (
                    pdf_svc._texto_dos_intervalos(texto, ranges, False) if fonte_bold is not None else texto
                )
                if texto and fonte is not None and fonte.faltando(usado):
                    if avisos is not None:
                        avisos.append(
                            f"Campo extra «{extra['id']}»: fonte sem "
                            f"{' '.join(fonte.faltando(usado))} — texto omitido."
                        )
                    texto = ""
                tw = 40.0
                if texto and fonte is not None:
                    segs = pdf_svc._segmentos_com_negrito(texto, ranges)
                    tw = pdf_svc._largura_segmentos(segs, fonte, fonte_bold, tam, 0.0)
                    tw = max(tw, 8.0)
                box = _bbox_relativo(
                    ancora_box,
                    extra["direcao"],
                    largura_pg,
                    altura_pg,
                    linha_h=linha_h,
                    largura_conteudo=tw,
                    align_h=align_h,
                    align_v=align_v,
                )
                box = _aplicar_offsets(
                    box, extra, largura_pg, altura_pg, align_h=align_h, align_v=align_v
                )
                th = tam * 1.05
                cx, cy = _pos_conteudo(box, tw if texto else box.width, th, align_h, align_v)
                if texto and fonte is not None and recurso is not None:
                    base_y = cy + tam * 0.85
                    cursor = cx
                    ops = ["q"]
                    for trecho, eh_n in pdf_svc._segmentos_com_negrito(texto, ranges):
                        if not trecho:
                            continue
                        if eh_n and fonte_bold is not None and bold_recurso:
                            f_use, rec_use = fonte_bold, bold_recurso
                        else:
                            f_use, rec_use = fonte, recurso
                        ops.append(
                            pdf_svc._op_texto(
                                cor, rec_use, tam, 0.0, cursor, altura_pg - base_y, f_use.codificar(trecho),
                                engrossar=eh_n and engrossar,
                            )
                        )
                        cursor += f_use.largura(trecho, tam, 0.0)
                    ops.append("Q")
                    _append_ops(doc, page, ops)
                    texto_box = fitz.Rect(cx, cy, cx + tw, cy + th)
                else:
                    texto_box = box if not box.is_empty else fitz.Rect(
                        ancora_box.x0,
                        ancora_box.y1 + GAP_PT,
                        ancora_box.x0 + 60,
                        ancora_box.y1 + GAP_PT + linha_h,
                    )
                reg = {
                    "pagina": pidx + 1,
                    "pagina_saida": pidx,
                    "modelo_id": int(modelo_id),
                    "marcador": f"__extra:{extra['id']}",
                    "chave": f"extra:{extra['id']}",
                    "texto": texto,
                    "negrito": [[a, b] for a, b in ranges],
                    "template": "",
                    "valores": {},
                    "editado": True,
                    "tipo": "campo_extra",
                    "extra_id": extra["id"],
                    "tamanho_pt": tam,
                    "fonte": getattr(fonte, "nome", None) if fonte is not None else None,
                    "align_h": align_h,
                    "align_v": align_v,
                    "page_w": largura_pg,
                    "page_h": altura_pg,
                    "area": pdf_svc._area_relativa(
                        texto_box & page_rect, largura_pg, altura_pg
                    ),
                    "bloquear_edicao": False,
                }
                regioes.append(reg)
                por_chave[reg["chave"]] = reg
                continue

            # Rede (uma ou várias empilhadas verticalmente).
            catalogo = redes_svc.por_chave()
            itens_rede = list(extra.get("redes") or [])
            if not itens_rede:
                itens_rede = [
                    {
                        "chave": str(extra.get("rede_chave") or ""),
                        "valor": str(extra.get("rede_valor") or ""),
                    }
                ]
            linhas_ok: list[dict[str, Any]] = []
            for item_r in itens_rede:
                chave_r = str(item_r.get("chave") or "").strip().lower()
                valor_r = str(item_r.get("valor") or "").strip()
                rede = catalogo.get(chave_r)
                if not rede or not rede.get("ativo"):
                    if avisos is not None:
                        avisos.append(
                            f"Campo extra «{extra['id']}»: rede «{chave_r}» indisponível."
                        )
                    continue
                linhas_ok.append({"rede": rede, "chave": chave_r, "valor": valor_r})
            if not linhas_ok:
                continue

            icone = (
                float(extra["icone_pt"])
                if extra.get("icone_pt") is not None
                else tam * 1.15
            )
            icone = max(TAMANHO_MIN, min(TAMANHO_MAX, icone))
            gap_i = max(2.0, tam * 0.25)
            gap_linha = max(2.0, tam * 0.35)
            estilo_pedido = str(extra.get("estilo") or "").strip().lower()
            estilo_logo = (
                estilo_pedido
                if estilo_pedido in redes_svc.ESTILOS_IDS
                else (estilo_redes if estilo_redes in redes_svc.ESTILOS_IDS else None)
            )

            medidas: list[dict[str, Any]] = []
            tw_max = 24.0
            for lin in linhas_ok:
                valor = lin["valor"]
                tw_txt = (
                    fonte.largura(valor, tam, 0.0)
                    if valor and fonte is not None and not fonte.faltando(valor)
                    else 0.0
                )
                tw_lin = icone + (gap_i + tw_txt if tw_txt else 0.0)
                tw_max = max(tw_max, tw_lin)
                medidas.append({"valor": valor, "tw_txt": tw_txt, "tw": tw_lin, "rede": lin["rede"], "chave": lin["chave"]})

            n = len(medidas)
            th_linha = max(icone, tam * 1.05)
            th_grupo = n * th_linha + max(0, n - 1) * gap_linha
            box = _bbox_relativo(
                ancora_box,
                extra["direcao"],
                largura_pg,
                altura_pg,
                linha_h=th_grupo,
                largura_conteudo=tw_max,
                align_h=align_h,
                align_v=align_v,
            )
            box = _aplicar_offsets(
                box, extra, largura_pg, altura_pg, align_h=align_h, align_v=align_v
            )
            cx, cy = _pos_conteudo(box, tw_max, th_grupo, align_h, align_v)
            if estilo is None and avisos is not None:
                avisos.append(
                    f"Campo extra «{extra['id']}»: tipografia da âncora "
                    "indisponível — só o logo foi aplicado."
                )

            area_union: Optional[Any] = None
            textos_reg: list[str] = []
            for i_lin, m in enumerate(medidas):
                y0 = cy + i_lin * (th_linha + gap_linha)
                centro = y0 + th_linha / 2
                caixa_logo = fitz.Rect(
                    cx, centro - icone / 2, cx + icone, centro + icone / 2
                )
                logo = redes_svc.caminho_logo(
                    m["rede"], estilo_logo, permitir_outro=True
                )
                if logo is not None:
                    try:
                        if logo.suffix.lower() == ".png":
                            page.insert_image(
                                caixa_logo, filename=str(logo), keep_proportion=True
                            )
                        else:
                            with fitz.open(str(logo)) as ld:
                                page.show_pdf_page(
                                    caixa_logo, ld, 0, keep_proportion=True
                                )
                    except Exception as exc:
                        logger.warning(
                            "Logo extra %s falhou: %s", m["chave"], exc
                        )
                elif avisos is not None:
                    avisos.append(
                        f"Campo extra «{extra['id']}»: logo de «{m['chave']}» indisponível."
                    )
                valor = m["valor"]
                textos_reg.append(valor)
                tx = caixa_logo.x1 + gap_i
                base_y = centro + tam * 0.15
                lin_box = fitz.Rect(caixa_logo)
                if (
                    valor
                    and fonte is not None
                    and recurso is not None
                    and not fonte.faltando(valor)
                ):
                    _append_ops(
                        doc,
                        page,
                        [
                            "q",
                            (
                                f"BT {cor} /{recurso} {tam:.4f} Tf 0 Tc "
                                f"1 0 0 1 {tx:.4f} {altura_pg - base_y:.4f} Tm "
                                f"<{fonte.codificar(valor)}> Tj ET"
                            ),
                            "Q",
                        ],
                    )
                    lin_box = fitz.Rect(
                        caixa_logo.x0,
                        min(caixa_logo.y0, base_y - tam * 0.85),
                        tx + max(m["tw_txt"], 1.0),
                        max(caixa_logo.y1, base_y + tam * 0.2),
                    )
                area_union = lin_box if area_union is None else (area_union | lin_box)

            texto_box = area_union if area_union is not None else box
            reg = {
                "pagina": pidx + 1,
                "pagina_saida": pidx,
                "modelo_id": int(modelo_id),
                "marcador": f"__extra_rede:{extra['id']}",
                "chave": f"extra:{extra['id']}",
                "texto": "\n".join(textos_reg),
                "negrito": [],
                "template": "",
                "valores": {},
                "editado": True,
                "tipo": "rede_extra",
                "extra_id": extra["id"],
                "rede_chave": medidas[0]["chave"],
                "redes": [
                    {"chave": m["chave"], "valor": m["valor"]} for m in medidas
                ],
                "tamanho_pt": tam,
                "icone_pt": icone,
                "estilo": estilo_logo,
                "fonte": getattr(fonte, "nome", None) if fonte is not None else None,
                "align_h": align_h,
                "align_v": align_v,
                "page_w": largura_pg,
                "page_h": altura_pg,
                "area": pdf_svc._area_relativa(
                    texto_box & page_rect, largura_pg, altura_pg
                ),
                "bloquear_edicao": False,
            }
            regioes.append(reg)
            por_chave[reg["chave"]] = reg
        return doc.tobytes(garbage=3, deflate=True)
    finally:
        doc.close()


def _aplicar_logo_partido(
    doc: Any,
    page: Any,
    extra: dict[str, Any],
    ancora_box: Any,
    partido_valor: Optional[str],
    *,
    pidx: int,
    modelo_id: int,
    avisos: Optional[list[str]],
) -> Optional[dict[str, Any]]:
    """Desenha a logo do partido do solicitante e devolve a região clicável."""
    import fitz

    from services import papelaria_partidos_service as partidos_svc
    from services import papelaria_prova_pdf_service as pdf_svc

    valor = str(partido_valor or "").strip()
    if not valor:
        if avisos is not None:
            avisos.append("Logo do partido: informe o partido do solicitante.")
        return None
    partido = partidos_svc.resolver(valor)
    if partido is None:
        if avisos is not None:
            avisos.append(f"Logo do partido: «{valor}» não está cadastrado em Configurações › Redes sociais.")
        return None
    logo = partidos_svc.logo_escolhida(partido, extra.get("logo_id"))
    caminho = partidos_svc.caminho_arquivo(partido["chave"], logo["arquivo"]) if logo else None
    if logo is None or caminho is None:
        if avisos is not None:
            avisos.append(f"Logo do partido: {partido['sigla']} está sem logo cadastrada.")
        return None
    if extra.get("logo_id") and extra["logo_id"] != logo["id"] and avisos is not None:
        avisos.append(
            f"Logo do partido: o modelo escolhido não é do {partido['sigla']} — usada a logo padrão."
        )

    page_rect = page.rect
    largura_pg, altura_pg = page_rect.width, page_rect.height
    altura = float(extra.get("logo_altura_pt") or LOGO_ALTURA_PADRAO)
    altura = max(LOGO_ALTURA_MIN, min(LOGO_ALTURA_MAX, altura))
    largura = altura * partidos_svc.proporcao(caminho)
    # Cabe na página (a 3 mm das bordas), mantendo a proporção.
    margem = float(getattr(pdf_svc, "MARGEM_MINIMA_PT", 8.5))
    fator = min(
        1.0,
        max(1.0, largura_pg - 2 * margem) / largura if largura else 1.0,
        max(1.0, altura_pg - 2 * margem) / altura if altura else 1.0,
    )
    largura, altura = largura * fator, altura * fator
    align_h = str(extra.get("align_h") or "esquerda")
    align_v = str(extra.get("align_v") or "topo")
    box = _bbox_relativo(
        ancora_box,
        extra["direcao"],
        largura_pg,
        altura_pg,
        linha_h=altura,
        largura_conteudo=largura,
        align_h=align_h,
        align_v=align_v,
    )
    box = _aplicar_offsets(box, extra, largura_pg, altura_pg, align_h=align_h, align_v=align_v)
    cx, cy = _pos_conteudo(box, largura, altura, align_h, align_v)
    caixa = fitz.Rect(cx, cy, cx + largura, cy + altura)
    try:
        if caminho.suffix.lower() == ".png":
            page.insert_image(caixa, filename=str(caminho), keep_proportion=True)
        else:
            with fitz.open(str(caminho)) as ld:
                page.show_pdf_page(caixa, ld, 0, keep_proportion=True)
    except Exception as exc:
        logger.warning("Logo do partido %s falhou: %s", partido["chave"], exc)
        if avisos is not None:
            avisos.append(f"Logo do partido: não foi possível desenhar a logo do {partido['sigla']}.")
        return None
    return {
        "pagina": pidx + 1,
        "pagina_saida": pidx,
        "modelo_id": int(modelo_id),
        "marcador": f"__extra_partido:{extra['id']}",
        "chave": f"extra:{extra['id']}",
        "texto": partido["sigla"],
        "negrito": [],
        "template": "",
        "valores": {},
        "editado": True,
        "tipo": "partido_extra",
        "extra_id": extra["id"],
        "partido_chave": partido["chave"],
        "logo_id": logo["id"],
        "logo_altura_pt": round(altura, 2),
        "align_h": align_h,
        "align_v": align_v,
        "page_w": largura_pg,
        "page_h": altura_pg,
        "area": pdf_svc._area_relativa(caixa & page_rect, largura_pg, altura_pg),
        "bloquear_edicao": False,
    }
