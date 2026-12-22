import { RotateCcw, Trash2 } from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { createPortal } from "react-dom";

import type { ProvaPdfRegiao } from "@/api/papelariaProvaPdf";
import {
  mmParaPt,
  ptParaMm,
  ajustarNegrito,
  intervaloDoNegrito,
  segmentosComNegrito,
  selecaoEstaEmNegrito,
  toggleNegritoRange,
  type CampoExtraAlignH,
  type CampoExtraAlignV,
  type CampoExtraRedeItem,
} from "@/features/papelaria/papelariaCamposExtras";
import { escalaEstilo } from "@/features/papelaria/papelariaCamposEstilo";
import type { PapelariaRedeEstilo } from "@/features/papelaria/types";
import { cn } from "@sagra/ui";

import { PapelariaEstiloToolbar } from "./PapelariaEstiloToolbar";
import {
  PapelariaPartidoLogoEditor,
  type PartidoPrevia,
} from "./PapelariaPartidoLogoEditor";
import {
  PapelariaRedeExtraEditor,
  type RedeExtraCatalogoItem,
} from "./PapelariaRedeExtraEditor";

const MARGEM = 8;
/** Largura mínima da caixa (px) — cabe a dica e os botões. */
const LARGURA_MINIMA = 288;
/** Folga da caixa em volta do campo: padding (2 × 8 px) + borda (2 × 1 px) + cursor. */
const FOLGA_CAIXA = 16 + 2 + 4;

/**
 * Aplica com Shift+Enter ou Ctrl+Enter (⌘+Enter no Mac); Enter sozinho
 * quebra a linha, como no texto do PDF.
 */
export function teclaAplica(e: {
  key: string;
  shiftKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
}): boolean {
  return e.key === "Enter" && (e.shiftKey || e.ctrlKey || e.metaKey);
}

/** Onde está o campo na tela (px da janela). */
export type AncoraEditor = { left: number; top: number; bottom: number };

export type ExtraEditorMeta = {
  tamanho_pt?: number | null;
  negrito?: Array<[number, number]>;
  align_h?: CampoExtraAlignH;
  align_v?: CampoExtraAlignV;
  x_pt?: number | null;
  y_pt?: number | null;
  redes?: CampoExtraRedeItem[];
  estilo?: PapelariaRedeEstilo | null;
  icone_pt?: number | null;
  /** Logo do partido (extra `partido`): modelo escolhido e altura em pt. */
  logo_id?: string | null;
  logo_altura_pt?: number | null;
  /** Objeto gráfico da réplica: fator sobre o tamanho original. */
  escala?: number | null;
};

function isExtra(regiao: ProvaPdfRegiao): boolean {
  return (
    regiao.tipo === "campo_extra" ||
    regiao.tipo === "rede_extra" ||
    regiao.tipo === "partido_extra"
  );
}

function fonteCss(nome: string | null | undefined): string | undefined {
  const limpo = String(nome || "")
    .replace(/^[A-Z]{6}\+/, "")
    // Sem o estilo: um texto que nasce em negrito não pode parecer negrito depois de tirado.
    .replace(/[-, ]*(semi|demi|extra)?(bold|black|heavy)(?=(mt|italic|oblique)?$)/i, "")
    .trim();
  if (!limpo) return undefined;
  return `"${limpo.replace(/"/g, "")}", Arial, Helvetica, sans-serif`;
}

function alignCss(align: CampoExtraAlignH): "left" | "center" | "right" {
  if (align === "centro") return "center";
  if (align === "direita") return "right";
  return "left";
}

/**
 * Caixa para editar texto na prévia. Sempre oferece tamanho, negrito e alinhamento
 * 3×3 (extras e campos do modelo). Posição em mm só nos extras.
 */
export function PapelariaTextoEditor({
  regiao,
  ancora,
  onAplicar,
  onRestaurar,
  onCancelar,
  extraMeta,
  redesCatalogo,
  redesEstilos,
  partido,
}: {
  regiao: ProvaPdfRegiao;
  ancora: () => AncoraEditor | null;
  onAplicar: (texto: string, meta?: ExtraEditorMeta) => void;
  onRestaurar?: () => void;
  onCancelar: () => void;
  /** Estado atual do extra / estilo do campo do modelo. */
  extraMeta?: ExtraEditorMeta;
  redesCatalogo?: RedeExtraCatalogoItem[];
  redesEstilos?: Array<{ id: PapelariaRedeEstilo; rotulo: string }>;
  /** Partido do solicitante (logo do partido). */
  partido?: PartidoPrevia | null;
}) {
  const modoExtra = isExtra(regiao);
  const modoRedeExtra = regiao.tipo === "rede_extra";
  const modoPartido = regiao.tipo === "partido_extra";
  const modoObjeto = regiao.tipo === "objeto";
  const permiteNegrito =
    !modoObjeto && regiao.tipo !== "rede" && regiao.tipo !== "rede_extra" && !modoPartido;
  const [logoId, setLogoId] = useState<string | null>(
    extraMeta?.logo_id !== undefined ? extraMeta.logo_id : null,
  );
  const [logoAlturaPt, setLogoAlturaPt] = useState<number>(
    extraMeta?.logo_altura_pt ?? regiao.logo_altura_pt ?? 28.35,
  );
  const [escalaPct, setEscalaPct] = useState(() => Number(((regiao.escala ?? 1) * 100).toFixed(1)));
  const [texto, setTexto] = useState(regiao.texto);
  const [tamanhoPt, setTamanhoPt] = useState<number>(
    extraMeta?.tamanho_pt ?? regiao.tamanho_pt ?? 11,
  );
  const [negrito, setNegrito] = useState<Array<[number, number]>>(
    extraMeta?.negrito ?? regiao.negrito ?? [],
  );
  // Sem alinhamento definido (texto intacto da réplica): só vai na edição se o operador escolher.
  const [alignH, setAlignH] = useState<CampoExtraAlignH | undefined>(
    extraMeta?.align_h ?? regiao.align_h,
  );
  const [alignV, setAlignV] = useState<CampoExtraAlignV | undefined>(
    extraMeta?.align_v ?? regiao.align_v,
  );
  const [alignInicial] = useState({ h: alignH, v: alignV });
  const [xMm, setXMm] = useState(() =>
    modoObjeto
      ? Number(ptParaMm(regiao.area[0] * (regiao.page_w || 595)).toFixed(2))
      : extraMeta?.x_pt != null ? Number(ptParaMm(extraMeta.x_pt).toFixed(2)) : 0,
  );
  const [yMm, setYMm] = useState(() =>
    modoObjeto
      ? Number(ptParaMm(regiao.area[1] * (regiao.page_h || 842)).toFixed(2))
      : extraMeta?.y_pt != null ? Number(ptParaMm(extraMeta.y_pt).toFixed(2)) : 0,
  );
  const [temPosicao, setTemPosicao] = useState(
    extraMeta?.x_pt != null && extraMeta?.y_pt != null,
  );
  const [sel, setSel] = useState({ start: 0, end: 0 });
  const [redesExtra, setRedesExtra] = useState<CampoExtraRedeItem[]>(() => {
    if (extraMeta?.redes?.length) return extraMeta.redes;
    if (regiao.redes?.length) return regiao.redes.map((r) => ({ chave: r.chave, valor: r.valor }));
    if (regiao.rede_chave) return [{ chave: regiao.rede_chave, valor: regiao.texto || "" }];
    return [{ chave: "instagram", valor: regiao.texto || "" }];
  });
  // Só o meta local guarda a intenção do operador (null = herdar da prova).
  // `regiao.estilo` / `regiao.icone_pt` são o valor já resolvido no desenho —
  // usá-los aqui “fixava” herança e fazia a logo parecer não reagir.
  const [estiloRede, setEstiloRede] = useState<PapelariaRedeEstilo | null>(
    extraMeta?.estilo ?? null,
  );
  const [iconePt, setIconePt] = useState<number | null>(
    extraMeta?.icone_pt ?? null,
  );

  const caixaRef = useRef<HTMLDivElement>(null);
  const campoRef = useRef<HTMLTextAreaElement>(null);
  const sobreposicaoRef = useRef<HTMLDivElement>(null);
  const [larguraTexto, setLarguraTexto] = useState(0);
  const [estilo, setEstilo] = useState<{ left: number; top: number } | null>(null);
  const ancoraRef = useRef(ancora);
  ancoraRef.current = ancora;

  const fonteFamilia = fonteCss(regiao.fonte);
  const fontSizeCss = `${Math.max(4, Math.min(72, tamanhoPt))}pt`;
  const negritoAtivo =
    permiteNegrito && selecaoEstaEmNegrito(negrito, ...intervaloDoNegrito(sel.start, sel.end, texto.length), texto.length);

  const [fontesProntas, setFontesProntas] = useState(0);
  useEffect(() => {
    let ativo = true;
    void document.fonts?.ready.then(() => {
      if (ativo) setFontesProntas((v) => v + 1);
    });
    return () => {
      ativo = false;
    };
  }, []);

  const atualizarSelecao = useCallback(() => {
    const campo = campoRef.current;
    if (!campo) return;
    setSel({ start: campo.selectionStart, end: campo.selectionEnd });
  }, []);

  useLayoutEffect(() => {
    const campo = campoRef.current;
    if (!campo) return;
    const anterior = campo.style.width;
    campo.style.width = "0px";
    const conteudo =
      campo.scrollWidth + (parseFloat(getComputedStyle(campo).paddingRight) || 0);
    const bordas = campo.offsetWidth - campo.clientWidth;
    campo.style.width = anterior;
    setLarguraTexto(Math.ceil(conteudo + bordas));
  }, [texto, fontesProntas, tamanhoPt, fonteFamilia, negrito]);

  useLayoutEffect(() => {
    const campo = campoRef.current;
    if (!campo) return;
    campo.style.height = "auto";
    const extra = campo.offsetHeight - campo.clientHeight;
    campo.style.height = `${campo.scrollHeight + extra}px`;
  }, [texto, larguraTexto, tamanhoPt, negrito]);

  const posicionar = useCallback(() => {
    const el = caixaRef.current;
    const a = ancoraRef.current();
    if (!el || !a) return;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    const left = Math.min(Math.max(MARGEM, a.left), Math.max(MARGEM, vw - w - MARGEM));
    let top = a.bottom + 6;
    if (top + h > vh - MARGEM) {
      top = a.top - h - 6 >= MARGEM ? a.top - h - 6 : Math.max(MARGEM, vh - h - MARGEM);
    }
    setEstilo((atual) =>
      atual && Math.abs(atual.left - left) < 0.5 && Math.abs(atual.top - top) < 0.5
        ? atual
        : { left, top },
    );
  }, []);

  useLayoutEffect(() => {
    posicionar();
  }, [posicionar, larguraTexto, texto, modoExtra, tamanhoPt, negrito]);

  // A caixa nasce invisível (sem posição) e o navegador ignora o autoFocus: foca ao aparecer.
  // Sem selecionar tudo: arrastar sobre texto já selecionado move o texto em vez de escolher um trecho.
  const visivel = estilo !== null;
  useEffect(() => {
    const campo = campoRef.current;
    if (!visivel || !campo) return;
    campo.focus();
    campo.setSelectionRange(campo.value.length, campo.value.length);
    atualizarSelecao();
  }, [visivel, atualizarSelecao]);

  useEffect(() => {
    window.addEventListener("resize", posicionar);
    window.addEventListener("scroll", posicionar, true);
    return () => {
      window.removeEventListener("resize", posicionar);
      window.removeEventListener("scroll", posicionar, true);
    };
  }, [posicionar]);

  const onCancelarRef = useRef(onCancelar);
  onCancelarRef.current = onCancelar;
  // ESC cancela mesmo com foco na toolbar (pt / mm / alinhamento), não só no textarea.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      onCancelarRef.current();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);

  const aplicar = () => {
    if (modoObjeto) {
      onAplicar(regiao.texto, {
        escala: escalaEstilo(escalaPct / 100),
        x_pt: mmParaPt(xMm),
        y_pt: mmParaPt(yMm),
      });
      return;
    }
    const textoFinal = modoRedeExtra
      ? redesExtra.map((r) => r.valor).join("\n")
      : texto;
    onAplicar(textoFinal, {
      tamanho_pt: tamanhoPt,
      negrito: permiteNegrito ? negrito : [],
      ...(alignH ? { align_h: alignH } : {}),
      ...(alignV ? { align_v: alignV } : {}),
      ...(modoExtra
        ? {
            x_pt: temPosicao ? mmParaPt(xMm) : (extraMeta?.x_pt ?? null),
            y_pt: temPosicao ? mmParaPt(yMm) : (extraMeta?.y_pt ?? null),
          }
        : // Campo do modelo já movido fica onde está; a âncora só é refeita se o alinhamento mudar.
          alignH !== alignInicial.h || alignV !== alignInicial.v
          ? { x_pt: null, y_pt: null }
          : {}),
      ...(modoRedeExtra
        ? {
            redes: redesExtra,
            estilo: estiloRede,
            icone_pt: iconePt,
          }
        : {}),
      ...(modoPartido ? { logo_id: logoId, logo_altura_pt: logoAlturaPt } : {}),
    });
  };

  const aplicarNegritoSelecao = () => {
    const campo = campoRef.current;
    if (!campo) return;
    const start = campo.selectionStart;
    const end = campo.selectionEnd;
    const [de, ate] = intervaloDoNegrito(start, end, texto.length);
    setNegrito(toggleNegritoRange(negrito, de, ate, texto.length));
    requestAnimationFrame(() => {
      campo.focus();
      campo.setSelectionRange(start, end);
      setSel({ start, end });
    });
  };

  const linhasTexto = texto.split("\n");
  const linhas = Math.max(1, linhasTexto.length);
  const larguraCaixa = Math.max(
    LARGURA_MINIMA,
    modoRedeExtra || modoPartido
      ? LARGURA_MINIMA + 80
      : modoExtra
        ? LARGURA_MINIMA + 40
        : larguraTexto + FOLGA_CAIXA,
  );

  const segsPreview = segmentosComNegrito(texto.length ? texto : " ", negrito);

  const tipografiaStyle: CSSProperties = {
    fontSize: fontSizeCss,
    fontFamily: fonteFamilia,
    lineHeight: 1.2,
    textAlign: alignCss(alignH ?? "esquerda"),
  };

  const caixa = (
    <div
      ref={caixaRef}
      role="dialog"
      aria-label={modoObjeto ? "Editar objeto gráfico" : modoPartido ? "Editar logo do partido" : "Editar texto da prévia"}
      className="fixed z-[200] rounded-lg border border-sagra-border bg-white p-3 shadow-xl"
      style={{
        left: estilo?.left ?? 0,
        top: estilo?.top ?? 0,
        visibility: estilo ? "visible" : "hidden",
        width: Math.max(larguraCaixa, LARGURA_MINIMA + 40),
        maxWidth: `calc(100vw - ${2 * MARGEM}px)`,
      }}
      onMouseDown={(e) => e.stopPropagation()}
      onContextMenu={(e) => {
        // Se o clique direito cair no modal (sobre a região), fecha para o menu da prévia aparecer no próximo uso.
        e.preventDefault();
        onCancelarRef.current();
      }}
    >
      {modoObjeto ? null : <PapelariaEstiloToolbar
        className="mb-2.5"
        tamanhoPt={tamanhoPt}
        onTamanhoPt={setTamanhoPt}
        mostrarTamanho={!modoPartido}
        align_h={alignH ?? "esquerda"}
        align_v={alignV ?? "topo"}
        onAlign={({ align_h, align_v }) => {
          setAlignH(align_h);
          setAlignV(align_v);
        }}
        mostrarNegrito={permiteNegrito}
        negritoAtivo={negritoAtivo}
        onNegrito={aplicarNegritoSelecao}
        mostrarIconePt={modoRedeExtra}
        iconePt={iconePt}
        onIconePt={setIconePt}
        mostrarMm={modoExtra}
        xMm={xMm}
        yMm={yMm}
        onXMm={(v) => {
          setTemPosicao(true);
          setXMm(v);
        }}
        onYMm={(v) => {
          setTemPosicao(true);
          setYMm(v);
        }}
      />}
      {modoObjeto ? (
        <div className="flex flex-wrap items-center gap-3">
          {(
            [
              ["Tamanho (%)", escalaPct, setEscalaPct, 5],
              ["X (mm)", xMm, setXMm, 0.5],
              ["Y (mm)", yMm, setYMm, 0.5],
            ] as const
          ).map(([rotulo, valor, onValor, passo], i) => (
            <label key={rotulo} className="flex items-center gap-1.5 text-xs font-semibold text-neutral-500">
              {rotulo}
              <input
                type="number"
                step={passo}
                min={i === 0 ? 5 : undefined}
                max={i === 0 ? 2000 : undefined}
                autoFocus={i === 0}
                value={valor}
                className="h-7 w-16 rounded-md border border-sagra-border bg-white px-1.5 text-xs tabular-nums text-neutral-800 outline-none focus:border-secondary-blue focus:ring-1 focus:ring-secondary-blue/30"
                onChange={(e) => {
                  if (Number.isFinite(e.target.valueAsNumber)) onValor(e.target.valueAsNumber);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") aplicar();
                }}
              />
            </label>
          ))}
        </div>
      ) : modoPartido ? (
        <PapelariaPartidoLogoEditor
          className="mb-1"
          partido={partido}
          logoId={logoId}
          onLogoId={setLogoId}
          alturaPt={logoAlturaPt}
          onAlturaPt={setLogoAlturaPt}
        />
      ) : modoRedeExtra ? (
        <PapelariaRedeExtraEditor
          className="mb-1"
          redes={redesExtra}
          onRedesChange={setRedesExtra}
          estilo={estiloRede}
          onEstiloChange={setEstiloRede}
          catalogo={redesCatalogo ?? []}
          estilosDisponiveis={redesEstilos}
        />
      ) : (
        <div className="relative">
          {segsPreview ? (
            <div
              ref={sobreposicaoRef}
              aria-hidden
              data-testid="papelaria-texto-preview"
              className="pointer-events-none absolute inset-0 overflow-hidden whitespace-pre break-spaces rounded-md border border-transparent px-2.5 py-2 text-neutral-800"
              style={tipografiaStyle}
            >
              {segsPreview.map((seg, i) => (
                <span
                  key={`${i}-${seg.negrito ? "b" : "r"}-${seg.texto.length}`}
                  data-negrito={seg.negrito || undefined}
                  // Contorno em vez de fonte bold: mantém a largura das letras, e a
                  // seleção do campo (transparente, por cima) cai no lugar certo.
                  style={{ WebkitTextStroke: seg.negrito ? "0.05em currentColor" : undefined }}
                >
                  {seg.texto}
                </span>
              ))}
            </div>
          ) : null}
          <textarea
            ref={campoRef}
            autoFocus
            aria-label="Texto"
            value={texto}
            rows={linhas}
            wrap="off"
            spellCheck={false}
            onChange={(e) => {
              const next = e.target.value;
              const cursor = e.target.selectionStart;
              setNegrito((prev) => ajustarNegrito(prev, texto, next, cursor));
              setTexto(next);
              atualizarSelecao();
            }}
            onScroll={(e) => {
              if (sobreposicaoRef.current) sobreposicaoRef.current.scrollLeft = e.currentTarget.scrollLeft;
            }}
            onSelect={atualizarSelecao}
            onKeyUp={atualizarSelecao}
            onMouseUp={atualizarSelecao}
            onFocus={atualizarSelecao}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                onCancelar();
              } else if (teclaAplica(e)) {
                e.preventDefault();
                aplicar();
              } else if (permiteNegrito && (e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
                e.preventDefault();
                aplicarNegritoSelecao();
              }
            }}
            style={{
              ...tipografiaStyle,
              color: segsPreview ? "transparent" : undefined,
              caretColor: "#171717",
            }}
            className={cn(
              "relative block w-full resize-none overflow-x-auto overflow-y-hidden whitespace-pre rounded-md border border-sagra-border px-2.5 py-2 leading-snug outline-none focus:border-secondary-blue focus:ring-1 focus:ring-secondary-blue/30",
              segsPreview ? "bg-transparent text-transparent" : "text-xs text-neutral-800",
            )}
          />
        </div>
      )}
      <p className="mt-1.5 text-xs leading-snug text-neutral-500">
        {modoObjeto
          ? "Enter aplica · Esc cancela · 100% é o tamanho original."
          : modoPartido
          ? "Esc cancela · Aplicar confirma o modelo, o tamanho e a posição da logo."
          : modoRedeExtra
          ? "Esc cancela · Aplicar confirma redes, logo e tipografia."
          : `Enter quebra a linha · Shift+Enter aplica${permiteNegrito ? " · Ctrl+B negrito (na seleção ou, sem ela, em tudo)" : ""} · Esc cancela.`}
      </p>
      <div className="mt-2.5 flex items-center justify-between gap-2">
        {onRestaurar ? (
          modoExtra ? (
            <button
              type="button"
              data-testid="papelaria-extra-remover-modal"
              className="inline-flex h-7 items-center gap-1 rounded-md border border-red-200 bg-white px-2.5 text-xs font-semibold text-red-700 hover:bg-red-50"
              onClick={onRestaurar}
              title="Remove este campo extra da prévia"
            >
              <Trash2 className="size-3.5" aria-hidden />
              Remover
            </button>
          ) : (
            <button
              type="button"
              className="inline-flex h-7 items-center gap-1 rounded-md px-1.5 text-xs font-semibold text-amber-700 hover:bg-amber-50 hover:text-amber-900"
              onClick={onRestaurar}
            >
              <RotateCcw className="size-3" aria-hidden />
              Restaurar original
            </button>
          )
        ) : (
          <span />
        )}
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            className="inline-flex h-7 items-center rounded-md border border-sagra-border bg-white px-2.5 text-xs font-semibold text-neutral-600 hover:bg-slate-50"
            onClick={onCancelar}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="inline-flex h-7 items-center rounded-md bg-secondary-blue px-2.5 text-xs font-semibold text-white hover:bg-secondary-blue/90"
            onClick={aplicar}
            title="Shift+Enter ou Ctrl+Enter"
          >
            Aplicar
          </button>
        </div>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(caixa, document.body) : caixa;
}
