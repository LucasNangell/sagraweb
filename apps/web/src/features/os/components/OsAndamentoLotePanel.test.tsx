import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { homeTestIds } from "@/lib/testId";
import type { OsSearchRow } from "../types";
import { OsAndamentoLotePanel } from "./OsAndamentoLotePanel";

const addOsHistory = vi.fn();
const toastSuccess = vi.fn();
const toastWarning = vi.fn();
const toastError = vi.fn();

vi.mock("@/api/os", () => ({
  addOsHistory: (...args: unknown[]) => addOsHistory(...args),
}));
vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSituacoesLookup: () => ({ data: ["Saída p/", "Entregue"] }),
  useSetoresLookup: () => ({ data: ["SEFOC", "SEIMP"] }),
}));
vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: <T,>(selector: (s: { user: { ponto: string; nome: string } }) => T) =>
    selector({ user: { ponto: "6214", nome: "Fulano" } }),
}));
vi.mock("../osRealtimeSync", () => ({
  silentRefreshOsSearch: vi.fn().mockResolvedValue(undefined),
}));
vi.mock("@/components/ui/toastStore", () => ({
  toast: {
    success: (...a: unknown[]) => toastSuccess(...a),
    warning: (...a: unknown[]) => toastWarning(...a),
    error: (...a: unknown[]) => toastError(...a),
  },
}));

const rows = [1932, 1933, 1934].map((nr_os) => ({ ano: 2026, nr_os }) as OsSearchRow);

function renderPanel(onEditingChange = vi.fn()) {
  const qc = new QueryClient();
  render(
    <QueryClientProvider client={qc}>
      <OsAndamentoLotePanel rows={rows} onEditingChange={onEditingChange} />
    </QueryClientProvider>,
  );
  return onEditingChange;
}

describe("OsAndamentoLotePanel", () => {
  beforeEach(() => {
    addOsHistory.mockReset();
    toastSuccess.mockReset();
    toastWarning.mockReset();
    toastError.mockReset();
  });

  it("lista em branco, editar e excluir bloqueados", () => {
    renderPanel();
    expect(screen.getByText(/3 OS selecionadas/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Editar" })).toBeDisabled();
    expect(screen.getByTitle(/Excluir não está disponível/)).toBeDisabled();
    expect(screen.queryByRole("cell")).toBeNull();
  });

  it("lança o mesmo andamento em todas as OS", async () => {
    addOsHistory.mockResolvedValue({ new_id: "x" });
    const onEditing = renderPanel();
    fireEvent.click(screen.getByTestId(homeTestIds.osAndamentoLoteNovo));
    expect(onEditing).toHaveBeenLastCalledWith(true);
    fireEvent.change(screen.getByLabelText("Andamento"), { target: { value: "Saída p/" } });
    fireEvent.change(screen.getByLabelText("Setor"), { target: { value: "SEIMP" } });
    fireEvent.change(screen.getByLabelText("Observação"), { target: { value: "lote" } });
    await act(async () => {
      fireEvent.click(screen.getByTestId(homeTestIds.osAndamentoLoteSalvar));
    });
    await waitFor(() => expect(toastSuccess).toHaveBeenCalledWith("Andamento lançado em 3 OS."));
    expect(addOsHistory.mock.calls.map((c) => [c[0], c[1]])).toEqual([
      [2026, 1932],
      [2026, 1933],
      [2026, 1934],
    ]);
    expect(addOsHistory.mock.calls[0]![2]).toEqual({
      situacao: "Saída p/",
      setor: "SEIMP",
      obs: "lote",
      usuario: "6214",
      confirm_main_os_target: true,
    });
    expect(onEditing).toHaveBeenLastCalledWith(false);
  });

  it("não lança Entregue em lote", async () => {
    renderPanel();
    fireEvent.click(screen.getByTestId(homeTestIds.osAndamentoLoteNovo));
    fireEvent.change(screen.getByLabelText("Andamento"), { target: { value: "Entregue" } });
    fireEvent.change(screen.getByLabelText("Setor"), { target: { value: "SEFOC" } });
    await act(async () => {
      fireEvent.click(screen.getByTestId(homeTestIds.osAndamentoLoteSalvar));
    });
    expect(addOsHistory).not.toHaveBeenCalled();
    expect(toastWarning).toHaveBeenCalledWith(expect.stringMatching(/individualmente/));
  });

  it("menu de grupo inicia o lançamento", () => {
    renderPanel();
    act(() => {
      window.dispatchEvent(new CustomEvent("sagra:os-andamento-lote"));
    });
    expect(screen.getByTestId(homeTestIds.osAndamentoLoteSalvar)).toHaveTextContent(
      "Salvar em 3 OS",
    );
  });
});
