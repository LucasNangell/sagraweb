import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { OsDetails, OsSearchRow } from "../types";
import { OsDetailsPanel } from "./OsDetailsPanel";

const details: OsDetails = {
  MaquinaLink: "A1",
  Tiragem: 100,
  Pags: 4,
  FormatoLink: "A4",
  EntregPrazoLink: "Prometido p/",
  EntregData: "2026-09-02",
  EntregPeriodo: "Noite",
};

vi.mock("@/api/hooks/useOsDetails", () => ({
  useOsDetails: () => ({
    isSuccess: true,
    isFetching: false,
    isPending: false,
    isLoading: false,
    isError: false,
    data: details,
  }),
}));

vi.mock("@/api/hooks/useSubOs", () => ({
  useOsComponentes: () => ({
    data: [],
    isPending: false,
  }),
}));

const selected: OsSearchRow = {
  nr_os: 2244,
  ano: 2026,
};

describe("OsDetailsPanel entrega", () => {
  it("mostra data de entrega em DD/MM/YYYY e o turno de EntregPeriodo", () => {
    render(<OsDetailsPanel selected={selected} />);

    expect(screen.getByText("Data de entrega")).toBeInTheDocument();
    expect(screen.getByTestId("os-details-data")).toHaveValue("02/09/2026");
    expect(screen.getByText("Turno")).toBeInTheDocument();
    expect(screen.getByTestId("os-details-turno")).toHaveValue("Noite");
  });

  it("deixa os valores selecionáveis (readOnly, não disabled) e associa o rótulo", () => {
    render(<OsDetailsPanel selected={selected} />);
    const turno = screen.getByLabelText("Turno");
    expect(turno).toHaveValue("Noite");
    expect(turno).not.toBeDisabled();
    expect(turno).toHaveAttribute("readonly");
  });

  it("escolhe colunas pela largura do painel (container), não da janela", () => {
    const { container } = render(<OsDetailsPanel selected={selected} />);
    expect(container.querySelector("section")?.className).toContain(
      "@container/os-details",
    );
    const grid = container.querySelector(".grid.min-h-0.flex-1");
    expect(grid?.className).toContain("@min-[24rem]/os-details:grid-cols-2");
    expect(grid?.className).toContain(
      "@min-[48rem]/os-details:grid-cols-[minmax(0,9fr)_minmax(0,9fr)_minmax(0,9fr)_minmax(0,13fr)]",
    );
    expect(grid?.className).not.toMatch(/(^|\s)lg:grid-cols/);
    const contato = screen.getByText("Contato").parentElement;
    expect(contato?.className).toContain("@min-[24rem]/os-details:col-span-2");
    expect(contato?.className).toContain("@min-[48rem]/os-details:col-span-1");
  });
});
