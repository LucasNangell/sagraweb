import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  fetchCotasGrafDashboard,
  fetchCotasGrafList,
  fetchCotasGrafOrgaoOps,
  fetchCotasGrafSolicitantesCotas,
  fetchSolicitanteConsumoHistorico,
  lancarCotasGraf,
} from "@/api/cotasGraf";
import type {
  CotasGrafDashboardParams,
  CotasGrafOrgaoOpsParams,
  CotasGrafSolicitanteClienteKey,
} from "@/api/cotasGraf";
import { queryKeys } from "@/api/query-keys";
import type { CotasGrafSearchFilters } from "@/features/cotas-graf/types";
import { hasCotasGrafTextFilterBelowMinLength } from "@/features/cotas-graf/filterStatus";

export function useCotasGrafList(
  filters: CotasGrafSearchFilters,
  enabled = true,
) {
  const blocked = hasCotasGrafTextFilterBelowMinLength(filters);
  return useQuery({
    queryKey: queryKeys.cotasGraf.list(filters),
    queryFn: () => fetchCotasGrafList(filters),
    enabled: enabled && !blocked,
    staleTime: 30_000,
  });
}

export function useCotasGrafSolicitantesCotas(
  filters: CotasGrafSearchFilters,
  enabled = true,
) {
  const blocked = hasCotasGrafTextFilterBelowMinLength(filters);
  return useQuery({
    queryKey: queryKeys.cotasGraf.solicitantesCotas(filters),
    queryFn: () => fetchCotasGrafSolicitantesCotas(filters),
    enabled: enabled && !blocked,
    staleTime: 30_000,
  });
}

export function useSolicitanteConsumoHistorico(
  cliente: CotasGrafSolicitanteClienteKey | null,
  enabled: boolean,
) {
  return useQuery({
    queryKey: queryKeys.cotasGraf.solicitanteHistorico(cliente),
    queryFn: () => fetchSolicitanteConsumoHistorico(cliente!),
    enabled: enabled && cliente != null,
    staleTime: 60_000,
  });
}

export function useLancarCotasGrafMutation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ ano, nrOs }: { ano: number; nrOs: number }) =>
      lancarCotasGraf(ano, nrOs),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.cotasGraf.prefix });
    },
  });
}

export function useCotasGrafOrgaoOps(params: CotasGrafOrgaoOpsParams | null) {
  return useQuery({
    queryKey: queryKeys.cotasGraf.orgaoOps(params),
    queryFn: () => fetchCotasGrafOrgaoOps(params!),
    enabled: params != null,
    staleTime: 5 * 60_000,
  });
}

export function useCotasGrafDashboard(params: CotasGrafDashboardParams) {
  return useQuery({
    queryKey: queryKeys.cotasGraf.dashboard(params),
    queryFn: () => fetchCotasGrafDashboard(params),
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  });
}
