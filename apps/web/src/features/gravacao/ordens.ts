import { osBelongsToAnyDashboardSector } from "@/features/dashboard-setor/utils";
import type { OsSearchRow } from "@/features/os/types";
import type { PrintqTicket } from "./types";

export interface GravacaoOrdem {
  os: OsSearchRow;
  tickets: PrintqTicket[];
  activeTickets: PrintqTicket[];
  status: string;
  gravadas: number;
  total: number;
  maquina: string;
}

/** Número e ano devem existir no mesmo nome, como números completos.
 * OS/SP são apenas rótulos; zeros à esquerda não mudam a identidade. */
export function filenameMatchesOs(name: string | null, os: Pick<OsSearchRow, "nr_os" | "ano">): boolean {
  const numbers = (name ?? "").match(/\d+/g)?.map(Number) ?? [];
  return numbers.some((value, index) => value === os.nr_os &&
    numbers.some((year, yearIndex) => yearIndex !== index && year === os.ano));
}

export function ticketIdentity(ticket: PrintqTicket): string | null {
  return ticket.name && ticket.created_at ? JSON.stringify([ticket.name, ticket.template, ticket.created_at]) : null;
}

export function buildGravacaoOrdens(orders: OsSearchRow[], tickets: PrintqTicket[], history: PrintqTicket[] = [], observed: ReadonlyMap<string, ReadonlySet<string>> = new Map()): GravacaoOrdem[] {
  const activeIds = new Set(tickets.map(ticketIdentity).filter((id): id is string => id !== null));
  return orders.filter((os) => osBelongsToAnyDashboardSector({
    nr_os: os.nr_os, ano: os.ano, situacao: os.situacao,
    setor: os.setor, andamento_anterior: os.andamento_anterior, andamentos_anteriores: os.andamentos_anteriores,
  }, ["Gravação"]))
    .map((os) => {
      const osKey = `${os.nr_os}/${os.ano}`;
      const known = observed.get(osKey);
      const continues = known && [...known].some((id) => activeIds.has(id));
      const migrated = !continues ? [] : history.filter((ticket) => {
        const id = ticketIdentity(ticket);
        return id !== null && !activeIds.has(id) && !!known?.has(id);
      });
      const match = (ticket: PrintqTicket) => {
        if (filenameMatchesOs(ticket.name, os)) return [ticket];
        const paths = ticket.paths.filter((path) => filenameMatchesOs(path.name, os));
        return paths.length ? [{ ...ticket, paths }] : [];
      };
      const active = tickets.flatMap(match);
      const matched = [...active, ...migrated.flatMap(match)];
      const paths = matched.flatMap((ticket) => ticket.paths);
      const gravadas = paths.filter((path) => path.status?.toLowerCase() === "printed").length;
      const printing = active.some((ticket) => ticket.status?.toLowerCase() === "printing" ||
        ticket.paths.some((path) => path.status?.toLowerCase() === "printing"));
      const allPrinted = paths.length > 0 && gravadas === paths.length &&
        matched.every((ticket) => ticket.status?.toLowerCase() !== "part printed");
      const status = !matched.length ? "Sem arquivos na fila" : printing ? "Em gravação" :
        allPrinted ? "Gravada" : gravadas > 0 || matched.some((ticket) => ticket.status?.toLowerCase() === "part printed")
          ? "Gravação parcial" : "Aguardando gravação";
      return {
        os, tickets: matched, activeTickets: active, status, gravadas, total: paths.length,
        // A antiga coluna Mídia contém a máquina de impressão (MediaName).
        maquina: [...new Set(matched.map((ticket) => ticket.media).filter(Boolean))].join(", ") || "—",
      };
    });
}
