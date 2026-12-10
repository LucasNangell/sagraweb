import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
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

const searchCalls: { situacao: string[]; setor: string[]; enabled: boolean }[] = [];

vi.mock("@/api/hooks/useOsSearch", () => ({
  useOsSearch: (filters: { situacao: string[]; setor: string[] }, enabled: boolean) => {
    searchCalls.push({ situacao: filters.situacao, setor: filters.setor, enabled });
    return {
    data: { data: [searchRow, { ...searchRow, nr_os: 6101, maquina: null }] },
    isLoading: false,
    isError: false,
    refetch: vi.fn(),
    };
  },
}));

vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSituacoesLookup: () => ({
    data: ["Em execução", "Entregue", "Cancelado", "Aguard. Aprovação", "Pendência Usuário", "Produção Suspensa", "Saída p/"],
    isLoading: false,
    isError: false,
  }),
  useSetoresLookup: () => ({ data: ["SEFOC"], isLoading: false }),
}));

function renderList(
  selected: typeof searchRow | null = null,
  extra: Partial<React.ComponentProps<typeof PapelariaSpList>> = {},
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <PapelariaSpList selected={selected} onSelect={() => undefined} {...extra} />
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

  it("modo job: trilho compacto com SP ativa, troca por teclado e volta à lista", () => {
    const onSelect = vi.fn();
    const onExitCompact = vi.fn();
    renderList(searchRow, { compact: true, onSelect, onExitCompact });

    expect(screen.queryAllByRole("columnheader")).toHaveLength(0);
    const ativa = screen.getByTestId("papelaria-sp-row-6100-2026");
    expect(ativa).toHaveAttribute("role", "option");
    expect(ativa).toHaveAttribute("aria-selected", "true");
    expect(ativa).toHaveTextContent("6100/2026");

    fireEvent.keyDown(screen.getByTestId("papelaria-sp-row-6101-2026"), { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ nr_os: 6101 }));

    fireEvent.click(screen.getByTestId("papelaria-sp-list-expandir"));
    expect(onExitCompact).toHaveBeenCalledTimes(1);
  });

  it("busca filtra por número, produto ou solicitante", () => {
    renderList();
    fireEvent.change(screen.getByTestId("papelaria-sp-busca"), {
      target: { value: "6101" },
    });
    expect(screen.queryByTestId("papelaria-sp-row-6100-2026")).not.toBeInTheDocument();
    expect(screen.getByTestId("papelaria-sp-row-6101-2026")).toBeInTheDocument();
    expect(screen.getByText("1 de 2 SP(s)")).toBeInTheDocument();
  });

  it("sem preferência salva usa a lista padrão do SEFOC, sem exigir configuração", () => {
    localStorage.removeItem(PAPELARIA_SP_SITUACOES_KEY);
    searchCalls.length = 0;
    renderList();
    expect(screen.getByTestId("papelaria-sp-row-6100-2026")).toBeInTheDocument();
    const ultima = searchCalls.at(-1)!;
    expect(ultima.enabled).toBe(true);
    expect(ultima.setor).toEqual(["SEFOC"]);
    expect(ultima.situacao).toEqual(["Em execução", "Saída p/"]);
  });

  it("Restaurar padrão apaga a escolha pessoal", () => {
    renderList();
    fireEvent.click(screen.getByTestId("papelaria-sp-list-settings"));
    fireEvent.click(screen.getByTestId("papelaria-sp-situacoes-padrao"));
    expect(localStorage.getItem(PAPELARIA_SP_SITUACOES_KEY)).toBeNull();
    expect(searchCalls.at(-1)!.situacao).toEqual(["Em execução", "Saída p/"]);
  });
});
