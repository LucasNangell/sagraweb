import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { createApiError } from "@/lib/api";
import { homeTestIds } from "@/lib/testId";
import { OsAndamentoEditor } from "./OsAndamentoEditor";

const mocks = vi.hoisted(() => ({
  add: vi.fn(), update: vi.fn(), replicate: vi.fn(), acquire: vi.fn(async () => true),
  release: vi.fn(async () => undefined), check: vi.fn(), toast: vi.fn(), warnings: vi.fn(),
}));
vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSetoresLookup: () => ({ data: ["SEFOC", "SEGEP"] }),
  useSituacoesLookup: () => ({ data: ["Saída p/"] }),
}));
vi.mock("@/api/hooks/useOsHistory", () => ({ useOsHistoryMutations: () => ({
  addMutation: { mutateAsync: mocks.add }, updateMutation: { mutateAsync: mocks.update },
  replicateMutation: { mutateAsync: mocks.replicate }, deleteMutation: {}, deleteManyMutation: {},
}) }));
vi.mock("@/api/hooks/useSubOs", () => ({
  useSubOsList: () => ({ data: [] }), useOsComponentes: () => ({ data: [] }),
  useSubOsHistoryMutations: () => ({ addMutation: {}, deleteMutation: {}, deleteManyMutation: {} }),
}));
vi.mock("@/api/os", () => ({ checkOsVinculoReplicacao: (...args: unknown[]) => mocks.check(...args) }));
vi.mock("../hooks/useOsEditLock", () => ({ useOsEditLock: () => ({ held: true, acquire: mocks.acquire, release: mocks.release }) }));
vi.mock("@/features/auth/authStore", () => ({ useAuthStore: (sel: (state: unknown) => unknown) => sel({ user: { ponto: "6214", nome: "Teste" } }) }));
vi.mock("@/components/ui/toastStore", () => ({ toast: { error: mocks.toast, warning: mocks.toast } }));
vi.mock("./OsMaquinaObrigatoriaModal", () => ({ OsMaquinaObrigatoriaModal: (props: { warning: unknown }) => {
  mocks.warnings(props.warning);
  return <div role="alertdialog">Defina a máquina</div>;
} }));
vi.mock("./OsEntregaModal", () => ({ OsEntregaModal: () => null }));
vi.mock("@/features/gravacao-externa/components/GravacaoPendenteLaunchModal", () => ({ GravacaoPendenteLaunchModal: () => null }));

describe("bloqueio de máquina no lançamento do andamento", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.check.mockResolvedValue({ requires_confirmation: false });
  });

  it("substitui o toast de erro pelo modal com a OS bloqueada", async () => {
    mocks.add.mockRejectedValueOnce(createApiError("Defina a máquina", 400, {
      code: "MAQUINA_OBRIGATORIA", nr_os: 42, ano: 2026,
    }));
    render(<QueryClientProvider client={new QueryClient()}>
      <OsAndamentoEditor selected={{ nr_os: 42, ano: 2026 }} historyRow={null} />
    </QueryClientProvider>);
    fireEvent.click(screen.getByTestId(homeTestIds.osHistoryNovo));
    await waitFor(() => expect(screen.getByTestId(homeTestIds.osHistorySalvar)).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("Andamento"), { target: { value: "Saída p/" } });
    fireEvent.change(screen.getByLabelText("Setor"), { target: { value: "SEFOC" } });
    fireEvent.click(screen.getByTestId(homeTestIds.osHistorySalvar));
    await screen.findByRole("alertdialog");
    expect(mocks.warnings).toHaveBeenCalledWith(expect.objectContaining({ row: expect.objectContaining({ nr_os: 42, ano: 2026 }), usuario: "6214" }));
    expect(mocks.toast).not.toHaveBeenCalled();
    expect(screen.getByTestId(homeTestIds.osHistorySalvar)).toBeInTheDocument();
  });
});
