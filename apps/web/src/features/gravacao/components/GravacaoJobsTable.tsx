import { cn } from "@sagra/ui";
import { ChevronDown, Search } from "lucide-react";
import { Fragment, useEffect, useId, useMemo, useState } from "react";

import { OS_HOME_TABLE_COLUMN_LABELS as labels } from "@/features/os/osHomeTableLayout";
import { formatDateBr, formatDateTimeBr } from "@/lib/format";
import { buildGravacaoOrdens, ticketIdentity } from "../ordens";
import { calcularMedias, estimarOrdem, formatarTempo, ordensEmProducao, percentual, timestamp } from "../estimativaGravacao";
import type { OsSearchRow } from "@/features/os/types";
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

function Status({ text }: { text: string }) {
  return <span className={cn("inline-flex rounded-full px-2 py-1 text-xs font-medium",
    text === "Em gravação" ? "bg-blue-100 text-blue-800" :
    text === "Gravada" || text === "Gravação Concluída" ? "bg-green-100 text-green-800" :
    text === "Gravação parcial" ? "bg-amber-100 text-amber-900" : "bg-slate-100 text-slate-600")}>{text}</span>;
}

function duration(ticket: PrintqTicket, readAt: string | null): string {
  if (!ticket.started_at) return "Não disponível";
  const end = ticket.finished_at ?? (ticket.status?.toLowerCase() === "printing" ? readAt : null);
  if (!end) return "Não disponível";
  const seconds = Math.floor((Date.parse(end) - Date.parse(ticket.started_at)) / 1000);
  if (!Number.isFinite(seconds) || seconds < 0) return "Não disponível";
  const hours = Math.floor(seconds / 3600);
  const formatted = `${hours ? `${hours}h ` : ""}${Math.floor((seconds % 3600) / 60)}min ${seconds % 60}s`;
  return ticket.time_source === "observado" ? `${formatted} (aprox.)` : formatted;
}

function TicketDetails({ ticket, readAt }: { ticket: PrintqTicket; readAt: string | null }) {
  return <section className="overflow-hidden rounded-lg border border-sagra-border bg-white">
    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-sagra-border bg-slate-50 px-4 py-3">
      <div className="min-w-0 flex-1">
        <h3 className="break-words text-sm font-semibold text-secondary-blue">{ticket.name || "Arquivo sem nome"}</h3>
        <p className="mt-1 text-xs text-neutral-500">{ticket.paths.length} chapas · Máquina: {ticket.media || "—"} · Tempo de gravação: {duration(ticket, readAt)}</p>
      </div>
      <Status text={statusLabel(ticket.status)} />
    </div>
    {ticket.paths.length === 0 ? <p className="p-4 text-sm text-neutral-500">Nenhuma chapa informada.</p> :
      <div className="max-h-96 overflow-auto">
        <table aria-label={`Chapas do trabalho ${ticket.name || "sem nome"}`} className="w-full text-left text-sm">
          <thead className="sticky top-0 bg-slate-50 text-xs uppercase text-neutral-500"><tr>
            <th className="px-4 py-2">Chapa</th><th className="px-4 py-2">Cor</th><th className="px-4 py-2">Status</th>
            <th className="px-4 py-2">Início</th><th className="px-4 py-2">Término</th>
          </tr></thead>
          <tbody>{ticket.paths.map((path, index) => <tr key={`${path.name}-${index}`} className="border-t border-sagra-border/60">
            <td className="break-words px-4 py-2">{path.name || "—"}</td>
            <td className="px-4 py-2">{path.colour || "—"}</td>
            <td className="px-4 py-2"><Status text={statusLabel(path.status)} /></td>
            <td className="whitespace-nowrap px-4 py-2 tabular-nums">{formatDateTimeBr(path.started_at) || "—"}</td>
            <td className="whitespace-nowrap px-4 py-2 tabular-nums">{formatDateTimeBr(path.printed_at) || "—"}</td>
          </tr>)}</tbody>
        </table>
      </div>}
  </section>;
}

const headings = [labels.nr_os, labels.ano, labels.data_entrada, labels.produto,
  labels.solicitante, labels.titulo, "STATUS", "Chapas gravadas", "Máquina", labels.prioridade, labels.data_entrega];

// Uma previsão por etapa. As leituras do monitor avançam o relógio mesmo
// sem Started ou quando a pausa já ultrapassou a média.
function ContagemRegressiva({ leitura, tempo }: { leitura: number; tempo: number }) {
  const [fim] = useState(() => leitura + tempo);
  return <>{formatarTempo(Math.max(0, fim - leitura))}</>;
}

export function GravacaoJobsTable({ orders, tickets, history = [], readAt = null, queueAvailable = true }: {
  orders: OsSearchRow[];
  tickets: PrintqTicket[];
  history?: PrintqTicket[];
  readAt?: string | null;
  queueAvailable?: boolean;
}) {
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const [search, setSearch] = useState("");
  const detailsId = useId();
  const [observed, setObserved] = useState<Map<string, Set<string>>>(() => new Map());
  const rows = useMemo(() => buildGravacaoOrdens(orders, queueAvailable ? tickets : [], queueAvailable ? history : [], observed), [orders, tickets, history, observed, queueAvailable]);
  useEffect(() => {
    setObserved((previous) => {
      const next = new Map<string, Set<string>>();
      for (const row of rows) {
        if (!row.activeTickets.length || (row.status !== "Em gravação" && row.status !== "Gravação parcial")) continue;
        const key = `${row.os.nr_os}/${row.os.ano}`;
        const ids = new Set<string>();
        for (const ticket of row.activeTickets) {
          const id = ticketIdentity(ticket);
          if (id) ids.add(id);
        }
        const old = previous.get(key);
        if (old && [...ids].some((id) => old.has(id))) {
          for (const id of old) ids.add(id);
        }
        next.set(key, ids);
      }
      const same = previous.size === next.size && [...next].every(([key, ids]) => {
        const old = previous.get(key);
        return old?.size === ids.size && [...ids].every((id) => old.has(id));
      });
      return same ? previous : next;
    });
  }, [rows]);
  const medias = useMemo(() => calcularMedias(tickets, history), [tickets, history]);
  const [anteriores, setAnteriores] = useState<Map<string, string>>(() => new Map());
  const { ordens: printingOrders, atuais } = useMemo(() => ordensEmProducao(rows, anteriores), [rows, anteriores]);
  useEffect(() => {
    if (atuais.size !== anteriores.size || [...atuais].some(([ctp, id]) => anteriores.get(ctp) !== id)) {
      setAnteriores(atuais);
    }
  }, [atuais, anteriores]);
  const leitura = timestamp(readAt);
  const waitingPlates = rows.reduce((sum, row) => sum + row.activeTickets.reduce((count, ticket) =>
    count + ticket.paths.filter((path) => path.status?.toLowerCase() === "ready").length, 0), 0);
  const normalize = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const visible = rows.filter(({ os, maquina }) => normalize(`${os.nr_os} ${os.ano} ${os.produto ?? ""} ${os.solicitante ?? ""} ${os.titulo ?? ""} ${maquina}`).includes(normalize(search.trim())));
  const toggle = (key: string) => setExpanded((previous) => {
    const next = new Set(previous);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  return <div className="space-y-4">
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
      {[
        ["Quantidade de OPs na fila", String(rows.length)],
        ["Quantidade de chapas na fila", queueAvailable ? String(waitingPlates) : "—"],
      ].map(([label, value]) => <div key={label} role="group" aria-label={label} className="rounded-lg border border-sagra-border bg-white px-4 py-3 shadow-sm">
        <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">{label}</p>
        <p className="mt-1 text-2xl font-semibold tabular-nums text-secondary-blue">{value}</p>
      </div>)}
      <div role="group" aria-label="Em gravação" className="min-w-0 rounded-lg border border-sagra-border bg-white px-4 py-3 shadow-sm sm:col-span-2">
        <p className="text-xs font-medium uppercase tracking-wide text-neutral-500">Em gravação</p>
        {!queueAvailable ? <p className="mt-1 text-sm text-neutral-500">Não disponível</p> :
          printingOrders.length === 0 ? <p className="mt-1 text-sm text-neutral-500">Nenhuma OS em gravação</p> :
            <div className="mt-1 divide-y divide-slate-100">{printingOrders.map((row) => {
              const { os, gravadas, total } = row;
              const nome = `${os.nr_os < 5000 ? "OS" : "SP"} ${os.nr_os}/${os.ano}`;
              const progress = percentual(gravadas, total);
              const tempo = estimarOrdem(row, medias, readAt);
              const etapa = JSON.stringify([gravadas, total, row.activeTickets.map((t) =>
                JSON.stringify([ticketIdentity(t) ?? t.name, t.machine, medias.get(t.machine?.trim() ?? ""),
                  t.status, t.paths.filter((p) => p.status?.toLowerCase() === "printing").map((p) => [p.name, p.started_at])])).sort()]);
              return <div key={`${os.ano}-${os.nr_os}`} className="space-y-1 py-1">
                <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                  <p className="text-2xl font-semibold tabular-nums text-secondary-blue">{nome}</p>
                  {progress !== null && <p className="text-sm tabular-nums text-neutral-600">{gravadas}/{total} chapas</p>}
                </div>
                {progress === null ? <p className="text-sm text-neutral-500">Progresso indisponível</p> : <div className="flex items-center gap-2">
                  <div role="progressbar" aria-label={`Progresso de ${nome}`} aria-valuemin={0} aria-valuemax={total} aria-valuenow={gravadas} aria-valuetext={`${gravadas} de ${total} chapas, ${progress}%`} className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-slate-100">
                    <div className="h-full rounded-full bg-primary-green transition-[width] duration-300 motion-reduce:transition-none" style={{ width: `${progress}%` }} />
                  </div>
                  <span className="w-10 text-right text-sm tabular-nums text-neutral-700">{progress}%</span>
                </div>}
                <p className="text-sm text-neutral-600">Tempo restante estimado: <span className="font-medium tabular-nums">{tempo === null || leitura === null ? "Calculando estimativa…" :
                  <ContagemRegressiva key={etapa} leitura={leitura} tempo={tempo} />}</span></p>
              </div>;
            })}</div>}
      </div>
    </div>
    <section className="overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-sagra-border p-4">
        <div><h2 className="font-semibold text-secondary-blue">Ordens de serviço em Gravação ({rows.length})</h2>
          <p className="mt-1 text-xs text-neutral-500">Clique em uma OS para consultar os arquivos e as chapas. Inclui saídas parciais do setor.</p>
        </div>
        <label className="flex items-center gap-2 rounded-md border border-sagra-border px-3 py-2 text-sm focus-within:ring-2 focus-within:ring-primary-green">
          <Search aria-hidden="true" className="size-4 text-neutral-400" />
          <input aria-label="Buscar OS, produto, solicitante, título ou máquina" placeholder="Buscar nesta lista…" value={search} onChange={(event) => setSearch(event.target.value)} className="w-56 max-w-full bg-transparent outline-none" />
        </label>
      </div>
      <div className="overflow-x-auto">
        <table aria-label="Ordens de serviço em Gravação" className="w-full text-left text-sm">
          <thead className="bg-slate-50 text-xs uppercase text-neutral-500"><tr>{headings.map((label) =>
            <th key={label} scope="col" className="whitespace-nowrap px-3 py-3 font-semibold">{label}</th>)}</tr></thead>
          <tbody>{visible.map(({ os, tickets: matched, status, gravadas, total, maquina }) => {
            const key = `${os.ano}-${os.nr_os}`;
            const isExpanded = expanded.has(key);
            const panelId = `${detailsId}-${key}`;
            return <Fragment key={key}>
              <tr onClick={() => toggle(key)} className={cn("cursor-pointer border-t border-sagra-border/60 transition-colors hover:bg-blue-50/50", isExpanded && "bg-blue-50/60")}>
                <td className="px-3 py-3 font-semibold tabular-nums text-secondary-blue">
                  <button type="button" aria-label={`Chapas da OS ${os.nr_os}/${os.ano}`} aria-expanded={isExpanded} aria-controls={isExpanded ? panelId : undefined}
                    onClick={(event) => { event.stopPropagation(); toggle(key); }} className="inline-flex items-center gap-2 rounded focus-visible:outline-2 focus-visible:outline-primary-green">
                    <ChevronDown aria-hidden="true" className={cn("size-4 transition-transform", isExpanded && "rotate-180")} />{os.nr_os}
                  </button>
                </td>
                <td className="px-3 py-3 tabular-nums">{os.ano}</td>
                <td className="whitespace-nowrap px-3 py-3 tabular-nums">{formatDateBr(os.data_entrada) || "—"}</td>
                <td className="min-w-32 px-3 py-3">{os.produto || "—"}</td>
                <td className="min-w-40 px-3 py-3">{os.solicitante || "—"}</td>
                <td className="min-w-56 px-3 py-3 font-medium">{os.titulo || "—"}</td>
                <td className="px-3 py-3"><Status text={queueAvailable ? status : "Fila indisponível"} /></td>
                <td className="whitespace-nowrap px-3 py-3 tabular-nums">{queueAvailable && matched.length ? `${gravadas} / ${total}` : "—"}</td>
                <td className="px-3 py-3">{maquina}</td>
                <td className="whitespace-nowrap px-3 py-3"><span className={cn("rounded px-1.5 py-0.5 text-xs",
                  os.prioridade?.includes("Prometido") ? "bg-red-100 text-red-900" : os.prioridade?.includes("Solicitado") ? "bg-amber-100 text-amber-900" : "text-neutral-600")}>{os.prioridade || "—"}</span></td>
                <td className="whitespace-nowrap px-3 py-3 tabular-nums">{formatDateBr(os.data_entrega) || "—"}</td>
              </tr>
              {isExpanded && <tr id={panelId} className="bg-slate-50"><td colSpan={headings.length} className="p-4">
                <div className="space-y-3">
                  <h3 className="text-sm font-semibold text-secondary-blue">Chapas da OS {os.nr_os}/{os.ano}</h3>
                  {!queueAvailable ? <p className="text-sm text-amber-800">Aguarde uma leitura válida da fila para consultar as chapas.</p> :
                    matched.length === 0 ? <p className="text-sm text-neutral-500">Nenhum arquivo com o número e o ano desta OS foi encontrado na fila PrintQ.</p> :
                    matched.map((ticket) => <TicketDetails key={JSON.stringify([ticket.name, ticket.template, ticket.created_at])} ticket={ticket} readAt={readAt} />)}
                </div>
              </td></tr>}
            </Fragment>;
          })}</tbody>
        </table>
      </div>
      {visible.length === 0 && <p className="p-8 text-center text-sm text-neutral-500">{rows.length ? "Nenhuma OS corresponde à busca." : "Nenhuma OS no setor Gravação."}</p>}
    </section>
  </div>;
}
