import { cn } from "@sagra/ui";
import { History } from "lucide-react";
import { useId, useState } from "react";

import {
  acumularGerenciaCotaAnterior,
  fetchGerenciaCotaAnterior,
  type GerenciaCotaAnterior,
} from "@/api/os";

import type { GerenciaFormState, GerenciaFormUpdater } from "../types";
import {
  type ComponenteCalcResumo,
  type ComponenteTipo,
  getCalculosDisplayRows,
  type TechSpec,
} from "../techSpec";
import {
  applyUsarTodaCota,
  computeTiragemMaximaFromForm,
  formatCoefA4Display,
  formatCotaEstimada,
  parseCoefA4Value,
  parseCotaEstimadaValue,
  patchTiragemMaximaFromCota,
  recalculateGerenciaCalcs,
} from "../utils";
import { Field, gerenciaInputClass } from "./gerenciaFormUi";

const CALC_FIELD_BY_TIPO: Record<
  ComponenteTipo,
  { color: keyof GerenciaFormState; pb: keyof GerenciaFormState }
> = {
  CAPA: { color: "calc_capa_color", pb: "calc_capa_pb" },
  MIOLO: { color: "calc_miolo_color", pb: "calc_miolo_pb" },
  ENCARTE: { color: "calc_encarte_color", pb: "calc_encarte_pb" },
};

/** Semestre corrente pela data: jan–jun = 1, jul–dez = 2 (ex.: "2026/2"). */
export function semestreCorrenteRotulo(hoje: Date = new Date()): string {
  return `${hoje.getFullYear()}/${hoje.getMonth() < 6 ? 1 : 2}`;
}

interface CalculosCustosPanelProps {
  form: GerenciaFormState;
  update: GerenciaFormUpdater;
  techSpec: TechSpec;
  readOnly: boolean;
}

function sumRows(rows: ComponenteCalcResumo[]) {
  return rows.reduce(
    (acc, r) => ({
      color: acc.color + r.color,
      pb: acc.pb + r.pb,
      outras: acc.outras + r.outras,
      total: acc.total + r.total,
    }),
    { color: 0, pb: 0, outras: 0, total: 0 },
  );
}

export function CalculosCustosPanel({
  form,
  update,
  techSpec,
  readOnly,
}: CalculosCustosPanelProps) {
  const rows = getCalculosDisplayRows(techSpec, form);
  const totals = sumRows(rows);
  const hasOutras = rows.some((r) => r.outras > 0);
  const tiragemFinalId = useId();
  const cotaAtualId = useId();
  const rotuloCota = `Cota ${semestreCorrenteRotulo()}`;
  const [acumuloAberto, setAcumuloAberto] = useState(false);
  const [anterior, setAnterior] = useState<GerenciaCotaAnterior | null>(null);
  const [acumuloStatus, setAcumuloStatus] = useState<"idle" | "loading" | "saving" | "error">(
    "idle",
  );
  const [acumuloErro, setAcumuloErro] = useState("");
  const cliente = {
    categoria: form.req_categoria,
    nome_usuario: form.req_solicitante,
    nro_os: Number.parseInt(form.op_os, 10) || 0,
  };
  const podeAcumular = !readOnly && form.req_solicitante.trim().length >= 2;

  const aplicarSaldo = (saldo: number) =>
    update((prev) => {
      const merged = { ...prev, op_cota_atual: formatCotaEstimada(saldo) };
      return { op_cota_atual: merged.op_cota_atual, ...patchTiragemMaximaFromCota(merged, calcOpts) };
    });

  const alternarAcumulo = async () => {
    if (acumuloAberto) {
      setAcumuloAberto(false);
      return;
    }
    setAcumuloAberto(true);
    setAcumuloStatus("loading");
    try {
      const res = await fetchGerenciaCotaAnterior(cliente);
      setAnterior(res.anterior);
      setAcumuloStatus("idle");
    } catch (e) {
      setAcumuloErro(e instanceof Error ? e.message : "Falha ao consultar a cota anterior.");
      setAcumuloStatus("error");
    }
  };

  const confirmarAcumulo = async () => {
    setAcumuloStatus("saving");
    try {
      const res = await acumularGerenciaCotaAnterior(cliente);
      setAnterior(res.anterior);
      aplicarSaldo(res.anterior.saldo_atual);
      setAcumuloStatus("idle");
    } catch (e) {
      setAcumuloErro(e instanceof Error ? e.message : "Falha ao acumular a cota.");
      setAcumuloStatus("error");
    }
  };
  const calcOpts = { techSpec };

  const setCalc = (field: keyof GerenciaFormState, value: string) => {
    update((prev) => {
      const merged = { ...prev, [field]: value };
      const withCalcs = { ...merged, ...recalculateGerenciaCalcs(merged, calcOpts) };
      return { ...withCalcs, ...patchTiragemMaximaFromCota(withCalcs, calcOpts) };
    });
  };

  return (
    <div className="space-y-3">
      <div>
        <p className="mb-1.5 text-[0.65rem] font-semibold uppercase tracking-wide text-slate-500">
          Páginas por componente
        </p>
        {rows.length === 0 ? (
          <p className="rounded-md border border-dashed border-slate-200 bg-slate-50/80 px-2 py-3 text-center text-xs text-slate-500">
            Adicione componentes em Detalhes Técnicos para calcular automaticamente.
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-slate-200">
            <table className="w-full min-w-[280px] border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 text-left text-[0.65rem] font-semibold uppercase text-slate-500">
                  <th className="px-2 py-1.5">Componente</th>
                  <th className="px-2 py-1.5 text-right">Policromia</th>
                  <th className="px-2 py-1.5 text-right">P/B</th>
                  {hasOutras ? (
                    <th className="px-2 py-1.5 text-right" title="Cores não classificadas no lote">
                      Outras
                    </th>
                  ) : null}
                  <th className="px-2 py-1.5 text-right">Total</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const fields = row.tipo ? CALC_FIELD_BY_TIPO[row.tipo] : undefined;
                  return (
                  <ComponenteCalcRow
                    key={row.tipo ?? row.label}
                    row={row}
                    readOnly={readOnly}
                    autoFromSpec={techSpec.componentes.length > 0}
                    showOutras={hasOutras}
                    colorValue={
                      fields ? (form[fields.color] as string) : String(row.color)
                    }
                    pbValue={
                      fields ? (form[fields.pb] as string) : String(row.pb)
                    }
                    onColorChange={(v) => {
                      if (fields) setCalc(fields.color, v);
                    }}
                    onPbChange={(v) => {
                      if (fields) setCalc(fields.pb, v);
                    }}
                  />
                  );
                })}
                <tr className="border-t border-slate-200 bg-slate-50/90 font-semibold text-slate-800">
                  <td className="px-2 py-1.5">Total</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{totals.color}</td>
                  <td className="px-2 py-1.5 text-right tabular-nums">{totals.pb}</td>
                  {hasOutras ? (
                    <td className="px-2 py-1.5 text-right tabular-nums text-amber-700">
                      {totals.outras}
                    </td>
                  ) : null}
                  <td className="px-2 py-1.5 text-right tabular-nums">{totals.total}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
        {hasOutras ? (
          <p className="mt-1 text-[0.6rem] text-amber-700">
            &quot;Outras&quot;: páginas sem tipo de cor definido no lote — selecione P/B ou policromia
            nas variações.
          </p>
        ) : null}
      </div>

      <div className="flex flex-col gap-3 xl:flex-row xl:items-end xl:gap-4">
        <div className="grid min-w-0 flex-1 grid-cols-2 items-end gap-2 sm:grid-cols-4">
          <div className="min-w-0">
            <div className="flex min-h-[1rem] items-center justify-between gap-1">
              <label htmlFor={cotaAtualId} className="text-xs font-semibold text-slate-600">
                {rotuloCota}
              </label>
              {podeAcumular ? (
                <button
                  type="button"
                  onClick={() => void alternarAcumulo()}
                  aria-expanded={acumuloAberto}
                  className="flex shrink-0 items-center gap-0.5 text-[0.6rem] font-semibold leading-none text-secondary-blue underline-offset-2 hover:underline"
                  title="Acumular a cota restante do semestre anterior"
                >
                  <History className="size-3" aria-hidden />
                  Acumular
                </button>
              ) : null}
            </div>
            <input
              id={cotaAtualId}
              readOnly
              tabIndex={-1}
              inputMode="decimal"
              value={form.op_cota_atual}
              className={cn(
                gerenciaInputClass,
                "min-w-0 bg-slate-50 text-slate-700",
              )}
              placeholder="—"
              title="Cota disponível do solicitante no semestre, calculada pelo sistema"
            />
          </div>
          <Field label="Tiragem máxima" className="min-w-0">
            <input
              readOnly
              tabIndex={-1}
              value={
                form.op_cota_atual.trim()
                  ? computeTiragemMaximaFromForm(form, calcOpts)
                  : form.op_tiragem_pret
              }
              className={cn(
                gerenciaInputClass,
                "min-w-0 bg-slate-50 text-slate-700",
              )}
              title="Calculada a partir da cota atual, páginas e formato"
            />
          </Field>
          <div className="min-w-0">
            <div className="flex min-h-[1rem] items-center justify-between gap-1">
              <label
                htmlFor={tiragemFinalId}
                className="text-xs font-semibold text-slate-600"
              >
                Tiragem final
              </label>
              {!readOnly ? (
                <button
                  type="button"
                  disabled={!computeTiragemMaximaFromForm(form, calcOpts)}
                  onClick={() =>
                    update((prev) => applyUsarTodaCota(prev, calcOpts))
                  }
                  className="shrink-0 text-[0.6rem] font-semibold leading-none text-secondary-blue underline-offset-2 hover:underline disabled:cursor-not-allowed disabled:no-underline disabled:opacity-40"
                  title="Define tiragem final e sincroniza cálculos"
                >
                  Usar toda cota
                </button>
              ) : null}
            </div>
            <input
              id={tiragemFinalId}
              readOnly={readOnly}
              value={form.op_tiragem_final}
              onChange={(e) => {
                const v = e.target.value;
                update((prev) => {
                  const merged = {
                    ...prev,
                    op_tiragem_final: v,
                    val_tiragem: v,
                    calc_tiragem: v,
                  };
                  const withCalcs = {
                    ...merged,
                    ...recalculateGerenciaCalcs(merged, calcOpts),
                  };
                  return {
                    ...withCalcs,
                    ...patchTiragemMaximaFromCota(withCalcs, calcOpts),
                  };
                });
              }}
              className={cn(gerenciaInputClass, "min-w-0")}
            />
          </div>
          <Field label="Qt. Modelos" className="min-w-0">
            <input
              readOnly={readOnly}
              inputMode="numeric"
              value={form.val_modelos}
              onChange={(e) => {
                const v = e.target.value;
                update((prev) => {
                  const merged = { ...prev, val_modelos: v };
                  const withCalcs = {
                    ...merged,
                    ...recalculateGerenciaCalcs(merged, calcOpts),
                  };
                  return {
                    ...withCalcs,
                    ...patchTiragemMaximaFromCota(withCalcs, calcOpts),
                  };
                });
              }}
              className={cn(gerenciaInputClass, "min-w-0")}
              title="Cada modelo consome a tiragem na cota (10 × 3 modelos = 30)"
            />
          </Field>
        </div>

        <div
          className="hidden h-10 w-px shrink-0 bg-slate-200 xl:block"
          aria-hidden
        />

        <div className="grid min-w-0 flex-1 grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto] items-end gap-2">
          <Field label="Coeficiente A4" className="min-w-0">
            <input
              readOnly={readOnly}
              inputMode="decimal"
              value={form.calc_coef_a4}
              onChange={(e) => update({ calc_coef_a4: e.target.value })}
              onBlur={() => {
                const n = parseCoefA4Value(form.calc_coef_a4);
                if (n <= 0) return;
                const formatted = formatCoefA4Display(n);
                if (formatted === form.calc_coef_a4) return;
                update({ calc_coef_a4: formatted });
              }}
              title="Unidades por folha A4 (editável conforme a montagem)"
              className={cn(
                gerenciaInputClass,
                "min-w-0 font-bold text-secondary-blue",
                readOnly && "bg-slate-100",
              )}
            />
          </Field>
          <div className="min-w-0">
            <div className="flex min-h-[1rem] items-center justify-between gap-1">
              <label
                htmlFor="gerencia-calc-cota-estimada"
                className="text-xs font-semibold text-slate-600"
              >
                Cota estimada
              </label>
              {!readOnly ? (
                <button
                  type="button"
                  onClick={() =>
                    update((prev) => ({
                      ...prev,
                      ...recalculateGerenciaCalcs(prev, {
                        ...calcOpts,
                        updateCota: true,
                      }),
                    }))
                  }
                  className="shrink-0 text-[0.6rem] font-semibold leading-none text-secondary-blue underline-offset-2 hover:underline"
                  title="Recalcula a cota estimada com a fórmula atual"
                >
                  Calcular
                </button>
              ) : null}
            </div>
            <input
              id="gerencia-calc-cota-estimada"
              readOnly={readOnly}
              inputMode="numeric"
              value={form.calc_cota_total}
              onChange={(e) => update({ calc_cota_total: e.target.value })}
              onBlur={() => {
                const raw = form.calc_cota_total.trim();
                if (!raw) return;
                const n = parseCotaEstimadaValue(raw);
                if (!Number.isFinite(n) || n < 0) return;
                const formatted = formatCotaEstimada(n);
                if (formatted === form.calc_cota_total) return;
                update({ calc_cota_total: formatted });
              }}
              title="Recalculada automaticamente ao alterar tiragem, páginas, formato, modelos ou cores; Calcular força o recálculo"
              className={cn(
                gerenciaInputClass,
                "min-w-0 border-emerald-200 bg-emerald-50 font-bold text-primary-green",
                readOnly && "bg-emerald-50/80",
              )}
            />
          </div>
          <DebitarCgrafToggle
            checked={form.chk_debitar_cgraf}
            readOnly={readOnly}
            onChange={(v) => update({ chk_debitar_cgraf: v })}
          />
        </div>
      </div>

      {acumuloAberto ? (
        <div
          role="region"
          aria-label="Cota do semestre anterior"
          className="rounded-md border border-slate-200 bg-slate-50 p-2 text-xs text-slate-700"
        >
          {acumuloStatus === "loading" ? (
            <p>Consultando a cota do semestre anterior…</p>
          ) : acumuloStatus === "error" ? (
            <p className="text-red-700">{acumuloErro}</p>
          ) : !anterior ? (
            <p>Só deputados têm cota para acumular.</p>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <ul className="space-y-0.5">
                <li>
                  Restante de {anterior.semestre} ({anterior.tipo.toUpperCase()}):{" "}
                  <strong className="tabular-nums">{formatCotaEstimada(anterior.restante)}</strong>
                  <span className="text-slate-500">
                    {" "}
                    (limite {formatCotaEstimada(anterior.limite)} − consumo{" "}
                    {formatCotaEstimada(anterior.consumo)})
                  </span>
                </li>
                <li>
                  Já acumulado em {anterior.semestre_atual}:{" "}
                  <strong className="tabular-nums">{formatCotaEstimada(anterior.acumulado)}</strong>
                </li>
              </ul>
              <button
                type="button"
                disabled={anterior.restante <= 0 || acumuloStatus === "saving" || anterior.acumulado === anterior.restante}
                onClick={() => void confirmarAcumulo()}
                className="rounded-md bg-secondary-blue px-2.5 py-1 font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40"
              >
                {acumuloStatus === "saving"
                  ? "Acumulando…"
                  : anterior.acumulado === anterior.restante && anterior.restante > 0
                    ? "Acumulado"
                    : `Acumular em ${anterior.semestre_atual}`}
              </button>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

function ComponenteCalcRow({
  row,
  readOnly,
  autoFromSpec,
  showOutras,
  colorValue,
  pbValue,
  onColorChange,
  onPbChange,
}: {
  row: ComponenteCalcResumo;
  readOnly: boolean;
  autoFromSpec: boolean;
  showOutras: boolean;
  colorValue: string;
  pbValue: string;
  onColorChange: (v: string) => void;
  onPbChange: (v: string) => void;
}) {
  const displayColor = autoFromSpec ? String(row.color) : colorValue;
  const displayPb = autoFromSpec ? String(row.pb) : pbValue;

  return (
    <tr className="border-t border-slate-100">
      <td className="px-2 py-1 font-medium text-slate-700">{row.label}</td>
      <td className="px-2 py-1 text-right">
        <CalcCellInput
          readOnly={readOnly || autoFromSpec}
          value={displayColor}
          onChange={onColorChange}
        />
      </td>
      <td className="px-2 py-1 text-right">
        <CalcCellInput
          readOnly={readOnly || autoFromSpec}
          value={displayPb}
          onChange={onPbChange}
        />
      </td>
      {showOutras ? (
        <td className="px-2 py-1 text-right tabular-nums text-amber-700">
          {row.outras || "—"}
        </td>
      ) : null}
      <td className="px-2 py-1 text-right tabular-nums font-medium">{row.total}</td>
    </tr>
  );
}

function CalcCellInput({
  value,
  readOnly,
  onChange,
}: {
  value: string;
  readOnly: boolean;
  onChange: (v: string) => void;
}) {
  if (readOnly) {
    return <span className="tabular-nums">{value || "0"}</span>;
  }
  return (
    <input
      type="number"
      min={0}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-14 rounded border border-slate-200 px-1.5 py-0.5 text-right text-xs tabular-nums"
    />
  );
}

function DebitarCgrafToggle({
  checked,
  readOnly,
  onChange,
}: {
  checked: boolean;
  readOnly: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <div className="flex shrink-0 flex-col items-center">
      <span className="max-w-[5.5rem] text-center text-xs font-semibold leading-tight text-slate-600">
        Debitar cota CGraf
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label="Debitar cota CGraf"
        disabled={readOnly}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative mt-1 inline-flex h-8 w-11 shrink-0 items-center rounded-full border-2 border-transparent transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-secondary-blue/30",
          checked ? "bg-primary-green" : "bg-slate-200",
          readOnly ? "cursor-not-allowed opacity-60" : "cursor-pointer",
        )}
      >
        <span
          className={cn(
            "pointer-events-none inline-block size-5 rounded-full bg-white shadow transition-transform",
            checked ? "translate-x-5" : "translate-x-0",
          )}
        />
      </button>
    </div>
  );
}
