import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SistemaSettingsSection } from "./SistemaSettingsSection";

const api = vi.hoisted(() => ({
  fetchSystemCatalogCategories: vi.fn(),
  fetchSystemCatalogItems: vi.fn(),
  deactivateSystemCatalogItem: vi.fn(),
  activateSystemCatalogByLabel: vi.fn(),
  fetchAcabamentoVariacoes: vi.fn(),
  deactivateAcabamentoVariacao: vi.fn(),
}));

vi.mock("@/api/adminSystem", () => api);
vi.mock("./SolicitantesCadastroPanel", () => ({ SolicitantesCadastroPanel: () => null }));
vi.mock("./MachineGroupsPanel", () => ({ MachineGroupsPanel: () => null }));
vi.mock("./ProdutoEtapasPanel", () => ({ ProdutoEtapasPanel: () => null }));

describe("SistemaSettingsSection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const categories = [
      { key: "setor", label: "Setores", description: "Setores" },
      { key: "cliente", label: "Clientes", description: "Clientes" },
      { key: "acabamento", label: "Acabamentos", description: "Acabamentos" },
    ];
    api.fetchSystemCatalogCategories.mockResolvedValue(categories);
    api.fetchSystemCatalogItems.mockImplementation(async (category: string) => ({
      category,
      meta: categories.find((item) => item.key === category),
      items: [
        { id: 1, label: "Cadastrado", active: true, source: "catalog", in_use: false },
        { id: null, label: "Histórico", active: false, source: "usage", in_use: true },
      ],
    }));
    api.fetchAcabamentoVariacoes.mockResolvedValue({
      variacoes: [{ id: 2, label: "Dobra", active: true }],
    });
    api.deactivateSystemCatalogItem.mockResolvedValue({});
    api.activateSystemCatalogByLabel.mockResolvedValue({});
    api.deactivateAcabamentoVariacao.mockResolvedValue({});
  });

  it("mostra a situação e mantém as ações de itens cadastrados e históricos em cada lista", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SistemaSettingsSection /></QueryClientProvider>);

    const active = await screen.findByRole("switch", { name: "Situação de Cadastrado" });
    expect(active).toBeChecked();
    expect(screen.getByRole("switch", { name: "Situação de Histórico" })).not.toBeChecked();
    fireEvent.click(active);
    await waitFor(() => expect(api.deactivateSystemCatalogItem).toHaveBeenCalledWith("setor", 1));

    fireEvent.click(screen.getByRole("button", { name: /Clientes/ }));
    const inactive = await screen.findByRole("switch", { name: "Situação de Histórico" });
    fireEvent.click(inactive);
    await waitFor(() => expect(api.activateSystemCatalogByLabel).toHaveBeenCalledWith("cliente", "Histórico"));

    fireEvent.click(screen.getByRole("button", { name: /Acabamentos/ }));
    await screen.findByRole("switch", { name: "Situação de Cadastrado" });
    fireEvent.click(screen.getByTitle("Expandir"));
    const variation = await screen.findByRole("switch", { name: "Situação da variação Dobra" });
    expect(variation).toBeChecked();
    fireEvent.click(variation);
    await waitFor(() => expect(api.deactivateAcabamentoVariacao).toHaveBeenCalledWith(1, 2));
  });
});
