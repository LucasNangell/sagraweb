import { cn } from "@sagra/ui";
import { useQuery } from "@tanstack/react-query";
import { Disc3, RefreshCw } from "lucide-react";

import { apiFetch } from "@/lib/api";
import type { OsSearchResponse } from "@/features/os/types";
import type { PrintqSnapshot } from "../types";
import { GravacaoJobsTable } from "./GravacaoJobsTable";

export function GravacaoPage() {
  const queue = useQuery({
    queryKey: ["gravacao", "printq"],
    queryFn: () => apiFetch<PrintqSnapshot>("/gravacao/printq"),
    refetchInterval: 2000,
    retry: false,
  });
  const orders = useQuery({
    queryKey: ["gravacao", "ordens"],
    queryFn: () => apiFetch<OsSearchResponse>("/gravacao/ordens", { cache: "no-store" }),
    refetchInterval: 15000,
    retry: false,
  });
  const available = !queue.isError && !!queue.data && !queue.data.meta.error;
  const refresh = () => { void queue.refetch(); void orders.refetch(); };

  return <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
    <header className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-sagra-border bg-white px-4 py-4 shadow-sm">
      <div className="flex items-center gap-3">
        <Disc3 className="size-8 text-primary-green" />
        <div><h1 className="text-xl font-semibold text-secondary-blue">Gravação</h1>
          <p className="text-sm text-neutral-600">Ordens de serviço do setor e acompanhamento das chapas no PrintQ.</p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <span className={cn("inline-flex items-center rounded-full px-2.5 py-1", available ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800")}>
          {available ? "Fila disponível" : queue.isPending ? "Consultando fila…" : "Fila indisponível"}
        </span>
        {queue.data?.meta.read_at && <span className="text-xs text-neutral-500">Última leitura: {new Date(queue.data.meta.read_at).toLocaleTimeString("pt-BR")}</span>}
        <button type="button" onClick={refresh} className="inline-flex items-center gap-2 rounded-md border border-sagra-border px-3 py-2 text-secondary-blue hover:bg-slate-50">
          <RefreshCw aria-hidden="true" className={cn("size-4", (queue.isFetching || orders.isFetching) && "animate-spin")} />Atualizar
        </button>
      </div>
    </header>
    {(queue.isError || queue.data?.meta.error) && <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
      {queue.isError ? "Não foi possível consultar a fila PrintQ. Verifique a conexão e tente novamente." : queue.data?.meta.error}
    </p>}
    {orders.isError ? <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Não foi possível consultar as OSs do setor Gravação. Tente atualizar a lista.</p> :
      orders.data ? <GravacaoJobsTable orders={orders.data.data} tickets={queue.data?.tickets ?? []} history={queue.data?.history ?? []} readAt={queue.data?.meta.read_at} queueAvailable={available} /> :
        <p role="status" className="rounded-lg bg-white p-4 text-sm text-neutral-500">Carregando OSs do setor Gravação…</p>}
  </div>;
}
