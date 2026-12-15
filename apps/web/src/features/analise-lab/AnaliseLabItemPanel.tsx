import { MousePointerClick, Trash2, Unlink, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import type {
  AnaliseLabItem,
  AnaliseLabItemEscopo,
  AnaliseLabItemProvidencia,
  AnaliseLabMark,
  UpdateAnaliseLabItemPayload,
  UpdateAnaliseLabMarkPayload,
} from "@/api/analiseLab";
import { ANALISE_LAB_PROBLEMA_TIPOS } from "@/api/analiseLab";
import { AnaliseHtmlEditor } from "@/features/analise/components/AnaliseHtmlEditor";
import {
  AnaliseLabMarkCompactEditor,
  type MarkSaveState,
} from "./AnaliseLabMarkCompactEditor";
import {
  buildItemPanelDirtySnapshot,
  confirmDiscardUnsavedChanges,
  shouldReportItemPanelDirty,
  type ItemPanelDirtySnapshot,
} from "./analiseLabItemPanelDirty";
import { labelTipo } from "./analiseLabLabels";
import {
  itemPanelPageSpecError,
  itemPanelScope,
  markScopeLabel,
} from "./analiseLabPageSpec";
import {
  PROVIDENCIA_TIPO_LIVRE,
  stripAutorizarDraft,
  type ProvidenciaDraft,
} from "./analiseLabProvidencias";
import { AnaliseLabToolPalette } from "./AnaliseLabToolPalette";
import type { AnaliseLabTool } from "./AnaliseLabMarkTools";

export type AnaliseLabItemPanelMode = "edit" | "register";

export interface AnaliseLabItemPanelModel {
  id?: number;
  titulo: string;
  htmlSnapshot: string;
  obs?: string | null;
  componente: string;
  escopo: AnaliseLabItemEscopo | string;
  pagina: number;
  paginas?: string | null;
  resolucaoObrigatoria?: boolean;
  corrigidoSefoc?: boolean;
  obsCorrecaoSefoc?: string | null;
  idProblemaPadrao?: number | null;
  idProblemaLab?: number | null;
  notaInterna?: string | null;
  providencias?: AnaliseLabItemProvidencia[];
}

interface AnaliseLabItemPanelProps {
  item: AnaliseLabItemPanelModel;
  mode?: AnaliseLabItemPanelMode;
  marks: AnaliseLabMark[];
  busy?: boolean;
  onSave: (payload: UpdateAnaliseLabItemPayload) => void;
  onSaveProvidencias?: (rows: ProvidenciaDraft[]) => void;
  onProvidenciasChange?: (rows: ProvidenciaDraft[]) => void;
  onClose: () => void;
  onDelete?: () => void;
  /** Notifica o pai se há alterações não salvas (para troca de item / close externo). */
  onDirtyChange?: (dirty: boolean) => void;
  onUnlinkMark?: (markId: number) => void;
  onDeleteMark?: (markId: number) => void;
  /** Spec de páginas controlado pelo pai (modo de seleção por clique). */
  pageSpecOverride?: string | null;
  onPageSpecChange?: (spec: string) => void;
  pagePickActive?: boolean;
  onTogglePagePick?: (currentSpec: string) => void;
  allPagesSpec?: string;
  onPayloadChange?: (payload: UpdateAnaliseLabItemPayload) => void;
  /** Paleta de marcas abaixo do HTML. */
  tool?: AnaliseLabTool;
  onToolChange?: (tool: AnaliseLabTool) => void;
  markToolsSlot?: ReactNode;
  /** Editor compacto da marca selecionada (abaixo da paleta). */
  selectedMark?: AnaliseLabMark | null;
  markAllPagesSpec?: string;
  onUpdateMark?: (markId: number, payload: UpdateAnaliseLabMarkPayload) => void;
  markSaveState?: MarkSaveState;
  onDeleteSelectedMark?: () => void;
}

function toProvidenciaDrafts(
  rows: AnaliseLabItemProvidencia[] | undefined,
): ProvidenciaDraft[] {
  const mapped = (rows ?? []).map((p, i) => ({
    key: String(p.id),
    id: p.id,
    texto: p.texto,
    tipo: p.tipo,
    ordem: p.ordem ?? i,
    selecionada: p.selecionada,
    origem: p.origem,
  }));
  return stripAutorizarDraft(mapped);
}

function buildPayload(args: {
  titulo: string;
  html: string;
  obs: string;
  componente: string;
  pageSpec: string;
  resolucaoObrigatoria: boolean;
  corrigidoSefoc: boolean;
  obsCorrecaoSefoc: string;
  isRegister: boolean;
  fallbackPagina: number;
  fileScope: boolean;
}): UpdateAnaliseLabItemPayload {
  const scope = itemPanelScope(
    args.pageSpec,
    args.fallbackPagina,
    args.fileScope,
  );
  const payload: UpdateAnaliseLabItemPayload = {
    titulo: args.titulo,
    html_snapshot: args.html,
    obs: args.obs || null,
    componente: args.componente,
    escopo: scope.escopo,
    pagina: scope.pagina,
    paginas: scope.paginas,
    resolucao_obrigatoria: args.resolucaoObrigatoria,
    corrigido_sefoc: args.isRegister ? false : args.corrigidoSefoc,
    obs_correcao_sefoc:
      !args.isRegister && args.corrigidoSefoc
        ? args.obsCorrecaoSefoc || null
        : null,
  };
  return payload;
}

export function AnaliseLabItemPanel({
  item,
  mode = "edit",
  marks,
  busy,
  onSave,
  onSaveProvidencias,
  onProvidenciasChange,
  onClose,
  onDelete,
  onDirtyChange,
  onUnlinkMark,
  onDeleteMark,
  pageSpecOverride = null,
  onPageSpecChange,
  pagePickActive = false,
  onTogglePagePick,
  allPagesSpec = "",
  onPayloadChange,
  tool,
  onToolChange,
  markToolsSlot,
  selectedMark = null,
  markAllPagesSpec = "",
  onUpdateMark,
  markSaveState = "idle",
  onDeleteSelectedMark,
}: AnaliseLabItemPanelProps) {
  const isRegister = mode === "register";
  const [titulo, setTitulo] = useState(item.titulo);
  const [html, setHtml] = useState(item.htmlSnapshot || "");
  const [obs, setObs] = useState(item.obs || "");
  const [escopo, setEscopo] = useState<AnaliseLabItemEscopo>(
    (item.escopo as AnaliseLabItemEscopo) || "pagina",
  );
  const [localPageSpec, setLocalPageSpec] = useState(
    item.paginas || (item.pagina > 0 ? String(item.pagina) : ""),
  );
  const baselineRef = useRef<ItemPanelDirtySnapshot | null>(null);
  const skipBaselineOnceRef = useRef(false);
  /** True só após o técnico alterar um campo (ignora normalização do HTML no load). */
  const userEditedRef = useRef(false);
  const htmlInteractiveRef = useRef(false);
  const touch = () => {
    userEditedRef.current = true;
  };
  const [pagesTouched, setPagesTouched] = useState(false);
  const pageSpec = pageSpecOverride ?? localPageSpec;
  const setPageSpec = (value: string) => {
    touch();
    setPagesTouched(true);
    setLocalPageSpec(value);
    onPageSpecChange?.(value);
  };
  const [componente, setComponente] = useState(item.componente);
  const [providencias, setProvidencias] = useState<ProvidenciaDraft[]>(() =>
    toProvidenciaDrafts(item.providencias),
  );
  const [resolucaoObrigatoria, setResolucaoObrigatoria] = useState(
    Boolean(item.resolucaoObrigatoria),
  );
  const [corrigidoSefoc, setCorrigidoSefoc] = useState(
    Boolean(item.corrigidoSefoc),
  );
  const [obsCorrecaoSefoc, setObsCorrecaoSefoc] = useState(
    item.obsCorrecaoSefoc || "",
  );

  useEffect(() => {
    setTitulo(item.titulo);
    setHtml(item.htmlSnapshot || "");
    setObs(item.obs || "");
    setEscopo((item.escopo as AnaliseLabItemEscopo) || "pagina");
    setLocalPageSpec(
      item.paginas || (item.pagina > 0 ? String(item.pagina) : ""),
    );
    setComponente(item.componente);
    setProvidencias(toProvidenciaDrafts(item.providencias));
    setResolucaoObrigatoria(Boolean(item.resolucaoObrigatoria));
    setCorrigidoSefoc(Boolean(item.corrigidoSefoc));
    setObsCorrecaoSefoc(item.obsCorrecaoSefoc || "");
    setPagesTouched(false);
    skipBaselineOnceRef.current = true;
    userEditedRef.current = false;
    htmlInteractiveRef.current = false;
  }, [item.id, item.idProblemaLab]);

  const currentSnapshot = useMemo(
    () =>
      buildItemPanelDirtySnapshot({
        titulo,
        html,
        obs,
        componente,
        escopo,
        pageSpec,
        resolucaoObrigatoria,
        corrigidoSefoc,
        obsCorrecaoSefoc,
        providencias,
      }),
    [
      titulo,
      html,
      obs,
      componente,
      escopo,
      pageSpec,
      resolucaoObrigatoria,
      corrigidoSefoc,
      obsCorrecaoSefoc,
      providencias,
    ],
  );

  useEffect(() => {
    // Enquanto o técnico não editou, reancora o baseline (HTML do editor etc.).
    if (
      skipBaselineOnceRef.current ||
      baselineRef.current == null ||
      !userEditedRef.current
    ) {
      baselineRef.current = currentSnapshot;
      skipBaselineOnceRef.current = false;
      onDirtyChange?.(false);
      return;
    }
    onDirtyChange?.(
      shouldReportItemPanelDirty(true, baselineRef.current, currentSnapshot),
    );
  }, [currentSnapshot, onDirtyChange]);

  const requestClose = () => {
    if (
      shouldReportItemPanelDirty(
        userEditedRef.current,
        baselineRef.current,
        currentSnapshot,
      ) &&
      !confirmDiscardUnsavedChanges()
    ) {
      return;
    }
    onDirtyChange?.(false);
    onClose();
  };

  const allPagesActive =
    Boolean(allPagesSpec) && pageSpec.trim() === allPagesSpec.trim();

  const fileScope = escopo === "arquivo";
  const pageError = useMemo(
    () => itemPanelPageSpecError(pageSpec, { fileScope, pagePickActive }),
    [pageSpec, fileScope, pagePickActive],
  );
  // Campo vazio ainda não tocado: orienta em cinza em vez de abrir o painel com erro vermelho.
  const pageErrorIsHint = Boolean(pageError) && !pagesTouched && !pageSpec.trim();

  const linkedMarks = useMemo(
    () => (item.id == null ? [] : marks.filter((m) => m.itemId === item.id)),
    [item.id, marks],
  );

  useEffect(() => {
    if (!onPayloadChange) return;
    onPayloadChange(
      buildPayload({
        titulo,
        html,
        obs,
        componente,
        pageSpec,
        resolucaoObrigatoria,
        corrigidoSefoc,
        obsCorrecaoSefoc,
        isRegister,
        fallbackPagina: item.pagina || 1,
        fileScope,
      }),
    );
  }, [
    fileScope,
    onPayloadChange,
    titulo,
    html,
    obs,
    componente,
    pageSpec,
    resolucaoObrigatoria,
    corrigidoSefoc,
    obsCorrecaoSefoc,
    isRegister,
    item.pagina,
  ]);

  useEffect(() => {
    onProvidenciasChange?.(providencias);
  }, [onProvidenciasChange, providencias]);

  const pagePickButton = onTogglePagePick ? (
    <button
      type="button"
      title="Selecionar páginas clicando no documento"
      aria-label="Selecionar páginas clicando no documento"
      aria-pressed={pagePickActive}
      onClick={() => {
        touch();
        onTogglePagePick(pageSpec);
      }}
      className={
        pagePickActive
          ? "inline-flex size-8 shrink-0 items-center justify-center rounded border border-sky-500 bg-sky-50 text-sky-700"
          : "sagra-btn sagra-btn--outline sagra-btn--icon"
      }
    >
      <MousePointerClick className="size-4 shrink-0" aria-hidden />
    </button>
  ) : null;

  return (
    <aside className="flex w-[360px] shrink-0 xl:w-[380px] 2xl:w-[460px] flex-col gap-2 overflow-y-auto border-r border-sagra-border bg-white p-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase text-neutral-600">
          {isRegister ? "Novo problema" : "Problema"}
        </h2>
        <button
          type="button"
          title="Fechar painel"
          aria-label="Fechar painel"
          className="-mr-1 inline-flex size-8 items-center justify-center rounded text-neutral-500 hover:bg-neutral-100 hover:text-neutral-800"
          onClick={requestClose}
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>

      {/* Campos ocultos temporariamente — mantidos no estado / payload.
      <label className="flex flex-col gap-1 text-xs text-neutral-600">
        Título
        <input
          value={titulo}
          onChange={(e) => setTitulo(e.target.value)}
          className="rounded border border-sagra-border px-2 py-1.5"
        />
      </label>

      <label className="flex flex-col gap-1 text-xs text-neutral-600">
        Componente
        <select
          value={componente}
          onChange={(e) => setComponente(e.target.value)}
          className="rounded border border-sagra-border px-2 py-1.5"
        >
          <option value="Capa">Capa</option>
          <option value="Miolo">Miolo</option>
          <option value="Arq. Único">Arq. Único</option>
        </select>
      </label>

      <label className="flex flex-col gap-1 text-xs text-neutral-600">
        Escopo
        <select
          value={escopo}
          onChange={(e) => setEscopo(e.target.value as AnaliseLabItemEscopo)}
          className="rounded border border-sagra-border px-2 py-1.5"
        >
          <option value="pagina">Página atual / única</option>
          <option value="paginas">Várias páginas</option>
          <option value="arquivo">Arquivo / componente inteiro</option>
        </select>
      </label>
      */}

      <div className="flex flex-col gap-1 text-xs text-neutral-600">
        <span>Páginas</span>
        <div className="flex items-center gap-1">
          <input
            value={pageSpec}
            onChange={(e) => setPageSpec(e.target.value)}
            placeholder={fileScope ? "Arquivo inteiro" : "1-15,20,23"}
            disabled={allPagesActive}
            className="min-w-0 flex-1 rounded border border-sagra-border px-2 py-1.5 disabled:bg-neutral-50"
          />
          {pagePickButton}
          {allPagesSpec ? (
            <label className="flex shrink-0 items-center gap-1 text-xs text-neutral-700">
              <input
                type="checkbox"
                checked={allPagesActive}
                onChange={(e) => {
                  if (e.target.checked) {
                    touch();
                    setPageSpec(allPagesSpec);
                    if (pagePickActive) onTogglePagePick?.(pageSpec);
                  } else {
                    setPageSpec("");
                  }
                }}
              />
              Todas as páginas
            </label>
          ) : null}
        </div>
        {pagePickActive ? (
          <span className="text-xs text-sky-700">
            Clique nas páginas do documento para incluir ou remover.
          </span>
        ) : null}
        {fileScope && !pageSpec.trim() && !pagePickActive ? (
          <span className="text-xs text-neutral-500">
            Vale para o arquivo inteiro. Informe páginas só se quiser restringir.
          </span>
        ) : null}
        {pageError ? (
          <span
            className={
              pageErrorIsHint
                ? "text-xs text-neutral-500"
                : "text-xs text-sagra-danger"
            }
          >
            {pageError}
          </span>
        ) : null}
      </div>

      <div
        // shrink-0: não ceder altura às providências; acima de metade da coluna, rola por dentro.
        className="min-h-32 max-h-[50%] shrink-0 overflow-auto rounded border border-sagra-border"
        onFocusCapture={() => {
          htmlInteractiveRef.current = true;
        }}
      >
        <AnaliseHtmlEditor
          html={html}
          onChange={(next) => {
            setHtml(next);
            if (htmlInteractiveRef.current) touch();
          }}
          readOnly={busy}
          itemTitulo={titulo}
        />
      </div>

      {tool != null && onToolChange ? (
        <div className="space-y-1.5 rounded border border-sagra-border bg-neutral-50 p-2">
          <h3 className="text-xs font-semibold uppercase text-neutral-600">
            Marcas
          </h3>
          <AnaliseLabToolPalette
            tool={tool}
            onToolChange={onToolChange}
            busy={busy}
          />
          {markToolsSlot}
          {selectedMark &&
          tool === "select" &&
          onUpdateMark &&
          onDeleteSelectedMark ? (
            <AnaliseLabMarkCompactEditor
              mark={selectedMark}
              allPagesSpec={markAllPagesSpec}
              busy={busy}
              saveState={markSaveState}
              onSave={(payload) => onUpdateMark(selectedMark.id, payload)}
              onDelete={onDeleteSelectedMark}
            />
          ) : null}
        </div>
      ) : null}

      <label className="flex flex-col gap-1 text-xs text-neutral-600">
        Observação
        <textarea
          value={obs}
          onChange={(e) => {
            touch();
            setObs(e.target.value);
          }}
          rows={2}
          className="rounded border border-sagra-border px-2 py-1.5"
        />
      </label>

      {item.notaInterna ? (
        <div className="rounded border border-sagra-danger/40 bg-red-50 px-2 py-1.5 text-xs text-sagra-danger">
          <p className="font-semibold">Nota interna (SEFOC) — não vai ao cliente</p>
          <p className="whitespace-pre-wrap">{item.notaInterna}</p>
        </div>
      ) : null}

      <div className="space-y-2 rounded border border-sagra-border bg-neutral-50 p-2 text-xs">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase text-neutral-600">
            Providências
          </h3>
          <label className="flex items-center gap-1.5 text-xs font-medium text-neutral-700">
            <input
              type="checkbox"
              checked={resolucaoObrigatoria}
              disabled={busy}
              onChange={(e) => {
                touch();
                setResolucaoObrigatoria(e.target.checked);
              }}
            />
            Resolução obrigatória
          </label>
        </div>
        <ul className="space-y-1.5">
          {providencias.map((row) => {
            return (
              <li
                key={row.key}
                className="flex items-start gap-1.5 rounded border border-sagra-border bg-white px-1.5 py-1"
              >
                <input
                  type="checkbox"
                  className="mt-1"
                  checked={row.selecionada}
                  disabled={busy}
                  title="Incluir no registro"
                  onChange={(e) => {
                    touch();
                    const checked = e.target.checked;
                    setProvidencias((prev) =>
                      prev.map((p) =>
                        p.key === row.key
                          ? { ...p, selecionada: checked }
                          : p,
                      ),
                    );
                  }}
                />
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                {tipoLabel(row.tipo) ? (
                  <span className="text-[10px] font-medium uppercase text-neutral-500">
                    {tipoLabel(row.tipo)}
                  </span>
                ) : null}
                <textarea
                  value={row.texto}
                  disabled={busy}
                  rows={Math.min(
                    6,
                    Math.max(2, (row.texto || "").split(/\n/).length, Math.ceil((row.texto || "").length / 42)),
                  )}
                  className="min-w-0 flex-1 resize-y rounded border border-sagra-border px-1.5 py-1 text-xs leading-snug whitespace-pre-wrap break-words disabled:bg-neutral-50"
                  onChange={(e) => {
                    touch();
                    const texto = e.target.value;
                    setProvidencias((prev) =>
                      prev.map((p) =>
                        p.key === row.key ? { ...p, texto } : p,
                      ),
                    );
                  }}
                />
                </div>
                <button
                  type="button"
                  className="inline-flex size-6 shrink-0 items-center justify-center rounded text-sagra-danger hover:bg-red-50 disabled:opacity-50"
                  disabled={busy}
                  title="Remover providência"
                  aria-label="Remover providência"
                  onClick={() => {
                    touch();
                    setProvidencias((prev) =>
                      prev.filter((p) => p.key !== row.key),
                    );
                  }}
                >
                  ×
                </button>
              </li>
            );
          })}
        </ul>
        <button
          type="button"
          disabled={busy}
          className="rounded border border-sagra-border bg-white px-2 py-1 text-xs font-medium text-secondary-blue hover:bg-blue-50"
          onClick={() => {
            touch();
            setProvidencias((prev) =>
              stripAutorizarDraft([
                ...prev,
                {
                  key: `new-${Date.now()}`,
                  texto: "",
                  tipo: PROVIDENCIA_TIPO_LIVRE,
                  ordem: prev.length,
                  selecionada: true,
                  origem: "manual",
                },
              ]),
            );
          }}
        >
          Adicionar providência
        </button>
        {!isRegister ? (
          <>
            <label className="flex items-center gap-2 text-neutral-700">
              <input
                type="checkbox"
                checked={corrigidoSefoc}
                onChange={(e) => {
                  touch();
                  setCorrigidoSefoc(e.target.checked);
                }}
                disabled={busy}
              />
              Corrigido (controle interno)
            </label>
            {corrigidoSefoc ? (
              <label className="flex flex-col gap-1 text-neutral-600">
                Observação da correção (interno)
                <textarea
                  value={obsCorrecaoSefoc}
                  onChange={(e) => {
                    touch();
                    setObsCorrecaoSefoc(e.target.value);
                  }}
                  rows={2}
                  className="rounded border border-sagra-border bg-white px-2 py-1.5"
                  disabled={busy}
                />
              </label>
            ) : null}
          </>
        ) : null}
      </div>

      {!isRegister ? (
        <div className="space-y-1.5 rounded border border-sagra-border bg-neutral-50 p-2">
          <h3 className="text-xs font-semibold uppercase text-neutral-600">
            Marca vinculada
          </h3>
          {linkedMarks.length ? (
            <ul className="space-y-0.5 text-xs">
              {linkedMarks.map((m) => (
                <li
                  key={m.id}
                  className="flex items-center gap-1 rounded bg-white px-1 py-0.5"
                >
                  <span className="min-w-0 flex-1 truncate">
                    {labelTipo(m.tipo)}
                    {m.rotulo ? ` · ${m.rotulo}` : ""}
                    {` · ${markScopeLabel(m)}`}
                  </span>
                  {onUnlinkMark ? (
                    <button
                      type="button"
                      className="text-neutral-500 hover:text-neutral-800"
                      title="Desvincular"
                      disabled={busy}
                      onClick={() => onUnlinkMark(m.id)}
                    >
                      <Unlink className="size-3" aria-hidden />
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className="text-sagra-danger"
                    title="Excluir marca"
                    disabled={busy}
                    onClick={() => onDeleteMark?.(m.id)}
                  >
                    ×
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-neutral-500">Nenhuma marca vinculada.</p>
          )}
        </div>
      ) : null}

      {/* Rodapé fixo: Salvar sempre visível; Excluir afastado à esquerda. */}
      <div className="sticky bottom-0 -mx-3 -mb-3 mt-auto flex items-center gap-3 border-t border-sagra-border bg-white px-3 py-2">
        {!isRegister && onDelete ? (
          <button
            type="button"
            disabled={busy}
            className="inline-flex h-8 items-center gap-1 rounded px-1.5 text-xs font-medium text-sagra-danger hover:bg-red-50 disabled:opacity-50"
            onClick={() => {
              if (
                window.confirm(
                  "Excluir este problema técnico e todas as marcas vinculadas?",
                )
              ) {
                onDelete();
              }
            }}
          >
            <Trash2 className="size-3.5" aria-hidden />
            Excluir
          </button>
        ) : null}
        <button
          type="button"
          disabled={
            busy || Boolean(pageError) || (!pageSpec.trim() && !fileScope)
          }
          className="ml-auto min-w-36 sagra-btn sagra-btn--secondary sagra-btn--md"
          onClick={() => {
            const payload = buildPayload({
              titulo,
              html,
              obs,
              componente,
              pageSpec,
              resolucaoObrigatoria,
              corrigidoSefoc,
              obsCorrecaoSefoc,
              isRegister,
              fallbackPagina: item.pagina || 1,
              fileScope,
            });
            onSaveProvidencias?.(providencias);
            onSave(payload);
          }}
        >
          {isRegister ? "Registrar" : "Salvar"}
        </button>
      </div>
    </aside>
  );
}

function tipoLabel(tipo: string | undefined): string | undefined {
  return ANALISE_LAB_PROBLEMA_TIPOS.find((t) => t.value === tipo)?.label;
}

export function toPanelModel(item: AnaliseLabItem): AnaliseLabItemPanelModel {
  return {
    id: item.id,
    titulo: item.titulo,
    htmlSnapshot: item.htmlSnapshot,
    obs: item.obs,
    componente: item.componente,
    escopo: item.escopo,
    pagina: item.pagina,
    paginas: item.paginas,
    resolucaoObrigatoria: item.resolucaoObrigatoria,
    corrigidoSefoc: item.corrigidoSefoc,
    obsCorrecaoSefoc: item.obsCorrecaoSefoc,
    idProblemaPadrao: item.idProblemaPadrao,
    idProblemaLab: item.idProblemaLab,
    notaInterna: item.notaInterna,
    providencias: item.providencias,
  };
}
