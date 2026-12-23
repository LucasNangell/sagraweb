import { cn } from "@sagra/ui";
import {
  ChevronDown,
  ChevronUp,
  Eraser,
  Filter,
  RefreshCw,
  Save,
  Undo2,
} from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  useOsFilterFormatos,
  useOsFilterProducts,
  useOsFilterRequesters,
  useOsFilterYears,
} from "@/api/hooks/useOsFilterOptions";
import {
  useCategoriasLookup,
  useMaquinasLookup,
  useSetoresLookup,
  useSituacoesLookup,
} from "@/api/hooks/useAuxLookups";
import { MultiSelect } from "@/components/ui/multi-select";
import { SearchableMultiSelect } from "@/components/ui/searchable-multi-select";
import { useEstadoTransferivel } from "@/features/atualizacao/passagem";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { homeTestIds } from "@/lib/testId";
import {
  formatNrOsFilter,
  nrOsPatchFromValues,
  parseNrOsInput,
} from "../nrOsFilter";
import { getActiveFilterValueSummary } from "../filterStatus";
import { hasOsHomeAdvancedFilters } from "../osSearchUtils";
import { useOsFiltersStore } from "../osFiltersStore";
import { formatProcessoMask } from "../processoMask";
import { PRIORIDADE_OPTIONS } from "../types";
import type { OsSearchFilters, SavedFilter } from "../types";

interface OsFiltersPanelProps {
  filtersOverride?: OsSearchFilters;
  onRefresh: () => void;
  isFetching?: boolean;
  savedFilters: SavedFilter[];
  savedFilterId: string;
  onSavedFilterChange: (id: string) => void;
  titleStatus: ReactNode;
  onPatchFilters: (patch: Partial<OsSearchFilters>) => void;
  onResetFilters: () => void;
  onOpenSettings?: () => void;
  onSaveCurrentFilters?: () => void;
}

export function OsFiltersPanel({
  filtersOverride,
  onRefresh,
  isFetching,
  savedFilters,
  savedFilterId,
  onSavedFilterChange,
  titleStatus,
  onPatchFilters,
  onResetFilters,
  onOpenSettings,
  onSaveCurrentFilters,
}: OsFiltersPanelProps) {
  const homeFilters = useOsFiltersStore((s) => s.filters);
  const filters = filtersOverride ?? homeFilters;
  const [mobileExpanded, setMobileExpanded] = useEstadoTransferivel(
    "home.filtrosAbertosMobile",
    false,
  );

  const [productsOpen, setProductsOpen] = useState(false);
  const [productSearch, setProductSearch] = useState("");
  const debouncedProductSearch = useDebouncedValue(productSearch, 250);

  const [requestersOpen, setRequestersOpen] = useState(false);
  const [requesterSearch, setRequesterSearch] = useState("");
  const debouncedRequesterSearch = useDebouncedValue(requesterSearch, 250);

  const [formatosOpen, setFormatosOpen] = useState(false);
  const [formatoSearch, setFormatoSearch] = useState("");
  const debouncedFormatoSearch = useDebouncedValue(formatoSearch, 250);
  const hasAdvanced = hasOsHomeAdvancedFilters(filters);
  const [advancedOpen, setAdvancedOpen] = useEstadoTransferivel(
    "home.filtrosAvancados",
    hasAdvanced,
  );

  useEffect(() => {
    if (hasAdvanced) {
      setAdvancedOpen(true);
    }
  }, [hasAdvanced]);

  const setoresQuery = useSetoresLookup();
  const situacoesQuery = useSituacoesLookup();
  const categoriasQuery = useCategoriasLookup();
  const maquinasQuery = useMaquinasLookup();
  const yearsQuery = useOsFilterYears();
  const productsQuery = useOsFilterProducts(debouncedProductSearch, productsOpen);
  const formatosQuery = useOsFilterFormatos(debouncedFormatoSearch, formatosOpen);
  const requestersQuery = useOsFilterRequesters(
    debouncedRequesterSearch,
    requestersOpen,
    filters.categorias,
  );

  // Texto livre do Nr OS ("2244, 2250"): preserva vírgula/espaço enquanto digita.
  const nrOsFromFilters = formatNrOsFilter(filters);
  const [nrOsText, setNrOsText] = useState(nrOsFromFilters);
  useEffect(() => {
    // Mudança externa (limpar, filtro salvo): reflete no campo se divergir.
    setNrOsText((current) =>
      parseNrOsInput(current).join(", ") === nrOsFromFilters
        ? current
        : nrOsFromFilters,
    );
  }, [nrOsFromFilters]);

  const yearOptions = useMemo(() => {
    const years = yearsQuery.data?.data ?? [];
    return years.map((y) => ({ value: String(y), label: String(y) }));
  }, [yearsQuery.data?.data]);

  const anosAsStrings = (filters.anos ?? []).map(String);

  // "/" leva ao Nr OS (o filtro mais usado), como a busca de sites conhecidos.
  const nrOsInputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (
        target?.closest("input, textarea, select, [contenteditable='true'], [role='dialog']")
      ) {
        return;
      }
      const input = nrOsInputRef.current;
      if (!input || input.offsetParent === null) {
        return;
      }
      event.preventDefault();
      input.focus();
      input.select();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  const activeSummary = getActiveFilterValueSummary(filters).join(" · ");

  const defaultSavedFilter = useMemo(
    () => savedFilters.find((f) => f.is_default) ?? null,
    [savedFilters],
  );
  const showBackToDefault =
    defaultSavedFilter != null &&
    String(defaultSavedFilter.id) !== savedFilterId;

  return (
    <section className="@container/os-filters relative z-30 shrink-0 overflow-visible rounded-lg border border-sagra-border border-t-4 border-t-secondary-blue bg-white shadow-sm">
      <div className="flex items-center justify-between gap-2 border-b border-sagra-border px-3 py-2 md:hidden">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-secondary-blue">
            {titleStatus}
          </h2>
          {!mobileExpanded && activeSummary ? (
            <p
              className="truncate text-xs text-neutral-600"
              title={activeSummary}
              data-testid="os-filters-mobile-summary"
            >
              {activeSummary}
            </p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => setMobileExpanded((v) => !v)}
          className="inline-flex min-h-11 shrink-0 items-center gap-1 rounded border border-sagra-border px-3 text-xs font-medium text-neutral-600"
          aria-expanded={mobileExpanded}
          data-testid={homeTestIds.osFiltersExpand}
        >
          {mobileExpanded ? (
            <>
              Ocultar <ChevronUp className="size-3.5" />
            </>
          ) : (
            <>
              Expandir <ChevronDown className="size-3.5" />
            </>
          )}
        </button>
      </div>

      <div className={cn(!mobileExpanded && "hidden", "md:block")}>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sagra-border px-3 py-2">
          <h2 className="hidden min-w-0 flex-1 text-sm font-semibold text-secondary-blue md:block">
            {titleStatus}
          </h2>

          <div className="flex flex-wrap items-center gap-4 text-xs text-neutral-600">
            <label className="flex cursor-pointer items-center gap-1.5 whitespace-nowrap">
              <input
                type="checkbox"
                checked={filters.includeOs}
                onChange={(e) =>
                  onPatchFilters({ includeOs: e.target.checked, page: 1 })
                }
                className="accent-primary-green"
                data-testid={homeTestIds.osFiltersOs}
              />
              Exibir OSs
            </label>
            <label className="flex cursor-pointer items-center gap-1.5 whitespace-nowrap">
              <input
                type="checkbox"
                checked={filters.includeSp}
                onChange={(e) =>
                  onPatchFilters({ includeSp: e.target.checked, page: 1 })
                }
                className="accent-primary-green"
                data-testid={homeTestIds.osFiltersSp}
              />
              Exibir SPs
            </label>
          </div>
        </div>

        {/*
          Layout (container os-filters = largura do painel):
          - < 68rem: filtros salvos + ações numa linha no topo; grupos ocupam a largura toda abaixo.
          - >= 68rem: filtros salvos à esquerda, grupos no meio, ações à direita.
        */}
        <div className="os-filter-groups grid grid-cols-[minmax(0,1fr)_auto] gap-3 px-3 py-3 @min-[68rem]/os-filters:grid-cols-[11rem_minmax(0,1fr)_auto] @min-[68rem]/os-filters:gap-4">
          <div className="os-filter-rail col-start-1 row-start-1 flex min-w-0 flex-wrap items-center gap-2 @min-[68rem]/os-filters:flex-col @min-[68rem]/os-filters:flex-nowrap @min-[68rem]/os-filters:items-stretch @min-[68rem]/os-filters:border-r @min-[68rem]/os-filters:border-sagra-border @min-[68rem]/os-filters:pr-4">
            {onOpenSettings ? (
              <button
                type="button"
                title="Preferências de filtros"
                onClick={onOpenSettings}
                className="sagra-btn sagra-btn--outline sagra-btn--sm h-8 shrink-0 @min-[68rem]/os-filters:w-full"
                aria-label="Abrir preferências de filtros"
                data-testid={homeTestIds.osFiltersCreate}
              >
                <Filter className="size-3.5" />
                <span className="text-xs font-medium">Gerenciar filtros</span>
              </button>
            ) : null}
            <select
              value={savedFilterId}
              onChange={(e) => onSavedFilterChange(e.target.value)}
              className="h-8 min-w-[10rem] max-w-[20rem] flex-1 rounded border border-sagra-border bg-white px-2 text-sm @min-[68rem]/os-filters:w-full @min-[68rem]/os-filters:max-w-none @min-[68rem]/os-filters:flex-none"
              aria-label="Filtros salvos"
              data-testid={homeTestIds.osFiltersSaved}
            >
              <option value="">Meus Filtros...</option>
              {savedFilters.map((f) => (
                <option key={f.id} value={String(f.id)}>
                  {f.nome}
                  {f.is_default ? " (Padrão)" : ""}
                </option>
              ))}
            </select>
            {showBackToDefault ? (
              <button
                type="button"
                title={`Voltar ao filtro padrão: ${defaultSavedFilter.nome}`}
                onClick={() =>
                  onSavedFilterChange(String(defaultSavedFilter.id))
                }
                className="sagra-btn sagra-btn--outline sagra-btn--sm h-8 shrink-0 @min-[68rem]/os-filters:w-full"
                data-testid={homeTestIds.osFiltersBackToDefault}
              >
                <Undo2 className="size-3.5" aria-hidden />
                <span className="text-xs font-medium">Voltar ao padrão</span>
              </button>
            ) : null}
          </div>

          <div className="@container/os-groups col-span-2 row-start-2 min-w-0 border-t border-sagra-border pt-3 @min-[68rem]/os-filters:col-span-1 @min-[68rem]/os-filters:col-start-2 @min-[68rem]/os-filters:row-start-1 @min-[68rem]/os-filters:border-t-0 @min-[68rem]/os-filters:pt-0">
          <div className="os-filter-group-grid grid min-w-0 grid-cols-1 gap-3 @min-[34rem]/os-groups:grid-cols-2 @min-[34rem]/os-groups:gap-x-4 @min-[50rem]/os-groups:grid-cols-[minmax(16.5rem,1fr)_minmax(0,1.45fr)_minmax(0,1.1fr)_minmax(9rem,0.85fr)]">
            <FilterGroup title="Ordem de serviço" className={groupDivider}>
              <FilterField label="Nr OS/Ano" labelWidth="os">
                <div className="flex min-w-0 w-full items-center gap-1.5">
                  <input
                    type="text"
                    inputMode="numeric"
                    placeholder="Ex: 2244, 2250"
                    title="Vários números: separe por vírgula (ex.: 2244, 2250, 5012). Atalho: /"
                    ref={nrOsInputRef}
                    aria-keyshortcuts="/"
                    value={nrOsText}
                    onChange={(e) => {
                      const raw = e.target.value.replace(/[^\d,;\s]/g, "");
                      setNrOsText(raw);
                      const values = parseNrOsInput(raw);
                      if (values.join(", ") === nrOsFromFilters) {
                        return;
                      }
                      onPatchFilters({
                        ...nrOsPatchFromValues(values),
                        page: 1,
                      });
                    }}
                    className={cn(inputClass, "min-w-[5rem] flex-1")}
                    aria-label="Nr OS"
                    data-testid={homeTestIds.osFiltersNrOs}
                  />
                  <span
                    className="shrink-0 text-sm font-semibold text-neutral-400"
                    aria-hidden
                  >
                    /
                  </span>
                  <MultiSelect
                    label="Ano"
                    hideLabel
                    aria-label="Ano"
                    testId={homeTestIds.osFiltersAno}
                    className="min-w-[5rem] flex-1"
                    dropdownClassName="min-w-[8rem]"
                    options={yearOptions}
                    value={anosAsStrings}
                    onChange={(vals) =>
                      onPatchFilters({
                        anos: vals
                          .map((v) => Number.parseInt(v, 10))
                          .filter((n) => !Number.isNaN(n)),
                        page: 1,
                      })
                    }
                    disabled={yearsQuery.isLoading && yearOptions.length === 0}
                    placeholder={
                      yearsQuery.isLoading ? "Carregando..." : "Todos"
                    }
                  />
                </div>
              </FilterField>
              <FilterField label="Processo" labelWidth="os">
                <input
                  type="text"
                  inputMode="numeric"
                  placeholder="00.000.000/0000"
                  value={filters.processo ?? ""}
                  onChange={(e) =>
                    onPatchFilters({
                      processo: formatProcessoMask(e.target.value),
                      page: 1,
                    })
                  }
                  className={cn(inputClass, "min-w-0 w-full")}
                  aria-label="Processo"
                  data-testid={homeTestIds.osFiltersProcesso}
                />
              </FilterField>
            </FilterGroup>

            <FilterGroup title="Dados da OS" className={groupDivider}>
              <FilterField label="Título" labelWidth="compact">
                <input
                  type="text"
                  aria-label="Título"
                  value={filters.titulo ?? ""}
                  onChange={(e) =>
                    onPatchFilters({ titulo: e.target.value, page: 1 })
                  }
                  className={cn(inputClass, "min-w-0 flex-1")}
                  data-testid={homeTestIds.osFiltersTitulo}
                />
              </FilterField>
              <FilterField label="Produto" labelWidth="compact">
                <SearchableMultiSelect
                  label="Produto"
                  hideLabel
                  aria-label="Produto"
                  className="min-w-0 w-full flex-1"
                  testId={homeTestIds.osFiltersProduto}
                  value={filters.produtos}
                  onChange={(produtos) =>
                    onPatchFilters({ produtos, produto: "", page: 1 })
                  }
                  options={productsQuery.data?.data ?? []}
                  isLoading={productsQuery.isFetching}
                  searchQuery={productSearch}
                  onSearchChange={setProductSearch}
                  onOpen={() => setProductsOpen(true)}
                />
              </FilterField>
            </FilterGroup>

            <FilterGroup title="Solicitante" className={groupDivider}>
              <FilterField label="Categoria" labelWidth="pair">
                <MultiSelect
                  label="Categoria"
                  hideLabel
                  aria-label="Categoria"
                  className="min-w-0 w-full flex-1"
                  testId={homeTestIds.osFiltersCategoria}
                  options={categoriasQuery.data ?? []}
                  value={filters.categorias}
                  onChange={(categorias) =>
                    onPatchFilters({
                      categorias,
                      solicitantes: [],
                      solicitante: "",
                      page: 1,
                    })
                  }
                  disabled={
                    categoriasQuery.isLoading &&
                    (categoriasQuery.data ?? []).length === 0
                  }
                  placeholder={
                    categoriasQuery.isLoading &&
                    (categoriasQuery.data ?? []).length === 0
                      ? "Carregando..."
                      : "Todos"
                  }
                  isLoading={categoriasQuery.isLoading}
                />
              </FilterField>
              <FilterField label="Nome" labelWidth="pair">
                <SearchableMultiSelect
                  label="Nome"
                  hideLabel
                  aria-label="Nome"
                  className="min-w-0 w-full flex-1"
                  testId={homeTestIds.osFiltersNome}
                  value={filters.solicitantes}
                  onChange={(solicitantes) =>
                    onPatchFilters({ solicitantes, solicitante: "", page: 1 })
                  }
                  options={requestersQuery.data?.data ?? []}
                  isLoading={requestersQuery.isFetching}
                  searchQuery={requesterSearch}
                  onSearchChange={setRequesterSearch}
                  onOpen={() => setRequestersOpen(true)}
                />
              </FilterField>
            </FilterGroup>

            <FilterGroup title="Andamento">
              <FilterField label="Setor" labelWidth="compact">
                <MultiSelect
                  label="Setor"
                  hideLabel
                  aria-label="Setor"
                  className="min-w-0 w-full flex-1"
                  testId={homeTestIds.osFiltersSetor}
                  options={setoresQuery.data ?? []}
                  value={filters.setor}
                  onChange={(setor) => onPatchFilters({ setor, page: 1 })}
                  disabled={setoresQuery.isLoading}
                />
              </FilterField>
              <FilterField label="Situação" labelWidth="compact">
                <MultiSelect
                  label="Situação"
                  hideLabel
                  aria-label="Situação"
                  className="min-w-0 w-full flex-1"
                  testId={homeTestIds.osFiltersSituacao}
                  options={situacoesQuery.data ?? []}
                  value={filters.situacao}
                  onChange={(situacao) => onPatchFilters({ situacao, page: 1 })}
                  disabled={situacoesQuery.isLoading}
                />
              </FilterField>
            </FilterGroup>
          </div>
          </div>

          <div className="os-filter-actions col-start-2 row-start-1 flex items-start justify-end gap-1.5 @min-[68rem]/os-filters:col-start-3 @min-[68rem]/os-filters:flex-col @min-[68rem]/os-filters:items-center @min-[68rem]/os-filters:justify-center @min-[68rem]/os-filters:border-l @min-[68rem]/os-filters:border-sagra-border @min-[68rem]/os-filters:pl-4">
            <div className="flex gap-1.5 @min-[68rem]/os-filters:flex-col">
              <button
                type="button"
                title="Limpar filtros"
                aria-label="Limpar filtros"
                onClick={() => {
                  setAdvancedOpen(false);
                  onResetFilters();
                }}
                className="sagra-btn sagra-btn--pending sagra-btn--icon"
                data-testid={homeTestIds.osFiltersClear}
              >
                <Eraser className="size-3.5" />
              </button>
              {onSaveCurrentFilters ? (
                <button
                  type="button"
                  title="Salvar filtros"
                  aria-label="Salvar filtros"
                  onClick={onSaveCurrentFilters}
                  className="sagra-btn sagra-btn--save sagra-btn--icon"
                  data-testid={homeTestIds.osFiltersSave}
                >
                  <Save className="size-3.5" />
                </button>
              ) : null}
            </div>
            <button
              type="button"
              title="Atualizar"
              aria-label="Atualizar"
              onClick={onRefresh}
              disabled={isFetching}
              className="sagra-btn sagra-btn--confirm sagra-btn--icon"
              data-testid={homeTestIds.osFiltersRefresh}
            >
              <RefreshCw
                className={cn("size-3.5", isFetching && "animate-spin")}
              />
            </button>
          </div>
        </div>

        {advancedOpen ? (
          <div className="grid grid-cols-1 gap-3 border-t border-sagra-border bg-slate-50/50 px-3 py-3 @min-[40rem]/os-filters:grid-cols-2 @min-[56rem]/os-filters:grid-cols-3 @min-[80rem]/os-filters:grid-cols-4">
            <FilterField label="Máquina" labelWidth="advanced">
              <MultiSelect
                label="Máquina"
                hideLabel
                aria-label="Máquina"
                className="min-w-0 w-full flex-1"
                testId={homeTestIds.osFiltersMaquina}
                options={maquinasQuery.data ?? []}
                value={filters.maquinas}
                onChange={(maquinas) => onPatchFilters({ maquinas, page: 1 })}
                disabled={maquinasQuery.isLoading}
              />
            </FilterField>
            <FilterField label="Prioridade" labelWidth="advanced">
              <MultiSelect
                label="Prioridade"
                hideLabel
                aria-label="Prioridade"
                className="min-w-0 w-full flex-1"
                testId={homeTestIds.osFiltersPrioridade}
                options={PRIORIDADE_OPTIONS}
                value={filters.prioridade}
                onChange={(prioridade) =>
                  onPatchFilters({ prioridade, page: 1 })
                }
              />
            </FilterField>
            <FilterField label="Data de entrada" labelWidth="advanced">
              <div className="flex min-w-0 flex-1 items-center gap-1.5">
                <input
                  type="date"
                  value={filters.dataEntradaDe ?? ""}
                  onChange={(e) =>
                    onPatchFilters({
                      dataEntradaDe: e.target.value,
                      page: 1,
                    })
                  }
                  className={cn(inputClass, "min-w-0 flex-1")}
                  aria-label="Data de entrada de"
                  data-testid={homeTestIds.osFiltersDataEntradaDe}
                />
                <span className="shrink-0 text-xs text-neutral-500">até</span>
                <input
                  type="date"
                  value={filters.dataEntradaAte ?? ""}
                  onChange={(e) =>
                    onPatchFilters({
                      dataEntradaAte: e.target.value,
                      page: 1,
                    })
                  }
                  className={cn(inputClass, "min-w-0 flex-1")}
                  aria-label="Data de entrada até"
                  data-testid={homeTestIds.osFiltersDataEntradaAte}
                />
              </div>
            </FilterField>
            <FilterField label="Formato" labelWidth="advanced">
              <SearchableMultiSelect
                label="Formato"
                hideLabel
                aria-label="Formato"
                className="min-w-0 w-full flex-1"
                testId={homeTestIds.osFiltersFormato}
                value={filters.formatos ?? []}
                onChange={(formatos) => onPatchFilters({ formatos, page: 1 })}
                options={formatosQuery.data?.data ?? []}
                isLoading={formatosQuery.isFetching}
                searchQuery={formatoSearch}
                onSearchChange={setFormatoSearch}
                onOpen={() => setFormatosOpen(true)}
              />
            </FilterField>
            <FilterField label="Papel" labelWidth="advanced">
              <input
                type="text"
                value={filters.papel ?? ""}
                onChange={(e) =>
                  onPatchFilters({ papel: e.target.value, page: 1 })
                }
                className={cn(inputClass, "min-w-0 flex-1")}
                aria-label="Papel"
                data-testid={homeTestIds.osFiltersPapel}
              />
            </FilterField>
            <FilterField label="Cores" labelWidth="advanced">
              <input
                type="text"
                value={filters.cores ?? ""}
                onChange={(e) =>
                  onPatchFilters({ cores: e.target.value, page: 1 })
                }
                className={cn(inputClass, "min-w-0 flex-1")}
                aria-label="Cores"
                data-testid={homeTestIds.osFiltersCores}
              />
            </FilterField>
            <FilterField label="Acabamento" labelWidth="advanced">
              <input
                type="text"
                value={filters.acabamento ?? ""}
                onChange={(e) =>
                  onPatchFilters({ acabamento: e.target.value, page: 1 })
                }
                className={cn(inputClass, "min-w-0 flex-1")}
                aria-label="Acabamento"
                data-testid={homeTestIds.osFiltersAcabamento}
              />
            </FilterField>
            <FilterField label="Observação" labelWidth="advanced">
              <input
                type="text"
                value={filters.observacao ?? ""}
                onChange={(e) =>
                  onPatchFilters({ observacao: e.target.value, page: 1 })
                }
                className={cn(inputClass, "min-w-0 flex-1")}
                aria-label="Observação"
                data-testid={homeTestIds.osFiltersObservacao}
              />
            </FilterField>
          </div>
        ) : null}

        <button
          type="button"
          onClick={() => setAdvancedOpen((open) => !open)}
          className="flex h-8 w-full items-center justify-center gap-1 border-t border-sagra-border bg-slate-50/80 text-xs font-medium text-neutral-600 hover:bg-slate-100"
          aria-expanded={advancedOpen}
          data-testid={homeTestIds.osFiltersAdvancedToggle}
        >
          <span>{advancedOpen ? "Menos filtros" : "Mais filtros"}</span>
          {hasAdvanced ? (
            <span
              className="font-semibold text-emerald-700"
              data-testid="os-filters-advanced-active"
            >
              (em uso)
            </span>
          ) : null}
          {advancedOpen ? (
            <ChevronUp className="size-4" aria-hidden />
          ) : (
            <ChevronDown className="size-4" aria-hidden />
          )}
        </button>
        {/* Celular: o painel aberto cobre a lista; um botão claro volta aos resultados. */}
        <div className="p-3 pt-2 md:hidden">
          <button
            type="button"
            onClick={() => setMobileExpanded(false)}
            className="sagra-btn sagra-btn--search min-h-11 w-full justify-center"
            data-testid="os-filters-mobile-apply"
          >
            Ver resultados
          </button>
        </div>
      </div>
    </section>
  );
}

const inputClass =
  "h-9 w-full rounded border border-sagra-border px-2 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green/30";

const groupDivider =
  "@min-[50rem]/os-groups:border-r @min-[50rem]/os-groups:border-sagra-border @min-[50rem]/os-groups:pr-3";

function FilterGroup({
  title,
  children,
  className,
}: {
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "os-filter-group relative flex min-w-0 max-w-full flex-col gap-2 overflow-visible",
        className,
      )}
    >
      <h3 className="text-[0.7rem] font-bold uppercase tracking-wide text-secondary-blue/80">
        {title}
      </h3>
      <div className="flex min-w-0 flex-col gap-2">{children}</div>
    </div>
  );
}

function FilterField({
  label,
  children,
  className,
  labelWidth,
  inGroups = labelWidth !== "advanced",
}: {
  label: string;
  children: ReactNode;
  className?: string;
  /**
   * Largura fixa do rótulo no layout horizontal:
   * texto alinhado à direita (espaço sobra à esquerda) para os campos ficarem alinhados.
   */
  labelWidth?: "os" | "pair" | "compact" | "advanced";
  /**
   * Campo dentro da grade de grupos: o rótulo vai para o lado conforme a largura
   * da grade (os-groups), não do painel inteiro — assim tablets também ficam compactos.
   */
  inGroups?: boolean;
}) {
  if (inGroups) {
    return (
      <div
        className={cn(
          "flex min-w-0 flex-col items-stretch gap-1 @min-[60rem]/os-groups:flex-row @min-[60rem]/os-groups:items-center @min-[60rem]/os-groups:gap-2",
          className,
        )}
      >
        <label
          className={cn(
            "text-xs font-semibold text-neutral-600 @min-[60rem]/os-groups:shrink-0 @min-[60rem]/os-groups:whitespace-nowrap @min-[60rem]/os-groups:text-right",
            labelWidth === "os" && "@min-[60rem]/os-groups:w-16",
            labelWidth === "pair" && "@min-[60rem]/os-groups:w-[5.25rem]",
            labelWidth === "compact" && "@min-[60rem]/os-groups:w-14",
          )}
        >
          {label}:
        </label>
        <div className="min-w-0 w-full flex-1">{children}</div>
      </div>
    );
  }
  return (
    <div
      className={cn(
        "flex min-w-0 flex-col items-stretch gap-1 @min-[76rem]/os-filters:flex-row @min-[76rem]/os-filters:items-center @min-[76rem]/os-filters:gap-2",
        className,
      )}
    >
      <label
        className={cn(
          // Mesmo ponto de troca dos grupos (60rem em os-groups ≈ 76rem do painel): rótulo acima ou ao lado igual nos dois blocos.
          "text-xs font-semibold text-neutral-600 @min-[76rem]/os-filters:shrink-0 @min-[76rem]/os-filters:whitespace-nowrap @min-[76rem]/os-filters:text-right",
          labelWidth === "os" && "@min-[76rem]/os-filters:w-[4.75rem]",
          labelWidth === "pair" && "@min-[76rem]/os-filters:w-[5.25rem]",
          labelWidth === "advanced" && "@min-[76rem]/os-filters:w-[6.5rem]",
        )}
      >
        {label}:
      </label>
      <div className="min-w-0 w-full flex-1">{children}</div>
    </div>
  );
}
