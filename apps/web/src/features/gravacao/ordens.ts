import { osBelongsToAnyDashboardSector } from "@/features/dashboard-setor/utils";
import type { OsSearchRow } from "@/features/os/types";
import type { PrintqTicket } from "./types";

export interface GravacaoOrdem {
  os: OsSearchRow;
  tickets: PrintqTicket[];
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

export function buildGravacaoOrdens(orders: OsSearchRow[], tickets: PrintqTicket[]): GravacaoOrdem[] {
  return orders.filter((os) => osBelongsToAnyDashboardSector({
    nr_os: os.nr_os, ano: os.ano, situacao: os.situacao,
    setor: os.setor, andamento_anterior: os.andamento_anterior, andamentos_anteriores: os.andamentos_anteriores,
  }, ["Gravação"]))
    .map((os) => {
      const matched = tickets.flatMap((ticket) => {
        if (filenameMatchesOs(ticket.name, os)) return [ticket];
        const paths = ticket.paths.filter((path) => filenameMatchesOs(path.name, os));
        return paths.length ? [{ ...ticket, paths }] : [];
      });
      const paths = matched.flatMap((ticket) => ticket.paths);
      const gravadas = paths.filter((path) => path.status?.toLowerCase() === "printed").length;
      const printing = matched.some((ticket) => ticket.status?.toLowerCase() === "printing") ||
        paths.some((path) => path.status?.toLowerCase() === "printing");
      const allPrinted = paths.length > 0 && gravadas === paths.length &&
        matched.every((ticket) => ticket.status?.toLowerCase() !== "part printed");
      const status = !matched.length ? "Sem arquivos na fila" : printing ? "Em gravação" :
        allPrinted ? "Gravada" : gravadas > 0 || matched.some((ticket) => ticket.status?.toLowerCase() === "part printed")
          ? "Gravação parcial" : "Aguardando gravação";
      return {
        os, tickets: matched, status, gravadas, total: paths.length,
        // A antiga coluna Mídia contém a máquina de impressão (MediaName).
        maquina: [...new Set(matched.map((ticket) => ticket.media).filter(Boolean))].join(", ") || "—",
      };
    });
}
