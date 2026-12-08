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
  reenviarSystemCatalogItemAccess: vi.fn(),
  setProdutoMaquinaObrigatoria: vi.fn(),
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
      { key: "produto", label: "Produtos", description: "Produtos" },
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

  it("salva a exigência de máquina de produtos cadastrados e em uso", async () => {
    const flags: Record<string, boolean> = { Cadastrado: true, Histórico: false };
    api.fetchSystemCatalogItems.mockImplementation(async () => ({
      items: [
        { id: 1, label: "Cadastrado", active: true, source: "catalog", in_use: false, maquina_obrigatoria: flags["Cadastrado"] },
        { id: null, label: "Histórico", active: true, source: "usage", in_use: true, maquina_obrigatoria: flags["Histórico"] },
      ],
    }));
    api.setProdutoMaquinaObrigatoria.mockImplementation(async (label: string, checked: boolean) => {
      flags[label] = checked;
      return { item: { id: 1 } };
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SistemaSettingsSection /></QueryClientProvider>);

    await screen.findByRole("switch", { name: "Situação de Cadastrado" });
    expect(screen.queryByRole("checkbox", { name: /Máquina Obrigatória/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Produtos/ }));
    const cadastrado = await screen.findByRole("checkbox", { name: "Máquina Obrigatória para Cadastrado" });
    expect(cadastrado).toBeChecked();
    fireEvent.click(cadastrado);
    await waitFor(() => expect(api.setProdutoMaquinaObrigatoria).toHaveBeenCalledWith("Cadastrado", false));
    await waitFor(() => expect(cadastrado).not.toBeChecked());

    fireEvent.click(screen.getByRole("checkbox", { name: "Máquina Obrigatória para Histórico" }));
    await waitFor(() => expect(api.setProdutoMaquinaObrigatoria).toHaveBeenCalledWith("Histórico", true));
    await waitFor(() => expect(screen.getByRole("checkbox", { name: "Máquina Obrigatória para Histórico" })).toBeChecked());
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

  it("com o Access ligado mostra o limite, o selo e só permite reenviar/desativar o que já foi ao Access", async () => {
    const categories = [
      { key: "setor", label: "Setores", description: "Setores", access: true, limite: 20, permite_incluir: true },
      { key: "categoria", label: "Categorias", description: "Categorias", access: true, limite: 10, permite_incluir: false },
    ];
    api.fetchSystemCatalogCategories.mockResolvedValue(categories);
    api.fetchSystemCatalogItems.mockImplementation(async (category: string) => ({
      category,
      meta: categories.find((item) => item.key === category),
      items: [
        { id: 1, label: "Expedição", active: true, source: "catalog", in_use: false, estado_access: "sincronizado" },
        { id: 2, label: "Arquivo", active: true, source: "catalog", in_use: false, estado_access: "falhou" },
        { id: 3, label: "Antigo", active: true, source: "catalog", in_use: false, estado_access: "legado" },
      ],
    }));
    api.reenviarSystemCatalogItemAccess.mockResolvedValue({});
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SistemaSettingsSection /></QueryClientProvider>);

    expect(await screen.findByText("No Access")).toBeInTheDocument();
    expect(screen.getByText("Não gravado no Access")).toBeInTheDocument();
    expect(screen.getByPlaceholderText(/Novo item em Setores/)).toHaveAttribute("maxLength", "20");
    expect(screen.getByText(/0\/20 caracteres/)).toBeInTheDocument();

    const excluir = screen.getAllByTitle(/Excluir|desative em vez de excluir/);
    expect(excluir[0]).toBeDisabled(); // sincronizado
    expect(excluir[1]).toBeDisabled(); // falhou
    expect(excluir[2]).not.toBeDisabled(); // legado

    fireEvent.click(screen.getByRole("button", { name: /Tentar de novo/ }));
    await waitFor(() => expect(api.reenviarSystemCatalogItemAccess).toHaveBeenCalledWith("setor", 2));

    fireEvent.click(screen.getByRole("button", { name: /Categorias/ }));
    expect(await screen.findByText(/não aceita inclusão pela web/)).toBeInTheDocument();
    expect(screen.queryByPlaceholderText(/Novo item em Categorias/)).not.toBeInTheDocument();
  });
});
