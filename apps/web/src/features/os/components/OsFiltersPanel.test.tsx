import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { defaultOsFilters, useOsFiltersStore } from "../osFiltersStore";
import { OsFiltersPanel } from "./OsFiltersPanel";

const categoriasLookup = vi.hoisted(() => ({
  data: [] as string[],
  isLoading: false,
}));

vi.mock("@/api/hooks/useOsFilterOptions", () => ({
  useOsFilterYears: () => ({ data: { data: [2026] }, isLoading: false }),
  useOsFilterProducts: () => ({ data: { data: [] }, isFetching: false }),
  useOsFilterRequesters: () => ({ data: { data: [] }, isFetching: false }),
  useOsFilterFormatos: () => ({
    data: { data: [{ value: "A4", label: "A4" }] },
    isFetching: false,
  }),
}));

vi.mock("@/api/hooks/useAuxLookups", () => ({
  useCategoriasLookup: () => categoriasLookup,
  useMaquinasLookup: () => ({ data: [], isLoading: false }),
  useSetoresLookup: () => ({ data: [], isLoading: false }),
  useSituacoesLookup: () => ({ data: [], isLoading: false }),
}));

function renderPanel(
  onPatchFilters = vi.fn(),
  onResetFilters = vi.fn(),
  extra: Partial<Parameters<typeof OsFiltersPanel>[0]> = {},
) {
  return render(
    <OsFiltersPanel
      onRefresh={vi.fn()}
      savedFilters={[]}
      savedFilterId=""
      onSavedFilterChange={vi.fn()}
      titleStatus="Filtros de Pesquisa"
      onPatchFilters={onPatchFilters}
      onResetFilters={onResetFilters}
      {...extra}
    />,
  );
}

describe("OsFiltersPanel layout responsivo", () => {
  beforeEach(() => {
    categoriasLookup.data = [];
    categoriasLookup.isLoading = false;
    useOsFiltersStore.setState({
      filters: defaultOsFilters(),
      globalSearch: "",
      filtersExpanded: true,
    });
  });

  it("usa estado independente e aceita vários números de OS", () => {
    const onPatch = vi.fn();
    const reportFilters = { ...defaultOsFilters(), nrOs: 111, nrOsList: [111, 222] };
    renderPanel(onPatch, vi.fn(), { filtersOverride: reportFilters });
    const input = screen.getByTestId("os-filters-nr-os");
    expect(input).toHaveValue("111, 222");
    fireEvent.change(input, { target: { value: "111, 222, 333" } });
    expect(onPatch).toHaveBeenCalledWith({ nrOs: 111, nrOsList: [111, 222, 333], page: 1 });
    expect(useOsFiltersStore.getState().filters.nrOs).toBeUndefined();
  });

  it("declara container de filtros e permite wrap dos grupos", () => {
    const { container } = renderPanel();
    const section = container.querySelector("section");
    expect(section?.className).toContain("@container/os-filters");
    expect(section?.className).toContain("z-30");
    expect(section?.className).toContain("overflow-visible");
    const grid = container.querySelector(".os-filter-group-grid");
    expect(grid?.className).toContain("grid");
    expect(grid?.parentElement?.className).toContain("@container/os-groups");
    const [osGroup, detailsGroup] = grid?.children ?? [];
    expect(osGroup?.className).toContain("overflow-visible");
    expect(osGroup).toContainElement(screen.getByTestId("os-filters-nr-os"));
    expect(detailsGroup).toContainElement(screen.getByTestId("os-filters-titulo"));
    expect(detailsGroup).toContainElement(screen.getByTestId("os-filters-produto"));
    expect(screen.getByTestId("os-filters-categoria")).toBeInTheDocument();
    expect(screen.getByText("Categoria:")).toBeInTheDocument();
  });
});

describe("OsFiltersPanel advanced filters", () => {
  beforeEach(() => {
    categoriasLookup.data = [];
    categoriasLookup.isLoading = false;
    useOsFiltersStore.setState({
      filters: defaultOsFilters(),
      globalSearch: "",
      filtersExpanded: true,
    });
  });

  it("abre e fecha a faixa com aria-expanded", () => {
    renderPanel();
    const toggle = screen.getByTestId("os-filters-advanced-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("os-filters-papel")).not.toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("os-filters-papel")).toBeInTheDocument();
    expect(screen.getByTestId("os-filters-formato")).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("os-filters-papel")).not.toBeInTheDocument();
  });

  it("abre automaticamente quando já há filtro avançado", () => {
    useOsFiltersStore.setState({
      filters: { ...defaultOsFilters(), papel: "couché" },
    });
    renderPanel();
    expect(screen.getByTestId("os-filters-advanced-toggle")).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByTestId("os-filters-papel")).toHaveValue("couché");
  });

  it("mostra Título e Produto mesmo com os filtros avançados recolhidos", () => {
    renderPanel();
    expect(screen.getByTestId("os-filters-titulo")).toBeInTheDocument();
    expect(screen.getByTestId("os-filters-produto")).toBeInTheDocument();
    expect(screen.queryByTestId("os-filters-maquina")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("os-filters-advanced-toggle"));
    expect(screen.getByTestId("os-filters-titulo")).toBeInTheDocument();
    expect(screen.getByTestId("os-filters-maquina")).toBeInTheDocument();
    expect(screen.getByTestId("os-filters-produto")).toBeInTheDocument();
    expect(screen.getByTestId("os-filters-prioridade")).toBeInTheDocument();
  });

  it("mantém os avançados recolhidos ao carregar Título e Produto preenchidos", () => {
    const onPatchFilters = vi.fn();
    useOsFiltersStore.setState({
      filters: { ...defaultOsFilters(), titulo: "convite", produtos: ["Cartão"] },
    });
    renderPanel(onPatchFilters);
    expect(screen.getByTestId("os-filters-advanced-toggle")).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    const title = screen.getByRole("textbox", { name: "Título" });
    expect(title).toHaveValue("convite");
    expect(screen.getByTestId("os-filters-produto")).toHaveTextContent("Cartão");
    fireEvent.change(title, { target: { value: "folheto" } });
    expect(onPatchFilters).toHaveBeenCalledWith({ titulo: "folheto", page: 1 });
  });

  it("mostra Título e Produto preenchidos nos filtros do Relatório", () => {
    const filtersOverride = {
      ...defaultOsFilters(),
      titulo: "convite",
      produtos: ["Cartão"],
    };
    renderPanel(vi.fn(), vi.fn(), {
      filtersOverride,
    });
    const toggle = screen.getByTestId("os-filters-advanced-toggle");
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByTestId("os-filters-titulo")).toHaveValue("convite");
    expect(screen.getByTestId("os-filters-produto")).toHaveTextContent("Cartão");
  });

  it("não dispara patch da busca ao digitar no dropdown de formato", () => {
    const onPatchFilters = vi.fn();
    renderPanel(onPatchFilters);
    fireEvent.click(screen.getByTestId("os-filters-advanced-toggle"));
    fireEvent.click(screen.getByTestId("os-filters-formato"));
    const search = screen.getByPlaceholderText("Digite para filtrar...");
    fireEvent.change(search, { target: { value: "A5" } });
    expect(onPatchFilters).not.toHaveBeenCalled();
  });
});

describe("OsFiltersPanel save current filters", () => {
  beforeEach(() => {
    categoriasLookup.data = [];
    categoriasLookup.isLoading = false;
    useOsFiltersStore.setState({
      filters: defaultOsFilters(),
      globalSearch: "",
      filtersExpanded: true,
    });
  });

  it("não mostra o botão de salvar sem callback", () => {
    renderPanel();
    expect(screen.queryByTestId("os-filters-save")).not.toBeInTheDocument();
  });

  it("mostra o botão e dispara o callback", () => {
    const onSaveCurrentFilters = vi.fn();
    renderPanel(vi.fn(), vi.fn(), { onSaveCurrentFilters });
    fireEvent.click(screen.getByTestId("os-filters-save"));
    expect(onSaveCurrentFilters).toHaveBeenCalledTimes(1);
  });
});

describe("OsFiltersPanel voltar ao padrão", () => {
  const savedFilters = [
    {
      id: 1,
      nome: "Meu padrão",
      situacoes: [],
      setores: [],
      is_default: true,
    },
    {
      id: 2,
      nome: "Outro",
      situacoes: ["Em Execução"],
      setores: [],
      is_default: false,
    },
  ];

  beforeEach(() => {
    categoriasLookup.data = [];
    categoriasLookup.isLoading = false;
    useOsFiltersStore.setState({
      filters: defaultOsFilters(),
      globalSearch: "",
      filtersExpanded: true,
    });
  });

  it("oculta o botão quando o filtro selecionado já é o padrão", () => {
    renderPanel(vi.fn(), vi.fn(), {
      savedFilters,
      savedFilterId: "1",
    });
    expect(
      screen.queryByTestId("os-filters-back-to-default"),
    ).not.toBeInTheDocument();
  });

  it("mostra o botão e aplica o filtro padrão quando outro está selecionado", () => {
    const onSavedFilterChange = vi.fn();
    renderPanel(vi.fn(), vi.fn(), {
      savedFilters,
      savedFilterId: "2",
      onSavedFilterChange,
    });
    fireEvent.click(screen.getByTestId("os-filters-back-to-default"));
    expect(onSavedFilterChange).toHaveBeenCalledWith("1");
  });

  it("mostra o botão quando nenhum filtro salvo está selecionado", () => {
    renderPanel(vi.fn(), vi.fn(), {
      savedFilters,
      savedFilterId: "",
    });
    expect(screen.getByTestId("os-filters-back-to-default")).toBeInTheDocument();
  });
});

describe("OsFiltersPanel categoria lookup", () => {
  beforeEach(() => {
    categoriasLookup.data = [];
    categoriasLookup.isLoading = false;
    useOsFiltersStore.setState({
      filters: defaultOsFilters(),
      globalSearch: "",
      filtersExpanded: true,
    });
  });

  it("desabilita Categoria só no primeiro carregamento sem opções", () => {
    categoriasLookup.isLoading = true;
    renderPanel();
    const trigger = screen.getByTestId("os-filters-categoria");
    expect(trigger).toBeDisabled();
    expect(trigger).toHaveTextContent("Carregando...");
  });

  it("mantém Categoria habilitada com opções em cache mesmo recarregando", () => {
    categoriasLookup.data = ["Deputado", "Orgao"];
    categoriasLookup.isLoading = true;
    renderPanel();
    const trigger = screen.getByTestId("os-filters-categoria");
    expect(trigger).not.toBeDisabled();
    expect(trigger).toHaveTextContent("Todos");
  });
});
