import { describe, expect, it } from "vitest";
import { buildGravacaoOrdens, filenameMatchesOs } from "./ordens";
import { order, ticket } from "./testFixtures";

describe("associação dos arquivos PrintQ às OSs", () => {
  it.each(["2026_OS 01234-Livro", "2026_SP 01234-Capa", "Capa 001234 ano 2026.tif", "OS1234_2026_Miolo", "2026-SP-1234"])("reconhece número e ano em %s", (name) => {
    expect(filenameMatchesOs(name, order)).toBe(true);
  });
  it.each(["2025_OS 01234", "2026_OS 11234", "2026_SP 12345", "OS 1234", "2026_OS 012340", "12026_OS 1234"])("não associa %s", (name) => {
    expect(filenameMatchesOs(name, order)).toBe(false);
  });
  it("não usa o ano isolado como número da OS", () => {
    expect(filenameMatchesOs("2026_Livro", { nr_os: 2026, ano: 2026 })).toBe(false);
    expect(filenameMatchesOs("2026_OS 02026", { nr_os: 2026, ano: 2026 })).toBe(true);
  });
  it("inclui saída parcial com andamento anterior no setor e exclui outros setores", () => {
    const rows = buildGravacaoOrdens([
      order,
      { ...order, nr_os: 2, situacao: "Saída parcial p/", setor: "SEIMP", andamento_anterior: { setor: "Gravação", situacao: "Em Execução" } },
      { ...order, nr_os: 3, situacao: "Saída p/", setor: "SEIMP", andamento_anterior: { setor: "Gravação" } },
      { ...order, nr_os: 4, setor: "Gravação Pendente" },
      { ...order, nr_os: 5, situacao: "Cancelada" },
      { ...order, nr_os: 7, situacao: "Saída parcial p/", setor: "SEIMP", andamentos_anteriores: [{ setor: "SEFOC", situacao: "Saída parcial p/" }, { setor: "Gravação", situacao: "Em Execução" }] },
      { ...order, nr_os: 6, setor: "Gravação Externa" },
    ], []);
    expect(rows.map((row) => row.os.nr_os)).toEqual([1234, 2, 7]);
  });
  it("agrupa todos os arquivos OS/SP e soma as chapas, usando Mídia como Máquina", () => {
    const [row] = buildGravacaoOrdens([order], [ticket, { ...ticket, name: "2026_SP 1234-Capa", media: "XL105" }, { ...ticket, name: "2025_OS 1234" }]);
    expect(row).toMatchObject({ total: 4, gravadas: 2, maquina: "SM74, XL105", status: "Em gravação" });
    expect(row!.tickets).toHaveLength(2);
  });
  it("consulta nomes de chapas e ignora metadados antigos de número e ano", () => {
    const [row] = buildGravacaoOrdens([order], [{ ...ticket, name: "Capa", nr_os: "99999", ano: "2025", paths: [
      { ...ticket.paths[0]!, name: "2026_SP 1234_K.tif" },
      { ...ticket.paths[1]!, name: "2026_OS 9999_C.tif" },
    ] }]);
    expect(row).toMatchObject({ total: 1, gravadas: 1 });
  });
  it("conclui pelo histórico quando os arquivos já saíram da fila", () => {
    const [printed, printing] = ticket.paths;
    const done = { ...ticket, status: "Printed", paths: [printed!] };
    const cancelled = { ...ticket, name: "2026_OS 1234 cancelado", status: "Ready", paths: [{ ...printing!, status: "Ready" }] };
    const status = (active: typeof done[], history: typeof done[]) => buildGravacaoOrdens([order], active, history)[0]?.status;
    expect(status([], [done, cancelled])).toBe("Gravação Concluída");
    expect(status([], [{ ...done, paths: [printed!, { ...printing!, status: "Ready", print: "false" }] }])).toBe("Gravação Concluída");
    expect(status([], [{ ...done, status: "Part Printed" }])).toBe("Gravação parcial");
    expect(status([], [cancelled])).toBe("Sem arquivos na fila");
    expect(status([cancelled], [done])).toBe("Aguardando gravação");
  });
  it("não associa versão do arquivo a outra OS", () => {
    expect(filenameMatchesOs("2026_OS 01234-v2", { nr_os: 2, ano: 2026 })).toBe(false);
  });
  it("mantém OS sem arquivo e distingue gravação parcial de concluída", () => {
    expect(buildGravacaoOrdens([order], [])[0]?.status).toBe("Sem arquivos na fila");
    expect(buildGravacaoOrdens([order], [{ ...ticket, status: "Part Printed", paths: [ticket.paths[0]!] }])[0]?.status).toBe("Gravação parcial");
    expect(buildGravacaoOrdens([order], [{ ...ticket, status: "Printed", paths: [ticket.paths[0]!] }])[0]?.status).toBe("Gravação Concluída");
  });
});
