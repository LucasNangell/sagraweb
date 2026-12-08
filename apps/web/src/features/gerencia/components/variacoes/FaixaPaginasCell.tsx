import { cn } from "@sagra/ui";
import { Check, ChevronDown } from "lucide-react";
import { useRef, useState } from "react";

import { parseFaixaPaginas } from "../../componentesTabs";
import { cellReadOnlyClass, cellTriggerClass } from "./CellSelect";
import { FloatingPanel } from "./FloatingPanel";

/**
 * Coluna Páginas: a quais páginas do componente a variação se aplica.
 * Vazio = "Todas". Ao informar páginas específicas, Qt. Pg. passa a ser a contagem.
 */
export function FaixaPaginasCell({
  value,
  readOnly,
  ariaLabel,
  onChange,
}: {
  value: string;
  readOnly: boolean;
  ariaLabel: string;
  /** `count` 0 = todas. */
  onChange: (faixa: string, count: number) => void;
}) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  const current = value.trim();
  const label = current || "Todas";

  if (readOnly) {
    return (
      <span className={cellReadOnlyClass} title={label} aria-label={ariaLabel}>
        <span className="min-w-0 whitespace-normal break-words leading-tight">{label}</span>
      </span>
    );
  }

  const openPanel = () => {
    setDraft(current);
    setError(null);
    setOpen(true);
  };

  const close = () => {
    setOpen(false);
    triggerRef.current?.focus();
  };

  const apply = (raw: string) => {
    const parsed = parseFaixaPaginas(raw);
    if (!parsed.ok) {
      setError(parsed.error);
      return;
    }
    if (parsed.normalized !== current) onChange(parsed.normalized, parsed.count);
    close();
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={cellTriggerClass}
        aria-label={ariaLabel}
        aria-haspopup="dialog"
        aria-expanded={open}
        title={label}
        onClick={() => (open ? setOpen(false) : openPanel())}
      >
        <span className={cn("min-w-0 whitespace-normal break-words leading-tight", !current && "text-slate-600")}>{label}</span>
        <ChevronDown
          className="absolute right-1 size-3.5 shrink-0 text-slate-400 opacity-0 transition group-hover:opacity-100 group-focus-visible:opacity-100"
          aria-hidden
        />
      </button>
      {open ? (
        <FloatingPanel
          anchor={triggerRef.current}
          onClose={() => setOpen(false)}
          minWidth={230}
          className="p-1"
          role="dialog"
          aria-label={ariaLabel}
        >
          <button
            type="button"
            onClick={() => apply("")}
            className={cn(
              "flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-[0.8rem] transition hover:bg-secondary-blue/10 hover:text-secondary-blue",
              !current ? "font-semibold text-secondary-blue" : "text-slate-700",
            )}
          >
            <span className="flex-1">Todas</span>
            {!current ? <Check className="size-3.5" aria-hidden /> : null}
          </button>
          <div className="mt-1 border-t border-slate-100 px-2.5 pb-1.5 pt-2">
            <label className="block text-[0.65rem] font-semibold text-slate-500" htmlFor={`${ariaLabel}-faixa`}>
              Páginas específicas
            </label>
            <div className="mt-1 flex gap-1.5">
              <input
                id={`${ariaLabel}-faixa`}
                autoFocus
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  setError(null);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    apply(draft);
                  }
                }}
                placeholder="Ex.: 1-4, 9"
                className="min-w-0 flex-1 rounded-md border border-slate-200 px-2 py-1 text-[0.8rem] outline-none focus:border-secondary-blue focus:ring-2 focus:ring-secondary-blue/15"
                aria-label="Páginas específicas"
                aria-invalid={error ? true : undefined}
              />
              <button
                type="button"
                onClick={() => apply(draft)}
                className="rounded-md bg-secondary-blue px-2.5 text-xs font-semibold text-white hover:bg-secondary-blue/90"
              >
                Aplicar
              </button>
            </div>
            {error ? (
              <p className="mt-1 text-[0.65rem] text-red-600" role="alert">
                {error}
              </p>
            ) : (
              <p className="mt-1 text-[0.65rem] text-slate-400">
                Qt. Pg. passa a ser a contagem das páginas informadas.
              </p>
            )}
          </div>
        </FloatingPanel>
      ) : null}
    </>
  );
}
