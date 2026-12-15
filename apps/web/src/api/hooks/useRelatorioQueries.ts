import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { apiUrl } from "@/api/client";
import { queryKeys } from "@/api/query-keys";
import type { OsSearchFilters } from "@/features/os/types";
import { buildReportFilters, reportSearchFilters } from "@/features/relatorio/utils";

export function useReportPreviewCount(filters: OsSearchFilters, debitarCgraf = false) {
  const osFilters = reportSearchFilters(filters);
  return useQuery({
    queryKey: queryKeys.relatorio.previewCount({ ...osFilters, debitarCgraf }),
    queryFn: async ({ signal }) => {
      const response = await fetch(apiUrl("/reports/preview-count"), {
        method: "POST", credentials: "include", signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildReportFilters(filters, debitarCgraf)),
      });
      if (!response.ok) throw new Error("Falha ao contar registros");
      const data = await response.json() as { count: number };
      return data.count;
    },
    staleTime: 0,
    retry: 1,
    placeholderData: keepPreviousData,
  });
}
