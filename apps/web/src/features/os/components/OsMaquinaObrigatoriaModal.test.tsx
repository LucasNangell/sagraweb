import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { OsMaquinaObrigatoriaModal } from "./OsMaquinaObrigatoriaModal";

const mocks = vi.hoisted(() => ({
  add: vi.fn(), addSub: vi.fn(), acquire: vi.fn(), release: vi.fn(), canEdit: true,
  success: vi.fn(), refresh: vi.fn(), gerencia: vi.fn(),
}));
vi.mock("@/api/os", () => ({ addOsHistory: mocks.add, addSubOsHistory: mocks.addSub }));
vi.mock("../hooks/useOsEditLock", () => ({ useOsEditLock: () => ({ acquire: mocks.acquire, release: mocks.release }) }));
vi.mock("@/features/auth/useAccessControl", () => ({ useAccessControl: () => ({ can: () => mocks.canEdit }) }));
vi.mock("@/components/ui/toastStore", () => ({ toast: { success: mocks.success } }));
vi.mock("../osRealtimeSync", () => ({ refreshAllSubOsQueries: mocks.refresh, silentRefreshOsSearch: mocks.refresh }));
vi.mock("./OsGerenciaDetailModal", () => ({ OsGerenciaDetailModal: (props: unknown) => { mocks.gerencia(props); return <div data-testid="os-gerencia-root" />; } }));

function show(subOsId?: number) {
  const onClose = vi.fn();
  const onRedirected = vi.fn();
  const beforeAction = vi.fn(async () => undefined);
  render(<QueryClientProvider client={new QueryClient()}>
    <OsMaquinaObrigatoriaModal warning={{ row: { nr_os: 42, ano: 2026 }, message: "Máquina não definida.", usuario: "6214", subOsId }}
      onClose={onClose} onRedirected={onRedirected} beforeAction={beforeAction} />
  </QueryClientProvider>);
  return { onClose, onRedirected, beforeAction };
}

describe("OsMaquinaObrigatoriaModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.canEdit = true;
    mocks.acquire.mockResolvedValue(true);
    mocks.release.mockResolvedValue(undefined);
    mocks.add.mockResolvedValue({ new_id: "42-02" });
    mocks.addSub.mockResolvedValue({ sub_history_id: 1 });
    mocks.refresh.mockResolvedValue(undefined);
  });

  it("mostra aviso central, prende o foco e abre detalhes técnicos em edição", async () => {
    const { beforeAction } = show();
    expect(screen.getByRole("alertdialog")).toHaveTextContent("OS 42/2026");
    const definir = screen.getByRole("button", { name: "Definir máquina" });
    expect(definir).toHaveFocus();
    fireEvent.keyDown(definir, { key: "Tab", shiftKey: true });
    expect(screen.getByRole("button", { name: "Voltar" })).toHaveFocus();
    fireEvent.click(definir);
    await screen.findByTestId("os-gerencia-root");
    expect(beforeAction).toHaveBeenCalledOnce();
    expect(mocks.gerencia).toHaveBeenCalledWith(expect.objectContaining({ initialSection: "tecnicos", startEditing: true, highlightMaquinas: true, row: { nr_os: 42, ano: 2026 } }));
    expect(mocks.add).not.toHaveBeenCalled();
  });

  it("lança uma única saída ao SEGEP com a observação exata", async () => {
    const { onClose, onRedirected, beforeAction } = show();
    const button = screen.getByRole("button", { name: "Saída p/ SEGEP" });
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
    expect(beforeAction).toHaveBeenCalledOnce();
    expect(mocks.add).toHaveBeenCalledExactlyOnceWith(2026, 42, {
      situacao: "Saída p/", setor: "SEGEP", obs: "Definir máquina que irá rodar o trabalho", usuario: "6214", confirm_main_os_target: true,
    });
    expect(onRedirected).toHaveBeenCalledOnce();
    expect(mocks.release).toHaveBeenCalledOnce();
  });

  it("mantém o componente selecionado ao encaminhar uma Sub OS", async () => {
    show(7);
    fireEvent.click(screen.getByRole("button", { name: "Saída p/ SEGEP" }));
    await waitFor(() => expect(mocks.addSub).toHaveBeenCalledWith(2026, 42, 7, expect.objectContaining({ setor: "SEGEP" })));
    expect(mocks.add).not.toHaveBeenCalled();
  });

  it("mantém o modal e mostra o erro quando a saída falha", async () => {
    mocks.add.mockRejectedValueOnce(new Error("Sem permissão para lançar"));
    const { onClose } = show();
    fireEvent.click(screen.getByRole("button", { name: "Saída p/ SEGEP" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sem permissão para lançar");
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(mocks.success).not.toHaveBeenCalled();
  });

  it("respeita a permissão de edição da OS", () => {
    mocks.canEdit = false;
    show();
    expect(screen.getByRole("button", { name: "Definir máquina" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Saída p/ SEGEP" })).toBeEnabled();
  });
});
