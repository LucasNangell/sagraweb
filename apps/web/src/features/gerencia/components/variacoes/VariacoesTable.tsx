import { cn } from "@sagra/ui";
import { Plus, Trash2 } from "lucide-react";

import type { AcabamentoCatalogItem } from "@/api/auxLookups";

import {
  coresForImpressao,
  impressaoForCores,
  impressaoForFv,
} from "../../impressaoCores";
import {
  IMPRESSAO_OPTIONS,
  loteCoresValue,
  lotePapelValue,
  parseImpressao,
  type TechSpec,
  type TechSpecLote,
} from "../../techSpec";
import { AcabamentosCell } from "./AcabamentosCell";
import { CellSelect, cellReadOnlyClass } from "./CellSelect";
import { FaixaPaginasCell } from "./FaixaPaginasCell";

// Larguras fixas; Acabamentos ocupa o resto — a tabela cabe sem barra de rolagem.
export const VARIACOES_COLUMNS: { key: string; label: string; className: string }[] = [
  { key: "paginas", label: "Qt. Pg.", className: "w-[3.75rem]" },
  { key: "faixa", label: "Páginas", className: "w-[6rem]" },
  { key: "formato", label: "Formato", className: "w-[12rem]" },
  { key: "papel", label: "Papel", className: "w-[11rem]" },
  { key: "impressao", label: "Impressão", className: "w-[5rem]" },
  { key: "cores", label: "Cores", className: "w-[7rem]" },
  { key: "fv", label: "F/V", className: "w-[4.5rem]" },
  { key: "maquina", label: "Máquina", className: "w-[8.5rem]" },
  { key: "acabamentos", label: "Acabamentos", className: "" },
];

/** Colunas + coluna de ações. */
export const VARIACOES_COL_COUNT = VARIACOES_COLUMNS.length + 1;

export function VariacoesColGroup() {
  return (
    <colgroup>
      {VARIACOES_COLUMNS.map((c) => (
        <col key={c.key} className={c.className} />
      ))}
      <col className="w-[3.25rem]" />
    </colgroup>
  );
}

export function VariacoesHead() {
  return (
    <thead>
      <tr className="border-b border-slate-200 bg-slate-50/90">
        {VARIACOES_COLUMNS.map((c) => (
          <th
            key={c.key}
            scope="col"
            className="px-2 py-1.5 text-center text-[0.65rem] font-bold uppercase tracking-wide text-slate-500"
          >
            {c.label}
          </th>
        ))}
        <th scope="col" className="px-1 py-1.5">
          <span className="sr-only">Ações</span>
        </th>
      </tr>
    </thead>
  );
}

function sameFormato(a: string, b: string): boolean {
  return a.trim().toLowerCase() === b.trim().toLowerCase();
}

/** Papel/cores do catálogo vão no *_link; texto fora do catálogo vai no *_desc (igual ao Access). */
function catalogOrDescPatch(
  kind: "papel" | "cores",
  value: string,
  catalog: string[],
): Partial<TechSpecLote> {
  const link = kind === "papel" ? "papel_link" : "cores_link";
  const desc = kind === "papel" ? "papel_desc" : "cores_desc";
  if (!value) return { [link]: "", [desc]: "" };
  if (catalog.includes(value)) return { [link]: value, [desc]: "" };
  return { [link]: "", [desc]: value };
}

export function VariacaoRow({
  index,
  compLabel,
  lote,
  spec,
  readOnly,
  maquinas,
  papeis,
  cores,
  acabamentos,
  formatoOptions,
  formatoOs,
  canRemove,
  onChange,
  onInsert,
  onRemove,
}: {
  index: number;
  compLabel: string;
  lote: TechSpecLote;
  spec: TechSpec;
  readOnly: boolean;
  maquinas: string[];
  papeis: string[];
  cores: string[];
  acabamentos: AcabamentoCatalogItem[];
  formatoOptions: string[];
  formatoOs: string;
  canRemove: boolean;
  onChange: (patch: Partial<TechSpecLote>) => void;
  onInsert: () => void;
  onRemove: () => void;
}) {
  const n = `${compLabel} ${index + 1}`;

  // Cores → impressão (Preto → 1/x, Policromia → 4/x) e F/V pelo verso.
  const setCores = (value: string) => {
    const impressao = impressaoForCores(lote, value);
    const parsed = parseImpressao(impressao);
    onChange({
      ...catalogOrDescPatch("cores", value, cores),
      impressao,
      frente_verso: parsed ? parsed.verso > 0 : lote.frente_verso,
    });
  };

  // Impressão → F/V e, quando determinável, Cores (4/4 → Policromia, 1/0 → Preto).
  const applyImpressao = (impressao: string, fallbackFv: boolean): Partial<TechSpecLote> => {
    const parsed = parseImpressao(impressao);
    const cor = coresForImpressao(impressao, loteCoresValue(lote), cores);
    return {
      impressao,
      frente_verso: parsed ? parsed.verso > 0 : fallbackFv,
      ...(cor ? catalogOrDescPatch("cores", cor, cores) : {}),
    };
  };

  const setImpressao = (value: string) => onChange(applyImpressao(value, false));

  // F/V Não → N/0; Sim → N/N.
  const setFv = (value: string) => {
    const fv = value === "Sim";
    onChange(applyImpressao(impressaoForFv(lote, fv), fv));
  };

  return (
    <tr className="group/row align-middle transition-colors hover:bg-slate-50/70">
      <td className="px-1 py-0.5">
        {readOnly ? (
          <span className={cellReadOnlyClass} aria-label={`Qt. Pg. ${n}`}>
            {lote.paginas || "—"}
          </span>
        ) : (
          <input
            type="number"
            min={0}
            inputMode="numeric"
            value={lote.paginas || ""}
            placeholder="0"
            onChange={(e) =>
              onChange({ paginas: Math.max(0, parseInt(e.target.value, 10) || 0) })
            }
            className="h-8 w-full rounded-md border border-transparent bg-transparent px-2 text-center text-[0.8rem] font-semibold text-slate-800 outline-none transition [appearance:textfield] hover:bg-slate-100 focus:border-secondary-blue focus:bg-white focus:ring-2 focus:ring-secondary-blue/15 [&::-webkit-inner-spin-button]:appearance-none"
            aria-label={`Qt. Pg. ${n}`}
          />
        )}
      </td>
      <td className="px-1 py-0.5">
        <FaixaPaginasCell
          value={lote.faixa_paginas ?? ""}
          readOnly={readOnly}
          ariaLabel={`Páginas ${n}`}
          onChange={(faixa, count) =>
            onChange(
              count > 0
                ? { faixa_paginas: faixa, paginas: count }
                : { faixa_paginas: undefined },
            )
          }
        />
      </td>
      <td className="px-1 py-0.5">
        <CellSelect
          value={String(lote.formato ?? "").trim() || formatoOs}
          options={formatoOptions}
          allowCustom
          singleLine
          readOnly={readOnly}
          ariaLabel={`Formato ${n}`}
          onChange={(v) =>
            // Igual ao da OS = herda (sem override): mudar o formato da OS acompanha.
            onChange({
              formato: v.trim() && !sameFormato(v, formatoOs) ? v.trim() : undefined,
            })
          }
        />
      </td>
      <td className="px-1 py-0.5">
        <CellSelect
          value={lotePapelValue(lote)}
          options={papeis}
          allowCustom
          minWidth={260}
          readOnly={readOnly}
          ariaLabel={`Papel ${n}`}
          onChange={(v) => onChange(catalogOrDescPatch("papel", v, papeis))}
        />
      </td>
      <td className="px-1 py-0.5">
        <CellSelect
          value={lote.impressao || ""}
          options={IMPRESSAO_OPTIONS}
          searchable={false}
          minWidth={110}
          singleLine
          readOnly={readOnly}
          ariaLabel={`Impressão ${n}`}
          placeholder="—"
          onChange={setImpressao}
        />
      </td>
      <td className="px-1 py-0.5">
        <CellSelect
          value={loteCoresValue(lote)}
          options={cores}
          allowCustom
          readOnly={readOnly}
          ariaLabel={`Cores ${n}`}
          onChange={setCores}
        />
      </td>
      <td className="px-1 py-0.5">
        <CellSelect
          value={lote.frente_verso ? "Sim" : "Não"}
          options={["Sim", "Não"]}
          searchable={false}
          minWidth={90}
          singleLine
          readOnly={readOnly}
          ariaLabel={`F/V ${n}`}
          onChange={setFv}
        />
      </td>
      <td className="px-1 py-0.5" data-os-machine-field>
        <CellSelect
          value={lote.maquina_link}
          options={maquinas}
          readOnly={readOnly}
          ariaLabel={`Máquina ${n}`}
          onChange={(v) => onChange({ maquina_link: v })}
        />
      </td>
      <td className="px-1 py-0.5">
        <AcabamentosCell
          selected={lote.acabamentos ?? []}
          catalog={acabamentos}
          readOnly={readOnly}
          techSpec={spec}
          ariaLabel={`Acabamentos ${n}`}
          onChange={(next) => onChange({ acabamentos: next })}
        />
      </td>
      <td className="px-1 py-0.5">
        {readOnly ? null : (
          <div className="flex items-center justify-end gap-0.5">
            {canRemove ? (
              <button
                type="button"
                onClick={onRemove}
                title="Remover variação"
                aria-label={`Remover variação ${n}`}
                className={cn(
                  "rounded-md p-1 text-slate-300 opacity-0 transition hover:bg-red-50 hover:text-red-600 focus-visible:opacity-100 group-hover/row:opacity-100",
                )}
              >
                <Trash2 className="size-3.5" aria-hidden />
              </button>
            ) : null}
            <button
              type="button"
              onClick={onInsert}
              title="Adicionar variação abaixo (outra configuração para parte das páginas)"
              aria-label={`Adicionar variação após ${n}`}
              className="rounded-md p-1 text-secondary-blue transition hover:bg-secondary-blue/10"
            >
              <Plus className="size-4" aria-hidden />
            </button>
          </div>
        )}
      </td>
    </tr>
  );
}
