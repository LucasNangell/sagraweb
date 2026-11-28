import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DashboardOsItem } from "@/features/dashboard-setor/types";

import { TabletOsModal } from "./TabletOsModal";

const addOsHistory = vi.fn();
const addTerminalAndamento = vi.fn();
const verifyTerminalPonto = vi.fn();
const verifyTerminalFace = vi.fn();
const lookupTabletPonto = vi.fn();
const registerTabletPonto = vi.fn();

vi.mock("@/api/os", () => ({
  addOsHistory: (...args: unknown[]) => addOsHistory(...args),
}));
vi.mock("@/api/painelTerminal", () => ({
  addTerminalAndamento: (...args: unknown[]) => addTerminalAndamento(...args),
  verifyTerminalPonto: (...args: unknown[]) => verifyTerminalPonto(...args),
  verifyTerminalFace: (...args: unknown[]) => verifyTerminalFace(...args),
}));
vi.mock("../api", () => ({
  verifyTabletFace: vi.fn(),
  verifyTabletPonto: vi.fn(),
  lookupTabletPonto: (...args: unknown[]) => lookupTabletPonto(...args),
  registerTabletPonto: (...args: unknown[]) => registerTabletPonto(...args),
}));
vi.mock("@/api/pcp", () => ({
  fetchAndamentos: async () => ["Recebido", "Em Execução", "Entregue"],
}));
vi.mock("@/api/auxLookups", () => ({
  fetchSetores: async () => ["SEFOC", "SEIMP"],
}));
vi.mock("@/features/auth/api", () => ({
  fetchUserNameByPonto: async () => ({ nome: "" }),
}));
vi.mock("./TabletOsSummary", () => ({
  TabletOsSummary: () => <div>resumo</div>,
}));

const item = {
  nr_os: 10,
  ano: 2026,
  uniqueKey: "10-2026",
  pcp_ordem: null,
  displaySituacao: "Em Execução",
  situacao: "Em Execução",
  priorityType: null,
  isNew: false,
} as DashboardOsItem;

afterEach(cleanup);

describe("TabletOsModal no terminal sem login", () => {
  beforeEach(() => {
    addOsHistory.mockReset();
    addTerminalAndamento.mockReset().mockResolvedValue({ new_id: "1" });
    verifyTerminalPonto.mockReset().mockResolvedValue({
      ponto: 123,
      nome: "Operador Teste",
      face_token: "tok.sig",
    });
    verifyTerminalFace.mockReset();
    lookupTabletPonto.mockReset();
    registerTabletPonto.mockReset();
  });

  it("modo ponto: digita o ponto, confirma e lança pela rota do terminal", async () => {
    const onSaved = vi.fn();
    const onClose = vi.fn();
    render(
      <TabletOsModal
        item={item}
        panelSector="SEFOC"
        terminalIdentity="ponto"
        onClose={onClose}
        onAndamentoSaved={onSaved}
      />,
    );
    expect(await screen.findByText("Informe seu ponto ao confirmar")).toBeInTheDocument();
    expect(verifyTerminalFace).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Recebido" }));
    fireEvent.click(screen.getByRole("button", { name: /Confirmar andamento/ }));

    expect(await screen.findByText("Digite seu ponto para lançar o andamento.")).toBeInTheDocument();
    // Sem câmera nem cadastro de nome no terminal.
    expect(screen.queryByPlaceholderText("Nome do operador")).not.toBeInTheDocument();
    for (const digit of ["1", "2", "3"]) {
      fireEvent.click(screen.getByRole("button", { name: digit }));
    }
    fireEvent.click(screen.getByRole("button", { name: "OK" }));

    await waitFor(() => expect(verifyTerminalPonto).toHaveBeenCalledWith(123, 2026, 10));
    expect(lookupTabletPonto).not.toHaveBeenCalled();
    fireEvent.click(await screen.findByRole("button", { name: /Confirmar e salvar/ }));

    await waitFor(() => expect(addTerminalAndamento).toHaveBeenCalledTimes(1));
    const [ano, id, payload] = addTerminalAndamento.mock.calls[0] ?? [];
    expect([ano, id]).toEqual([2026, 10]);
    expect(payload).toMatchObject({ situacao: "Recebido", setor: "SEFOC", face_token: "tok.sig" });
    expect(addOsHistory).not.toHaveBeenCalled();
    expect(registerTabletPonto).not.toHaveBeenCalled();
    expect(onSaved).toHaveBeenCalled();
    // Volta direto para o painel, sem a tela "Andamento … lançado por …".
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(screen.queryByText(/lançado por/)).not.toBeInTheDocument();
  });

  it("ponto não reconhecido mostra o erro e não lança", async () => {
    verifyTerminalPonto.mockRejectedValue(new Error("Ponto não encontrado."));
    render(
      <TabletOsModal
        item={item}
        panelSector="SEFOC"
        terminalIdentity="ponto"
        onClose={() => {}}
        onAndamentoSaved={() => {}}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "Recebido" }));
    fireEvent.click(screen.getByRole("button", { name: /Confirmar andamento/ }));
    fireEvent.click(await screen.findByRole("button", { name: "9" }));
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect((await screen.findAllByText("Ponto não encontrado.")).length).toBeGreaterThan(0);
    expect(addTerminalAndamento).not.toHaveBeenCalled();
  });
});
