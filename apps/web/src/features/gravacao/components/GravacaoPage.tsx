import { cn } from "@sagra/ui";
import { useQuery } from "@tanstack/react-query";
import { Disc3 } from "lucide-react";

import { apiFetch } from "@/lib/api";
import type { PrintqSnapshot } from "../types";
import { GravacaoJobsTable } from "./GravacaoJobsTable";

export function GravacaoPage() {
  const { data: snapshot, isError, isPending, refetch } = useQuery({
    queryKey: ["gravacao", "printq"],
    queryFn: () => apiFetch<PrintqSnapshot>("/gravacao/printq"),
    refetchInterval: 2000,
    retry: false,
  });
  const available = !isError && !!snapshot && !snapshot.meta.error;
  const readAt = snapshot?.meta.read_at;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto">
      <header className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-sagra-border bg-white px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3">
          <Disc3 className="size-8 text-primary-green" />
          <div><h1 className="text-xl font-semibold text-secondary-blue">Gravação — Fila PrintQ</h1>
            <p className="text-sm text-neutral-600">Acompanhe os trabalhos e chapas da fila de gravação.</p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <span className={cn("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1", available ? "bg-green-100 text-green-800" : "bg-amber-100 text-amber-800")}>
            {available ? "Fila disponível" : isPending ? "Consultando…" : "Fila indisponível"}
          </span>
          {readAt && <span className="text-neutral-500">Última leitura: {new Date(readAt).toLocaleTimeString("pt-BR")}</span>}
          {(isError || snapshot?.meta.error) && <button type="button" onClick={() => void refetch()} className="rounded border border-sagra-border px-3 py-1 hover:bg-slate-50">Tentar novamente</button>}
        </div>
      </header>

      {isError ? (
        <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Não foi possível consultar a fila PrintQ. Verifique a conexão e tente novamente.</p>
      ) : snapshot?.meta.error ? (
        <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">{snapshot.meta.error}</p>
      ) : snapshot ? (
        <GravacaoJobsTable tickets={snapshot.tickets} history={snapshot.history} readAt={snapshot.meta.read_at} />
      ) : (
        <p role="status" className="rounded-lg bg-white p-4 text-sm text-neutral-500">Aguardando leitura da fila PrintQ…</p>
      )}
    </div>
  );
}
