import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PAPELARIA_SP_SITUACOES_KEY } from "../papelariaSpSituacoesPrefs";

import { PapelariaSpList } from "./PapelariaSpList";

const searchRow = {
  nr_os: 6100,
  ano: 2026,
  produto: "Timbrado",
  solicitante: "Fulano",
  tiragem: 1500,
  maquina: "Digital Colorida",
  situacao: "Em execução",
  setor: "SEFOC",
  last_update: "2026-11-18",
  andamento_ponto: "918713",
};

vi.mock("@/api/hooks/useOsSearch", () => ({
  useOsSearch: () => ({
    data: { data: [searchRow, { ...searchRow, nr_os: 6101, maquina: null }] },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
  }),
}));

vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSituacoesLookup: () => ({ data: ["Em execução"], isLoading: false }),
  useSetoresLookup: () => ({ data: ["SEFOC"], isLoading: false }),
}));

function renderList(selected: typeof searchRow | null = null) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <PapelariaSpList selected={selected} onSelect={() => undefined} />
    </QueryClientProvider>,
  );
}

describe("PapelariaSpList", () => {
  beforeEach(() => {
    localStorage.setItem(
      PAPELARIA_SP_SITUACOES_KEY,
      JSON.stringify(["Em execução"]),
    );
  });

  it("exibe a máquina da OP e usa um travessão quando ela não foi informada", () => {
    renderList();
    const row = within(screen.getByTestId("papelaria-sp-row-6100-2026"));
    const rowWithoutMachine = within(
      screen.getByTestId("papelaria-sp-row-6101-2026"),
    );
    expect(row.getByRole("cell", { name: "Digital Colorida" })).toBeVisible();
    expect(rowWithoutMachine.getByRole("cell", { name: "—" })).toBeVisible();
  });

  it("mostra Máquina após Tiragem e omite as colunas Prova e Imposição", () => {
    renderList();
    const headers = screen.getAllByRole("columnheader").map((el) => el.textContent);
    expect(headers).toEqual([
      "Nr SP",
      "Ano",
      "Produto",
      "Solicitante",
      "Situação",
      "Tiragem",
      "Máquina",
    ]);
    expect(screen.getByTestId("papelaria-sp-tiragem-6100")).toHaveTextContent(
      "1.500",
    );
    expect(screen.getByTestId("papelaria-sp-situacao-6100")).toHaveTextContent(
      "Em execução",
    );
  });

  it("não embute tramitação na linha selecionada", () => {
    renderList(searchRow);
    expect(screen.getByTestId("papelaria-sp-situacao-6100")).toHaveTextContent(
      "Em execução",
    );
    expect(
      screen.queryByTestId("papelaria-sp-tramitacao-6100"),
    ).not.toBeInTheDocument();
  });
});
