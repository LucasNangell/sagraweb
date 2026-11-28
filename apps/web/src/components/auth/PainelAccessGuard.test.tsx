import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAuthStore } from "@/features/auth/authStore";
import { usePainelTerminalState } from "@/features/painel-terminal/usePainelTerminalKey";

import { PainelAccessGuard } from "./PainelAccessGuard";

const fetchPainelScopePermissions = vi.fn();
const requestPainelTerminalChave = vi.fn();

vi.mock("@/features/auth/api", () => ({
  fetchPainelScopePermissions: () => fetchPainelScopePermissions(),
}));

vi.mock("@/api/painelTerminal", () => ({
  requestPainelTerminalChave: (clientId: string) =>
    requestPainelTerminalChave(clientId),
}));

function TerminalProbe() {
  const state = usePainelTerminalState();
  return <span data-testid="probe">{state ? state.status : "sem-contexto"}</span>;
}

describe("PainelAccessGuard", () => {
  beforeEach(() => {
    fetchPainelScopePermissions.mockReset();
    requestPainelTerminalChave.mockReset();
    localStorage.clear();
    window.history.replaceState(null, "", "/painel/setor-moderno");
    useAuthStore.setState({ isAuthenticated: false, isHydrating: false });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("sem terminalKey não consulta a chave (painéis atuais inalterados)", async () => {
    fetchPainelScopePermissions.mockResolvedValue({ sb_dashboard_setor: true });
    render(
      <PainelAccessGuard route="/painel/setor">
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    expect(await screen.findByTestId("probe")).toHaveTextContent("sem-contexto");
    expect(requestPainelTerminalChave).not.toHaveBeenCalled();
  });

  it("com terminalKey consulta a chave antes da permissão do IP", async () => {
    const order: string[] = [];
    requestPainelTerminalChave.mockImplementation(async () => {
      order.push("chave");
      return { status: "ativa", ipMigrado: { de: "10.0.0.1", para: "10.0.0.2" } };
    });
    fetchPainelScopePermissions.mockImplementation(async () => {
      order.push("ip");
      return { sb_dashboard_setor: true };
    });
    render(
      <PainelAccessGuard route="/painel/setor" terminalKey>
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    expect(await screen.findByTestId("probe")).toHaveTextContent("ativa");
    expect(order[0]).toBe("chave");
    expect(order).toContain("ip");
    expect(requestPainelTerminalChave.mock.calls[0]?.[0]).toMatch(/^[A-Za-z0-9._-]{8,64}$/);
  });

  it("falha na chave não bloqueia: segue só pela regra de IP", async () => {
    requestPainelTerminalChave.mockRejectedValue(new Error("rede"));
    fetchPainelScopePermissions.mockResolvedValue({ sb_dashboard_setor: true });
    render(
      <PainelAccessGuard route="/painel/setor" terminalKey>
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    expect(await screen.findByTestId("probe")).toHaveTextContent("erro");
  });

  it("IP sem cadastro com pedido pendente mostra o código e libera após aprovação", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    requestPainelTerminalChave.mockResolvedValue({ status: "pendente", codigo: "K7P-42Q" });
    fetchPainelScopePermissions.mockRejectedValue(new Error("403"));
    render(
      <PainelAccessGuard route="/painel/setor" terminalKey>
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    expect(await screen.findByText("K7P-42Q")).toBeInTheDocument();

    requestPainelTerminalChave.mockResolvedValue({ status: "ativa" });
    fetchPainelScopePermissions.mockResolvedValue({ sb_dashboard_setor: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(16_000);
    });
    await waitFor(() =>
      expect(screen.getByTestId("probe")).toHaveTextContent("ativa"),
    );
  });

  it("janela espelhada (?mirror=) não usa a chave", async () => {
    window.history.replaceState(null, "", "/painel/setor-moderno?mirror=outro-terminal-01");
    fetchPainelScopePermissions.mockResolvedValue({ sb_dashboard_setor: true });
    render(
      <PainelAccessGuard route="/painel/setor" terminalKey>
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    expect(await screen.findByTestId("probe")).toHaveTextContent("idle");
    expect(requestPainelTerminalChave).not.toHaveBeenCalled();
  });

  it("usuário logado não usa a chave", async () => {
    useAuthStore.setState({ isAuthenticated: true });
    render(
      <PainelAccessGuard route="/painel/setor" terminalKey>
        <TerminalProbe />
      </PainelAccessGuard>,
    );
    await waitFor(() => expect(requestPainelTerminalChave).not.toHaveBeenCalled());
    expect(fetchPainelScopePermissions).not.toHaveBeenCalled();
  });
});
