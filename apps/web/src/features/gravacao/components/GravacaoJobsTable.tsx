import { cn } from "@sagra/ui";
import { ChevronDown } from "lucide-react";
import { Fragment, useId, useState } from "react";

import type { PrintqTicket } from "../types";

function statusLabel(status: string | null): string {
  switch (status?.toLowerCase()) {
    case "ready": return "Aguardando";
    case "printing": return "Em gravação";
    case "printed": return "Gravada";
    case "part printed": return "Gravação parcial";
    default: return status || "Não informado";
  }
}

function statusClass(status: string | null): string {
  switch (status?.toLowerCase()) {
    case "printing": return "bg-blue-100 text-blue-800";
    case "printed": return "bg-green-100 text-green-800";
    case "ready": return "bg-slate-100 text-slate-700";
    default: return "bg-amber-100 text-amber-800";
  }
}

function duration(ticket: PrintqTicket, readAt: string | null): string {
  if (!ticket.started_at) return "Não disponível";
  const end = ticket.finished_at ?? (ticket.status?.toLowerCase() === "printing" ? readAt : null);
  if (!end) return "Não disponível";
  const seconds = Math.floor((Date.parse(end) - Date.parse(ticket.started_at)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0) return "Não disponível";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remaining = seconds % 60;
  const formatted = `${hours ? `${hours}h ` : ""}${minutes}min ${remaining}s`;
  return ticket.time_source === "observado" ? `${formatted} (aprox.)` : formatted;
}

export function GravacaoJobsTable({ tickets, history = [], readAt = null }: { tickets: PrintqTicket[]; history?: PrintqTicket[]; readAt?: string | null }) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const detailsId = useId();
  const toggleTicket = (key: string) => {
    setExpanded((previous) => {
      const next = new Set(previous);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  };
  const active = tickets.filter((ticket) =>
    ticket.status?.toLowerCase() === "printing" ||
    ticket.paths.some((path) => path.status?.toLowerCase() === "printing"),
  );

  return (
    <div className="space-y-4">
      <section className="rounded-lg border border-sagra-border bg-white p-4 shadow-sm">
        <h2 className="font-semibold text-secondary-blue">Em gravação</h2>
        {active.length === 0 ? (
          <p className="mt-2 text-sm text-neutral-500">Nenhum trabalho informado como em gravação.</p>
        ) : active.map((ticket, index) => (
          <div key={`${ticket.name}-${index}`} className="mt-3 rounded-md bg-blue-50 p-3 text-sm">
            <p className="break-words font-semibold text-secondary-blue">{ticket.name || "Trabalho sem nome"}</p>
            <p className="mt-1 text-neutral-700">
              {ticket.paths.filter((path) => path.status?.toLowerCase() === "printed").length} de {ticket.paths.length} chapas gravadas
              {ticket.machine ? ` · Máquina ${ticket.machine}` : ""}
            </p>
            <p className="mt-1 text-neutral-700">Tempo de gravação: {duration(ticket, readAt)}</p>
            {ticket.paths.filter((path) => path.status?.toLowerCase() === "printing").map((path, pathIndex) => (
              <p key={`${path.name}-${pathIndex}`} className="mt-1 break-words text-blue-800">
                Chapa em gravação: {path.name || "sem nome"}{path.colour ? ` · Cor ${path.colour}` : ""}
              </p>
            ))}
          </div>
        ))}
      </section>

      <section className="rounded-lg border border-sagra-border bg-white shadow-sm">
        <h2 className="border-b border-sagra-border px-4 py-3 font-semibold text-secondary-blue">Fila PrintQ ({tickets.length})</h2>
        <p className="px-4 pt-2 text-xs text-neutral-500">Trabalhos na ordem informada pelo PrintQ. Clique para ver as chapas.</p>
        {tickets.length === 0 ? (
          <p className="px-4 py-6 text-center text-sm text-neutral-500">Nenhum trabalho na fila.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 text-xs uppercase text-neutral-500"><tr>
                <th className="px-3 py-2">Trabalho</th><th className="px-3 py-2">OS</th>
                <th className="px-3 py-2">Status</th><th className="px-3 py-2">Chapas gravadas</th>
                <th className="px-3 py-2">Tempo de gravação</th><th className="px-3 py-2">Prioridade</th><th className="px-3 py-2">Mídia</th>
              </tr></thead>
              <tbody>{tickets.map((ticket, index) => {
                const key = JSON.stringify([ticket.name, ticket.template, ticket.created_at]);
                const isExpanded = expanded.has(key);
                const panelId = `${detailsId}-${index}`;
                return (
                  <Fragment key={key}>
                  <tr onClick={() => toggleTicket(key)} className="cursor-pointer border-t border-sagra-border/60 hover:bg-slate-50">
                  <td className="min-w-48 break-words px-3 py-2 font-medium">
                    <button
                      type="button"
                      aria-expanded={isExpanded}
                      aria-controls={isExpanded ? panelId : undefined}
                      onClick={(event) => { event.stopPropagation(); toggleTicket(key); }}
                      className="inline-flex items-center gap-2 text-left text-secondary-blue focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary-green"
                    >
                      <ChevronDown aria-hidden="true" className={cn("size-4 shrink-0 transition-transform", isExpanded && "rotate-180")} />
                      {ticket.name || "Trabalho sem nome"}
                    </button>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">{ticket.nr_os ? `${ticket.nr_os}/${ticket.ano}` : "—"}</td>
                  <td className="px-3 py-2"><span className={cn("rounded px-1.5 py-0.5 text-xs", statusClass(ticket.status))}>{statusLabel(ticket.status)}</span></td>
                  <td className="px-3 py-2 tabular-nums">{ticket.paths.filter((path) => path.status?.toLowerCase() === "printed").length}/{ticket.paths.length}</td>
                  <td className="whitespace-nowrap px-3 py-2">{duration(ticket, readAt)}</td>
                  <td className="px-3 py-2">{ticket.priority || "—"}</td>
                  <td className="px-3 py-2">{ticket.media || "—"}</td>
                </tr>
                {isExpanded && <tr id={panelId} className="bg-slate-50">
                  <td colSpan={7} className="px-4 py-3">
                    <h3 className="mb-2 text-sm font-semibold text-secondary-blue">Chapas ({ticket.paths.length})</h3>
                    {ticket.paths.length === 0 ? <p className="text-sm text-neutral-500">Nenhuma chapa informada.</p> : (
                      <div className="max-h-96 overflow-auto rounded border border-sagra-border bg-white">
                        <table aria-label={`Chapas do trabalho ${ticket.name || "sem nome"}`} className="w-full text-left text-sm">
                          <thead className="sticky top-0 bg-slate-50 text-xs uppercase text-neutral-500"><tr>
                            <th className="px-3 py-2">Chapa</th><th className="px-3 py-2">Cor</th><th className="px-3 py-2">Status</th>
                          </tr></thead><tbody>{ticket.paths.map((path, pathIndex) => (
                            <tr key={`${path.name}-${pathIndex}`} className="border-t border-sagra-border/60">
                              <td className="break-words px-3 py-2">{path.name || "—"}</td><td className="px-3 py-2">{path.colour || "—"}</td>
                              <td className="px-3 py-2"><span className={cn("rounded px-1.5 py-0.5 text-xs", statusClass(path.status))}>{statusLabel(path.status)}</span></td>
                            </tr>
                          ))}</tbody>
                        </table>
                      </div>
                    )}
                  </td>
                </tr>}
                  </Fragment>
                );
              })}</tbody>
            </table>
          </div>
        )}
      </section>

      <section className="rounded-lg border border-sagra-border bg-white p-4 shadow-sm">
        <h2 className="font-semibold text-secondary-blue">Trabalhos que saíram da fila</h2>
        <p className="mt-1 text-xs text-neutral-500">Últimos 100 trabalhos registrados pelo monitor. A saída da fila não confirma a conclusão.</p>
        {history.length === 0 ? <p className="mt-3 text-sm text-neutral-500">Nenhum histórico registrado.</p> : (
          <div className="mt-3 overflow-x-auto"><table className="w-full text-left text-sm"><thead className="bg-slate-50 text-xs uppercase text-neutral-500"><tr>
            <th className="px-3 py-2">Trabalho</th><th className="px-3 py-2">Último status</th><th className="px-3 py-2">Tempo de gravação</th>
          </tr></thead><tbody>{history.map((ticket, index) => <tr key={`${ticket.name}-${index}`} className="border-t border-sagra-border/60">
            <td className="break-words px-3 py-2">{ticket.name || "—"}</td><td className="px-3 py-2">{statusLabel(ticket.status)}</td>
            <td className="whitespace-nowrap px-3 py-2">{duration(ticket, null)}</td>
          </tr>)}</tbody></table></div>
        )}
      </section>

    </div>
  );
}
