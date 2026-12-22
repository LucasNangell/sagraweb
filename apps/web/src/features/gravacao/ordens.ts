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
  // Como no monitor: o protocolo explícito prevalece ("2026_OS 1234-v2" não é a OS 2).
  const explicit = [...(name ?? "").matchAll(/(?<!\d)(20\d{2})[ _-]*(?:OS|SP)[ _-]*(\d+)/gi)];
  if (explicit.length) return explicit.some(([, ano, nro]) => Number(nro) === os.nr_os && Number(ano) === os.ano);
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
      // Arquivo gravado sai da fila: sem nada ativo, o histórico comprova a gravação.
      // Sem nenhuma chapa gravada é cancelamento/reenvio e não conta.
      // shortcut: uma OS que volta para regravar aparece concluída até o novo arquivo entrar na fila;
      // o histórico é limitado aos 100 últimos arquivos (database_snapshot).
      const matched = active.length ? [...active, ...migrated.flatMap(match)] :
        history.flatMap(match).filter((ticket) => ticket.paths.some((path) => path.status?.toLowerCase() === "printed"));
      // Chapas marcadas para não imprimir não impedem a conclusão (como no monitor).
      const paths = matched.flatMap((ticket) => ticket.paths).filter((path) => path.print?.toLowerCase() !== "false");
      const gravadas = paths.filter((path) => path.status?.toLowerCase() === "printed").length;
      const printing = active.some((ticket) => ticket.status?.toLowerCase() === "printing" ||
        ticket.paths.some((path) => path.status?.toLowerCase() === "printing"));
      const allPrinted = paths.length > 0 && gravadas === paths.length &&
        matched.every((ticket) => ticket.status?.toLowerCase() !== "part printed");
      const status = !matched.length ? "Sem arquivos na fila" : printing ? "Em gravação" :
        allPrinted ? "Gravação Concluída" : gravadas > 0 || matched.some((ticket) => ticket.status?.toLowerCase() === "part printed")
          ? "Gravação parcial" : "Aguardando gravação";
      return {
        os, tickets: matched, activeTickets: active, status, gravadas, total: paths.length,
        // A antiga coluna Mídia contém a máquina de impressão (MediaName).
        maquina: [...new Set(matched.map((ticket) => ticket.media).filter(Boolean))].join(", ") || "—",
      };
    });
}
