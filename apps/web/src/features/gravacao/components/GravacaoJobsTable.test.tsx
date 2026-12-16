import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { order, ticket } from "../testFixtures";
import { GravacaoJobsTable } from "./GravacaoJobsTable";

describe("lista de OSs em Gravação", () => {
  it("mostra início e término por chapa quando disponíveis", () => {
    const paths = [
      { ...ticket.paths[0]!, started_at: "2026-11-30T09:55:00", printed_at: "2026-11-30T10:00:00" },
      { ...ticket.paths[1]!, started_at: null, printed_at: null },
    ];
    render(<GravacaoJobsTable orders={[order]} tickets={[{ ...ticket, paths }]} />);
    fireEvent.click(screen.getByRole("button", { name: "Chapas da OS 1234/2026" }));
    const table = screen.getByRole("table", { name: `Chapas do trabalho ${ticket.name}` });
    const rows = within(table).getAllByRole("row");
    expect(within(rows[0]!).getByText("Início")).toBeTruthy();
    expect(within(rows[0]!).getByText("Término")).toBeTruthy();
    expect(within(rows[1]!).getByText(/30\/11\/2026.*09:55/)).toBeTruthy();
    expect(within(rows[1]!).getByText(/30\/11\/2026.*10:00/)).toBeTruthy();
    expect(within(rows[2]!).getAllByText("—")).toHaveLength(2);
  });
  it("exibe as colunas da home com STATUS, chapas gravadas e Máquina", () => {
    render(<GravacaoJobsTable orders={[order]} tickets={[ticket]} />);
    const table = screen.getByRole("table", { name: "Ordens de serviço em Gravação" });
    expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual([
      "Nr OS", "Ano", "Entrada", "Produto", "Solicitante", "Título", "STATUS", "Chapas gravadas", "Máquina", "Prioridade", "Data",
    ]);
    expect(within(table).getByText("Relatório anual")).toBeTruthy();
    expect(within(table).getByText("SM74")).toBeTruthy();
    expect(within(table).getByText("1 / 2")).toBeTruthy();
    const button = screen.getByRole("button", { name: "Chapas da OS 1234/2026" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("chapa-1.tif")).toBeNull();
    fireEvent.click(button);
    const details = screen.getByRole("table", { name: `Chapas do trabalho ${ticket.name}` });
    expect(within(details).getByText("chapa-1.tif")).toBeTruthy();
    expect(within(details).getByText("Gravada")).toBeTruthy();
    fireEvent.click(button);
    expect(screen.queryByText("chapa-1.tif")).toBeNull();
  });

  it("expande todos os arquivos da OS e mantém a expansão ao reordenar", () => {
    const other = { ...order, nr_os: 9000, titulo: "Outra OS" };
    const sp = { ...ticket, name: "2026_SP 1234-Capa" };
    const { rerender } = render(<GravacaoJobsTable orders={[order, other]} tickets={[ticket, sp]} />);
    fireEvent.click(screen.getByText("Relatório anual").closest("tr")!);
    expect(screen.getAllByRole("table")).toHaveLength(3);
    rerender(<GravacaoJobsTable orders={[other, order]} tickets={[sp, ticket]} />);
    expect(screen.getByRole("button", { name: "Chapas da OS 1234/2026" }).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getAllByRole("table")).toHaveLength(3);
  });

  it("exibe OS sem arquivos e permite buscar por título sem acentos", () => {
    render(<GravacaoJobsTable orders={[order, { ...order, nr_os: 9000, titulo: "Capa especial" }]} tickets={[ticket]} />);
    expect(screen.getByText("Sem arquivos na fila")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Chapas da OS 9000/2026" }));
    expect(screen.getByText(/Nenhum arquivo com o número e o ano/)).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "relatorio" } });
    expect(within(screen.getByRole("table", { name: "Ordens de serviço em Gravação" })).getByText("Relatório anual")).toBeTruthy();
    expect(screen.queryByText("Capa especial")).toBeNull();
  });

  it("não apresenta dados antigos de chapas quando a fila está indisponível", () => {
    render(<GravacaoJobsTable orders={[order]} tickets={[ticket]} queueAvailable={false} />);
    expect(screen.getByText("Fila indisponível")).toBeTruthy();
    expect(screen.queryByText("SM74")).toBeNull();
    expect(screen.queryByText("Sem arquivos na fila")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Chapas da OS 1234/2026" }));
    expect(screen.getByText(/Aguarde uma leitura válida/)).toBeTruthy();
  });

  it("preserva o tempo de gravação nos detalhes", () => {
    render(<GravacaoJobsTable orders={[order]} tickets={[{ ...ticket, started_at: "2026-12-01T16:00:00Z", time_source: "observado" }]} readAt="2026-12-01T16:02:00Z" />);
    fireEvent.click(screen.getByRole("button", { name: "Chapas da OS 1234/2026" }));
    expect(screen.getByText(/Tempo de gravação: 2min 0s \(aprox\.\)/)).toBeTruthy();
  });

  it("conta apenas chapas aguardando e identifica as OSs em gravação nos KPIs", () => {
    const waiting = { ...ticket.paths[0]!, status: "Ready" };
    render(<GravacaoJobsTable orders={[order, { ...order, nr_os: 9000 }]} tickets={[{
      ...ticket, paths: [...ticket.paths, waiting, { ...waiting, name: "outra-chapa.tif", status: "ready" }],
    }]} />);
    const groups = screen.getAllByRole("group");
    expect(groups.map((group) => group.getAttribute("aria-label"))).toEqual([
      "Quantidade de OPs na fila", "Quantidade de chapas na fila", "Em gravação",
    ]);
    expect(within(groups[0]!).getByText("2")).toBeTruthy();
    expect(within(groups[1]!).getByText("2")).toBeTruthy();
    expect(within(groups[2]!).getByText("OS 1234/2026")).toBeTruthy();
    expect(within(groups[2]!).queryByText("SP 9000/2026")).toBeNull();
  });

  it("informa quando não há gravação ativa sem contar chapas já gravadas", () => {
    render(<GravacaoJobsTable orders={[order]} tickets={[{ ...ticket, status: "Printed", paths: [ticket.paths[0]!] }]} />);
    expect(within(screen.getByRole("group", { name: "Quantidade de chapas na fila" })).getByText("0")).toBeTruthy();
    expect(within(screen.getByRole("group", { name: "Em gravação" })).getByText("Nenhuma OS em gravação")).toBeTruthy();
  });
  it("apresenta progresso acessível e mantém o KPI ao pesquisar", () => {
    const { rerender } = render(<GravacaoJobsTable orders={[order]} tickets={[ticket]} />);
    const group = screen.getByRole("group", { name: "Em gravação" });
    const bar = within(group).getByRole("progressbar", { name: "Progresso de OS 1234/2026" });
    expect(bar.getAttribute("aria-valuetext")).toBe("1 de 2 chapas, 50%");
    expect(within(group).getByText("Calculando estimativa…")).toBeTruthy();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "inexistente" } });
    expect(within(group).getByText("1/2 chapas")).toBeTruthy();
    rerender(<GravacaoJobsTable orders={[order]} tickets={[ticket]} queueAvailable={false} />);
    expect(within(group).getByText("Não disponível")).toBeTruthy();
    expect(within(group).queryByRole("progressbar")).toBeNull();
  });

  it("preserva a contagem de arquivo observado ao migrar para histórico sem incluir arquivo antigo", () => {
    const first = { ...ticket, name: "2026_OS 1234 primeiro", created_at: "2026-12-01T12:00:00Z", paths: [ticket.paths[0]!] };
    const second = { ...ticket, name: "2026_OS 1234 segundo", created_at: "2026-12-01T12:01:00Z", paths: [ticket.paths[1]!] };
    const old = { ...first, name: "2026_OS 1234 antigo", created_at: "2025-01-01T00:00:00Z" };
    const { rerender } = render(<GravacaoJobsTable orders={[order]} tickets={[first, second]} history={[old]} />);
    rerender(<GravacaoJobsTable orders={[order]} tickets={[second]} history={[old, first]} />);
    const group = screen.getByRole("group", { name: "Em gravação" });
    expect(within(group).getByText("1/2 chapas")).toBeTruthy();
    expect(within(screen.getByRole("table", { name: "Ordens de serviço em Gravação" })).getByText("1 / 2")).toBeTruthy();
  });


  it("mantém a parcial entre arquivos, faz contagem regressiva e recalcula ao gravar outra chapa", () => {
    const first = { ...ticket, created_at: "2026-12-01T10:00:00Z", paths: [ticket.paths[1]!] };
    const ready = { ...ticket.paths[1]!, status: "Ready" };
    const next = { ...ticket, name: "2026_OS 1234 miolo", created_at: "2026-12-01T10:01:00Z", status: "Ready", paths: [ready, ready] };
    const done = { ...first, status: "Printed", paths: [{ ...ticket.paths[0]!, started_at: "2026-12-01T12:00:00Z", printed_at: "2026-12-01T12:05:00Z" }] };
    const { rerender } = render(<GravacaoJobsTable orders={[order]} tickets={[first, next]} />);
    const kpi = within(screen.getByRole("group", { name: "Em gravação" }));
    const update = (time: string, job: typeof ticket = next) => rerender(<GravacaoJobsTable orders={[order]} tickets={[job]}
      history={[done]} readAt={`2026-12-01T12:${time}:00Z`} />);
    update("05");
    expect(kpi.getByText("1/3 chapas")).toBeTruthy();
    expect(kpi.getByText("10min")).toBeTruthy();
    update("06");
    expect(kpi.getByText("9min")).toBeTruthy();
    update("07", { ...next, status: "Printing", paths: [ticket.paths[1]!, ready] });
    update("08", { ...next, status: "Printing", paths: [ticket.paths[1]!, ready] });
    expect(kpi.getByText("9min")).toBeTruthy();
    const printed = { ...ready, status: "Printed", started_at: "2026-12-01T12:07:00Z", printed_at: "2026-12-01T12:10:00Z" };
    update("10", { ...next, status: "Part Printed", paths: [printed, ready] });
    expect(kpi.getByText("2/3 chapas")).toBeTruthy();
    expect(kpi.getByText("6min")).toBeTruthy();
    update("20", { ...next, status: "Part Printed", paths: [printed, ready] });
    expect(kpi.getByText("1min")).toBeTruthy();
    update("21", { ...next, status: "Printed", paths: [printed, printed] });
    expect(kpi.getByText("Nenhuma OS em gravação")).toBeTruthy();
  });

  it("substitui a parcial no mesmo CTP e preserva a produção paralela", () => {
    const orders = [order, { ...order, nr_os: 9000 }];
    const partial = { ...ticket, status: "Part Printed", paths: [ticket.paths[0]!, { ...ticket.paths[1]!, status: "Ready" }] };
    const sp = { ...ticket, name: "2026_SP 9000" };
    const { rerender } = render(<GravacaoJobsTable orders={orders} tickets={[partial]} />);
    const kpi = within(screen.getByRole("group", { name: "Em gravação" }));
    expect(kpi.getByText("OS 1234/2026")).toBeTruthy();
    rerender(<GravacaoJobsTable orders={orders} tickets={[partial, sp]} />);
    expect(kpi.queryByText("OS 1234/2026")).toBeNull();
    expect(kpi.getByText("SP 9000/2026")).toBeTruthy();
    rerender(<GravacaoJobsTable orders={orders} tickets={[partial, { ...partial, name: sp.name }]} />);
    expect(kpi.getByText("SP 9000/2026")).toBeTruthy();
    rerender(<GravacaoJobsTable orders={orders} tickets={[partial, { ...sp, machine: "456" }]} />);
    expect(kpi.getAllByRole("progressbar")).toHaveLength(2);
  });
});
