import { cn } from "@sagra/ui";
import { Check, ChevronDown, Search } from "lucide-react";
import { useMemo, useRef, useState, type KeyboardEvent } from "react";

import { FloatingPanel } from "./FloatingPanel";

export const cellTriggerClass =
  "group relative flex min-h-8 w-full min-w-0 items-center justify-center gap-1 rounded-md px-4 py-1 text-center text-[0.8rem] text-slate-800 outline-none transition hover:bg-slate-100 focus-visible:ring-2 focus-visible:ring-secondary-blue/30";

export const cellReadOnlyClass =
  "flex min-h-8 min-w-0 items-center justify-center px-2 py-1 text-center text-[0.8rem] text-slate-800";

function norm(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

type Option = { value: string; label: string; hint?: string };

/**
 * Célula da tabela de variações: mostra o valor e, ao clicar, abre a lista
 * (com busca quando a lista é longa). `allowCustom` aceita valor digitado fora
 * do catálogo — mesmo comportamento dos campos de descrição do Access.
 */
export function CellSelect({
  value,
  options,
  onChange,
  readOnly,
  ariaLabel,
  placeholder = "Selecionar",
  emptyOption,
  allowCustom = false,
  searchable,
  minWidth = 200,
  testId,
  singleLine = false,
}: {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  readOnly: boolean;
  ariaLabel: string;
  placeholder?: string;
  /** Opção que limpa o campo (ex.: "Igual ao trabalho"). */
  emptyOption?: string;
  allowCustom?: boolean;
  searchable?: boolean;
  minWidth?: number;
  testId?: string;
  /** Texto sempre em uma linha (a coluna tem largura para o maior valor). */
  singleLine?: boolean;
}) {
  const textClass = singleLine ? "whitespace-nowrap" : "min-w-0 whitespace-normal break-words leading-tight";
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const current = value.trim();

  const allOptions = useMemo<Option[]>(() => {
    const list: Option[] = [];
    if (emptyOption) list.push({ value: "", label: emptyOption });
    const seen = new Set<string>();
    for (const item of options) {
      const v = item.trim();
      if (!v || seen.has(v)) continue;
      seen.add(v);
      list.push({ value: v, label: v });
    }
    if (current && !seen.has(current)) {
      list.push({ value: current, label: current, hint: "fora do catálogo" });
    }
    return list;
  }, [options, emptyOption, current]);

  const showSearch = searchable ?? (allowCustom || allOptions.length > 8);
  const q = norm(query);
  const filtered = q
    ? allOptions.filter((o) => o.value && norm(o.label).includes(q))
    : allOptions;
  const exact = allOptions.some((o) => norm(o.value) === q);
  const custom = allowCustom && query.trim() && !exact ? query.trim() : "";
  const entries: Option[] = custom
    ? [...filtered, { value: custom, label: `Usar "${custom}"`, hint: "texto livre" }]
    : filtered;

  if (readOnly) {
    return (
      <span className={cellReadOnlyClass} title={current || undefined} aria-label={ariaLabel}>
        <span className={cn(textClass, !current && "text-slate-400")}>
          {current || (emptyOption ?? "—")}
        </span>
      </span>
    );
  }

  const openList = () => {
    setQuery("");
    const idx = allOptions.findIndex((o) => o.value === current);
    setActive(idx >= 0 ? idx : 0);
    setOpen(true);
  };

  const choose = (next: string) => {
    setOpen(false);
    if (next !== current) onChange(next);
    triggerRef.current?.focus();
  };

  const onListKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(entries.length - 1, i + 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(0, i - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const entry = entries[active];
      if (entry) choose(entry.value);
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={cn(cellTriggerClass, singleLine && "px-3")}
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        title={current || undefined}
        data-testid={testId}
        onClick={() => (open ? setOpen(false) : openList())}
        onKeyDown={(e) => {
          if (!open && (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            openList();
          }
        }}
      >
        <span className={cn(textClass, !current && "text-slate-400")}>
          {current || (emptyOption ?? placeholder)}
        </span>
        <ChevronDown
          className="absolute right-1 size-3.5 shrink-0 text-slate-400 opacity-0 transition group-hover:opacity-100 group-focus-visible:opacity-100"
          aria-hidden
        />
      </button>
      {open ? (
        <FloatingPanel
          anchor={triggerRef.current}
          onClose={() => setOpen(false)}
          minWidth={minWidth}
          className="max-w-[22rem]"
        >
          {showSearch ? (
            <div className="flex items-center gap-1.5 border-b border-slate-100 px-2.5 py-2">
              <Search className="size-3.5 shrink-0 text-slate-400" aria-hidden />
              <input
                autoFocus
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                }}
                onKeyDown={onListKey}
                placeholder={allowCustom ? "Buscar ou digitar…" : "Buscar…"}
                className="min-w-0 flex-1 bg-transparent text-[0.8rem] outline-none placeholder:text-slate-400"
                aria-label={`Buscar ${ariaLabel}`}
              />
            </div>
          ) : null}
          <ul
            role="listbox"
            aria-label={ariaLabel}
            tabIndex={showSearch ? -1 : 0}
            ref={(el) => {
              if (el && !showSearch) el.focus();
            }}
            onKeyDown={showSearch ? undefined : onListKey}
            className="min-h-0 flex-1 overflow-y-auto p-1 outline-none"
          >
            {entries.length === 0 ? (
              <li className="px-2.5 py-2 text-xs text-slate-500">Nenhum item encontrado.</li>
            ) : (
              entries.map((entry, idx) => {
                const selected = entry.value === current && !entry.hint?.startsWith("texto");
                return (
                  <li
                    key={`${entry.value}|${entry.label}`}
                    role="option"
                    aria-selected={selected}
                    onMouseEnter={() => setActive(idx)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => choose(entry.value)}
                    className={cn(
                      "flex cursor-pointer items-center gap-2 rounded-md px-2.5 py-1.5 text-[0.8rem]",
                      idx === active ? "bg-secondary-blue/10 text-secondary-blue" : "text-slate-700",
                      !entry.value && "italic text-slate-500",
                    )}
                  >
                    <span className="min-w-0 flex-1 truncate">{entry.label}</span>
                    {entry.hint ? (
                      <span className="shrink-0 text-[0.65rem] text-slate-400">{entry.hint}</span>
                    ) : null}
                    {selected ? <Check className="size-3.5 shrink-0" aria-hidden /> : null}
                  </li>
                );
              })
            )}
          </ul>
        </FloatingPanel>
      ) : null}
    </>
  );
}
