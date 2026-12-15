import { useCallback, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { useReportPreviewCount } from "@/api/hooks/useRelatorioQueries";
import { useSavedFilters } from "@/api/hooks/useSavedFilters";
import {
  downloadReportXlsx,
  fetchReportPreview,
  generateCustomReportHtml,
  generateCustomReportXlsx,
  openReportHtml,
} from "@/api/reports";
import { useAuthStore } from "@/features/auth/authStore";
import type { OsSearchFilters, SavedFilter } from "@/features/os/types";
import { getTextFilterMinLengthHint } from "@/features/os/filterStatus";
import { defaultOsFilters } from "@/features/os/osFiltersStore";
import { savedFilterToOsPatch } from "@/features/os/savedFilterApply";
import { OsFiltersPanel } from "@/features/os/components/OsFiltersPanel";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { DEFAULT_SORT_BY } from "../constants";
import type { ReportFormat, ReportRequest, RelatorioSortOrder } from "../types";
import {
  buildReportFilters,
  buildSelectedColumns,
  getDefaultFieldSelection,
} from "../utils";
import { RelatorioColumnsPanel } from "./RelatorioColumnsPanel";
import { RelatorioPreview } from "./RelatorioPreview";
import { getSortOptions } from "../utils";

export function RelatorioPage() {
  const user = useAuthStore((s) => s.user);
  const ponto = user?.ponto != null ? String(user.ponto) : "";

  const [filters, setFilters] = useState<OsSearchFilters>(defaultOsFilters);
  const [sortBy, setSortBy] = useState(DEFAULT_SORT_BY);
  const [sortOrder, setSortOrder] = useState<RelatorioSortOrder>("ASC");
  const [fieldSelection, setFieldSelection] = useState(getDefaultFieldSelection);
  const [savedFilterId, setSavedFilterId] = useState("");
  const [debitarCgraf, setDebitarCgraf] = useState(false);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewPage, setPreviewPage] = useState(1);
  const [generatingFormat, setGeneratingFormat] = useState<ReportFormat | null>(
    null,
  );
  const [actionError, setActionError] = useState<string | null>(null);

  const savedFiltersQuery = useSavedFilters(ponto || null);

  const previewFilters = useDebouncedValue(filters, 450);
  const filtersPending = JSON.stringify(filters) !== JSON.stringify(previewFilters);
  const previewQuery = useReportPreviewCount(previewFilters, debitarCgraf);
  const previewPayload = useMemo<ReportRequest>(() => ({
    filters: buildReportFilters(previewFilters, debitarCgraf),
    columns: buildSelectedColumns(fieldSelection),
    generated_by: ponto || "Usuário",
    sort_by: sortBy,
    sort_order: sortOrder,
  }), [previewFilters, debitarCgraf, fieldSelection, ponto, sortBy, sortOrder]);
  const rowsQuery = useQuery({
    queryKey: ["relatorio", "rows", previewPayload, previewPage],
    queryFn: ({ signal }) => fetchReportPreview(previewPayload, previewPage, signal),
    enabled: previewOpen && !filtersPending && previewPayload.columns.length > 0,
  });

  const patchFilters = useCallback((patch: Partial<OsSearchFilters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setSavedFilterId("");
    setPreviewPage(1);
  }, []);

  const clearFilters = useCallback(() => {
    setFilters(defaultOsFilters());
    setDebitarCgraf(false);
    setSavedFilterId("");
    setPreviewPage(1);
  }, []);

  const applySavedFilter = useCallback((filter: SavedFilter) => {
    setFilters((prev) => ({ ...prev, ...savedFilterToOsPatch(filter) }));
    setSavedFilterId(String(filter.id));
    setPreviewPage(1);
  }, []);

  const handleSavedFilterChange = (id: string) => {
    setSavedFilterId(id);
    if (!id) return;
    const filter = savedFiltersQuery.data?.find((f) => String(f.id) === id);
    if (filter) {
      applySavedFilter(filter);
    }
  };

  const toggleField = (fieldId: string, checked: boolean) => {
    setFieldSelection((prev) => ({ ...prev, [fieldId]: checked }));
    setPreviewPage(1);
  };

  const toggleAllFields = (checked: boolean) => {
    setPreviewPage(1);
    setFieldSelection((prev) => {
      const next = { ...prev };
      for (const key of Object.keys(next)) {
        next[key] = checked;
      }
      return next;
    });
  };

  const buildPayload = (): ReportRequest | null => {
    const textHint = getTextFilterMinLengthHint(filters);
    if (textHint) {
      setActionError(textHint);
      return null;
    }
    const columns = buildSelectedColumns(fieldSelection);
    if (columns.length === 0) {
      setActionError("Selecione pelo menos um campo para o relatório.");
      return null;
    }
    setActionError(null);
    return {
      filters: buildReportFilters(filters, debitarCgraf),
      columns,
      generated_by: ponto || "Usuário",
      sort_by: sortBy || DEFAULT_SORT_BY,
      sort_order: sortOrder,
    };
  };

  const generateReport = async (format: ReportFormat) => {
    const payload = buildPayload();
    if (!payload) return;

    setGeneratingFormat(format);
    setActionError(null);

    try {
      if (format === "html") {
        const html = await generateCustomReportHtml(payload);
        const opened = openReportHtml(html);
        if (!opened) {
          setActionError(
            "Pop-up bloqueado. Permita pop-ups para visualizar o relatório.",
          );
        }
      } else {
        const blob = await generateCustomReportXlsx(payload);
        downloadReportXlsx(blob);
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : "Falha ao gerar relatório.";
      setActionError(`Erro: ${message}`);
    } finally {
      setGeneratingFormat(null);
    }
  };

  const previewError =
    previewQuery.isError && !previewQuery.isFetching
      ? "Erro ao contar registros."
      : null;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto md:h-full">
      <OsFiltersPanel
        filtersOverride={filters}
        onPatchFilters={patchFilters}
        onResetFilters={clearFilters}
        savedFilters={savedFiltersQuery.data ?? []}
        savedFilterId={savedFilterId}
        onSavedFilterChange={handleSavedFilterChange}
        titleStatus="Filtros do Relatório"
        onRefresh={() => {
          void previewQuery.refetch();
          if (previewOpen && !filtersPending && previewPayload.columns.length > 0) void rowsQuery.refetch();
        }}
        isFetching={previewQuery.isFetching || rowsQuery.isFetching}
      />
      <div className="flex flex-wrap gap-3 rounded-lg border border-sagra-border bg-white px-3 py-2 text-sm">
        <label>Ordenar por <select className="rounded border border-sagra-border p-1" value={sortBy} onChange={(e) => { setSortBy(e.target.value); setPreviewPage(1); }}>
          <option value={DEFAULT_SORT_BY}>Número OS</option>
          {getSortOptions().filter((option) => option.value !== DEFAULT_SORT_BY).map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
        </select></label>
        <label>Ordem <select className="rounded border border-sagra-border p-1" value={sortOrder} onChange={(e) => { setSortOrder(e.target.value as RelatorioSortOrder); setPreviewPage(1); }}>
          <option value="DESC">Decrescente</option><option value="ASC">Crescente</option>
        </select></label>
      </div>

      <RelatorioColumnsPanel
        fieldSelection={fieldSelection}
        onToggleField={toggleField}
        onToggleAll={toggleAllFields}
        debitarCgraf={debitarCgraf}
        onDebitarCgrafChange={(checked) => { setDebitarCgraf(checked); setPreviewPage(1); }}
        previewCount={
          previewQuery.isSuccess ? (previewQuery.data ?? 0) : null
        }
        previewLoading={previewQuery.isFetching}
        previewError={previewError}
        previewOpen={previewOpen}
        onTogglePreview={() => setPreviewOpen((open) => !open)}
      />

      <RelatorioPreview
        open={previewOpen}
        columns={previewPayload.columns}
        data={rowsQuery.data}
        loading={filtersPending || rowsQuery.isFetching}
        error={rowsQuery.isError ? "Erro ao carregar os registros. Tente novamente." : null}
        onRetry={() => void rowsQuery.refetch()}
        page={previewPage}
        onPageChange={setPreviewPage}
        generatingFormat={generatingFormat}
        onExportExcel={() => void generateReport("xlsx")}
        onGeneratePdf={() => void generateReport("html")}
      />

      {actionError ? (
        <div
          role="alert"
          className="shrink-0 rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800"
        >
          {actionError}
        </div>
      ) : null}
    </div>
  );
}
