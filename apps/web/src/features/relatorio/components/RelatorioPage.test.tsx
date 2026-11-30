import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { RelatorioPage } from "./RelatorioPage";

const fetchPreview = vi.hoisted(() => vi.fn());
vi.mock("@/api/reports", () => ({
  fetchReportPreview: fetchPreview,
  downloadReportXlsx: vi.fn(),
  generateCustomReportHtml: vi.fn(),
  generateCustomReportXlsx: vi.fn(),
  openReportHtml: vi.fn(),
}));
vi.mock("@/api/hooks/useRelatorioQueries", () => ({
  useReportPreviewCount: () => ({ isSuccess: true, data: 2, isFetching: false, refetch: vi.fn() }),
}));
vi.mock("@/api/hooks/useSavedFilters", () => ({ useSavedFilters: () => ({ data: [] }) }));
vi.mock("@/features/auth/authStore", () => ({ useAuthStore: (selector: (state: unknown) => unknown) => selector({ user: { ponto: 123 } }) }));
vi.mock("@/features/os/components/OsFiltersPanel", () => ({ OsFiltersPanel: () => <div>Filtros</div> }));

describe("visualização do relatório", () => {
  beforeEach(() => {
    fetchPreview.mockReset();
    fetchPreview.mockResolvedValue({
      rows: [{ "Número OS": 2244, Ano: 2025, "Data Entrada": "2025-02-03T10:00:00", Título: "Teste" }],
      has_next: true,
    });
  });

  it("abre a lista com os campos selecionados e atualiza ao alterar a seleção", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><RelatorioPage /></QueryClientProvider>);
    expect(screen.getByLabelText("Ordem")).toHaveValue("ASC");
    expect(fetchPreview).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Visualizar" }));
    const region = screen.getByRole("region", { name: "Visualização do relatório" });
    expect(await within(region).findByText("2244")).toBeInTheDocument();
    expect(fetchPreview.mock.calls[0]?.[0].sort_order).toBe("ASC");
    expect(screen.getByLabelText("Título")).toBeVisible();
    expect(screen.getByLabelText("Título").compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(region).getByText("03/02/2025")).toBeInTheDocument();
    expect(within(region).getByRole("columnheader", { name: "Título" })).toBeInTheDocument();
    expect(within(region).getByRole("button", { name: "Exportar Excel" })).toBeInTheDocument();
    expect(within(region).getByRole("button", { name: "Gerar PDF" })).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Título"));
    await waitFor(() => expect(fetchPreview).toHaveBeenCalledTimes(2));
    const payload = fetchPreview.mock.calls[1]?.[0];
    expect(payload.columns.some((column: { label: string }) => column.label === "Título")).toBe(false);
    await waitFor(() => expect(within(region).queryByRole("columnheader", { name: "Título" })).not.toBeInTheDocument());
    fireEvent.click(within(region).getByRole("button", { name: "Próxima" }));
    await waitFor(() => expect(fetchPreview.mock.calls.at(-1)?.[1]).toBe(2));
  });
});
