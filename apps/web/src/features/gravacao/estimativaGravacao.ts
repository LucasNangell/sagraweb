import type { PrintqTicket } from "./types";
import type { GravacaoOrdem } from "./ordens";

export interface MediaGravacao { gravacao: number; pausa: number }

// Horários sem offset no XML representam a hora civil de Brasília.
export function timestamp(value: string | null | undefined): number | null {
  if (!value) return null;
  const parts = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$/i.exec(value);
  if (!parts) return null;
  const [, y, m, d, h, min, sec] = parts;
  const year = Number(y), month = Number(m), day = Number(d);
  const calendar = new Date(Date.UTC(year, month - 1, day));
  if (calendar.getUTCFullYear() !== year || calendar.getUTCMonth() !== month - 1 || calendar.getUTCDate() !== day ||
      Number(h) > 23 || Number(min) > 59 || Number(sec) > 59) return null;
  const normalized = /(?:Z|[+-]\d\d:?\d\d)$/i.test(value) ? value : `${value}-03:00`;
  const result = Date.parse(normalized);
  return Number.isFinite(result) ? result : null;
}
const dia = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" });
const mesmaData = (a: number, b: number) => dia.format(a) === dia.format(b);
const status = (value: string | null) => value?.trim().toLowerCase();

export function calcularMedias(tickets: PrintqTicket[], history: PrintqTicket[]): Map<string, MediaGravacao> {
  const seen = new Map<string, { inicio: number | null; fim: number }>();
  const grouped = new Map<string, { inicio: number | null; fim: number }[]>();
  for (const ticket of [...tickets, ...history]) {
    const machine = ticket.machine?.trim();
    if (!machine) continue;
    const occurrences = new Map<string, number>();
    ticket.paths.forEach((path) => {
      if (status(path.status) !== "printed") return;
      const fim = timestamp(path.printed_at);
      if (fim === null) return;
      // A ocorrência distingue chapas idênticas sem depender da ordem da lista.
      const identity = JSON.stringify([ticket.name, ticket.template, ticket.created_at, machine, path.name, path.colour, fim]);
      const occurrence = occurrences.get(identity) ?? 0;
      occurrences.set(identity, occurrence + 1);
      const key = JSON.stringify([identity, occurrence]);
      const parsed = timestamp(path.started_at);
      const inicio = parsed !== null && parsed < fim ? parsed : null;
      const existing = seen.get(key);
      if (existing) {
        if (existing.inicio === null) existing.inicio = inicio;
        return;
      }
      const event = { inicio, fim };
      seen.set(key, event);
      const items = grouped.get(machine) ?? [];
      items.push(event);
      grouped.set(machine, items);
    });
  }
  const result = new Map<string, MediaGravacao>();
  for (const [machine, events] of grouped) {
    events.sort((a, b) => a.fim - b.fim);
    const valid = events.filter((event): event is { inicio: number; fim: number } => event.inicio !== null).slice(-15);
    if (!valid.length) continue;
    const gravacao = valid.reduce((sum, event) => sum + event.fim - event.inicio, 0) / valid.length;
    const pausas: number[] = [];
    for (let i = 1; i < valid.length; i++) {
      const previous = valid[i - 1]!;
      const current = valid[i]!;
      if (current.inicio >= previous.fim && mesmaData(previous.fim, current.inicio) &&
          !events.some((event) => event.inicio === null && event.fim > previous.fim && event.fim <= current.inicio)) {
        pausas.push(current.inicio - previous.fim);
      }
    }
    result.set(machine, { gravacao, pausa: pausas.length ? pausas.reduce((a, b) => a + b, 0) / pausas.length : 0 });
  }
  return result;
}

export function percentual(gravadas: number, total: number): number | null {
  if (total <= 0) return null;
  const value = Math.max(0, Math.min(total, gravadas));
  return value < total ? Math.min(99, Math.round(value / total * 100)) : 100;
}

export function formatarTempo(ms: number): string {
  const minutes = Math.max(1, Math.ceil(ms / 60000));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor(minutes % 1440 / 60);
  const remaining = String(minutes % 60).padStart(2, "0");
  return days ? `${days}d${String(hours).padStart(2, "0")}h${remaining}min` : hours ? `${hours}h${remaining}min` : `${minutes}min`;
}

export function estimarOrdem(ordem: GravacaoOrdem, medias: Map<string, MediaGravacao>, readAt: string | null): number | null {
  const now = timestamp(readAt);
  if (now === null || ordem.total <= ordem.gravadas) return null;
  const groups = new Map<string, typeof ordem.tickets>();
  for (const ticket of ordem.tickets) {
    const pending = ticket.paths.some((path) => status(path.status) !== "printed");
    const machine = ticket.machine?.trim();
    if (!machine || !medias.has(machine)) {
      if (pending) return null;
      continue;
    }
    const items = groups.get(machine) ?? [];
    items.push(ticket);
    groups.set(machine, items);
  }
  if (!groups.size) return null;
  const times: number[] = [];
  for (const [machine, tickets] of groups) {
    const media = medias.get(machine)!;
    const paths = tickets.flatMap((ticket) => ticket.paths);
    const remaining = paths.filter((path) => status(path.status) !== "printed").length;
    if (!remaining) continue;
    const active = ordem.activeTickets.filter((ticket) => ticket.machine?.trim() === machine);
    const current = active.flatMap((ticket) => ticket.paths).find((path) => status(path.status) === "printing");
    const printing = !!current || active.some((ticket) => status(ticket.status) === "printing");
    if (printing) {
      const start = timestamp(current?.started_at);
      const elapsed = start === null ? 0 : Math.max(0, now - start);
      times.push(Math.max(0, media.gravacao - elapsed) + Math.max(0, remaining - 1) * (media.gravacao + media.pausa));
    } else {
      const ends = paths.filter((path) => status(path.status) === "printed").map((path) => timestamp(path.printed_at)).filter((value): value is number => value !== null && value <= now);
      const last = ends.length ? Math.max(...ends) : null;
      const elapsed = last !== null && mesmaData(last, now) ? now - last : 0;
      times.push(Math.max(0, media.pausa - elapsed) + remaining * media.gravacao + Math.max(0, remaining - 1) * media.pausa);
    }
  }
  return times.length ? Math.max(...times) : null;
}

// A fila determina a atividade. O histórico vinculado pode comprovar o progresso
// de uma OS cujo próximo arquivo ainda está Ready.
export function ordensEmProducao(rows: GravacaoOrdem[], anteriores: ReadonlyMap<string, string>) {
  const ocupados = new Set<string>();
  const parciais = new Map<string, { row: GravacaoOrdem; fim: number }>();
  const selecionadas = new Set<GravacaoOrdem>();
  const atuais = new Map<string, string>();
  for (const row of rows) {
    if (!row.activeTickets.length || (row.total > 0 && row.gravadas === row.total)) continue;
    const id = `${row.os.nr_os}/${row.os.ano}`;
    for (const ticket of row.activeTickets) {
      const ctp = ticket.machine?.trim() || "";
      if (status(ticket.status) === "printing" || ticket.paths.some((p) => status(p.status) === "printing")) {
        ocupados.add(ctp);
        atuais.set(ctp, id);
        selecionadas.add(row);
        continue;
      }
      if (row.status !== "Gravação parcial" || !ticket.paths.some((p) => status(p.status) !== "printed")) continue;
      const fins = row.tickets.filter((t) => (t.machine?.trim() || "") === ctp)
        .flatMap((t) => t.paths).filter((p) => status(p.status) === "printed")
        .map((p) => timestamp(p.printed_at) ?? 0);
      const fim = Math.max(0, ...fins);
      const anterior = parciais.get(ctp);
      if (!anterior || fim > anterior.fim || (fim === anterior.fim && anteriores.get(ctp) === id)) {
        parciais.set(ctp, { row, fim });
      }
    }
  }
  for (const [ctp, { row }] of parciais) {
    if (ocupados.has(ctp)) continue;
    atuais.set(ctp, `${row.os.nr_os}/${row.os.ano}`);
    selecionadas.add(row);
  }
  return { ordens: rows.filter((row) => selecionadas.has(row)), atuais };
}
