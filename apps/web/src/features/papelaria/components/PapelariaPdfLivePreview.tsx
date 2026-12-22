import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import {
  AlertTriangle,
  AlignCenterHorizontal,
  AlignCenterVertical,
  AlignEndHorizontal,
  AlignEndVertical,
  AlignHorizontalDistributeCenter,
  AlignStartHorizontal,
  AlignStartVertical,
  AlignVerticalDistributeCenter,
  Frame,
  Loader2,
  Maximize2,
  Pencil,
  Redo2,
  Undo2,
  ZoomIn,
  ZoomOut,
  type LucideIcon,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type WheelEvent,
} from "react";

import { previaPdfAoVivo, type ProvaPdfPrevia, type ProvaPdfRegiao } from "@/api/papelariaProvaPdf";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import type { PapelariaComposicao, PapelariaRedeEstilo } from "@/features/papelaria/types";
import {
  DIRECOES_EXTRA,
  LOGO_PARTIDO_ALTURA_PADRAO_PT,
  ancoraPtDeAreaFrac,
  espelhoRedePrincipal,
  mmParaPt,
  ajustarNegrito,
  intervaloDoNegrito,
  segmentosComNegrito,
  selecaoEstaEmNegrito,
  toggleNegritoRange,
  type CampoExtraAlignH,
  type CampoExtraAlignV,
  type CampoExtraDirecao,
  type CampoExtraRedeItem,
  type CampoExtraTipo,
} from "@/features/papelaria/papelariaCamposExtras";
import {
  cropRegiaoDaImagem,
  delayPreviaParaChave,
  intersecaoAreaFrac,
  type AreaFrac,
  type ConteudoOtimistaExtra,
} from "@/features/papelaria/papelariaPreviaOtimista";
import {
  apagadosDaPagina,
  membrosDoGrupo,
  regiaoAlteradaPeloCliente,
  regioesParaExibir,
  textoDoGrupo,
  type AlteracoesClientePrevia,
} from "@/features/papelaria/papelariaTextosEditados";

import {
  alinharAreas,
  deslocarArea,
  distribuirAreas,
  type ModoAlinhar,
} from "@/features/papelaria/papelariaAlinhamento";
import type { ControleHistorico } from "@/features/papelaria/papelariaHistorico";
import { PapelariaEstiloToolbar } from "./PapelariaEstiloToolbar";
import {
  PapelariaPartidoLogoEditor,
  type PartidoPrevia,
} from "./PapelariaPartidoLogoEditor";
import {
  PapelariaRedeExtraEditor,
  type RedeExtraCatalogoItem,
} from "./PapelariaRedeExtraEditor";
import { PapelariaTextoEditor, type ExtraEditorMeta } from "./PapelariaTextoEditor";

export type RedeCatalogoItem = RedeExtraCatalogoItem;

export type AdicionarCampoExtraPayload = {
  tipo: CampoExtraTipo;
  ancora_chave: string;
  direcao: CampoExtraDirecao;
  texto?: string;
  rede_chave?: string;
  rede_valor?: string;
  redes?: CampoExtraRedeItem[];
  estilo?: PapelariaRedeEstilo | null;
  icone_pt?: number | null;
  tamanho_pt?: number | null;
  negrito?: Array<[number, number]>;
  align_h?: CampoExtraAlignH;
  align_v?: CampoExtraAlignV;
  x_pt?: number | null;
  y_pt?: number | null;
  /** Logo do partido (tipo partido): modelo e altura em pt. */
  logo_id?: string | null;
  logo_altura_pt?: number | null;
};

export type MoverCampoExtraPayload = {
  extraId: string;
  x_pt: number;
  y_pt: number;
};

/** Arraste de campo padrão do modelo → `__campos_estilo` x_pt/y_pt. */
export type MoverCampoModeloPayload = {
  chave: string;
  x_pt: number;
  y_pt: number;
};

const DRAG_THRESHOLD_PX = 4;
const GUIDE_TOLERANCE_PX = 3;

/** Setas movem 0,5 mm; com Shift, 5 mm. */
const PASSO_SETA_MM = 0.5;
const PASSO_SETA_SHIFT_MM = 5;
/** Espera depois da última seta antes de pedir a prévia (uma por rajada). */
const ESPERA_SETAS_MS = 350;
/** Margem de segurança mostrada sobre a prévia (não vai para a prova). */
export const MARGEM_SEGURANCA_MM = 3;

const BOTOES_ALINHAR: Array<{ modo: ModoAlinhar; rotulo: string; Icone: LucideIcon }> = [
  { modo: "esquerda", rotulo: "Alinhar à esquerda", Icone: AlignStartVertical },
  { modo: "centro", rotulo: "Centralizar na horizontal", Icone: AlignCenterVertical },
  { modo: "direita", rotulo: "Alinhar à direita", Icone: AlignEndVertical },
  { modo: "topo", rotulo: "Alinhar ao topo", Icone: AlignStartHorizontal },
  { modo: "meio", rotulo: "Centralizar na vertical", Icone: AlignCenterHorizontal },
  { modo: "base", rotulo: "Alinhar à base", Icone: AlignEndHorizontal },
];

/** Foco em campo de texto, diálogo ou menu: o teclado é deles. */
function focoEmCampo(alvo: EventTarget | null): boolean {
  const el = alvo as HTMLElement | null;
  return Boolean(
    el?.closest?.(
      "input, textarea, select, [contenteditable=''], [contenteditable='true'], [role=dialog], [role=menu]",
    ),
  );
}

const ZOOM_MIN = 0.5;
const ZOOM_MAX = 3;
const ZOOM_STEP = 0.25;

type DragState = {
  chave: string;
  kind: "extra" | "modelo";
  extraId?: string;
  pagina: number;
  startX: number;
  startY: number;
  orig: AreaFrac;
  cur: AreaFrac;
  pageW: number;
  pageH: number;
  moved: boolean;
  /** Após soltar: mantém área até a prévia nova confirmar. */
  committed?: boolean;
  align_h: CampoExtraAlignH;
  align_v: CampoExtraAlignV;
  /** Recorte PNG da região (formatação fiel), sem pixels de outras regiões. */
  cropDataUrl?: string | null;
};

/**
 * Gate da prévia PDF ao vivo (pipeline Ct Visita): vale para qualquer produto
 * com ``tem_prova_pdf`` — campos dinâmicos / prévia por imagem não bloqueiam.
 */
export function deveUsarPreviaPdfAoVivo(
  temProvaPdf: boolean | undefined,
  selectedModelId: number | null,
  hasValues: boolean,
): boolean {
  return Boolean(temProvaPdf) && selectedModelId !== null && hasValues;
}

export function clampZoom(zoom: number): number {
  const stepped = Math.round(zoom / ZOOM_STEP) * ZOOM_STEP;
  return Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, Number(stepped.toFixed(2))));
}

type Caixa = { left: number; top: number; width: number; height: number };
type Size = { w: number; h: number };

/**
 * Tamanho de cada página para caber na viewport (contain) × zoom do usuário.
 * ``zoom = 1`` = maior tamanho que cabe sem scroll; >1 amplia com scroll.
 */
export function tamanhoPaginaPrevia(opts: {
  natural: Size;
  viewport: Size;
  layout: "stack" | "row";
  pageCount: number;
  zoom: number;
  pad?: number;
  gap?: number;
  titleH?: number;
}): Size | null {
  const { natural: nat, viewport, layout, pageCount, zoom } = opts;
  const pad = opts.pad ?? 16;
  const gap = opts.gap ?? 16;
  const titleH = opts.titleH ?? 22;
  if (!nat.w || !nat.h || viewport.w < 40 || viewport.h < 40) return null;

  const n = Math.max(pageCount, 1);
  let boxW = Math.max(40, viewport.w - pad);
  let boxH = Math.max(40, viewport.h - pad - titleH);
  if (layout === "row" && n > 1) {
    boxW = Math.max(40, (viewport.w - pad - gap * (n - 1)) / n);
  } else if (layout === "stack" && n > 1) {
    boxH = Math.max(
      40,
      (viewport.h - pad - gap * (n - 1) - titleH * n) / n,
    );
  }
  const fit = Math.min(boxW / nat.w, boxH / nat.h);
  if (!Number.isFinite(fit) || fit <= 0) return null;
  return {
    w: Math.max(40, nat.w * fit * zoom),
    h: Math.max(40, nat.h * fit * zoom),
  };
}

/** Chave estável dos valores (ordem das chaves não importa). */
function chaveValores(values: Record<string, string>): string {
  const ordenado: Record<string, string> = {};
  for (const k of Object.keys(values).sort()) ordenado[k] = values[k] ?? "";
  return JSON.stringify(ordenado);
}

/** Debounce dual: ação (extras/textos) imediata; digitação de form ~250ms. */
function useDebouncedChave(chave: string): string {
  const [v, setV] = useState(chave);
  const prevRef = useRef(chave);
  useEffect(() => {
    const delay = delayPreviaParaChave(prevRef.current, chave);
    prevRef.current = chave;
    if (delay <= 0) {
      setV(chave);
      return;
    }
    const t = window.setTimeout(() => setV(chave), delay);
    return () => window.clearTimeout(t);
  }, [chave]);
  return v;
}

function estiloAreaFrac(area: AreaFrac, caixa: Caixa) {
  const [x0, y0, x1, y1] = area;
  return {
    left: x0 * caixa.width,
    top: y0 * caixa.height,
    width: Math.max(8, (x1 - x0) * caixa.width),
    height: Math.max(8, (y1 - y0) * caixa.height),
  };
}

function fonteCssPreview(nome: string | null | undefined): string | undefined {
  const limpo = String(nome || "")
    .replace(/^[A-Z]{6}\+/, "")
    .trim();
  if (!limpo) return undefined;
  return `"${limpo.replace(/"/g, "")}", Arial, Helvetica, sans-serif`;
}

function tituloPagina(indice: number): string {
  if (indice === 0) return "Frente";
  if (indice === 1) return "Verso";
  return `Pág. ${indice + 1}`;
}

/**
 * Prévia ao vivo a partir do PDF do modelo: o servidor aplica os valores do
 * formulário com a mesma renderização da prova final (fonte, cor, negrito,
 * linhas que somem quando vazias). Substitui a prévia por imagem + posições.
 */
export type FetchPreviaPdf = (
  modeloId: number,
  dados: Record<string, string>,
  signal?: AbortSignal,
  composicao?: PapelariaComposicao | null,
) => Promise<ProvaPdfPrevia>;

export function PapelariaPdfLivePreview({
  modeloId,
  values,
  composicao = null,
  className,
  onEditarTexto,
  onRestaurarTexto,
  fetchPrevia = previaPdfAoVivo,
  queryKeyPrefix = "papelaria",
  versaoBase = null,
  /** `stack` = frente acima do verso; `row` = frente à esquerda, verso à direita. */
  layout = "stack",
  /** Menu de contexto para campos extras (operador). Portal passa `false`. */
  permitirCamposExtras = true,
  redesCatalogo = [],
  redesEstilos,
  onAdicionarCampoExtra,
  onRemoverCampoExtra,
  onMoverCampoExtra,
  onMoverCampoModelo,
  onAgruparTextos,
  onApagarTextos,
  onEditarGrupo,
  extrasMeta,
  alteracoesCliente = null,
  partido = null,
  temLogoPartido = false,
  historico = null,
}: {
  modeloId: number;
  values: Record<string, string>;
  /** Frente e verso independentes: junta a frente e o verso escolhidos. */
  composicao?: PapelariaComposicao | null;
  className?: string;
  /** Texto digitado direto na prévia (com as regras do campo do PDF). */
  onEditarTexto?: (regiao: ProvaPdfRegiao, texto: string, meta?: ExtraEditorMeta) => void;
  /** Volta o campo ao texto do template. */
  onRestaurarTexto?: (regiao: ProvaPdfRegiao) => void;
  /** Por padrão chama a API autenticada; o portal passa a variante com token. */
  fetchPrevia?: FetchPreviaPdf;
  /** Prefixo da queryKey (ex.: portal) para não misturar caches. */
  queryKeyPrefix?: string;
  /** Versão do PDF de base (repetição): outra versão é outra prévia, sem cache velho. */
  versaoBase?: string | null;
  layout?: "stack" | "row";
  permitirCamposExtras?: boolean;
  redesCatalogo?: RedeCatalogoItem[];
  /** Estilos de logo disponíveis no bloco do modelo. */
  redesEstilos?: Array<{ id: PapelariaRedeEstilo; rotulo: string }>;
  onAdicionarCampoExtra?: (payload: AdicionarCampoExtraPayload) => void;
  onRemoverCampoExtra?: (extraId: string) => void;
  onMoverCampoExtra?: (payload: MoverCampoExtraPayload) => void;
  /** Arraste de campos padrão do modelo (posição em `__campos_estilo`). */
  onMoverCampoModelo?: (payload: MoverCampoModeloPayload) => void;
  /** Agrupar campos selecionados (mesma página) num campo só. */
  onAgruparTextos?: (regioes: ProvaPdfRegiao[]) => void;
  /** Delete: esvazia os campos do modelo/repetição (Restaurar desfaz). */
  onApagarTextos?: (regioes: ProvaPdfRegiao[]) => void;
  /** Texto do editor de um grupo → uma linha por campo (cada um na sua fonte). */
  onEditarGrupo?: (
    regioes: ProvaPdfRegiao[],
    texto: string,
    negrito: Array<[number, number]>,
    alinhamento: { align_h?: CampoExtraAlignH; align_v?: CampoExtraAlignV },
  ) => void;
  /** Metadados locais dos extras (align/tamanho/posição) para o editor. */
  extrasMeta?: Record<string, ExtraEditorMeta>;
  /** O que o cliente alterou: as regiões ganham um balão de aviso (só na tela). */
  alteracoesCliente?: AlteracoesClientePrevia | null;
  /** Partido do solicitante (campo «partido») com as logos cadastradas. */
  partido?: PartidoPrevia | null;
  /** A prova já tem a logo do partido (só pode haver uma: o menu a reposiciona). */
  temLogoPartido?: boolean;
  /** Desfazer/refazer (Ctrl+Z / Ctrl+Y); null = sem histórico. */
  historico?: ControleHistorico | null;
}) {
  const chave = useMemo(() => chaveValores(values), [values]);
  const chaveDebounced = useDebouncedChave(chave);
  const chaveComposicao = composicao
    ? `${composicao.frente.modelo_id}:${composicao.frente.pagina}|${composicao.verso.modelo_id}:${composicao.verso.pagina}`
    : "";

  const query = useQuery({
    queryKey: [queryKeyPrefix, "previa-pdf", modeloId, chaveComposicao, chaveDebounced, versaoBase],
    queryFn: ({ signal }) =>
      fetchPrevia(
        modeloId,
        JSON.parse(chaveDebounced) as Record<string, string>,
        signal,
        composicao,
      ),
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });

  // Mantém a última prévia boa quando uma atualização falha (ex.: caractere
  // que a fonte não tem) — o erro aparece sem apagar a imagem.
  const [ultima, setUltima] = useState<ProvaPdfPrevia | null>(null);
  useEffect(() => {
    if (query.data && !query.isPlaceholderData) setUltima(query.data);
  }, [query.data, query.isPlaceholderData]);
  useEffect(() => {
    setUltima(null);
  }, [modeloId]);
  const exibida = query.data ?? ultima;

  const paginas = exibida?.paginas ?? [];
  const atualizando = query.isFetching || chave !== chaveDebounced;

  const editavel = Boolean(onEditarTexto);
  const todasRegioes = useMemo(
    () => (editavel ? (exibida?.regioes ?? []) : []),
    [editavel, exibida?.regioes],
  );
  // Grupo = uma região só; campos apagados não aparecem.
  const regioesExibidas = useMemo(() => regioesParaExibir(todasRegioes), [todasRegioes]);
  const [editando, setEditando] = useState<string | null>(null);
  const regiaoEditada = regioesExibidas.find((r) => r.chave === editando) ?? null;
  // Campo de um grupo: o editor recebe o grupo inteiro (com as linhas apagadas).
  const grupoEditado = useMemo(
    () => (regiaoEditada?.grupo && onEditarGrupo ? membrosDoGrupo(todasRegioes, regiaoEditada) : null),
    [regiaoEditada, todasRegioes, onEditarGrupo],
  );
  const [redeDialog, setRedeDialog] = useState<{
    ancora_chave: string;
    direcao: CampoExtraDirecao;
  } | null>(null);
  const [redeLinhas, setRedeLinhas] = useState<CampoExtraRedeItem[]>([
    { chave: "instagram", valor: "" },
  ]);
  const [redeEstilo, setRedeEstilo] = useState<PapelariaRedeEstilo | null>(null);
  const [redeIconePt, setRedeIconePt] = useState<number | null>(null);
  const [textoDialog, setTextoDialog] = useState<{
    ancora_chave: string;
    direcao: CampoExtraDirecao;
  } | null>(null);
  const [textoNovo, setTextoNovo] = useState("");
  const [textoTamanhoPt, setTextoTamanhoPt] = useState(11);
  const [textoNegrito, setTextoNegrito] = useState<Array<[number, number]>>([]);
  const [textoAlignH, setTextoAlignH] = useState<CampoExtraAlignH>("esquerda");
  const [textoAlignV, setTextoAlignV] = useState<CampoExtraAlignV>("topo");
  const [textoXMm, setTextoXMm] = useState(0);
  const [textoYMm, setTextoYMm] = useState(0);
  const [textoTemPos, setTextoTemPos] = useState(false);
  const [textoSel, setTextoSel] = useState({ start: 0, end: 0 });
  const textoCampoRef = useRef<HTMLTextAreaElement>(null);
  const [redeTamanhoPt, setRedeTamanhoPt] = useState(11);
  const [redeAlignH, setRedeAlignH] = useState<CampoExtraAlignH>("esquerda");
  const [redeAlignV, setRedeAlignV] = useState<CampoExtraAlignV>("topo");
  const [redeXMm, setRedeXMm] = useState(0);
  const [redeYMm, setRedeYMm] = useState(0);
  const [redeTemPos, setRedeTemPos] = useState(false);
  const [partidoDialog, setPartidoDialog] = useState<{
    ancora_chave: string;
    direcao: CampoExtraDirecao;
  } | null>(null);
  const [partidoLogoId, setPartidoLogoId] = useState<string | null>(null);
  const [partidoAlturaPt, setPartidoAlturaPt] = useState(LOGO_PARTIDO_ALTURA_PADRAO_PT);
  const [partidoAlignH, setPartidoAlignH] = useState<CampoExtraAlignH>("esquerda");
  const [partidoAlignV, setPartidoAlignV] = useState<CampoExtraAlignV>("topo");
  const [partidoXMm, setPartidoXMm] = useState(0);
  const [partidoYMm, setPartidoYMm] = useState(0);
  const [partidoTemPos, setPartidoTemPos] = useState(false);
  const [drag, setDrag] = useState<DragState | null>(null);
  const [guides, setGuides] = useState<{ v: number[]; h: number[] }>({ v: [], h: [] });
  const [conteudosOtimistas, setConteudosOtimistas] = useState<
    Record<string, ConteudoOtimistaExtra>
  >({});

  useEffect(() => {
    setEditando(null);
    setRedeDialog(null);
    setTextoDialog(null);
    setPartidoDialog(null);
    setDrag(null);
    setConteudosOtimistas({});
    setAreasLocais({});
  }, [modeloId]);

  // Mantém posição otimista até a prévia confirmar (evita snap-back).
  useEffect(() => {
    if (drag?.committed && !atualizando) setDrag(null);
  }, [drag?.committed, atualizando]);

  useEffect(() => {
    if (!atualizando) setConteudosOtimistas({});
  }, [atualizando]);

  const menuExtrasAtivo =
    permitirCamposExtras && Boolean(onAdicionarCampoExtra) && editavel;

  // Seleção múltipla (Ctrl/Shift+clique) para Agrupar e Delete — só operador.
  const [selecionadas, setSelecionadas] = useState<string[]>([]);
  const regioesSelecionadas = useMemo(
    () =>
      regioesExibidas
        .filter((r) => selecionadas.includes(r.chave))
        .flatMap((r) => membrosDoGrupo(todasRegioes, r)),
    [regioesExibidas, todasRegioes, selecionadas],
  );
  const agrupaveis =
    regioesSelecionadas.length >= 2 &&
    regioesSelecionadas.every(
      (r) =>
        (!r.tipo || r.tipo === "campo") &&
        !r.bloquear_edicao &&
        r.pagina_saida === regioesSelecionadas[0]?.pagina_saida,
    );
  const apagarSelecionadas = useCallback(() => {
    const campos: ProvaPdfRegiao[] = [];
    for (const r of regioesSelecionadas) {
      if (r.bloquear_edicao) continue;
      const extraId = r.extra_id ?? (r.chave.startsWith("extra:") ? r.chave.slice(6) : null);
      if (r.tipo === "campo_extra" || r.tipo === "rede_extra" || r.tipo === "partido_extra") {
        if (extraId) onRemoverCampoExtra?.(extraId);
      } else if (r.tipo === "rede") {
        onEditarTexto?.(r, "");
      } else {
        campos.push(r);
      }
    }
    if (campos.length) onApagarTextos?.(campos);
    setSelecionadas([]);
  }, [regioesSelecionadas, onRemoverCampoExtra, onEditarTexto, onApagarTextos]);
  const algumDialogo = Boolean(textoDialog || redeDialog || partidoDialog);
  useEffect(() => {
    if (!menuExtrasAtivo || editando !== null || algumDialogo || !regioesSelecionadas.length) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Delete") return;
      const alvo = e.target as HTMLElement | null;
      if (alvo?.closest?.("input, textarea, select, [contenteditable=''], [contenteditable='true'], [role=dialog]")) return;
      e.preventDefault();
      apagarSelecionadas();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [menuExtrasAtivo, editando, algumDialogo, regioesSelecionadas.length, apagarSelecionadas]);

  // ── Mover pelo teclado, alinhar e distribuir ─────────────────────────────
  // Mesmas regras do arraste: extra do operador ou campo do modelo fora de grupo.
  const regiaoMovivel = useCallback(
    (r: ProvaPdfRegiao) => {
      if (r.bloquear_edicao) return false;
      const isExtra =
        r.tipo === "campo_extra" || r.tipo === "rede_extra" || r.tipo === "partido_extra";
      if (isExtra) {
        const extraId = r.extra_id ?? (r.chave.startsWith("extra:") ? r.chave.slice(6) : null);
        return menuExtrasAtivo && Boolean(extraId) && Boolean(onMoverCampoExtra);
      }
      return r.tipo !== "rede" && editavel && Boolean(onMoverCampoModelo);
    },
    [menuExtrasAtivo, onMoverCampoExtra, editavel, onMoverCampoModelo],
  );
  const moveisSelecionadas = useMemo(
    () => regioesExibidas.filter((r) => selecionadas.includes(r.chave) && regiaoMovivel(r)),
    [regioesExibidas, selecionadas, regiaoMovivel],
  );
  const mesmaPagina =
    moveisSelecionadas.length > 0 &&
    moveisSelecionadas.every((r) => r.pagina_saida === moveisSelecionadas[0]!.pagina_saida);

  /** Posição local (setas/alinhar) até a prévia nova chegar. */
  const [areasLocais, setAreasLocais] = useState<Record<string, AreaFrac>>({});
  const areasLocaisRef = useRef(areasLocais);
  areasLocaisRef.current = areasLocais;
  const regioesRef = useRef(regioesExibidas);
  regioesRef.current = regioesExibidas;
  const setasPendentes = useRef<{ timer: number | null; chaves: Set<string> }>({
    timer: null,
    chaves: new Set(),
  });

  const confirmarArea = useCallback(
    (r: ProvaPdfRegiao, area: AreaFrac) => {
      const extraId = r.extra_id ?? (r.chave.startsWith("extra:") ? r.chave.slice(6) : null);
      const meta = (extraId ? extrasMeta?.[extraId] : undefined) ?? extrasMeta?.[r.chave];
      const ancora = ancoraPtDeAreaFrac(
        area,
        r.page_w || 595,
        r.page_h || 842,
        meta?.align_h ?? r.align_h ?? "esquerda",
        meta?.align_v ?? r.align_v ?? "topo",
      );
      const isExtra =
        r.tipo === "campo_extra" || r.tipo === "rede_extra" || r.tipo === "partido_extra";
      if (isExtra && extraId) onMoverCampoExtra?.({ extraId, ...ancora });
      else if (!isExtra && r.grupo) {
        // Bloco (agrupado ou detectado na réplica): cada linha anda o mesmo tanto.
        const dx = area[0] - r.area[0];
        const dy = area[1] - r.area[1];
        for (const m of membrosDoGrupo(todasRegioes, r)) {
          if (!m.texto) continue;
          const a = ancoraPtDeAreaFrac(
            [m.area[0] + dx, m.area[1] + dy, m.area[2] + dx, m.area[3] + dy],
            m.page_w || 595,
            m.page_h || 842,
            m.align_h ?? "esquerda",
            m.align_v ?? "topo",
          );
          onMoverCampoModelo?.({ chave: m.chave, ...a });
        }
      } else if (!isExtra) onMoverCampoModelo?.({ chave: r.chave, ...ancora });
    },
    [extrasMeta, onMoverCampoExtra, onMoverCampoModelo, todasRegioes],
  );

  const confirmarSetas = useCallback(() => {
    const pend = setasPendentes.current;
    pend.timer = null;
    const chaves = [...pend.chaves];
    pend.chaves.clear();
    for (const chave of chaves) {
      const r = regioesRef.current.find((x) => x.chave === chave);
      const area = areasLocaisRef.current[chave];
      if (r && area) confirmarArea(r, area);
    }
  }, [confirmarArea]);

  const moverSelecionadas = useCallback(
    (dxMm: number, dyMm: number) => {
      if (!moveisSelecionadas.length) return;
      setAreasLocais((prev) => {
        const next = { ...prev };
        for (const r of moveisSelecionadas) {
          next[r.chave] = deslocarArea(
            prev[r.chave] ?? (r.area as AreaFrac),
            mmParaPt(dxMm),
            mmParaPt(dyMm),
            r.page_w || 595,
            r.page_h || 842,
          );
        }
        return next;
      });
      const pend = setasPendentes.current;
      for (const r of moveisSelecionadas) pend.chaves.add(r.chave);
      if (pend.timer !== null) window.clearTimeout(pend.timer);
      pend.timer = window.setTimeout(confirmarSetas, ESPERA_SETAS_MS);
    },
    [moveisSelecionadas, confirmarSetas],
  );

  const aplicarAreas = useCallback(
    (fn: (areas: AreaFrac[]) => AreaFrac[]) => {
      if (moveisSelecionadas.length < 2 || !mesmaPagina) return;
      const atuais = moveisSelecionadas.map(
        (r) => areasLocaisRef.current[r.chave] ?? (r.area as AreaFrac),
      );
      const novas = fn(atuais);
      const mudou: Record<string, AreaFrac> = {};
      moveisSelecionadas.forEach((r, i) => {
        const nova = novas[i]!;
        if (nova.some((v, k) => Math.abs(v - atuais[i]![k]!) > 1e-6)) mudou[r.chave] = nova;
      });
      if (!Object.keys(mudou).length) return;
      setAreasLocais((prev) => ({ ...prev, ...mudou }));
      // Mesmo tique: o histórico guarda tudo num passo só.
      for (const r of moveisSelecionadas) if (mudou[r.chave]) confirmarArea(r, mudou[r.chave]!);
    },
    [moveisSelecionadas, mesmaPagina, confirmarArea],
  );

  useEffect(() => {
    if (!atualizando && setasPendentes.current.timer === null) setAreasLocais({});
  }, [atualizando]);
  useEffect(
    () => () => {
      const t = setasPendentes.current.timer;
      if (t !== null) window.clearTimeout(t);
    },
    [],
  );

  // Clicar fora dos campos (na página, no formulário…) tira a seleção.
  useEffect(() => {
    if (!selecionadas.length) return;
    const onDown = (e: PointerEvent) => {
      const el = e.target instanceof Element ? e.target : null;
      if (
        el?.closest(
          "[data-testid=papelaria-previa-regiao], [data-previa-manter-selecao], [role=menu], [role=dialog]",
        )
      )
        return;
      setSelecionadas([]);
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, [selecionadas.length]);

  const articleRef = useRef<HTMLElement>(null);
  const [margemVisivel, setMargemVisivel] = useState(true);

  useEffect(() => {
    if (!editavel || editando !== null || algumDialogo) return;
    const onKey = (e: KeyboardEvent) => {
      if (focoEmCampo(e.target)) return;
      // Só com o foco na prévia (ou em lugar nenhum): não mexe na lista de SPs.
      const alvo = e.target instanceof Node ? e.target : null;
      if (!alvo || (alvo !== document.body && !articleRef.current?.contains(alvo))) return;
      const ctrl = e.ctrlKey || e.metaKey;
      const tecla = e.key.toLowerCase();
      if (ctrl && historico && (tecla === "z" || tecla === "y")) {
        const refazer = tecla === "y" || e.shiftKey;
        if (refazer ? !historico.podeRefazer : !historico.podeDesfazer) return;
        e.preventDefault();
        if (refazer) historico.refazer();
        else historico.desfazer();
        return;
      }
      if (ctrl) return;
      if (e.key === "Escape" && selecionadas.length) {
        e.preventDefault();
        setSelecionadas([]);
        return;
      }
      const passo = e.shiftKey ? PASSO_SETA_SHIFT_MM : PASSO_SETA_MM;
      const delta: Record<string, [number, number]> = {
        ArrowLeft: [-passo, 0],
        ArrowRight: [passo, 0],
        ArrowUp: [0, -passo],
        ArrowDown: [0, passo],
      };
      const d = delta[e.key];
      if (!d || !moveisSelecionadas.length) return;
      e.preventDefault();
      moverSelecionadas(d[0], d[1]);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [
    editavel,
    editando,
    algumDialogo,
    historico,
    selecionadas.length,
    moveisSelecionadas.length,
    moverSelecionadas,
  ]);

  /** Limpa só o conteúdo digitável; a tipografia vem da âncora. */
  const limparConteudoCriacao = useCallback(() => {
    setTextoNovo("");
    setTextoNegrito([]);
    setTextoSel({ start: 0, end: 0 });
    setTextoXMm(0);
    setTextoYMm(0);
    setTextoTemPos(false);
    setRedeLinhas([{ chave: redesCatalogo[0]?.chave ?? "instagram", valor: "" }]);
    setRedeEstilo(null);
    setRedeIconePt(null);
    setRedeXMm(0);
    setRedeYMm(0);
    setRedeTemPos(false);
    setPartidoXMm(0);
    setPartidoYMm(0);
    setPartidoTemPos(false);
  }, [redesCatalogo]);

  /**
   * Herda tipografia/alinhamento do campo em que o usuário abriu o menu
   * (região + extrasMeta), para o modal já nascer no mesmo padrão.
   */
  const aplicarEstiloDaAncora = useCallback(
    (regiao: ProvaPdfRegiao) => {
      const eid =
        regiao.extra_id ??
        (regiao.chave.startsWith("extra:") ? regiao.chave.slice(6) : null);
      const meta =
        (eid ? extrasMeta?.[eid] : undefined) ?? extrasMeta?.[regiao.chave];
      const tamanho = Math.max(
        4,
        Math.min(72, Number(meta?.tamanho_pt ?? regiao.tamanho_pt ?? 11) || 11),
      );
      const align_h = meta?.align_h ?? regiao.align_h ?? "esquerda";
      const align_v = meta?.align_v ?? regiao.align_v ?? "topo";
      setTextoTamanhoPt(tamanho);
      setTextoAlignH(align_h);
      setTextoAlignV(align_v);
      setRedeTamanhoPt(tamanho);
      setRedeAlignH(align_h);
      setRedeAlignV(align_v);
      setPartidoAlignH(align_h);
      setPartidoAlignV(align_v);
    },
    [extrasMeta],
  );

  /** Dados da logo do partido já na prova (reposicionar mantém modelo e tamanho). */
  const metaLogoPartido = useMemo(
    () =>
      Object.values(extrasMeta ?? {}).find(
        (m) => m.logo_altura_pt !== undefined || m.logo_id !== undefined,
      ),
    [extrasMeta],
  );

  const abrirPartidoDialog = useCallback(
    (ancora_chave: string, direcao: CampoExtraDirecao) => {
      setPartidoLogoId(metaLogoPartido?.logo_id ?? null);
      setPartidoAlturaPt(metaLogoPartido?.logo_altura_pt ?? LOGO_PARTIDO_ALTURA_PADRAO_PT);
      setPartidoDialog({ ancora_chave, direcao });
    },
    [metaLogoPartido],
  );

  const confirmarPartidoExtra = useCallback(() => {
    if (!partidoDialog || !onAdicionarCampoExtra) return;
    onAdicionarCampoExtra({
      tipo: "partido",
      ancora_chave: partidoDialog.ancora_chave,
      direcao: partidoDialog.direcao,
      logo_id: partidoLogoId,
      logo_altura_pt: partidoAlturaPt,
      align_h: partidoAlignH,
      align_v: partidoAlignV,
      x_pt: partidoTemPos ? mmParaPt(partidoXMm) : null,
      y_pt: partidoTemPos ? mmParaPt(partidoYMm) : null,
      negrito: [],
    });
    setPartidoDialog(null);
    limparConteudoCriacao();
  }, [
    partidoDialog,
    onAdicionarCampoExtra,
    partidoLogoId,
    partidoAlturaPt,
    partidoAlignH,
    partidoAlignV,
    partidoTemPos,
    partidoXMm,
    partidoYMm,
    limparConteudoCriacao,
  ]);

  const confirmarRedeExtra = useCallback(() => {
    if (!redeDialog || !onAdicionarCampoExtra || !redeLinhas.length) return;
    const redes = redeLinhas
      .map((r) => ({ chave: r.chave.trim().toLowerCase(), valor: r.valor.trim() }))
      .filter((r) => r.chave);
    if (!redes.length) return;
    const espelho = espelhoRedePrincipal(redes);
    onAdicionarCampoExtra({
      tipo: "rede",
      ancora_chave: redeDialog.ancora_chave,
      direcao: redeDialog.direcao,
      redes,
      rede_chave: espelho.rede_chave,
      rede_valor: espelho.rede_valor,
      estilo: redeEstilo,
      icone_pt: redeIconePt,
      tamanho_pt: redeTamanhoPt,
      align_h: redeAlignH,
      align_v: redeAlignV,
      x_pt: redeTemPos ? mmParaPt(redeXMm) : null,
      y_pt: redeTemPos ? mmParaPt(redeYMm) : null,
      negrito: [],
    });
    setRedeDialog(null);
    limparConteudoCriacao();
  }, [
    redeDialog,
    onAdicionarCampoExtra,
    redeLinhas,
    redeEstilo,
    redeIconePt,
    redeTamanhoPt,
    redeAlignH,
    redeAlignV,
    redeTemPos,
    redeXMm,
    redeYMm,
    limparConteudoCriacao,
  ]);

  const confirmarTextoExtra = useCallback(() => {
    if (!textoDialog || !onAdicionarCampoExtra) return;
    onAdicionarCampoExtra({
      tipo: "texto",
      ancora_chave: textoDialog.ancora_chave,
      direcao: textoDialog.direcao,
      texto: textoNovo,
      tamanho_pt: textoTamanhoPt,
      negrito: textoNegrito,
      align_h: textoAlignH,
      align_v: textoAlignV,
      x_pt: textoTemPos ? mmParaPt(textoXMm) : null,
      y_pt: textoTemPos ? mmParaPt(textoYMm) : null,
    });
    setTextoDialog(null);
    limparConteudoCriacao();
  }, [
    textoDialog,
    onAdicionarCampoExtra,
    textoNovo,
    textoTamanhoPt,
    textoNegrito,
    textoAlignH,
    textoAlignV,
    textoTemPos,
    textoXMm,
    textoYMm,
    limparConteudoCriacao,
  ]);

  const aplicarNegritoCriacao = useCallback(() => {
    const campo = textoCampoRef.current;
    if (!campo) return;
    const start = campo.selectionStart;
    const end = campo.selectionEnd;
    const [de, ate] = intervaloDoNegrito(start, end, textoNovo.length);
    setTextoNegrito(toggleNegritoRange(textoNegrito, de, ate, textoNovo.length));
    requestAnimationFrame(() => {
      campo.focus();
      campo.setSelectionRange(start, end);
      setTextoSel({ start, end });
    });
  }, [textoNovo, textoNegrito]);

  const calcGuides = useCallback(
    (pagina: number, area: [number, number, number, number], selfChave: string, caixa: Caixa) => {
      const others = todasRegioes.filter(
        (r) => r.pagina_saida === pagina && r.chave !== selfChave,
      );
      const edges = (a: [number, number, number, number]) => ({
        l: a[0],
        c: (a[0] + a[2]) / 2,
        r: a[2],
        t: a[1],
        m: (a[1] + a[3]) / 2,
        b: a[3],
      });
      const me = edges(area);
      const tol = GUIDE_TOLERANCE_PX / Math.max(caixa.width, 1);
      const v: number[] = [];
      const h: number[] = [];
      for (const o of others) {
        const e = edges(o.area);
        for (const [a, b] of [
          [me.l, e.l],
          [me.l, e.r],
          [me.r, e.l],
          [me.r, e.r],
          [me.c, e.c],
        ] as const) {
          if (Math.abs(a - b) <= tol) v.push(b);
        }
        for (const [a, b] of [
          [me.t, e.t],
          [me.t, e.b],
          [me.b, e.t],
          [me.b, e.b],
          [me.m, e.m],
        ] as const) {
          if (Math.abs(a - b) <= tol) h.push(b);
        }
      }
      setGuides({ v: [...new Set(v)], h: [...new Set(h)] });
    },
    [todasRegioes],
  );

  const [zoom, setZoom] = useState(1);
  const viewportRef = useRef<HTMLDivElement>(null);
  const [viewport, setViewport] = useState<Size>({ w: 0, h: 0 });
  const [naturais, setNaturais] = useState<Size[]>([]);

  useEffect(() => {
    setZoom(1);
    setNaturais([]);
  }, [modeloId, chaveComposicao, layout]);

  useLayoutEffect(() => {
    const el = viewportRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const { width, height } = entry.contentRect;
      setViewport({ w: Math.max(0, width), h: Math.max(0, height) });
    });
    ro.observe(el);
    setViewport({ w: el.clientWidth, h: el.clientHeight });
    return () => ro.disconnect();
  }, []);

  const registrarNatural = useCallback((indice: number, img: HTMLImageElement) => {
    const w = img.naturalWidth;
    const h = img.naturalHeight;
    if (!w || !h) return;
    setNaturais((prev) => {
      const next = prev.slice();
      while (next.length <= indice) next.push({ w: 0, h: 0 });
      if (next[indice]?.w === w && next[indice]?.h === h) return prev;
      next[indice] = { w, h };
      return next;
    });
  }, []);

  const tamanhosExibicao = useMemo(() => {
    return paginas.map((_, i) => {
      const nat = naturais[i];
      if (!nat?.w || !nat?.h) {
        return { w: undefined as number | undefined, h: undefined as number | undefined };
      }
      const size = tamanhoPaginaPrevia({
        natural: nat,
        viewport,
        layout,
        pageCount: paginas.length,
        zoom,
      });
      return size
        ? { w: size.w, h: size.h }
        : { w: undefined as number | undefined, h: undefined as number | undefined };
    });
  }, [paginas, naturais, viewport, layout, zoom]);

  // Caixa de cada imagem (frações da página → pixels).
  const imgRefs = useRef<Array<HTMLImageElement | null>>([]);
  const [caixas, setCaixas] = useState<Caixa[]>([]);
  const medir = useCallback(() => {
    setCaixas(
      imgRefs.current.map((img) => {
        if (!img) return { left: 0, top: 0, width: 0, height: 0 };
        return {
          left: img.offsetLeft + img.clientLeft,
          top: img.offsetTop + img.clientTop,
          width: img.clientWidth,
          height: img.clientHeight,
        };
      }),
    );
  }, []);
  const temImagem = paginas.length > 0;
  useLayoutEffect(() => {
    if (!temImagem || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(medir);
    for (const img of imgRefs.current) {
      if (!img) continue;
      ro.observe(img);
      if (img.parentElement) ro.observe(img.parentElement);
    }
    medir();
    return () => ro.disconnect();
  }, [medir, temImagem, paginas.length, zoom, tamanhosExibicao]);

  const onWheelZoom = useCallback((e: WheelEvent<HTMLDivElement>) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const delta = e.deltaY > 0 ? -ZOOM_STEP : ZOOM_STEP;
    setZoom((z) => clampZoom(z + delta));
  }, []);

  const caixaVazia: Caixa = { left: 0, top: 0, width: 0, height: 0 };
  const caixaEditada =
    regiaoEditada != null
      ? (caixas[regiaoEditada.pagina_saida] ?? caixaVazia)
      : null;

  const zoomLabel = `${Math.round(zoom * 100)}%`;

  return (
    <article
      ref={articleRef}
      className={cn(
        "flex h-full min-h-0 w-full flex-1 flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm",
        className,
      )}
      data-testid="papelaria-pdf-live-preview"
    >
      <header
        className="flex flex-wrap items-center justify-between gap-2 border-b border-sagra-border px-3 py-2"
        data-previa-manter-selecao
      >
        <div className="min-w-0">
          <h3 className="text-xs font-bold uppercase tracking-wide text-neutral-600">
            Prévia em tempo real
          </h3>
          <p className="text-xs text-neutral-500">
            {todasRegioes.length ? (
              <span className="inline-flex items-center gap-1">
                <Pencil className="size-2.5" aria-hidden />
                Clique seleciona · duplo clique edita · Ctrl+clique seleciona vários · setas movem
                (Shift = {PASSO_SETA_SHIFT_MM} mm) · Ctrl+Z desfaz · Ctrl+scroll dá zoom.
              </span>
            ) : (
              "Gerada a partir do PDF do modelo — igual à prova final. Ctrl+scroll para zoom."
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {moveisSelecionadas.length >= 2 && mesmaPagina ? (
            <div
              className="inline-flex items-center gap-0.5 rounded border border-sagra-border bg-neutral-50 p-0.5"
              role="toolbar"
              aria-label={`Alinhar ${moveisSelecionadas.length} itens selecionados`}
              data-testid="papelaria-previa-alinhar"
            >
              {BOTOES_ALINHAR.map(({ modo, rotulo, Icone }) => (
                <button
                  key={modo}
                  type="button"
                  className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue"
                  aria-label={rotulo}
                  title={rotulo}
                  onClick={() => aplicarAreas((a) => alinharAreas(a, modo))}
                >
                  <Icone className="size-3.5" aria-hidden />
                </button>
              ))}
              <span className="mx-0.5 h-4 w-px bg-sagra-border" aria-hidden />
              {(
                [
                  ["h", "Distribuir na horizontal", AlignHorizontalDistributeCenter],
                  ["v", "Distribuir na vertical", AlignVerticalDistributeCenter],
                ] as const
              ).map(([eixo, rotulo, Icone]) => (
                <button
                  key={eixo}
                  type="button"
                  className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue disabled:opacity-40"
                  aria-label={rotulo}
                  title={
                    moveisSelecionadas.length < 3 ? `${rotulo} (selecione 3 ou mais)` : rotulo
                  }
                  disabled={moveisSelecionadas.length < 3}
                  onClick={() => aplicarAreas((a) => distribuirAreas(a, eixo))}
                >
                  <Icone className="size-3.5" aria-hidden />
                </button>
              ))}
            </div>
          ) : null}
          {historico ? (
            <div className="inline-flex items-center gap-0.5 rounded border border-sagra-border bg-neutral-50 p-0.5">
              <button
                type="button"
                className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue disabled:opacity-40"
                aria-label="Desfazer"
                title="Desfazer (Ctrl+Z)"
                disabled={!historico.podeDesfazer}
                onClick={historico.desfazer}
              >
                <Undo2 className="size-3.5" aria-hidden />
              </button>
              <button
                type="button"
                className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue disabled:opacity-40"
                aria-label="Refazer"
                title="Refazer (Ctrl+Y)"
                disabled={!historico.podeRefazer}
                onClick={historico.refazer}
              >
                <Redo2 className="size-3.5" aria-hidden />
              </button>
            </div>
          ) : null}
          {editavel ? (
            <button
              type="button"
              className={cn(
                "inline-flex items-center gap-1 rounded border px-1.5 py-1 text-xs font-medium",
                margemVisivel
                  ? "border-rose-300 bg-rose-50 text-rose-700"
                  : "border-sagra-border bg-neutral-50 text-neutral-600 hover:text-secondary-blue",
              )}
              aria-pressed={margemVisivel}
              title={`Mostra a margem de segurança de ${MARGEM_SEGURANCA_MM} mm: textos fora dela correm risco no corte. Só na tela.`}
              onClick={() => setMargemVisivel((v) => !v)}
            >
              <Frame className="size-3" aria-hidden />
              Margem {MARGEM_SEGURANCA_MM} mm
            </button>
          ) : null}
          <div
            className="inline-flex items-center gap-0.5 rounded border border-sagra-border bg-neutral-50 p-0.5"
            data-testid="papelaria-previa-zoom"
          >
            <button
              type="button"
              className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue disabled:opacity-40"
              aria-label="Diminuir zoom"
              disabled={zoom <= ZOOM_MIN}
              onClick={() => setZoom((z) => clampZoom(z - ZOOM_STEP))}
            >
              <ZoomOut className="size-3.5" aria-hidden />
            </button>
            <span className="min-w-[2.75rem] text-center text-xs font-semibold tabular-nums text-neutral-700">
              {zoomLabel}
            </span>
            <button
              type="button"
              className="rounded p-1 text-neutral-600 hover:bg-white hover:text-secondary-blue disabled:opacity-40"
              aria-label="Aumentar zoom"
              disabled={zoom >= ZOOM_MAX}
              onClick={() => setZoom((z) => clampZoom(z + ZOOM_STEP))}
            >
              <ZoomIn className="size-3.5" aria-hidden />
            </button>
            <button
              type="button"
              className="ml-0.5 inline-flex items-center gap-1 rounded px-1.5 py-1 text-xs font-medium text-neutral-600 hover:bg-white hover:text-secondary-blue"
              aria-label="Ajustar à área"
              title="Ajustar à área"
              onClick={() => setZoom(1)}
            >
              <Maximize2 className="size-3" aria-hidden />
              Ajustar
            </button>
          </div>
          <span
            className={cn(
              "inline-flex items-center gap-1 text-xs text-neutral-500 transition-opacity",
              atualizando ? "opacity-100" : "opacity-0",
            )}
            aria-live="polite"
          >
            <Loader2 className="size-3 animate-spin" aria-hidden />
            Atualizando
          </span>
        </div>
      </header>

      <div
        ref={viewportRef}
        className="relative flex min-h-0 flex-1 flex-col items-center overflow-auto bg-slate-50 p-2"
        onWheel={onWheelZoom}
        data-testid="papelaria-previa-viewport"
      >
        {paginas.length ? (
          <div
            className={cn(
              "flex w-full items-start gap-4",
              layout === "row"
                ? "flex-row flex-wrap justify-center"
                : "flex-col items-center",
              zoom > 1 ? "min-w-max" : "max-w-full",
            )}
            data-layout={layout}
          >
            {paginas.map((src, i) => {
              const titulo = tituloPagina(i);
              const regioesPagina = regioesExibidas.filter((r) => r.pagina_saida === i);
              const apagadosPagina = apagadosDaPagina(todasRegioes, i);
              const caixa = caixas[i] ?? { left: 0, top: 0, width: 0, height: 0 };
              const size = tamanhosExibicao[i];
              return (
                <section
                  key={i}
                  className={cn(
                    "relative flex flex-col items-center gap-1",
                    layout === "row" && zoom <= 1 ? "min-w-0" : undefined,
                  )}
                  data-testid={`papelaria-previa-pagina-${i}`}
                >
                  <h4 className="w-full text-center text-xs font-semibold text-slate-600">
                    {titulo}
                  </h4>
                  <div className="relative inline-block">
                    <img
                      ref={(el) => {
                        imgRefs.current[i] = el;
                        if (el?.complete && el.naturalWidth) registrarNatural(i, el);
                      }}
                      src={src}
                      alt={`Prévia da página ${i + 1}`}
                      onLoad={(e) => {
                        registrarNatural(i, e.currentTarget);
                        medir();
                      }}
                      width={size?.w}
                      height={size?.h}
                      style={
                        size?.w && size?.h
                          ? { width: size.w, height: size.h }
                          : undefined
                      }
                      className={cn(
                        "rounded border border-slate-200 bg-white object-contain shadow-sm transition-opacity",
                        !size?.w &&
                          (layout === "row"
                            ? "max-h-full max-w-full w-auto"
                            : "max-h-full max-w-full"),
                        atualizando && "opacity-80",
                      )}
                    />
                    {(() => {
                      if (!margemVisivel || !editavel || !caixa.width) return null;
                      const ref = todasRegioes.find((r) => r.pagina_saida === i && r.page_w && r.page_h);
                      if (!ref) return null;
                      const mx = mmParaPt(MARGEM_SEGURANCA_MM) / ref.page_w!;
                      const my = mmParaPt(MARGEM_SEGURANCA_MM) / ref.page_h!;
                      return (
                        <div
                          aria-hidden
                          data-testid="papelaria-previa-margem"
                          className="pointer-events-none absolute border border-dashed border-rose-400/70"
                          style={estiloAreaFrac([mx, my, 1 - mx, 1 - my], caixa)}
                        />
                      );
                    })()}
                    {drag && drag.pagina === i && !drag.committed
                      ? [
                          ...guides.v.map((xf, gi) => (
                            <div
                              key={`gv-${gi}`}
                              data-testid="papelaria-extra-guide-v"
                              className="pointer-events-none absolute top-0 bottom-0 border-l border-dashed border-sky-500"
                              style={{ left: xf * caixa.width }}
                            />
                          )),
                          ...guides.h.map((yf, gi) => (
                            <div
                              key={`gh-${gi}`}
                              data-testid="papelaria-extra-guide-h"
                              className="pointer-events-none absolute left-0 right-0 border-t border-dashed border-sky-500"
                              style={{ top: yf * caixa.height }}
                            />
                          )),
                        ]
                      : null}
                    {drag &&
                    drag.pagina === i &&
                    drag.moved &&
                    drag.cropDataUrl ? (
                      <>
                        <div
                          aria-hidden
                          data-testid="papelaria-extra-tapa-origem"
                          className="pointer-events-none absolute z-[5] bg-white"
                          style={estiloAreaFrac(drag.orig, caixa)}
                        />
                        <img
                          aria-hidden
                          data-testid="papelaria-extra-clone"
                          src={drag.cropDataUrl}
                          alt=""
                          className="pointer-events-none absolute z-[25] object-fill"
                          style={estiloAreaFrac(drag.cur, caixa)}
                        />
                      </>
                    ) : null}
                    {regioesPagina.map((r) => {
                      const isExtra =
                        r.tipo === "campo_extra" ||
                        r.tipo === "rede_extra" ||
                        r.tipo === "partido_extra";
                      const isModeloPadrao = !isExtra && r.tipo !== "rede";
                      const extraId =
                        r.extra_id ?? (r.chave.startsWith("extra:") ? r.chave.slice(6) : null);
                      const area =
                        drag && drag.chave === r.chave
                          ? drag.cur
                          : (areasLocais[r.chave] ?? r.area);
                      const bloqueada = Boolean(r.bloquear_edicao);
                      const ativa = !bloqueada && r.chave === editando;
                      const selecionada = menuExtrasAtivo && selecionadas.includes(r.chave);
                      const arrastandoEsta = Boolean(drag && drag.chave === r.chave);
                      const outroArrasteAtivo = Boolean(drag && drag.chave !== r.chave);
                      const estiloArea = estiloAreaFrac(area, caixa);
                      const otimista =
                        extraId && conteudosOtimistas[extraId]
                          ? conteudosOtimistas[extraId]
                          : null;
                      const podeArrastarExtra =
                        isExtra && menuExtrasAtivo && Boolean(extraId) && Boolean(onMoverCampoExtra);
                      const podeArrastarModelo =
                        isModeloPadrao && editavel && Boolean(onMoverCampoModelo);
                      const podeArrastar = podeArrastarExtra || podeArrastarModelo;
                      // Logo do partido só é editada pelo operador (não no portal).
                      if (bloqueada || (r.tipo === "partido_extra" && !menuExtrasAtivo)) {
                        return (
                          <div
                            key={r.chave}
                            aria-hidden
                            title="Edição bloqueada nas configurações do modelo"
                            data-testid="papelaria-previa-regiao-bloqueada"
                            className="pointer-events-none absolute rounded-[2px]"
                            style={estiloArea}
                          />
                        );
                      }
                      const botaoProps = {
                        type: "button" as const,
                        "aria-label": r.tipo === "objeto" ? r.texto : `Editar texto: ${r.texto || r.marcador}`,
                        title: podeArrastar
                          ? menuExtrasAtivo
                            ? isExtra
                              ? "Arraste para mover · duplo clique para editar · botão direito para opções"
                              : "Arraste para mover · duplo clique para editar · botão direito para campos extras"
                            : "Arraste para mover · duplo clique para editar"
                          : menuExtrasAtivo
                            ? "Duplo clique para editar · botão direito para campos extras"
                            : r.editado
                              ? "Texto editado — duplo clique para alterar"
                              : "Duplo clique para editar",
                        "data-testid": "papelaria-previa-regiao",
                        "data-editado": r.editado ? ("true" as const) : undefined,
                        "aria-pressed": menuExtrasAtivo ? selecionada : undefined,
                        className: cn(
                          "peer absolute rounded-[2px] outline-1 outline-offset-1 transition-colors focus-visible:outline-2 focus-visible:outline-secondary-blue",
                          podeArrastar ? "cursor-grab active:cursor-grabbing" : "cursor-text",
                          arrastandoEsta && "z-20 cursor-grabbing",
                          outroArrasteAtivo && "pointer-events-none",
                          ativa
                            ? "bg-secondary-blue/10 outline outline-secondary-blue"
                            : selecionada
                              ? "bg-secondary-blue/15 outline outline-2 outline-secondary-blue"
                              : r.editado && !isExtra
                              ? "outline-dashed outline-amber-400/80 hover:bg-amber-100/30"
                              : "outline-dashed outline-transparent hover:bg-secondary-blue/5 hover:outline-secondary-blue/70",
                          arrastandoEsta && drag?.moved && "opacity-0",
                        ),
                        style: estiloArea,
                        onClick: (e: ReactMouseEvent) => {
                          if (drag?.moved) {
                            e.preventDefault();
                            e.stopPropagation();
                            return;
                          }
                          if (menuExtrasAtivo && (e.ctrlKey || e.shiftKey || e.metaKey)) {
                            setEditando(null);
                            setSelecionadas((prev) =>
                              prev.includes(r.chave) ? prev.filter((c) => c !== r.chave) : [...prev, r.chave],
                            );
                            return;
                          }
                          // Clique simples só seleciona; o editor abre no duplo clique.
                          setEditando(null);
                          setSelecionadas(menuExtrasAtivo ? [r.chave] : []);
                        },
                        onDoubleClick: (e: ReactMouseEvent) => {
                          if (drag?.moved || e.ctrlKey || e.shiftKey || e.metaKey) return;
                          setSelecionadas(menuExtrasAtivo ? [r.chave] : []);
                          setEditando(r.chave);
                        },
                        onPointerDown: podeArrastar
                          ? (e: ReactPointerEvent<HTMLButtonElement>) => {
                              // Ctrl/Shift+clique seleciona; não arrasta.
                              if (e.button !== 0 || e.ctrlKey || e.shiftKey || e.metaKey) return;
                              e.preventDefault();
                              e.stopPropagation();
                              // Arraste e edição não convivem.
                              setEditando(null);
                              try {
                                e.currentTarget.setPointerCapture(e.pointerId);
                              } catch {
                                /* jsdom / captura indisponível */
                              }
                              const orig = [...r.area] as AreaFrac;
                              const align_h = r.align_h ?? "esquerda";
                              const align_v = r.align_v ?? "topo";
                              const metaLocal =
                                (extraId ? extrasMeta?.[extraId] : undefined) ??
                                extrasMeta?.[r.chave];
                              setDrag({
                                chave: r.chave,
                                kind: isExtra ? "extra" : "modelo",
                                extraId: extraId ?? undefined,
                                pagina: i,
                                startX: e.clientX,
                                startY: e.clientY,
                                orig,
                                cur: orig,
                                pageW: r.page_w || 595,
                                pageH: r.page_h || 842,
                                moved: false,
                                committed: false,
                                align_h: metaLocal?.align_h ?? align_h,
                                align_v: metaLocal?.align_v ?? align_v,
                                cropDataUrl: null,
                              });
                            }
                          : undefined,
                        onPointerMove: podeArrastar
                          ? (e: ReactPointerEvent<HTMLButtonElement>) => {
                              setDrag((prev) => {
                                if (!prev || prev.chave !== r.chave || prev.committed) {
                                  return prev;
                                }
                                const dxPx = e.clientX - prev.startX;
                                const dyPx = e.clientY - prev.startY;
                                const moved =
                                  prev.moved ||
                                  Math.hypot(dxPx, dyPx) >= DRAG_THRESHOLD_PX;
                                if (!moved) return prev;
                                e.stopPropagation();
                                const dx = dxPx / caixa.width;
                                const dy = dyPx / caixa.height;
                                const [a0, a1, a2, a3] = prev.orig;
                                const w = a2 - a0;
                                const h = a3 - a1;
                                let nx0 = a0 + dx;
                                let ny0 = a1 + dy;
                                nx0 = Math.max(0, Math.min(1 - w, nx0));
                                ny0 = Math.max(0, Math.min(1 - h, ny0));
                                const cur: AreaFrac = [nx0, ny0, nx0 + w, ny0 + h];
                                calcGuides(i, cur, r.chave, caixa);
                                let cropDataUrl = prev.cropDataUrl;
                                if (!cropDataUrl) {
                                  const img = imgRefs.current[i];
                                  if (img) {
                                    const mascaras = regioesPagina
                                      .filter((o) => o.chave !== r.chave)
                                      .map((o) => o.area as AreaFrac)
                                      .filter((a) => intersecaoAreaFrac(prev.orig, a));
                                    cropDataUrl = cropRegiaoDaImagem(
                                      img,
                                      prev.orig,
                                      mascaras,
                                    );
                                  }
                                }
                                return { ...prev, cur, moved: true, cropDataUrl };
                              });
                            }
                          : undefined,
                        onPointerUp: podeArrastar
                          ? (e: ReactPointerEvent<HTMLButtonElement>) => {
                              try {
                                e.currentTarget.releasePointerCapture(e.pointerId);
                              } catch {
                                /* ignore */
                              }
                              e.stopPropagation();
                              setDrag((prev) => {
                                if (!prev || prev.chave !== r.chave) return prev;
                                setGuides({ v: [], h: [] });
                                if (!prev.moved) return null;
                                const ancora = ancoraPtDeAreaFrac(
                                  prev.cur,
                                  prev.pageW,
                                  prev.pageH,
                                  prev.align_h,
                                  prev.align_v,
                                );
                                if (prev.kind === "extra" && prev.extraId && onMoverCampoExtra) {
                                  onMoverCampoExtra({
                                    extraId: prev.extraId,
                                    x_pt: ancora.x_pt,
                                    y_pt: ancora.y_pt,
                                  });
                                } else if (prev.kind === "modelo" && onMoverCampoModelo) {
                                  if (r.grupo) confirmarArea(r, prev.cur);
                                  else
                                    onMoverCampoModelo({
                                      chave: prev.chave,
                                      x_pt: ancora.x_pt,
                                      y_pt: ancora.y_pt,
                                    });
                                }
                                // Mantém cur até !atualizando (sem snap-back).
                                return { ...prev, moved: true, committed: true };
                              });
                            }
                          : undefined,
                      };
                      const balaoCliente =
                        !arrastandoEsta && regiaoAlteradaPeloCliente(r, alteracoesCliente) ? (
                          <BalaoAlteradoCliente estiloArea={estiloArea} />
                        ) : null;
                      const overlayOtimista =
                        otimista &&
                        r.tipo === "campo_extra" &&
                        !(drag && drag.chave === r.chave && drag.moved) ? (
                          <>
                            <div
                              aria-hidden
                              className="pointer-events-none absolute bg-white"
                              style={estiloArea}
                              data-testid="papelaria-extra-tapa-conteudo"
                            />
                            <div
                              aria-hidden
                              data-testid="papelaria-extra-conteudo-otimista"
                              className="pointer-events-none absolute overflow-hidden whitespace-pre leading-none text-neutral-900"
                              style={{
                                ...estiloArea,
                                fontSize: `${Math.max(4, Math.min(72, otimista.tamanho_pt))}pt`,
                                fontFamily: fonteCssPreview(otimista.fonte ?? r.fonte),
                                textAlign:
                                  otimista.align_h === "centro"
                                    ? "center"
                                    : otimista.align_h === "direita"
                                      ? "right"
                                      : "left",
                              }}
                            >
                              {segmentosComNegrito(otimista.texto || " ", otimista.negrito).map(
                                (seg, si) => (
                                  <span
                                    key={si}
                                    style={{ fontWeight: seg.negrito ? 700 : 400 }}
                                  >
                                    {seg.texto}
                                  </span>
                                ),
                              )}
                            </div>
                          </>
                        ) : null;
                      if (!menuExtrasAtivo) {
                        return (
                          <div key={r.chave} className="contents">
                            {overlayOtimista}
                            <button {...botaoProps} />
                            {balaoCliente}
                          </div>
                        );
                      }
                      return (
                        <div key={r.chave} className="contents">
                          {overlayOtimista}
                          <ContextMenu
                            onOpenChange={(open) => {
                              if (open) {
                                // Editor (z-200) cobre o menu (z-50); fecha antes de abrir.
                                setEditando(null);
                              }
                            }}
                          >
                          <ContextMenuTrigger asChild>
                            <button
                              {...botaoProps}
                              onContextMenu={() => {
                                setEditando(null);
                                setSelecionadas((prev) => (prev.includes(r.chave) ? prev : [r.chave]));
                              }}
                            />
                          </ContextMenuTrigger>
                          <ContextMenuContent
                            className="z-[220] w-56"
                            data-testid="papelaria-previa-extras-menu"
                          >
                            {agrupaveis && selecionadas.includes(r.chave) && onAgruparTextos ? (
                              <>
                                <ContextMenuItem
                                  data-testid="papelaria-previa-agrupar"
                                  onSelect={() => {
                                    onAgruparTextos(regioesSelecionadas);
                                    setSelecionadas([]);
                                  }}
                                >
                                  Agrupar {regioesSelecionadas.length} campos
                                </ContextMenuItem>
                                <ContextMenuSeparator />
                              </>
                            ) : null}
                            {apagadosPagina.length && onRestaurarTexto ? (
                              <>
                                <ContextMenuItem
                                  data-testid="papelaria-previa-restaurar-apagados"
                                  onSelect={() => apagadosPagina.forEach((a) => onRestaurarTexto(a))}
                                >
                                  Restaurar campos apagados ({apagadosPagina.length})
                                </ContextMenuItem>
                                <ContextMenuSeparator />
                              </>
                            ) : null}
                            <ContextMenuLabel>Adicionar texto</ContextMenuLabel>
                            {DIRECOES_EXTRA.map((d) => (
                              <ContextMenuItem
                                key={`t-${d.id}`}
                                data-testid={`papelaria-extra-texto-${d.id}`}
                                onSelect={() => {
                                  limparConteudoCriacao();
                                  aplicarEstiloDaAncora(r);
                                  setTextoDialog({
                                    ancora_chave: r.chave,
                                    direcao: d.id,
                                  });
                                }}
                              >
                                {d.label}
                              </ContextMenuItem>
                            ))}
                            <ContextMenuSeparator />
                            <ContextMenuLabel>Adicionar rede social</ContextMenuLabel>
                            {DIRECOES_EXTRA.map((d) => (
                              <ContextMenuItem
                                key={`r-${d.id}`}
                                data-testid={`papelaria-extra-rede-${d.id}`}
                                onSelect={() => {
                                  limparConteudoCriacao();
                                  aplicarEstiloDaAncora(r);
                                  setRedeDialog({
                                    ancora_chave: r.chave,
                                    direcao: d.id,
                                  });
                                }}
                              >
                                {d.label}
                              </ContextMenuItem>
                            ))}
                            <ContextMenuSeparator />
                            <ContextMenuLabel>
                              {temLogoPartido ? "Mover logo do partido" : "Adicionar logo do partido"}
                            </ContextMenuLabel>
                            {partido ? (
                              DIRECOES_EXTRA.map((d) => (
                                <ContextMenuItem
                                  key={`p-${d.id}`}
                                  data-testid={`papelaria-extra-partido-${d.id}`}
                                  onSelect={() => {
                                    limparConteudoCriacao();
                                    aplicarEstiloDaAncora(r);
                                    abrirPartidoDialog(r.chave, d.id);
                                  }}
                                >
                                  {d.label}
                                </ContextMenuItem>
                              ))
                            ) : (
                              <ContextMenuItem disabled data-testid="papelaria-extra-partido-indisponivel">
                                Informe um partido cadastrado no campo Partido
                              </ContextMenuItem>
                            )}
                            {isModeloPadrao && onApagarTextos ? (
                              <>
                                <ContextMenuSeparator />
                                <ContextMenuItem
                                  data-testid="papelaria-previa-apagar"
                                  onSelect={() => {
                                    onApagarTextos(membrosDoGrupo(todasRegioes, r));
                                    setSelecionadas([]);
                                  }}
                                >
                                  Apagar (Delete)
                                </ContextMenuItem>
                              </>
                            ) : null}
                            {isExtra && extraId && onRemoverCampoExtra ? (
                              <>
                                <ContextMenuSeparator />
                                <ContextMenuItem
                                  data-testid="papelaria-extra-remover"
                                  onSelect={() => onRemoverCampoExtra(extraId)}
                                >
                                  Remover campo extra
                                </ContextMenuItem>
                              </>
                            ) : null}
                          </ContextMenuContent>
                        </ContextMenu>
                          {balaoCliente}
                        </div>
                      );
                    })}
                    {regiaoEditada &&
                    !regiaoEditada.bloquear_edicao &&
                    regiaoEditada.pagina_saida === i &&
                    onEditarTexto &&
                    caixaEditada ? (
                      <PapelariaTextoEditor
                        key={regiaoEditada.chave}
                        regiao={regiaoEditada}
                        redesCatalogo={redesCatalogo}
                        redesEstilos={redesEstilos}
                        partido={partido}
                        extraMeta={
                          (regiaoEditada.extra_id
                            ? extrasMeta?.[regiaoEditada.extra_id]
                            : undefined) ?? extrasMeta?.[regiaoEditada.chave]
                        }
                        ancora={() => {
                          const img = imgRefs.current[i];
                          if (!img) return null;
                          const r = img.getBoundingClientRect();
                          const x = r.left + img.clientLeft;
                          const y = r.top + img.clientTop;
                          const h = img.clientHeight || caixaEditada.height;
                          const w = img.clientWidth || caixaEditada.width;
                          const area =
                            drag && drag.chave === regiaoEditada.chave
                              ? drag.cur
                              : regiaoEditada.area;
                          return {
                            left: x + area[0] * w,
                            top: y + area[1] * h,
                            bottom: y + area[3] * h,
                          };
                        }}
                        onAplicar={(texto, meta) => {
                          if (grupoEditado && onEditarGrupo) {
                            setEditando(null);
                            onEditarGrupo(grupoEditado, texto, meta?.negrito ?? [], {
                              align_h: meta?.align_h,
                              align_v: meta?.align_v,
                            });
                            return;
                          }
                          const eid =
                            regiaoEditada.extra_id ??
                            (regiaoEditada.chave.startsWith("extra:")
                              ? regiaoEditada.chave.slice(6)
                              : null);
                          if (eid && regiaoEditada.tipo === "campo_extra" && meta) {
                            setConteudosOtimistas((prev) => ({
                              ...prev,
                              [eid]: {
                                texto,
                                tamanho_pt: meta.tamanho_pt ?? regiaoEditada.tamanho_pt ?? 11,
                                negrito: meta.negrito ?? [],
                                align_h: meta.align_h ?? "esquerda",
                                align_v: meta.align_v ?? "topo",
                                fonte: regiaoEditada.fonte,
                              },
                            }));
                          }
                          setEditando(null);
                          onEditarTexto(regiaoEditada, texto, meta);
                        }}
                        onRestaurar={
                          (regiaoEditada.editado ||
                            regiaoEditada.tipo === "rede" ||
                            regiaoEditada.tipo === "campo_extra" ||
                            regiaoEditada.tipo === "rede_extra" ||
                            regiaoEditada.tipo === "partido_extra") &&
                          onRestaurarTexto
                            ? () => {
                                setEditando(null);
                                // Restaurar um campo do grupo desfaz o grupo inteiro.
                                for (const r of grupoEditado ?? [regiaoEditada]) onRestaurarTexto(r);
                              }
                            : undefined
                        }
                        onCancelar={() => setEditando(null)}
                      />
                    ) : null}
                  </div>
                </section>
              );
            })}
          </div>
        ) : query.isError ? null : (
          <span className="m-auto inline-flex items-center gap-2 text-xs text-neutral-500">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            Gerando prévia…
          </span>
        )}
        {query.isError && !paginas.length ? (
          <p className="m-auto flex max-w-sm items-start gap-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden />
            {(query.error as Error)?.message || "Não foi possível gerar a prévia."}
          </p>
        ) : null}
      </div>

      {query.isError && paginas.length ? (
        <p className="flex items-start gap-1.5 border-t border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
          <AlertTriangle className="mt-px size-3 shrink-0" aria-hidden />
          {(query.error as Error)?.message || "Não foi possível atualizar a prévia."} Mostrando a última versão.
        </p>
      ) : null}
      {(query.isError ? [] : (exibida?.avisos ?? [])).map((aviso, i) => (
        <p key={i} className="border-t border-amber-200 bg-amber-50 px-3 py-1.5 text-xs text-amber-900">
          {aviso}
        </p>
      ))}

      {redeDialog ? (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Adicionar rede social"
          data-testid="papelaria-extra-rede-dialog"
          onClick={() => setRedeDialog(null)}
        >
          <div
            className="w-full max-w-md rounded-lg border border-sagra-border bg-white p-4 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-sm font-semibold text-neutral-800">Rede social extra</h3>
            <p className="mt-1 text-xs text-neutral-500">
              Uma ou várias redes, variante da logo e tipografia neste mesmo passo.
            </p>
            <PapelariaEstiloToolbar
              className="mt-3 border-b-0 pb-0"
              tamanhoPt={redeTamanhoPt}
              onTamanhoPt={setRedeTamanhoPt}
              align_h={redeAlignH}
              align_v={redeAlignV}
              onAlign={({ align_h, align_v }) => {
                setRedeAlignH(align_h);
                setRedeAlignV(align_v);
              }}
              mostrarIconePt
              iconePt={redeIconePt}
              onIconePt={setRedeIconePt}
              mostrarMm
              xMm={redeXMm}
              yMm={redeYMm}
              onXMm={(v) => {
                setRedeTemPos(true);
                setRedeXMm(v);
              }}
              onYMm={(v) => {
                setRedeTemPos(true);
                setRedeYMm(v);
              }}
            />
            <PapelariaRedeExtraEditor
              className="mt-3"
              redes={redeLinhas}
              onRedesChange={setRedeLinhas}
              estilo={redeEstilo}
              onEstiloChange={setRedeEstilo}
              catalogo={redesCatalogo}
              estilosDisponiveis={redesEstilos}
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded px-3 py-1.5 text-xs text-neutral-600 hover:bg-slate-100"
                onClick={() => setRedeDialog(null)}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="rounded bg-secondary-blue px-3 py-1.5 text-xs font-medium text-white hover:opacity-90"
                onClick={confirmarRedeExtra}
                disabled={!redeLinhas.some((r) => r.chave)}
              >
                Adicionar
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {partidoDialog ? (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Logo do partido"
          data-testid="papelaria-extra-partido-dialog"
          onClick={() => setPartidoDialog(null)}
        >
          <div
            className="w-full max-w-md rounded-lg border border-sagra-border bg-white p-4 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-sm font-semibold text-neutral-800">
              {temLogoPartido ? "Mover logo do partido" : "Logo do partido"}
            </h3>
            <p className="mt-1 text-xs text-neutral-500">
              Uma logo por prova, do partido informado no campo Partido. Escolha o modelo, a altura e o alinhamento.
            </p>
            <PapelariaEstiloToolbar
              className="mt-3 border-b-0 pb-0"
              tamanhoPt={11}
              onTamanhoPt={() => undefined}
              mostrarTamanho={false}
              align_h={partidoAlignH}
              align_v={partidoAlignV}
              onAlign={({ align_h, align_v }) => {
                setPartidoAlignH(align_h);
                setPartidoAlignV(align_v);
              }}
              mostrarMm
              xMm={partidoXMm}
              yMm={partidoYMm}
              onXMm={(v) => {
                setPartidoTemPos(true);
                setPartidoXMm(v);
              }}
              onYMm={(v) => {
                setPartidoTemPos(true);
                setPartidoYMm(v);
              }}
            />
            <PapelariaPartidoLogoEditor
              className="mt-3"
              partido={partido}
              logoId={partidoLogoId}
              onLogoId={setPartidoLogoId}
              alturaPt={partidoAlturaPt}
              onAlturaPt={setPartidoAlturaPt}
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded px-3 py-1.5 text-xs text-neutral-600 hover:bg-slate-100"
                onClick={() => setPartidoDialog(null)}
              >
                Cancelar
              </button>
              <button
                type="button"
                data-testid="papelaria-extra-partido-confirmar"
                className="rounded bg-secondary-blue px-3 py-1.5 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50"
                onClick={confirmarPartidoExtra}
                disabled={!partido?.logos.length}
              >
                {temLogoPartido ? "Mover" : "Adicionar"}
              </button>
            </div>
          </div>
        </div>
      ) : null}

      {textoDialog ? (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/40 p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Adicionar texto"
          data-testid="papelaria-extra-texto-dialog"
          onClick={() => setTextoDialog(null)}
        >
          <div
            className="w-full max-w-sm rounded-lg border border-sagra-border bg-white p-4 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-sm font-semibold text-neutral-800">Texto extra</h3>
            <p className="mt-1 text-xs text-neutral-500">
              Digite o texto e configure tipografia/alinhamento neste mesmo passo.
            </p>
            <PapelariaEstiloToolbar
              className="mt-3 border-b-0 pb-0"
              tamanhoPt={textoTamanhoPt}
              onTamanhoPt={setTextoTamanhoPt}
              align_h={textoAlignH}
              align_v={textoAlignV}
              onAlign={({ align_h, align_v }) => {
                setTextoAlignH(align_h);
                setTextoAlignV(align_v);
              }}
              mostrarNegrito
              negritoAtivo={selecaoEstaEmNegrito(
                textoNegrito,
                ...intervaloDoNegrito(textoSel.start, textoSel.end, textoNovo.length),
                textoNovo.length,
              )}
              onNegrito={aplicarNegritoCriacao}
              mostrarMm
              xMm={textoXMm}
              yMm={textoYMm}
              onXMm={(v) => {
                setTextoTemPos(true);
                setTextoXMm(v);
              }}
              onYMm={(v) => {
                setTextoTemPos(true);
                setTextoYMm(v);
              }}
            />
            <label className="mt-3 block text-xs font-medium text-neutral-700">
              Texto
              <textarea
                ref={textoCampoRef}
                className="mt-0.5 w-full rounded border border-sagra-border px-2 py-1.5 text-sm"
                rows={3}
                value={textoNovo}
                onChange={(e) => {
                  const { value, selectionStart } = e.target;
                  setTextoNegrito((prev) => ajustarNegrito(prev, textoNovo, value, selectionStart));
                  setTextoNovo(value);
                }}
                onSelect={(e) =>
                  setTextoSel({
                    start: e.currentTarget.selectionStart,
                    end: e.currentTarget.selectionEnd,
                  })
                }
                autoFocus
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault();
                    confirmarTextoExtra();
                  }
                  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
                    e.preventDefault();
                    aplicarNegritoCriacao();
                  }
                  if (e.key === "Escape") setTextoDialog(null);
                }}
              />
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                className="rounded px-3 py-1.5 text-xs text-neutral-600 hover:bg-slate-100"
                onClick={() => setTextoDialog(null)}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="rounded bg-secondary-blue px-3 py-1.5 text-xs font-medium text-white hover:opacity-90"
                onClick={confirmarTextoExtra}
              >
                Adicionar
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </article>
  );
}

/**
 * Balão «Esse campo foi alterado pelo cliente» sobre a região da prévia. É só
 * um aviso de tela (a prova é gerada no servidor a partir dos dados). Some ao
 * passar o mouse no campo, para não esconder o texto de cima. Fica logo depois
 * do botão da região (`peer`).
 */
function BalaoAlteradoCliente({ estiloArea }: { estiloArea: CSSProperties }) {
  return (
    <>
      <div
        aria-hidden
        className="pointer-events-none absolute z-[6] rounded-[2px] outline outline-1 outline-offset-1 outline-amber-500 peer-hover:outline-transparent"
        style={estiloArea}
      />
      <div
        role="note"
        data-testid="papelaria-balao-alterado-cliente"
        className="pointer-events-none absolute z-[7] -translate-y-full pb-1 transition-opacity peer-hover:opacity-0 peer-focus-visible:opacity-0"
        style={{ left: estiloArea.left, top: estiloArea.top }}
      >
        <span className="relative block whitespace-nowrap rounded bg-amber-500 px-1.5 py-0.5 text-xs font-semibold leading-tight text-white shadow-sm">
          Esse campo foi alterado pelo cliente
          <span
            aria-hidden
            className="absolute left-2 top-full border-x-4 border-t-4 border-x-transparent border-t-amber-500"
          />
        </span>
      </div>
    </>
  );
}
