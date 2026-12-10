import { cn } from "@sagra/ui";
import type { ReactNode } from "react";
import { useMemo } from "react";

import { useOsDetails } from "@/api/hooks/useOsDetails";
import { useOsComponentes } from "@/api/hooks/useSubOs";
import { toCheck } from "@/features/gerencia/utils";
import { formatDateBr } from "@/lib/format";
import { homeTestIds } from "@/lib/testId";
import {
  EMPTY_TECH_FIELD,
  extractComponentTechDetails,
  findComponenteById,
} from "../componentTechDetails";
import type { OsSearchRow } from "../types";

interface OsDetailsPanelProps {
  selected: OsSearchRow | null;
  flash?: boolean;
  embedded?: boolean;
}

export function OsDetailsPanel({
  selected,
  flash,
  embedded = false,
}: OsDetailsPanelProps) {
  const isSubOs = Boolean(selected?.is_sub_os);
  const ano = isSubOs
    ? (selected?.parent_ano ?? selected?.ano ?? null)
    : (selected?.ano ?? null);
  const id = isSubOs
    ? (selected?.parent_nr_os ?? selected?.nr_os ?? null)
    : (selected?.nr_os ?? null);
  const componenteId = isSubOs ? (selected?.componente_id ?? null) : null;

  const detailsQuery = useOsDetails(ano, id);
  const componentesQuery = useOsComponentes(ano, id, {
    includeInactive: true,
    enabled: isSubOs && ano != null && id != null,
  });

  const showDetailsFields =
    selected != null &&
    detailsQuery.isSuccess &&
    detailsQuery.data != null &&
    !detailsQuery.isFetching &&
    (!isSubOs || componentesQuery.data != null);

  const data = showDetailsFields ? detailsQuery.data : undefined;

  const componentTech = useMemo(() => {
    if (!isSubOs) {
      return null;
    }
    const comp = findComponenteById(componentesQuery.data, componenteId);
    return extractComponentTechDetails(comp);
  }, [isSubOs, componentesQuery.data, componenteId]);

  const displayLabel =
    selected?.display_label ??
    (selected?.componente_nome
      ? `${selected.parent_nr_os ?? selected.nr_os} [${selected.componente_nome}]`
      : null);

  const title = isSubOs
    ? `DETALHES — ${displayLabel ?? "Sub OS"}`
    : selected
      ? `DETALHES DA OS ${selected.nr_os}/${selected.ano}`
      : "DETALHES DA OS";

  const maquina = isSubOs
    ? (componentTech?.maquina ?? EMPTY_TECH_FIELD)
    : (data?.MaquinaLink ?? "");
  const paginas = isSubOs
    ? (componentTech?.paginas ?? EMPTY_TECH_FIELD)
    : data?.Pags != null
      ? String(data.Pags)
      : "";
  const papel = isSubOs
    ? (componentTech?.papel ?? EMPTY_TECH_FIELD)
    : [data?.PapelLink, data?.PapelDescricao].filter(Boolean).join("\n");
  const cores = isSubOs
    ? (componentTech?.cores ?? EMPTY_TECH_FIELD)
    : [data?.Cores, data?.CoresDescricao].filter(Boolean).join("\n");

  const loading =
    selected &&
    (detailsQuery.isPending ||
      detailsQuery.isLoading ||
      (detailsQuery.isFetching && !detailsQuery.data) ||
      (isSubOs &&
        componentesQuery.isPending &&
        !componentesQuery.data));

  return (
    <section
      className={cn(
        "@container/os-details flex min-h-0 flex-1 flex-col transition-shadow",
        embedded
          ? ""
          : "rounded-lg border border-sagra-border bg-white shadow-sm",
        flash && "ring-2 ring-inset ring-primary-green/40",
      )}
    >
      <div className="shrink-0 border-b border-sagra-border bg-slate-50/80 px-3 py-1.5">
        <h3 className="text-xs font-bold tracking-wide text-secondary-blue">
          {title}
        </h3>
        {isSubOs && displayLabel ? (
          <p className="mt-0.5 inline-flex rounded bg-amber-100 px-2 py-0.5 text-[0.65rem] font-semibold text-amber-900">
            Detalhes técnicos exibidos para: {displayLabel}
          </p>
        ) : null}
      </div>

      {!selected && (
        <p className="flex flex-1 items-center justify-center p-4 text-sm text-neutral-500">
          Selecione uma OS na tabela acima.
        </p>
      )}

      {selected && loading && (
        <p className="flex flex-1 items-center justify-center p-4 text-sm text-neutral-500">
          Carregando detalhes...
        </p>
      )}

      {selected && detailsQuery.isError && !detailsQuery.isFetching && (
        <div className="flex flex-1 flex-col items-center justify-center gap-2 p-4 text-sm text-sagra-danger">
          <p>Erro ao carregar detalhes.</p>
          <button
            type="button"
            onClick={() => void detailsQuery.refetch()}
            className="sagra-btn sagra-btn--search sagra-btn--sm"
            data-testid="os-details-retry"
          >
            Tentar novamente
          </button>
        </div>
      )}

      {showDetailsFields && data && (
        <div
          className={cn(
            "grid min-h-0 flex-1 grid-cols-1 gap-1.5 overflow-y-auto p-2 text-xs",
            // Colunas pela largura do próprio painel (não da janela): em 1024–1366 ele tem só ~30–40rem.
            "@min-[24rem]/os-details:grid-cols-2",
            "@min-[48rem]/os-details:grid-cols-[minmax(0,9fr)_minmax(0,9fr)_minmax(0,9fr)_minmax(0,13fr)]",
            "@min-[48rem]/os-details:grid-rows-[auto_minmax(0,1fr)]",
            // Sem overflow-hidden: em telas baixas rola em vez de cortar a Especificação.
          )}
        >
          <div className="flex min-w-0 flex-col gap-1.5 @min-[24rem]/os-details:col-span-2 @min-[48rem]/os-details:col-span-3">
            <Group title="Produção">
              <div
                className={cn(
                  "grid grid-cols-2 items-end gap-1.5",
                  "@min-[36rem]/os-details:grid-cols-[minmax(0,2.2fr)_minmax(3.25rem,0.55fr)_minmax(3.25rem,0.55fr)_minmax(3.25rem,0.55fr)_auto]",
                )}
              >
                <Field label="Máquina" value={maquina} className="col-span-2 @min-[36rem]/os-details:col-span-1">
                  <ReadonlyInput value={maquina} testId={homeTestIds.osDetails("maquina")} />
                </Field>
                <Field label="Tiragem" value={data.Tiragem}>
                  <ReadonlyInput value={data.Tiragem} testId={homeTestIds.osDetails("tiragem")} />
                </Field>
                <Field label="Páginas" value={paginas}>
                  <ReadonlyInput value={paginas} testId={homeTestIds.osDetails("paginas")} />
                </Field>
                <Field label="Modelos" value={data.ModelosArq}>
                  <ReadonlyInput value={data.ModelosArq} testId={homeTestIds.osDetails("modelos")} />
                </Field>
                <label className="flex items-end gap-1.5 pb-1 leading-tight text-neutral-600">
                  <input
                    type="checkbox"
                    checked={toCheck(data.FrenteVerso)}
                    readOnly
                    tabIndex={-1}
                    aria-readonly="true"
                    data-testid={homeTestIds.osDetails("frente-verso")}
                    onChange={() => {}}
                    className="pointer-events-none size-3.5 shrink-0 accent-primary-green"
                  />
                  <span className="whitespace-nowrap">Frente/Verso</span>
                </label>
              </div>
            </Group>

            <Group title="Formato e entrega">
              <div className="grid grid-cols-2 gap-1.5 @min-[36rem]/os-details:grid-cols-4">
                <Field label="Formato" value={data.FormatoLink}>
                  <ReadonlyInput value={data.FormatoLink} testId={homeTestIds.osDetails("formato")} />
                </Field>
                <Field label="Prioridade" value={data.EntregPrazoLink}>
                  <ReadonlyInput value={data.EntregPrazoLink} testId={homeTestIds.osDetails("prioridade")} />
                </Field>
                <Field label="Data de entrega" value={formatDateBr(data.EntregData)}>
                  <ReadonlyInput
                    value={formatDateBr(data.EntregData)}
                    testId={homeTestIds.osDetails("data")}
                  />
                </Field>
                <Field label="Turno" value={data.EntregPeriodo}>
                  <ReadonlyInput
                    value={data.EntregPeriodo}
                    testId={homeTestIds.osDetails("turno")}
                  />
                </Field>
              </div>
            </Group>
          </div>

          <Field
            label="Contato"
            value={data.ContatoTrab}
            fill
            className="min-h-[5.5rem] h-full @min-[24rem]/os-details:col-span-2 @min-[48rem]/os-details:col-span-1"
          >
            <ReadonlyTextarea value={data.ContatoTrab} fill testId={homeTestIds.osDetails("contato")} />
          </Field>

          <Group
            title="Especificação"
            className="flex min-h-0 flex-col @min-[24rem]/os-details:col-span-2 @min-[48rem]/os-details:col-span-4"
          >
            <div className="grid min-h-0 flex-1 grid-cols-1 gap-1.5 @min-[24rem]/os-details:grid-cols-2 @min-[48rem]/os-details:grid-cols-[minmax(0,9fr)_minmax(0,9fr)_minmax(0,9fr)_minmax(0,13fr)]">
              {(
                [
                  ["Papel", papel, "papel"],
                  ["Cores", cores, "cores"],
                  ["Acabamento", data.DescAcabamento, "acabamento"],
                  ["Obs", data.Observ, "obs"],
                ] as const
              ).map(([label, value, key]) => (
                <Field
                  key={key}
                  label={label}
                  value={value}
                  fill
                  // ~4 linhas: papel, cores, acabamento e obs costumam ter várias linhas.
                  className="min-h-[5.5rem] h-full"
                >
                  <ReadonlyTextarea value={value} fill testId={homeTestIds.osDetails(key)} />
                </Field>
              ))}
            </div>
          </Group>
        </div>
      )}
    </section>
  );
}

function isEmptyValue(value: unknown): boolean {
  return value == null || String(value).trim() === "";
}

function Group({
  title,
  className,
  children,
}: {
  title: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div role="group" aria-label={title} className={cn("min-w-0", className)}>
      <p className="mb-1 border-b border-sagra-border/70 pb-0.5 font-bold text-secondary-blue">
        {title}
      </p>
      {children}
    </div>
  );
}

function Field({
  label,
  value,
  children,
  className,
  fill,
}: {
  label: string;
  value: unknown;
  children: ReactNode;
  className?: string;
  fill?: boolean;
}) {
  return (
    // <label> envolvendo o campo: associa o rótulo sem precisar de id.
    <label
      className={cn(
        "min-w-0",
        fill && "flex h-full min-h-0 flex-1 flex-col",
        // Painel estreito (celular): campo vazio não ocupa espaço.
        isEmptyValue(value) &&
          (fill ? "hidden @min-[24rem]/os-details:flex" : "hidden @min-[24rem]/os-details:block"),
        className,
      )}
    >
      <span className="mb-0.5 block shrink-0 font-semibold text-neutral-600">
        {label}
      </span>
      {fill ? <div className="min-h-0 flex-1">{children}</div> : children}
    </label>
  );
}

function ReadonlyInput({
  value,
  testId,
}: {
  value: unknown;
  testId?: string;
}) {
  return (
    <input
      type="text"
      readOnly
      value={value != null ? String(value) : ""}
      title={value != null && String(value) !== "" ? String(value) : undefined}
      className="h-8 w-full truncate rounded border border-sagra-border bg-slate-50 px-2 text-[0.8125rem] outline-none focus-visible:ring-2 focus-visible:ring-secondary-blue/40"
      data-testid={testId}
    />
  );
}

function ReadonlyTextarea({
  value,
  rows,
  fill,
  testId,
}: {
  value: unknown;
  rows?: number;
  fill?: boolean;
  testId?: string;
}) {
  return (
    <textarea
      readOnly
      rows={fill ? undefined : (rows ?? 2)}
      value={value != null ? String(value) : ""}
      className={cn(
        "w-full resize-none rounded border border-sagra-border bg-slate-50 px-2 py-1 text-[0.8125rem] leading-snug outline-none focus-visible:ring-2 focus-visible:ring-secondary-blue/40",
        fill && "h-full min-h-0",
      )}
      data-testid={testId}
    />
  );
}
