import { cn } from "@sagra/ui";
import { Check, ChevronRight, Plus, Ruler, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { AcabamentoCatalogItem } from "@/api/auxLookups";
import { isLombadaAcabamentoLabel } from "@/features/lombada/lombadaPapelMatch";

import { lombadaInputFromTechSpec } from "../../lombadaFromTechSpec";
import {
  acabamentoKey,
  formatAcabamentoLabel,
  type TechSpec,
  type TechSpecAcabamento,
} from "../../techSpec";
import { cellReadOnlyClass } from "./CellSelect";
import { FloatingPanel } from "./FloatingPanel";
import { LombadaConfigModal } from "./LombadaConfigModal";

function norm(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

function isLombada(item: TechSpecAcabamento): boolean {
  return isLombadaAcabamentoLabel(item.label);
}

/** Célula da tabela: um acabamento por linha. Inline: "+" e chips lado a lado (acabamentos do produto). */
const LIST_CLASS = {
  cell: "flex min-h-8 min-w-0 flex-col items-center justify-center gap-1 px-1 py-1",
  inline: "flex min-w-0 flex-wrap items-center gap-1",
} as const;

const chipClass =
  "inline-flex min-w-0 max-w-full items-center gap-0.5 rounded-lg border border-secondary-blue/20 bg-secondary-blue/5 py-0.5 pl-1.5 pr-0.5 text-left text-[0.72rem] font-medium leading-snug text-secondary-blue";

type LombadaDraft = { entry: TechSpecAcabamento; replaceKey?: string };

/**
 * Coluna Acabamentos: um chip por acabamento e um "+" para incluir o próximo.
 * Itens com variações (ex.: Laminação → Fosca/Brilho) abrem submenu à direita;
 * lombada abre o modal com a calculadora.
 */
export function AcabamentosCell({
  selected,
  catalog,
  readOnly,
  onChange,
  techSpec,
  ariaLabel = "Acabamentos",
  variant = "cell",
  addLabel = "Adicionar acabamento",
}: {
  selected: TechSpecAcabamento[];
  catalog: AcabamentoCatalogItem[];
  readOnly: boolean;
  onChange: (next: TechSpecAcabamento[]) => void;
  techSpec?: TechSpec;
  ariaLabel?: string;
  variant?: keyof typeof LIST_CLASS;
  addLabel?: string;
}) {
  const listClass = LIST_CLASS[variant];
  const inline = variant === "inline";
  const addRef = useRef<HTMLButtonElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<{ id: number; anchor: HTMLElement } | null>(null);
  const [obsEdit, setObsEdit] = useState<{ key: string; anchor: HTMLElement } | null>(null);
  const [lombada, setLombada] = useState<LombadaDraft | null>(null);
  /** Recém-incluído: abre o campo de descrição assim que o chip aparecer. */
  const [pendingDesc, setPendingDesc] = useState<string | null>(null);
  const chipRefs = useRef(new Map<string, HTMLButtonElement>());
  const obsCancelRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (!pendingDesc) return;
    const anchor = chipRefs.current.get(pendingDesc);
    if (anchor) setObsEdit({ key: pendingDesc, anchor });
    setPendingDesc(null);
  }, [pendingDesc, selected]);

  const keys = new Set(selected.map(acabamentoKey));

  if (readOnly) {
    const textos = selected.map(formatAcabamentoLabel).filter(Boolean);
    if (!textos.length) {
      if (inline) return null;
      return (
        <span className={cellReadOnlyClass} aria-label={ariaLabel}>
          <span className="text-slate-400">—</span>
        </span>
      );
    }
    // Um acabamento por linha, texto completo (medida, descrição…) na mesma linha.
    return (
      <div className={listClass} aria-label={ariaLabel}>
        {textos.map((t) => (
          <span key={t} className={chipClass} title={t}>
            <span className="min-w-0 break-words px-0.5">{t}</span>
          </span>
        ))}
      </div>
    );
  }

  const closeMenu = () => {
    setMenuOpen(false);
    setExpanded(null);
    setQuery("");
  };

  const add = (entry: TechSpecAcabamento) => {
    closeMenu();
    if (isLombada(entry)) {
      setLombada({ entry });
      return;
    }
    if (keys.has(acabamentoKey(entry))) return;
    onChange([...selected, entry]);
    setPendingDesc(acabamentoKey(entry));
  };

  const remove = (key: string) => {
    setObsEdit(null);
    onChange(selected.filter((item) => acabamentoKey(item) !== key));
  };

  const setObs = (key: string, obs: string) => {
    onChange(
      selected.map((item) =>
        acabamentoKey(item) === key ? { ...item, obs: obs || undefined } : item,
      ),
    );
  };

  const confirmLombada = (obs: string) => {
    if (!lombada) return;
    // Medida confirmada pelo usuário deixa de ser automática.
    const { auto: _auto, ...base } = lombada.entry;
    const entry: TechSpecAcabamento = { ...base, obs: obs || undefined };
    const replaceKey = lombada.replaceKey ?? acabamentoKey(entry);
    const exists = selected.some((item) => acabamentoKey(item) === replaceKey);
    onChange(
      exists
        ? selected.map((item) => (acabamentoKey(item) === replaceKey ? entry : item))
        : [...selected, entry],
    );
    setLombada(null);
  };

  const q = norm(query);
  const visible = q
    ? catalog.filter(
        (item) =>
          norm(item.label).includes(q) ||
          item.variacoes.some((v) => norm(v.label).includes(q)),
      )
    : catalog;
  const expandedItem = expanded ? catalog.find((c) => c.id === expanded.id) : undefined;

  const itemDone = (item: AcabamentoCatalogItem) =>
    item.variacoes.length === 0
      ? keys.has(`c:${item.id}`)
      : item.variacoes.every((v) => keys.has(`v:${v.id}`));

  /** Texto completo do que já foi incluído deste item (ex.: "Lombada 12 mm"). */
  const selecionadosDe = (item: AcabamentoCatalogItem, variacaoId?: number) =>
    selected
      .filter((s) =>
        variacaoId != null
          ? s.variacao_id === variacaoId
          : s.catalog_id === item.id,
      )
      .map(formatAcabamentoLabel);

  const addButton = (
    <button
      ref={addRef}
      type="button"
      onClick={() => (menuOpen ? closeMenu() : setMenuOpen(true))}
      className={cn(
        "inline-flex shrink-0 items-center gap-1 rounded-full text-[0.72rem] font-semibold text-secondary-blue transition hover:bg-secondary-blue/10",
        inline
          ? "size-6 justify-center border border-secondary-blue/30 bg-white"
          : selected.length
            ? "size-6 justify-center"
            : "h-6 px-2 text-slate-400 hover:text-secondary-blue",
      )}
      aria-label={inline || selected.length ? addLabel : `Selecionar ${ariaLabel}`}
      aria-haspopup="menu"
      aria-expanded={menuOpen}
      title={addLabel}
    >
      <Plus className="size-3.5" aria-hidden />
      {inline || selected.length ? null : "Adicionar"}
    </button>
  );

  const editing = obsEdit ? selected.find((s) => acabamentoKey(s) === obsEdit.key) : undefined;

  return (
    <div className={listClass} aria-label={ariaLabel}>
      {inline || selected.length === 0 ? addButton : null}
      {selected.map((item, idx) => {
        const key = acabamentoKey(item);
        const label = formatAcabamentoLabel(item);
        const chip = (
          <span key={key} className={chipClass}>
            <button
              type="button"
              className="min-w-0 break-words pl-0.5 text-left hover:underline"
              ref={(el) => {
                if (el) chipRefs.current.set(key, el);
                else chipRefs.current.delete(key);
              }}
              title={`${label} — ${isLombada(item) ? "configurar lombada" : "editar descrição"}`}
              onClick={(e) => {
                if (isLombada(item)) {
                  setLombada({ entry: item, replaceKey: key });
                } else {
                  setObsEdit({ key, anchor: e.currentTarget });
                }
              }}
            >
              {isLombada(item) ? <Ruler className="mr-1 inline size-3" aria-hidden /> : null}
              {label}
            </button>
            <button
              type="button"
              onClick={() => remove(key)}
              className="shrink-0 rounded-full p-0.5 text-secondary-blue/60 hover:bg-red-50 hover:text-red-600"
              aria-label={`Remover ${label}`}
            >
              <X className="size-3" aria-hidden />
            </button>
          </span>
        );
        // "+" ao lado do último acabamento.
        return !inline && idx === selected.length - 1 ? (
          <div key={key} className="flex min-w-0 max-w-full items-center gap-1">
            {chip}
            {addButton}
          </div>
        ) : (
          chip
        );
      })}
      {menuOpen ? (
        <FloatingPanel
          anchor={addRef.current}
          onClose={closeMenu}
          minWidth={230}
          className="max-w-[18rem]"
          role="menu"
          aria-label="Acabamentos disponíveis"
        >
          {catalog.length > 8 ? (
            <div className="flex items-center gap-1.5 border-b border-slate-100 px-2.5 py-2">
              <Search className="size-3.5 shrink-0 text-slate-400" aria-hidden />
              <input
                autoFocus
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setExpanded(null);
                }}
                placeholder="Buscar acabamento…"
                className="min-w-0 flex-1 bg-transparent text-[0.8rem] outline-none placeholder:text-slate-400"
                aria-label="Buscar acabamento"
              />
            </div>
          ) : null}
          <ul className="min-h-0 flex-1 overflow-y-auto p-1">
            {visible.length === 0 ? (
              <li className="px-2.5 py-2 text-xs text-slate-500">
                {catalog.length ? "Nenhum acabamento encontrado." : "Nenhum acabamento ativo no catálogo."}
              </li>
            ) : (
              visible.map((item) => {
                const hasVar = item.variacoes.length > 0;
                const done = itemDone(item);
                const isOpen = expanded?.id === item.id;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      role="menuitem"
                      aria-haspopup={hasVar ? "menu" : undefined}
                      aria-expanded={hasVar ? isOpen : undefined}
                      disabled={!hasVar && done}
                      onMouseEnter={(e) => {
                        if (hasVar) setExpanded({ id: item.id, anchor: e.currentTarget });
                        else setExpanded(null);
                      }}
                      onClick={(e) => {
                        if (hasVar) {
                          setExpanded({ id: item.id, anchor: e.currentTarget });
                          return;
                        }
                        add({ catalog_id: item.id, label: item.label });
                      }}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[0.8rem] transition disabled:cursor-default disabled:text-slate-400",
                        isOpen ? "bg-secondary-blue/10 text-secondary-blue" : "text-slate-700 hover:bg-slate-50",
                      )}
                    >
                      <span className="min-w-0 flex-1">
                        <span className="block truncate">{item.label}</span>
                        {selecionadosDe(item).length ? (
                          <span className="block whitespace-normal break-words text-[0.65rem] font-normal text-primary-green">
                            {selecionadosDe(item).join(", ")}
                          </span>
                        ) : null}
                      </span>
                      {isLombadaAcabamentoLabel(item.label) ? (
                        <Ruler className="size-3.5 shrink-0 text-slate-400" aria-hidden />
                      ) : null}
                      {done ? <Check className="size-3.5 shrink-0 text-primary-green" aria-hidden /> : null}
                      {hasVar ? <ChevronRight className="size-3.5 shrink-0 text-slate-400" aria-hidden /> : null}
                    </button>
                  </li>
                );
              })
            )}
          </ul>
        </FloatingPanel>
      ) : null}

      {menuOpen && expanded && expandedItem ? (
        <FloatingPanel
          key={expandedItem.id}
          anchor={expanded.anchor}
          placement="right"
          onClose={closeMenu}
          minWidth={170}
          className="max-w-[16rem]"
          role="menu"
          aria-label={`Variações de ${expandedItem.label}`}
        >
          <p className="border-b border-slate-100 px-3 py-1.5 text-[0.65rem] font-semibold uppercase tracking-wide text-slate-500">
            {expandedItem.label}
          </p>
          <ul className="min-h-0 flex-1 overflow-y-auto p-1">
            {expandedItem.variacoes.map((v) => {
              const done = keys.has(`v:${v.id}`);
              return (
                <li key={v.id}>
                  <button
                    type="button"
                    role="menuitem"
                    disabled={done}
                    onClick={() =>
                      add({
                        catalog_id: expandedItem.id,
                        label: expandedItem.label,
                        variacao_id: v.id,
                        variacao_label: v.label,
                      })
                    }
                    className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[0.8rem] text-slate-700 transition hover:bg-secondary-blue/10 hover:text-secondary-blue disabled:cursor-default disabled:bg-transparent disabled:text-slate-400"
                  >
                    <span className="min-w-0 flex-1">
                      <span className="block truncate">{v.label}</span>
                      {done ? (
                        <span className="block whitespace-normal break-words text-[0.65rem] text-primary-green">
                          {selecionadosDe(expandedItem, v.id).join(", ")}
                        </span>
                      ) : null}
                    </span>
                    {done ? <Check className="size-3.5 shrink-0 text-primary-green" aria-hidden /> : null}
                  </button>
                </li>
              );
            })}
          </ul>
        </FloatingPanel>
      ) : null}

      {obsEdit && editing ? (
        <FloatingPanel
          anchor={obsEdit.anchor}
          onClose={() => setObsEdit(null)}
          onEscape={() => obsCancelRef.current?.()}
          minWidth={260}
          className="p-3"
          role="dialog"
          aria-label="Editar descrição do acabamento"
        >
          <ObsEditor
            key={obsEdit.key}
            nome={formatAcabamentoLabel({ ...editing, obs: undefined })}
            initial={editing.obs ?? ""}
            cancelRef={obsCancelRef}
            onCommit={(obs) => setObs(obsEdit.key, obs)}
            onDone={() => setObsEdit(null)}
          />
        </FloatingPanel>
      ) : null}

      {lombada ? (
        <LombadaConfigModal
          titulo={formatAcabamentoLabel({ ...lombada.entry, obs: undefined })}
          initialObs={lombada.entry.obs}
          defaults={lombadaInputFromTechSpec(techSpec)}
          onCancel={() => setLombada(null)}
          onConfirm={confirmLombada}
        />
      ) : null}
    </div>
  );
}

/**
 * Descrição do acabamento (vai junto ao nome: "Orelhas 30mm").
 * Confirmar/Enter (ou clicar fora) grava; Cancelar/Esc descarta o que foi digitado.
 */
function ObsEditor({
  nome,
  initial,
  cancelRef,
  onCommit,
  onDone,
}: {
  nome: string;
  initial: string;
  cancelRef: { current: (() => void) | null };
  onCommit: (obs: string) => void;
  onDone: () => void;
}) {
  const [value, setValue] = useState(initial);
  const valueRef = useRef(value);
  valueRef.current = value;
  const commitRef = useRef(onCommit);
  commitRef.current = onCommit;
  const skipRef = useRef(false);

  const cancel = () => {
    skipRef.current = true;
    onDone();
  };
  cancelRef.current = cancel;

  useEffect(
    () => () => {
      cancelRef.current = null;
      if (skipRef.current) return;
      const next = valueRef.current.trim();
      if (next !== initial.trim()) commitRef.current(next);
    },
    [initial, cancelRef],
  );

  return (
    <>
      <p
        className="whitespace-normal break-words text-xs font-semibold text-secondary-blue"
        title={value.trim() ? `${nome} ${value.trim()}` : nome}
        data-testid="acabamento-desc-preview"
      >
        {nome}
        {value.trim() ? <span className="text-slate-700"> {value.trim()}</span> : null}
      </p>
      <label className="mt-2 block">
        <span className="text-[0.65rem] font-semibold text-slate-500">
          Descrição <span className="font-normal text-slate-400">(opcional)</span>
        </span>
        <input
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              onDone();
            }
          }}
          placeholder="Ex.: 30mm, Frente"
          className="mt-1 w-full rounded-md border border-slate-200 px-2 py-1 text-[0.8rem] outline-none focus:border-secondary-blue focus:ring-2 focus:ring-secondary-blue/15"
          aria-label="Descrição do acabamento"
        />
      </label>
      <div className="mt-3 flex items-center justify-between gap-2">
        <button
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onClick={cancel}
          className="sagra-btn sagra-btn--outline sagra-btn--sm"
        >
          Cancelar
        </button>
        <button
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onClick={onDone}
          className="sagra-btn sagra-btn--secondary sagra-btn--sm"
        >
          Confirmar
        </button>
      </div>
    </>
  );
}
