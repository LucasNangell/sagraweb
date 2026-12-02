import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { PrintqTicket } from "../types";
import { GravacaoJobsTable } from "./GravacaoJobsTable";

const tickets: PrintqTicket[] = [{
  name: "2026_OS 01234-Trabalho", status: "Printing", priority: "5", template: null,
  media: "SM74", machine: "123", created_at: null, nr_os: "01234", ano: "2026",
  paths: [
    { name: "chapa-1.tif", status: "Printed", colour: "K", printed_at: null, hold: "false", print: "true" },
    { name: "chapa-2.tif", status: "Printing", colour: "C", printed_at: null, hold: "false", print: "true" },
  ],
}];

describe("fila PrintQ", () => {
  it("mostra o trabalho e a chapa em gravação com progresso e detalhes", () => {
    render(<GravacaoJobsTable tickets={tickets} />);
    expect(screen.getByText(/1 de 2 chapas gravadas/)).toBeTruthy();
    expect(screen.getByText(/Chapa em gravação: chapa-2.tif/)).toBeTruthy();
    expect(screen.getByText("01234/2026")).toBeTruthy();
    const button = screen.getByRole("button", { name: "2026_OS 01234-Trabalho" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("chapa-1.tif")).toBeNull();
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const details = screen.getByRole("table", { name: "Chapas do trabalho 2026_OS 01234-Trabalho" });
    expect(within(details).getByText("chapa-1.tif")).toBeTruthy();
    expect(within(details).getByText("Gravada")).toBeTruthy();
    fireEvent.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("chapa-1.tif")).toBeNull();
  });

  it("expande ao clicar na linha e mantém o trabalho aberto após a fila ser reordenada", () => {
    const other = { ...tickets[0]!, name: "Outro trabalho", nr_os: "09999", status: "Ready", paths: [] };
    const { rerender } = render(<GravacaoJobsTable tickets={[tickets[0]!, other]} />);
    fireEvent.click(screen.getByText("09999/2026").closest("tr")!);
    expect(screen.getByText("Nenhuma chapa informada.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Outro trabalho" }).getAttribute("aria-expanded")).toBe("true");
    rerender(<GravacaoJobsTable tickets={[other, tickets[0]!]} />);
    expect(screen.getByRole("button", { name: "Outro trabalho" }).getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Nenhuma chapa informada.")).toBeTruthy();
  });

  it("distingue a fila vazia de um trabalho em gravação", () => {
    render(<GravacaoJobsTable tickets={[]} />);
    expect(screen.getByText("Nenhum trabalho na fila.")).toBeTruthy();
    expect(screen.getByText("Nenhum trabalho informado como em gravação.")).toBeTruthy();
  });

  it("mostra o tempo medido e identifica uma estimativa no histórico", () => {
    const active = { ...tickets[0]!, started_at: "2026-12-01T16:00:00Z", time_source: "xml" };
    const completed = { ...active, name: "Anterior", status: "Printed", finished_at: "2026-12-01T16:05:00Z", time_source: "observado" };
    render(<GravacaoJobsTable tickets={[active]} history={[completed]} readAt="2026-12-01T16:02:00Z" />);
    expect(screen.getByText("Tempo de gravação: 2min 0s")).toBeTruthy();
    expect(screen.getByText("5min 0s (aprox.)")).toBeTruthy();
  });
});
