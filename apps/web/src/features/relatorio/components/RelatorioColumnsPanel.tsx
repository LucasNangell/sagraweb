import { cn } from "@sagra/ui";
import { Eye, Loader2 } from "lucide-react";

import { AVAILABLE_FIELDS } from "../constants";

interface RelatorioColumnsPanelProps {
  fieldSelection: Record<string, boolean>;
  onToggleField: (fieldId: string, checked: boolean) => void;
  onToggleAll: (checked: boolean) => void;
  debitarCgraf: boolean;
  onDebitarCgrafChange: (checked: boolean) => void;
  previewCount: number | null;
  previewLoading: boolean;
  previewError: string | null;
  previewOpen: boolean;
  onTogglePreview: () => void;
}

export function RelatorioColumnsPanel({
  fieldSelection,
  onToggleField,
  onToggleAll,
  debitarCgraf,
  onDebitarCgrafChange,
  previewCount,
  previewLoading,
  previewError,
  previewOpen,
  onTogglePreview,
}: RelatorioColumnsPanelProps) {
  const previewText = previewError
    ? previewError
    : previewCount != null
      ? `${previewCount} registros encontrados com os filtros atuais.`
      : previewLoading
        ? "Contando registros..."
        : "0 registros encontrados com os filtros atuais.";

  return (
    <section className="flex shrink-0 flex-col rounded-lg border border-sagra-border bg-white shadow-sm">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-sagra-border px-3 py-2">
        <h2 className="text-sm font-semibold text-secondary-blue">
          Configuração de Colunas do Relatório
        </h2>
        <div className="text-xs text-secondary-blue">
          <button
            type="button"
            className="underline hover:no-underline"
            onClick={() => onToggleAll(true)}
          >
            Marcar Todos
          </button>
          <span className="mx-1">|</span>
          <button
            type="button"
            className="underline hover:no-underline"
            onClick={() => onToggleAll(false)}
          >
            Desmarcar Todos
          </button>
        </div>
      </div>

      <div className="p-2">
        <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,140px),1fr))] gap-2 sm:grid-cols-[repeat(auto-fill,minmax(180px,1fr))] md:grid-cols-[repeat(auto-fill,minmax(200px,1fr))]">
          {AVAILABLE_FIELDS.map((group) => (
            <div key={group.category} className="contents">
              <div
                className="col-span-full border-b border-slate-200 pb-1 pt-2 text-sm font-bold text-primary-green"
              >
                {group.category}
              </div>
              {group.fields.map((field) => (
                <label
                  key={field.id}
                  className={cn(
                    "flex cursor-pointer items-center gap-2 rounded border border-slate-100 px-2 py-1.5 text-sm hover:bg-slate-50",
                  )}
                >
                  <input
                    type="checkbox"
                    checked={Boolean(fieldSelection[field.id])}
                    onChange={(e) => onToggleField(field.id, e.target.checked)}
                    className="accent-primary-green"
                  />
                  <span>{field.label}</span>
                </label>
              ))}
              {/* Filtro, não coluna: não entra em Marcar/Desmarcar Todos. */}
              {group.category === "Outros" ? (
                <label
                  title="Filtra só as OSs com Debitar CGRAF marcado"
                  className="flex cursor-pointer items-center gap-2 rounded border border-slate-100 px-2 py-1.5 text-sm hover:bg-slate-50"
                >
                  <input
                    type="checkbox"
                    checked={debitarCgraf}
                    onChange={(e) => onDebitarCgrafChange(e.target.checked)}
                    className="accent-primary-green"
                  />
                  <span>Debitar CGRAF</span>
                </label>
              ) : null}
            </div>
          ))}
        </div>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-3 border-t border-sagra-border bg-slate-50 px-3 py-2">
        <button type="button" onClick={onTogglePreview} aria-expanded={previewOpen} aria-controls="relatorio-visualizacao" className="sagra-btn sagra-btn--outline sagra-btn--sm">
          <Eye className="size-4" aria-hidden />
          {previewOpen ? "Ocultar" : "Visualizar"}
        </button>
        <span
          className={cn(
            "flex min-w-0 items-center gap-2 text-sm font-semibold",
            previewError ? "text-red-700" : "text-neutral-600",
          )}
        >
          {previewLoading && previewCount != null ? (
            <Loader2 className="size-3.5 shrink-0 animate-spin text-neutral-500" aria-hidden />
          ) : null}
          <span className="min-w-0 break-words">{previewText}</span>
        </span>
      </div>
    </section>
  );
}
