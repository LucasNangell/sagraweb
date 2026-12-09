import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useAuthStore } from "@/features/auth/authStore";
import { createDeniedPermissions } from "@/features/auth/permissions";
import { ConfiguracoesPage } from "./ConfiguracoesPage";

vi.mock("./PreAnaliseChecksSection", () => ({ PreAnaliseChecksSection: () => <div data-testid="PreAnaliseChecksSection" /> }));
vi.mock("./EmailTemplatesSection", () => ({ EmailTemplatesSection: () => <div data-testid="EmailTemplatesSection" /> }));
vi.mock("./GerenciaSettingsSection", () => ({ GerenciaSettingsSection: () => <div data-testid="GerenciaSettingsSection" /> }));
vi.mock("./CotasGrafSettingsSection", () => ({ CotasGrafSettingsSection: () => <div data-testid="CotasGrafSettingsSection" /> }));
vi.mock("./PapelariaProdutosAdminSection", () => ({ PapelariaProdutosAdminSection: () => <div data-testid="PapelariaProdutosAdminSection" /> }));
vi.mock("./PapelariaWorkerQueueSection", () => ({ PapelariaWorkerQueueSection: () => <div data-testid="PapelariaWorkerQueueSection" /> }));
vi.mock("./PapelariaVariaveisSection", () => ({ PapelariaVariaveisSection: () => <div data-testid="PapelariaVariaveisSection" /> }));
vi.mock("./PapelariaRedesSection", () => ({ PapelariaRedesSection: () => <div data-testid="PapelariaRedesSection" /> }));
vi.mock("./PapelariaPartidosSection", () => ({ PapelariaPartidosSection: () => <div data-testid="PapelariaPartidosSection" /> }));
vi.mock("./CredenciaisDepolModelosSection", () => ({ CredenciaisDepolModelosSection: () => <div data-testid="CredenciaisDepolModelosSection" /> }));
vi.mock("./BoxModelsSection", () => ({ BoxModelsSection: () => <div data-testid="BoxModelsSection" /> }));
vi.mock("./SistemaSettingsSection", () => ({ SistemaSettingsSection: () => <div data-testid="SistemaSettingsSection" /> }));
vi.mock("./CustosSettingsSection", () => ({ CustosSettingsSection: () => <div data-testid="CustosSettingsSection" /> }));
vi.mock("./OrcamentoSettingsSection", () => ({ OrcamentoSettingsSection: () => <div data-testid="OrcamentoSettingsSection" /> }));
vi.mock("./SetorPainelDefaultsSection", () => ({ SetorPainelDefaultsPanel: () => <div data-testid="SetorPainelDefaultsPanel" /> }));
vi.mock("./SincronizacaoSettingsSection", () => ({ SincronizacaoSettingsSection: () => <div data-testid="SincronizacaoSettingsSection" /> }));
vi.mock("./DesenvolvimentoSettingsSection", () => ({ DesenvolvimentoSettingsSection: () => <div data-testid="DesenvolvimentoSettingsSection" /> }));

beforeEach(() => useAuthStore.setState({ permissions: createDeniedPermissions() }));

function grant(...keys: string[]) {
  useAuthStore.setState({ permissions: { ...createDeniedPermissions(), ...Object.fromEntries(keys.map((key) => [key, true])) } });
}

describe("Configurações por aba", () => {
  it("não monta seções com as permissões antigas", () => {
    grant("sb_admin_ips", "sb_configuracoes");
    render(<ConfiguracoesPage />);
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
    expect(screen.queryByTestId("PreAnaliseChecksSection")).not.toBeInTheDocument();
  });

  it("seleciona a primeira aba permitida e não monta as demais", () => {
    grant("sb_admin_configuracoes", "cfg_gerencia", "cfg_variaveis");
    render(<ConfiguracoesPage />);
    expect(screen.getAllByRole("tab")).toHaveLength(2);
    expect(screen.getByRole("tab", { name: "Gerência" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByTestId("PapelariaVariaveisSection")).not.toBeInTheDocument();
    expect(screen.queryByTestId("PreAnaliseChecksSection")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Variáveis" }));
    expect(screen.getByTestId("PapelariaVariaveisSection")).toBeInTheDocument();
    expect(screen.getByTestId("GerenciaSettingsSection")).not.toBeVisible();
    const tab = screen.getByRole("tab", { name: "Variáveis" });
    expect(screen.getByRole("tabpanel").id).toBe(tab.getAttribute("aria-controls"));
  });

  it("abre na aba pedida por ?aba= quando permitida; senão, na primeira permitida", () => {
    grant("sb_admin_configuracoes", "cfg_gerencia", "cfg_custos");
    const { unmount } = render(<ConfiguracoesPage initialTab="custos" />);
    expect(screen.getByRole("tab", { name: "Custos" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId("CustosSettingsSection")).toBeInTheDocument();
    unmount();
    render(<ConfiguracoesPage initialTab="email" />);
    expect(screen.getByRole("tab", { name: "Gerência" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByTestId("EmailTemplatesSection")).not.toBeInTheDocument();
  });

  it("remove o conteúdo se a permissão for revogada durante a sessão", () => {
    grant("sb_admin_configuracoes", "cfg_gerencia");
    render(<ConfiguracoesPage />);
    expect(screen.getByTestId("GerenciaSettingsSection")).toBeInTheDocument();
    act(() => grant("sb_admin_configuracoes"));
    expect(screen.queryByTestId("GerenciaSettingsSection")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Nenhuma aba");
  });

  it("a permissão da aba também exige acesso à página", () => {
    grant("cfg_gerencia");
    render(<ConfiguracoesPage />);
    expect(screen.queryAllByRole("tab")).toHaveLength(0);
  });
});
