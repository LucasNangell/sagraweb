import { cn } from "@sagra/ui";
import { ChevronDown, Eye, EyeOff, Loader2, MessageSquareWarning } from "lucide-react";
import { useState } from "react";

import { agruparCampos, campoOcupaLinha, type GrupoCamposId } from "../papelariaCamposGrupos";
import type { PapelariaField } from "../types";

export type CampoAlteradoCliente = {
  antes: string;
  depois: string;
  /** Versão da prova em que o cliente pediu a alteração. */
  versao?: string;
};

function valorOuTraco(value: string): string {
  return value.trim() || "—";
}

function rotuloDoCampo(field: PapelariaField): string {
  const semExemplo = field.label
    .replace(/\s*\.\s*Ex:.*$/i, "")
    .replace(/\s+Ex:.*$/i, "")
    .trim();
  switch (field.key) {
    case "nome_deputado":
      return "Nome";
    case "genero":
      return "Gênero";
    case "partido":
      return "Partido";
    default:
      return semExemplo || field.label;
  }
}

/**
 * «Informações do cliente» em seções (identificação, gabinete, contato…),
 * com o badge «Alterado pelo cliente» nos campos que o cliente mudou desde a
 * última aprovação — no formulário ou direto na prévia.
 */
export function PapelariaCamposCliente({
  fields,
  isLoading,
  values,
  camposAlterados = {},
  onChange,
  excludedFields = [],
  onToggleExclude,
  readOnly = false,
}: {
  fields: PapelariaField[] | undefined;
  isLoading: boolean;
  values: Record<string, string>;
  camposAlterados?: Record<string, CampoAlteradoCliente>;
  onChange: (key: string, value: string) => void;
  excludedFields?: string[];
  onToggleExclude?: (key: string) => void;
  /** Prova aprovada: os campos só são exibidos. */
  readOnly?: boolean;
}) {
  const [fechados, setFechados] = useState<Partial<Record<GrupoCamposId, boolean>>>({});
  const [soAlterados, setSoAlterados] = useState(false);

  if (isLoading) {
    return (
      <p className="flex items-center gap-2 py-4 text-xs text-neutral-500">
        <Loader2 className="size-3 animate-spin" aria-hidden />
        Carregando campos...
      </p>
    );
  }
  if (!fields?.length) {
    return (
      <p className="py-4 text-center text-xs text-neutral-500">
        Sem campos obrigatórios para este modelo.
      </p>
    );
  }

  const totalAlterados = fields.filter((f) => camposAlterados[f.key]).length;
  const filtrar = soAlterados && totalAlterados > 0;
  const grupos = agruparCampos(filtrar ? fields.filter((f) => camposAlterados[f.key]) : fields);

  return (
    <div className="space-y-2" data-testid="papelaria-campos-cliente">
      {totalAlterados > 0 ? (
        <div className="flex items-center justify-between gap-2 rounded border border-amber-200 bg-amber-50 px-2 py-1 text-xs text-amber-900">
          <span className="flex min-w-0 items-center gap-1 font-semibold">
            <MessageSquareWarning className="size-3 shrink-0" aria-hidden />
            {totalAlterados === 1
              ? "1 campo alterado pelo cliente"
              : `${totalAlterados} campos alterados pelo cliente`}
          </span>
          <label className="flex shrink-0 cursor-pointer items-center gap-1">
            <input
              type="checkbox"
              className="size-3"
              checked={soAlterados}
              onChange={(e) => setSoAlterados(e.target.checked)}
              data-testid="papelaria-campos-so-alterados"
            />
            Só alterados
          </label>
        </div>
      ) : null}
      {grupos.map((grupo) => {
        const alteradosNoGrupo = grupo.campos.filter((f) => camposAlterados[f.key]).length;
        const aberto = filtrar || !fechados[grupo.id];
        return (
          <section
            key={grupo.id}
            className="rounded-md border border-sagra-border"
            data-testid={`papelaria-grupo-${grupo.id}`}
          >
            <button
              type="button"
              className="flex w-full items-center gap-1.5 rounded-t-md bg-slate-50 px-2 py-1 text-left"
              aria-expanded={aberto}
              onClick={() => setFechados((prev) => ({ ...prev, [grupo.id]: aberto }))}
            >
              <span className="min-w-0 flex-1 truncate text-xs font-semibold text-secondary-blue">
                {grupo.titulo}
              </span>
              {alteradosNoGrupo > 0 ? (
                <span className="shrink-0 rounded-full bg-amber-100 px-1.5 text-xs font-semibold text-amber-800">
                  {alteradosNoGrupo} {alteradosNoGrupo === 1 ? "alterado" : "alterados"}
                </span>
              ) : null}
              <span className="shrink-0 text-xs text-neutral-400">{grupo.campos.length}</span>
              <ChevronDown
                className={cn("size-3 shrink-0 text-neutral-500 transition-transform", aberto && "rotate-180")}
                aria-hidden
              />
            </button>
            {aberto ? (
              <div className="grid grid-cols-2 gap-x-2 gap-y-1.5 p-2">
                {grupo.campos.map((field) => (
                  <CampoCliente
                    key={field.key}
                    field={field}
                    value={values[field.key] ?? ""}
                    alteracao={camposAlterados[field.key]}
                    isExcluded={excludedFields.includes(field.key)}
                    onChange={onChange}
                    onToggleExclude={readOnly ? undefined : onToggleExclude}
                    readOnly={readOnly}
                  />
                ))}
              </div>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}

function CampoCliente({
  field,
  value,
  alteracao,
  isExcluded,
  onChange,
  onToggleExclude,
  readOnly,
}: {
  field: PapelariaField;
  value: string;
  alteracao?: CampoAlteradoCliente;
  isExcluded: boolean;
  onChange: (key: string, value: string) => void;
  onToggleExclude?: (key: string) => void;
  readOnly: boolean;
}) {
  const label = rotuloDoCampo(field);
  const inputClassName = cn(
    "w-full rounded border px-2 py-0.5 text-xs transition-colors",
    alteracao ? "border-amber-400 bg-amber-50/60 ring-1 ring-amber-200" : "border-sagra-border",
    isExcluded && "bg-neutral-100 text-neutral-400 border-neutral-200 line-through",
    readOnly && "bg-slate-50 text-neutral-700",
  );
  const operadorMudou = Boolean(alteracao) && value.trim() !== (alteracao?.depois ?? "").trim();

  return (
    <div
      className={cn("min-w-0", campoOcupaLinha(field) ? "col-span-2" : "col-span-1", isExcluded && "opacity-70")}
      data-testid={`papelaria-campo-${field.key}`}
    >
      <div className="mb-0.5 flex items-center justify-between gap-1">
        <label
          title={label}
          className={cn(
            "min-w-0 flex-1 truncate text-xs font-medium text-neutral-700",
            isExcluded && "text-neutral-400 line-through",
          )}
        >
          {label}
          {field.required && !isExcluded ? " *" : ""}
        </label>
        {onToggleExclude ? (
          <button
            type="button"
            onClick={() => onToggleExclude(field.key)}
            className={cn(
              "inline-flex size-6 shrink-0 items-center justify-center rounded border transition-colors",
              isExcluded
                ? "border-amber-300 bg-amber-50 text-amber-800 hover:bg-amber-100"
                : "border-neutral-200 bg-white text-neutral-500 hover:bg-slate-50 hover:text-secondary-blue",
            )}
            aria-pressed={isExcluded}
            title={isExcluded ? "Campo omitido — clique para incluir no cartão" : "Omitir este campo do cartão"}
            aria-label={isExcluded ? "Incluir campo no cartão" : "Omitir campo do cartão"}
          >
            {isExcluded ? <EyeOff className="size-3.5" aria-hidden /> : <Eye className="size-3.5" aria-hidden />}
          </button>
        ) : null}
      </div>
      {field.type === "textarea" ? (
        <textarea
          className={inputClassName}
          rows={field.rows ?? 2}
          value={value}
          onChange={(e) => onChange(field.key, e.target.value)}
          disabled={isExcluded}
          readOnly={readOnly}
          aria-label={label}
        />
      ) : (
        <input
          type={field.type === "email" ? "email" : "text"}
          className={inputClassName}
          value={value}
          onChange={(e) => onChange(field.key, e.target.value)}
          disabled={isExcluded}
          readOnly={readOnly}
          aria-label={label}
        />
      )}
      {alteracao && !isExcluded ? (
        <div className="mt-0.5 space-y-0.5 text-xs leading-snug text-amber-900/90">
          <span
            className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-1.5 py-px font-semibold text-amber-800"
            title={`Valor original: ${valorOuTraco(alteracao.antes)}`}
            data-testid="papelaria-badge-alterado-cliente"
          >
            Alterado pelo cliente{alteracao.versao ? ` · prova ${alteracao.versao}` : ""}
          </span>
          <p className="break-words">
            <span className="font-medium">Original:</span> {valorOuTraco(alteracao.antes)}
          </p>
          {operadorMudou ? (
            <p className="break-words">
              <span className="font-medium">Pedido do cliente:</span> {valorOuTraco(alteracao.depois)}
            </p>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
