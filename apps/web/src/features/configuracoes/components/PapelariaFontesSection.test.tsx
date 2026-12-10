import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  fetchPapelariaFontes: vi.fn(),
  uploadPapelariaFonte: vi.fn(),
  excluirPapelariaFonte: vi.fn(),
}));
vi.mock("@/api/adminSystem", () => api);

import { PapelariaFontesSection } from "./PapelariaFontesSection";

const fonte = { arquivo: "ArialMT.ttf", nome: "ArialMT", nome_exibido: "Arial Regular", tamanho_kb: 900 };

describe("PapelariaFontesSection", () => {
  it("lista, envia e remove fontes", async () => {
    api.fetchPapelariaFontes.mockResolvedValue({ fontes: [] });
    api.uploadPapelariaFonte.mockResolvedValue({ fontes: [fonte] });
    api.excluirPapelariaFonte.mockResolvedValue({ fontes: [] });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaFontesSection />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Nenhuma fonte enviada.")).toBeTruthy();
    const arquivo = new File(["x"], "arial.ttf");
    fireEvent.change(screen.getByTestId("pw-fonte-input"), { target: { files: [arquivo] } });
    expect(await screen.findByText("ArialMT")).toBeTruthy();
    expect(api.uploadPapelariaFonte).toHaveBeenCalledWith(arquivo);
    fireEvent.click(screen.getByRole("button", { name: "Remover fonte ArialMT" }));
    await waitFor(() => expect(api.excluirPapelariaFonte).toHaveBeenCalled());
    expect(api.excluirPapelariaFonte.mock.calls[0]![0]).toBe("ArialMT.ttf");
    expect(await screen.findByText("Nenhuma fonte enviada.")).toBeTruthy();
  });
});
