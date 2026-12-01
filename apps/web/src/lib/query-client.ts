import { QueryClient } from "@tanstack/react-query";

import { isNetworkError, isSessionError } from "@/lib/sessionEvents";

function errorStatus(error: unknown): number | undefined {
  if (!error || typeof error !== "object") return undefined;
  const status = (error as { status?: unknown }).status;
  return typeof status === "number" ? status : undefined;
}

/**
 * Sessão expirada: não insiste (a reconexão automática invalida as queries ao
 * restaurar). Falha de rede ou gateway (502/503/504, API trocando de release /
 * Nginx reiniciando): algumas tentativas extras com backoff.
 */
export function shouldRetryQuery(failureCount: number, error: unknown): boolean {
  if (isSessionError(error)) return false;
  if (isNetworkError(error)) return failureCount < 3;
  const status = errorStatus(error);
  if (status === 502 || status === 503 || status === 504) return failureCount < 3;
  return failureCount < 1;
}

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      retry: shouldRetryQuery,
      refetchOnWindowFocus: false,
    },
  },
});
