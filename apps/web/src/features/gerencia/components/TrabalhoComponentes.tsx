import { cn } from "@sagra/ui";
import { CircleAlert, CircleCheck, Layers, Pencil, Plus, X } from "lucide-react";
import { QueryClient, QueryClientContext, useQuery } from "@tanstack/react-query";
import { useContext, useEffect, useMemo, useRef, useState } from "react";

import { fetchPapeisLombada, type AcabamentoCatalogItem } from "@/api/auxLookups";
import { queryKeys } from "@/api/query-keys";
import { toast } from "@/components/ui/toastStore";
import { homeTestIds } from "@/lib/testId";

import {
  COMPONENTE_NOME_MAX,
  createLoteFrom,
  nextComponenteNome,
  renameComponenteAt,
} from "../componentesTabs";
import type { FormatoLookupItem } from "../formatoDimensions";
import {
  aplicarLombadaAutomatica,
  specExigeMult4,
  specTemLombadaAutomatica,
} from "../lombadaAuto";
import { resolveMult4, type Mult4Info } from "../mult4";
import {
  COMPONENTE_LABELS,
  COMPONENTE_TIPOS,
  calculateRemainingPages,
  createComponente,
  createGenericoComponente,
  createNamedComponente,
  getComponenteKey,
  getComponenteLabel,
  isGenericoComponente,
  loteIsVersoZero,
  type ComponenteTipo,
  type TechSpec,
  type TechSpecChangeMeta,
  type TechSpecComponente,
  type TechSpecLote,
} from "../techSpec";
import { FloatingPanel } from "./variacoes/FloatingPanel";
import {
  VARIACOES_COL_COUNT,
  VariacaoRow,
  VariacoesColGroup,
  VariacoesHead,
} from "./variacoes/VariacoesTable";

interface TrabalhoComponentesProps {
  spec: TechSpec;
  /** Total de páginas da OS (campo Detalhes Técnicos) — usado para sugerir miolo/encarte. */
  totalPaginas?: string;
  onChange: (spec: TechSpec, meta?: TechSpecChangeMeta) => void;
  readOnly: boolean;
  maquinas: string[];
  papeis: string[];
  cores: string[];
  acabamentos: AcabamentoCatalogItem[];
  formatos?: FormatoLookupItem[];
  /** Formato da OS (exibido nas variações sem formato próprio). */
  formatoOs?: string;
}

function parseTotalPaginas(raw: string | undefined): number {
  return Math.max(0, parseInt(String(raw ?? "").trim(), 10) || 0);
}

function componenteTemDados(comp: TechSpecComponente): boolean {
  return comp.lotes.some((l) =>
    Boolean(
      l.paginas ||
        l.papel_link ||
        l.papel_desc ||
        l.cores_link ||
        l.cores_desc ||
        l.faixa_paginas ||
        (l.acabamentos ?? []).length,
    ),
  );
}

/**
 * Componentes do trabalho numa lista única: um cabeçalho de colunas e, para
 * cada componente (Capa, Miolo, Arquivo ou nome livre), uma linha divisória
 * com o nome seguida das variações. O nome é o rótulo dos memos do Access ("Capa: …").
 */
export function TrabalhoComponentes({
  spec,
  totalPaginas,
  onChange,
  readOnly,
  maquinas,
  papeis,
  cores,
  acabamentos,
  formatos = [],
  formatoOs = "",
}: TrabalhoComponentesProps) {
  const [renaming, setRenaming] = useState<number | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const addRef = useRef<HTMLButtonElement>(null);
  const count = spec.componentes.length;
  const formatoOptions = formatos.map((f) => f.formato);

  useEffect(() => {
    if (readOnly) {
      setRenaming(null);
      setAddOpen(false);
    }
  }, [readOnly]);

  // Badge "múltiplo de 4" só com lombada ou grampo canoa.
  const mult4 = specExigeMult4(spec) ? resolveMult4(spec, totalPaginas) : null;

  // Lombada automática na Capa (miolo > 80 pg), com a medida da calculadora.
  // Sem QueryClientProvider (formulário isolado em testes) a busca fica desligada.
  const queryCtx = useContext(QueryClientContext);
  const queryClient = useMemo(() => queryCtx ?? new QueryClient(), [queryCtx]);
  const papeisLombada = useQuery(
    {
      queryKey: queryKeys.aux.papeisLombada,
      queryFn: fetchPapeisLombada,
      staleTime: 120_000,
      enabled: !readOnly && queryCtx != null,
    },
    queryClient,
  );
  const papeisProntos = !papeisLombada.isPending || papeisLombada.isError;
  const tinhaAutoRef = useRef(specTemLombadaAutomatica(spec));
  const dispensadaRef = useRef(false);
  useEffect(() => {
    const temAuto = specTemLombadaAutomatica(spec);
    // Usuário tirou a lombada automática: não insistir nesta edição.
    if (tinhaAutoRef.current && !temAuto) dispensadaRef.current = true;
    tinhaAutoRef.current = temAuto;
    if (readOnly) dispensadaRef.current = false;
    if (readOnly || !papeisProntos || acabamentos.length === 0) return;
    const next = aplicarLombadaAutomatica(spec, {
      catalog: acabamentos,
      papeis: papeisLombada.data ?? [],
      dispensada: dispensadaRef.current,
    });
    if (next) {
      tinhaAutoRef.current = specTemLombadaAutomatica(next);
      onChange(next);
    }
  }, [spec, readOnly, papeisProntos, papeisLombada.data, acabamentos, onChange]);

  const usedTipos = new Set(
    spec.componentes.map((c) => c.tipo).filter(Boolean) as ComponenteTipo[],
  );
  const availableTipos = COMPONENTE_TIPOS.filter((t) => !usedTipos.has(t));

  const paginasSugeridas = (): number | undefined => {
    const total = parseTotalPaginas(totalPaginas);
    if (total <= 0) return undefined;
    const restante = calculateRemainingPages(total, spec);
    return restante > 0 ? restante : undefined;
  };

  const maquinaPadrao = (): string =>
    spec.componentes.flatMap((c) => c.lotes).find((l) => l.maquina_link.trim())
      ?.maquina_link ?? "";

  const appendComponente = (comp: TechSpecComponente, rename = false) => {
    if (!comp.lotes[0].maquina_link) comp.lotes[0].maquina_link = maquinaPadrao();
    onChange({ ...spec, componentes: [...spec.componentes, comp] });
    setAddOpen(false);
    if (rename) setRenaming(count);
  };

  const addTipo = (tipo: ComponenteTipo) =>
    appendComponente(
      createComponente(tipo, {
        paginasInicial: tipo === "CAPA" ? undefined : paginasSugeridas(),
      }),
    );

  const addPersonalizado = () =>
    appendComponente(
      createNamedComponente(nextComponenteNome(spec), {
        paginasInicial: paginasSugeridas(),
      }),
      true,
    );

  const removeAt = (index: number) => {
    const comp = spec.componentes[index];
    if (!comp) return;
    if (
      componenteTemDados(comp) &&
      !window.confirm(
        `Remover o componente "${getComponenteLabel(comp)}" e todas as suas variações?`,
      )
    ) {
      return;
    }
    const remaining = spec.componentes.filter((_, i) => i !== index);
    onChange(
      { ...spec, componentes: remaining.length ? remaining : [createGenericoComponente()] },
      { syncValPgs: true },
    );
    setRenaming(null);
  };

  const commitRename = (index: number, raw: string) => {
    setRenaming(null);
    const result = renameComponenteAt(spec, index, raw);
    if ("error" in result) {
      toast.warning(result.error);
      return;
    }
    if (result.spec !== spec) onChange(result.spec);
  };

  const updateLotes = (
    compIdx: number,
    mutate: (lotes: TechSpecLote[]) => TechSpecLote[],
    meta?: TechSpecChangeMeta,
  ) => {
    onChange(
      {
        ...spec,
        componentes: spec.componentes.map((c, i) =>
          i === compIdx ? { ...c, lotes: mutate(c.lotes) } : c,
        ),
      },
      meta,
    );
  };

  return (
    <div className="min-w-0" data-testid={homeTestIds.gerenciaField("componentes")}>
      <div className="rounded-lg border border-slate-200 bg-white shadow-sm">
        <table
          className="w-full table-fixed border-collapse"
          aria-label="Componentes do trabalho"
          data-testid={homeTestIds.gerenciaField("variacoes_table")}
        >
          <VariacoesColGroup />
          <VariacoesHead />
          {spec.componentes.map((comp, compIdx) => {
            const label = getComponenteLabel(comp);
            const alvoMult4 = mult4?.alvoKey === getComponenteKey(comp) ? mult4 : null;
            return (
              <tbody
                key={`${compIdx}:${getComponenteKey(comp)}`}
                aria-label={label}
                className="divide-y divide-slate-100"
              >
                <ComponenteDivider
                  comp={comp}
                  first={compIdx === 0}
                  readOnly={readOnly}
                  renaming={renaming === compIdx}
                  removable={!readOnly && count > 1}
                  mult4={alvoMult4}
                  onStartRename={() => setRenaming(compIdx)}
                  onCommitRename={(nome) => commitRename(compIdx, nome)}
                  onCancelRename={() => setRenaming(null)}
                  onRemove={() => removeAt(compIdx)}
                />
                {comp.lotes.map((lote, idx) => (
                    <VariacaoRow
                      key={lote.id}
                      index={idx}
                      compLabel={label}
                      lote={lote}
                      spec={spec}
                      readOnly={readOnly}
                      maquinas={maquinas}
                      papeis={papeis}
                      cores={cores}
                      acabamentos={acabamentos}
                      formatoOptions={formatoOptions}
                      formatoOs={formatoOs}
                      canRemove={comp.lotes.length > 1}
                      onChange={(patch) =>
                        updateLotes(
                          compIdx,
                          (lotes) => lotes.map((l, i) => (i === idx ? { ...l, ...patch } : l)),
                          "paginas" in patch ? { syncValPgs: true } : undefined,
                        )
                      }
                      onInsert={() =>
                        updateLotes(compIdx, (lotes) => [
                          ...lotes.slice(0, idx + 1),
                          createLoteFrom(lotes[idx]),
                          ...lotes.slice(idx + 1),
                        ])
                      }
                      onRemove={() =>
                        updateLotes(
                          compIdx,
                          (lotes) => (lotes.length > 1 ? lotes.filter((_, i) => i !== idx) : lotes),
                          { syncValPgs: true },
                        )
                      }
                    />
                ))}
              </tbody>
            );
          })}
          {!readOnly ? (
            <tfoot>
              <tr className="border-t border-slate-200">
                <td colSpan={VARIACOES_COL_COUNT} className="px-2 py-1.5">
                  <button
                    ref={addRef}
                    type="button"
                    onClick={() => setAddOpen((v) => !v)}
                    className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-xs font-semibold text-secondary-blue transition hover:bg-secondary-blue/10"
                    aria-haspopup="menu"
                    aria-expanded={addOpen}
                  >
                    <Plus className="size-4" aria-hidden />
                    Adicionar componente
                  </button>
                </td>
              </tr>
            </tfoot>
          ) : null}
        </table>
      </div>

      {addOpen ? (
        <FloatingPanel
          anchor={addRef.current}
          onClose={() => setAddOpen(false)}
          minWidth={210}
          role="menu"
          aria-label="Adicionar componente"
        >
          <ul className="p-1">
            {availableTipos.map((tipo) => (
              <li key={tipo}>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => addTipo(tipo)}
                  className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[0.8rem] text-slate-700 hover:bg-secondary-blue/10 hover:text-secondary-blue"
                >
                  <Plus className="size-3.5 text-slate-400" aria-hidden />
                  {COMPONENTE_LABELS[tipo]}
                </button>
              </li>
            ))}
            {availableTipos.length ? <li className="my-1 border-t border-slate-100" aria-hidden /> : null}
            <li>
              <button
                type="button"
                role="menuitem"
                onClick={addPersonalizado}
                className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[0.8rem] text-slate-700 hover:bg-secondary-blue/10 hover:text-secondary-blue"
              >
                <Pencil className="size-3.5 text-slate-400" aria-hidden />
                Outro componente…
              </button>
            </li>
          </ul>
        </FloatingPanel>
      ) : null}
    </div>
  );
}

function componenteHint(comp: TechSpecComponente): string | null {
  if (comp.tipo !== "CAPA") return null;
  return comp.lotes.some((l) => loteIsVersoZero(l, comp))
    ? "4 páginas; verso 0 não entra na cota"
    : "fixa em 4 páginas (ajuste se necessário)";
}

/** Linha divisória que abre cada componente na lista. */
function ComponenteDivider({
  comp,
  first,
  readOnly,
  renaming,
  removable,
  mult4,
  onStartRename,
  onCommitRename,
  onCancelRename,
  onRemove,
}: {
  comp: TechSpecComponente;
  first: boolean;
  readOnly: boolean;
  renaming: boolean;
  removable: boolean;
  mult4: Mult4Info | null;
  onStartRename: () => void;
  onCommitRename: (nome: string) => void;
  onCancelRename: () => void;
  onRemove: () => void;
}) {
  const label = getComponenteLabel(comp);
  const paginas = comp.lotes.reduce((s, l) => s + (Number(l.paginas) || 0), 0);
  const hint = componenteHint(comp);

  return (
    <tr
      className={cn(
        "group/comp bg-slate-100/80",
        !first && "border-t-2 border-t-slate-300",
      )}
    >
      <th colSpan={VARIACOES_COL_COUNT} scope="rowgroup" className="px-2 py-1 text-left font-normal">
        <div className="flex min-h-7 items-center gap-2">
          <Layers className="size-3.5 shrink-0 text-secondary-blue/70" aria-hidden />
          {renaming ? (
            <ComponenteNomeInput
              initial={label}
              onCommit={onCommitRename}
              onCancel={onCancelRename}
            />
          ) : (
            <span
              className={cn(
                "min-w-0 truncate text-xs font-extrabold text-secondary-blue",
                !isGenericoComponente(comp) && "uppercase",
                !readOnly && "cursor-text",
              )}
              onDoubleClick={readOnly ? undefined : onStartRename}
              title={readOnly ? label : `${label} — clique duas vezes para renomear`}
            >
              {label}
            </span>
          )}
          {!readOnly && !renaming ? (
            <button
              type="button"
              onClick={onStartRename}
              className="shrink-0 rounded p-0.5 text-slate-400 transition hover:bg-white hover:text-secondary-blue"
              title="Renomear componente"
              aria-label={`Renomear ${label}`}
            >
              <Pencil className="size-3" aria-hidden />
            </button>
          ) : null}
          {paginas > 0 ? (
            <span className="shrink-0 rounded-full bg-white px-1.5 py-px text-[0.62rem] font-semibold text-slate-600 ring-1 ring-slate-200">
              {paginas} pg
            </span>
          ) : null}
          {hint ? <span className="truncate text-[0.65rem] text-slate-500">{hint}</span> : null}
          <div className="ml-auto flex shrink-0 items-center gap-1">
            {mult4 ? <Mult4Badge info={mult4} componente={label} /> : null}
            {removable ? (
              <button
                type="button"
                onClick={onRemove}
                className="rounded-full p-0.5 text-slate-400 transition hover:bg-red-50 hover:text-red-600"
                title="Remover componente"
                aria-label={`Remover ${label}`}
              >
                <X className="size-3.5" aria-hidden />
              </button>
            ) : null}
          </div>
        </div>
      </th>
    </tr>
  );
}

function ComponenteNomeInput({
  initial,
  onCommit,
  onCancel,
}: {
  initial: string;
  onCommit: (nome: string) => void;
  onCancel: () => void;
}) {
  const [value, setValue] = useState(initial);
  const doneRef = useRef(false);

  const finish = (commit: boolean) => {
    if (doneRef.current) return;
    doneRef.current = true;
    if (commit) onCommit(value);
    else onCancel();
  };

  return (
    <input
      autoFocus
      value={value}
      maxLength={COMPONENTE_NOME_MAX}
      onFocus={(e) => e.currentTarget.select()}
      onChange={(e) => setValue(e.target.value)}
      onBlur={() => finish(true)}
      onKeyDown={(e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          finish(true);
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          e.nativeEvent.stopImmediatePropagation();
          finish(false);
        }
      }}
      className="h-6 w-48 min-w-0 rounded border border-secondary-blue/40 bg-white px-1.5 text-xs font-bold text-secondary-blue outline-none ring-2 ring-secondary-blue/15"
      aria-label="Nome do componente"
    />
  );
}

/** Badge do aviso Mult4: nunca bloqueia o salvamento. */
export function Mult4Badge({ info, componente }: { info: Mult4Info; componente?: string }) {
  const Icon = info.multiplo ? CircleCheck : CircleAlert;
  return (
    <span
      className={
        info.multiplo
          ? "inline-flex shrink-0 items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[0.7rem] font-semibold text-emerald-700"
          : "inline-flex shrink-0 items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[0.7rem] font-semibold text-amber-700"
      }
      title={`${componente ? `${componente}: ` : ""}${info.paginas} página(s)`}
      data-testid={homeTestIds.gerenciaField("mult4_badge")}
      data-multiplo={info.multiplo ? "1" : "0"}
    >
      <Icon
        className={info.multiplo ? "size-3.5 text-emerald-600" : "size-3.5 text-amber-500"}
        aria-hidden
      />
      {info.multiplo ? "Qtd. de páginas múltipla de 4" : "Qtd. de páginas não é múltipla de 4"}
    </span>
  );
}
