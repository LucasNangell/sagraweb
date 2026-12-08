import type { OsSearchRow } from "@/features/os/types";
import type { PrintqTicket } from "./types";

export const order: OsSearchRow = { nr_os: 1234, ano: 2026, setor: "Gravação", situacao: "Em Execução", titulo: "Relatório anual", produto: "Livro", solicitante: "Câmara" };
export const ticket: PrintqTicket = {
  name: "2026_OS 01234-Trabalho", status: "Printing", priority: "5", template: null,
  media: "SM74", machine: "123", created_at: null, nr_os: "01234", ano: "2026",
  paths: [
    { name: "chapa-1.tif", status: "Printed", colour: "K", printed_at: null, hold: "false", print: "true" },
    { name: "chapa-2.tif", status: "Printing", colour: "C", printed_at: null, hold: "false", print: "true" },
  ],
};
