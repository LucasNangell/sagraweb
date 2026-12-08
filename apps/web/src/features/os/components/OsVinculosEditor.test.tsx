import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { OsVinculosEditor } from "./OsVinculosEditor";
import type { OsSearchRow } from "../types";

const fetchOsVinculos = vi.fn();
const fetchOsVinculoGrupoConfig = vi.fn();
const createOsVinculo = vi.fn();
const createOsVinculoNovaOs = vi.fn();
const canMock = vi.fn((key: string) => key !== "__none__");
const updateOsVinculoGrupoAndamentos = vi.fn();
const deleteOsVinculo = vi.fn();
const fetchProtocoloLookup = vi.fn();

vi.mock("@/api/os", () => ({
  fetchOsVinculos: (...args: unknown[]) => fetchOsVinculos(...args),
  fetchOsVinculoGrupoConfig: (...args: unknown[]) =>
    fetchOsVinculoGrupoConfig(...args),
  createOsVinculo: (...args: unknown[]) => createOsVinculo(...args),
  createOsVinculoNovaOs: (...args: unknown[]) => createOsVinculoNovaOs(...args),
  updateOsVinculoGrupoAndamentos: (...args: unknown[]) =>
    updateOsVinculoGrupoAndamentos(...args),
  deleteOsVinculo: (...args: unknown[]) => deleteOsVinculo(...args),
}));

vi.mock("@/api/email", () => ({
  fetchProtocoloLookup: (...args: unknown[]) => fetchProtocoloLookup(...args),
}));

vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSituacoesLookup: () => ({
    data: ["Recebido", "Saída p/", "Em Execução"],
  }),
  useSetoresLookup: () => ({
    data: ["SEFOC", "SEIMP", "SEGRA"],
  }),
}));

vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: (sel: (s: { user: { ponto: number } }) => unknown) =>
    sel({ user: { ponto: 1234 } }),
}));

vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({ can: (key: string) => canMock(key) }),
}));

const row: OsSearchRow = { nr_os: 100, ano: 2026 };

function renderEditor(onNovaOsCriada?: (row: OsSearchRow) => void, onConcluir?: () => void) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <OsVinculosEditor row={row} onNovaOsCriada={onNovaOsCriada} onConcluir={onConcluir} />
    </QueryClientProvider>,
  );
}

describe("OsVinculosEditor", () => {
  beforeEach(() => {
    fetchOsVinculos.mockReset();
    fetchOsVinculoGrupoConfig.mockReset();
    createOsVinculo.mockReset();
    createOsVinculoNovaOs.mockReset();
    canMock.mockImplementation(() => true);
    updateOsVinculoGrupoAndamentos.mockReset();
    deleteOsVinculo.mockReset();
    fetchProtocoloLookup.mockReset();
    fetchOsVinculos.mockResolvedValue([]);
    fetchOsVinculoGrupoConfig.mockResolvedValue({ membros: [] });
  });

  it("permite adicionar mais de um par andamento+setor", async () => {
    renderEditor();
    await waitFor(() => {
      expect(screen.getByTestId("os-vincular-andamento-0")).toBeInTheDocument();
      expect(screen.getByText("Nenhuma vinculação.")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("os-vincular-andamento-1")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("os-vincular-add-andamento"));
    expect(screen.getByTestId("os-vincular-andamento-1")).toBeInTheDocument();
    const andamentoSelects = screen.getAllByLabelText(/Andamento/);
    expect(andamentoSelects).toHaveLength(2);
    expect(andamentoSelects[0]).not.toBeDisabled();
    expect(andamentoSelects[1]).not.toBeDisabled();
  });

  it("não trava os pares depois que o grupo já existe", async () => {
    fetchOsVinculos.mockResolvedValue([{ numero: 200, ano: 2026 }]);
    fetchOsVinculoGrupoConfig.mockResolvedValue({
      grupo_id: 9,
      situacao: "Recebido",
      setor: "SEFOC",
      membros: [
        { numero: 100, ano: 2026 },
        { numero: 200, ano: 2026 },
      ],
      andamentos: [
        { situacao: "Recebido", setor: "SEFOC" },
        { situacao: "Saída p/", setor: "SEIMP" },
      ],
    });
    renderEditor();
    await waitFor(() => {
      expect(screen.getByTestId("os-vincular-andamento-1")).toBeInTheDocument();
    });
    const andamentoSelects = screen.getAllByLabelText(/Andamento/);
    expect(andamentoSelects).toHaveLength(2);
    for (const select of andamentoSelects) {
      expect(select).not.toBeDisabled();
    }
    expect(screen.getByTestId("os-vincular-save-andamentos")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("os-vincular-add-andamento"));
    expect(screen.getByTestId("os-vincular-andamento-2")).toBeInTheDocument();
  });

  it("cria nova OS vinculada com os pares do grupo", async () => {
    fetchOsVinculoGrupoConfig.mockResolvedValue({
      grupo_id: 9,
      membros: [],
      andamentos: [{ situacao: "Recebido", setor: "SEFOC" }],
    });
    createOsVinculoNovaOs.mockResolvedValue({ new_id: 101, new_year: 2026 });
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    renderEditor();
    await waitFor(() => {
      expect(screen.getAllByLabelText(/Andamento/)[0]).toHaveValue("Recebido");
    });
    fireEvent.click(screen.getByTestId("os-vincular-nova-os"));
    await waitFor(() => {
      expect(createOsVinculoNovaOs).toHaveBeenCalledWith(2026, 100, {
        usuario: "1234",
        andamentos: [{ situacao: "Recebido", setor: "SEFOC" }],
        criado_por: "1234",
      });
    });
    expect(createOsVinculo).not.toHaveBeenCalled();
    confirmSpy.mockRestore();
  });

  it("cria OS sem andamento e informa a OS criada", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const onNovaOsCriada = vi.fn();
    createOsVinculoNovaOs.mockResolvedValue({ new_id: 101, new_year: 2026 });
    renderEditor(onNovaOsCriada);
    await waitFor(() => {
      expect(screen.getByTestId("os-vincular-nova-os")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("os-vincular-nova-os"));
    await waitFor(() => expect(onNovaOsCriada).toHaveBeenCalledWith({ nr_os: 101, ano: 2026 }));
    expect(createOsVinculoNovaOs).toHaveBeenCalledWith(2026, 100, {
      usuario: "1234", andamentos: [], criado_por: "1234",
    });
    confirmSpy.mockRestore();
  });

  it("vincula OS existente sem andamento", async () => {
    fetchProtocoloLookup.mockResolvedValue({ NroProtocolo: 200 });
    createOsVinculo.mockResolvedValue({ status: "ok" });
    renderEditor();
    fireEvent.change(screen.getByLabelText("Número da OS para vincular"), { target: { value: "200" } });
    fireEvent.change(screen.getByLabelText("Ano da OS para vincular"), { target: { value: "2026" } });
    await waitFor(() => expect(screen.getByTestId("os-vincular-confirm")).toBeEnabled());
    fireEvent.click(screen.getByTestId("os-vincular-confirm"));
    await waitFor(() => expect(createOsVinculo).toHaveBeenCalledWith(2026, 100, 200, 2026, {
      situacao: undefined, setor: undefined, andamentos: [], criado_por: "1234",
    }));
  });

  it("conclui o vínculo pendente antes de fechar", async () => {
    const onConcluir = vi.fn();
    fetchProtocoloLookup.mockResolvedValue({ NroProtocolo: 200 });
    createOsVinculo.mockResolvedValue({ status: "ok" });
    renderEditor(undefined, onConcluir);
    fireEvent.change(screen.getByLabelText("Número da OS para vincular"), { target: { value: "200" } });
    fireEvent.change(screen.getByLabelText("Ano da OS para vincular"), { target: { value: "2026" } });
    await waitFor(() => expect(screen.getByTestId("os-vincular-confirm")).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Concluir" }));
    await waitFor(() => expect(onConcluir).toHaveBeenCalledOnce());
    expect(createOsVinculo).toHaveBeenCalledOnce();
  });

  it("mantém o modal aberto quando o vínculo pendente falha", async () => {
    const onConcluir = vi.fn();
    fetchProtocoloLookup.mockResolvedValue({ NroProtocolo: 200 });
    createOsVinculo.mockRejectedValue(new Error("falha"));
    renderEditor(undefined, onConcluir);
    fireEvent.change(screen.getByLabelText("Número da OS para vincular"), { target: { value: "200" } });
    fireEvent.change(screen.getByLabelText("Ano da OS para vincular"), { target: { value: "2026" } });
    await waitFor(() => expect(screen.getByTestId("os-vincular-confirm")).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "Concluir" }));
    await waitFor(() => expect(createOsVinculo).toHaveBeenCalledOnce());
    expect(onConcluir).not.toHaveBeenCalled();
  });

  it("permite remover a última regra do grupo", async () => {
    fetchOsVinculoGrupoConfig.mockResolvedValue({
      grupo_id: 9, membros: [], andamentos: [{ situacao: "Recebido", setor: "SEFOC" }],
    });
    updateOsVinculoGrupoAndamentos.mockResolvedValue({ grupo_id: 9, membros: [], andamentos: [] });
    renderEditor();
    await waitFor(() => expect(screen.getByLabelText("Andamento 1")).toHaveValue("Recebido"));
    fireEvent.change(screen.getByLabelText("Andamento 1"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Setor 1"), { target: { value: "" } });
    fireEvent.click(screen.getByTestId("os-vincular-save-andamentos"));
    await waitFor(() => expect(updateOsVinculoGrupoAndamentos).toHaveBeenCalledWith(2026, 100, []));
  });

  it("esconde o botão sem permissão de duplicar", async () => {
    canMock.mockImplementation((key) => key !== "ctx_duplicar_os");
    renderEditor();
    await waitFor(() => {
      expect(screen.getByText("Nenhuma vinculação.")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("os-vincular-nova-os")).not.toBeInTheDocument();
  });
});
