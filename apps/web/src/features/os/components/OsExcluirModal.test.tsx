import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { OsExclusaoPreview } from "@/api/os";

import { OsExcluirModal } from "./OsExcluirModal";

const fetchOsExclusaoPreview = vi.fn();
const excluirOs = vi.fn();
const toastSuccess = vi.fn();
const toastError = vi.fn();

vi.mock("@/api/os", () => ({
  fetchOsExclusaoPreview: (...args: unknown[]) => fetchOsExclusaoPreview(...args),
  excluirOs: (...args: unknown[]) => excluirOs(...args),
}));

vi.mock("@/components/ui/toastStore", () => ({
  toast: {
    success: (...args: unknown[]) => toastSuccess(...args),
    error: (...args: unknown[]) => toastError(...args),
  },
}));

function preview(over: Partial<OsExclusaoPreview> = {}): OsExclusaoPreview {
  return {
    nro: 1932,
    ano: 2026,
    faixa: "OS Atual",
    existe: true,
    titulo: "Intercâmbio Legislativo",
    solicitante: "Serviço de Publicidade",
    andamentos: [
      {
        cod_status: "019322026-01",
        situacao: "Entrada Inicial",
        setor: "SEORG",
        data: "2026-11-24T00:00:00",
        ponto: "6.214",
        observacao: "18h24",
      },
      {
        cod_status: "019322026-02",
        situacao: "Saída p/",
        setor: "SEFOC",
        data: "2026-11-24T00:00:00",
        ponto: "6.214",
        observacao: null,
      },
    ],
    ultima_mysql: { nro: 1932, ano: 2026 },
    ultima_mdb: { nro: 1932, ano: 2026 },
    mdb_status: "ok",
    mdb_erro: null,
    bloqueios: [],
    motivos: [],
    pode_excluir: true,
    confirmacao_esperada: "EXCLUIR 1932",
    ...over,
  };
}

function renderModal() {
  const onClose = vi.fn();
  const onDeleted = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <OsExcluirModal ano={2026} id={1932} onClose={onClose} onDeleted={onDeleted} />
    </QueryClientProvider>,
  );
  return { onClose, onDeleted };
}

describe("OsExcluirModal", () => {
  beforeEach(() => {
    fetchOsExclusaoPreview.mockReset();
    excluirOs.mockReset();
    toastSuccess.mockReset();
    toastError.mockReset();
  });

  it("lista os andamentos e só habilita com EXCLUIR <nro>", async () => {
    fetchOsExclusaoPreview.mockResolvedValue(preview());
    renderModal();
    expect(await screen.findByText("Entrada Inicial")).toBeInTheDocument();
    expect(screen.getByText("Saída p/")).toBeInTheDocument();
    expect(screen.getByText("Andamentos (2)")).toBeInTheDocument();
    const botao = screen.getByTestId("os-excluir-confirm");
    expect(botao).toBeDisabled();

    const input = screen.getByTestId("os-excluir-input");
    fireEvent.change(input, { target: { value: "EXCLUIR 1931" } });
    expect(botao).toBeDisabled();
    fireEvent.change(input, { target: { value: "  excluir   1932 " } });
    expect(botao).toBeEnabled();
  });

  it("exclui e avisa o modal pai", async () => {
    fetchOsExclusaoPreview.mockResolvedValue(preview());
    excluirOs.mockResolvedValue({ nro: 1932, ano: 2026, andamentos: 2, mdb: "excluido" });
    const { onDeleted } = renderModal();
    fireEvent.change(await screen.findByTestId("os-excluir-input"), {
      target: { value: "EXCLUIR 1932" },
    });
    fireEvent.click(screen.getByTestId("os-excluir-confirm"));
    await waitFor(() => expect(onDeleted).toHaveBeenCalled());
    expect(excluirOs).toHaveBeenCalledWith(2026, 1932, "EXCLUIR 1932");
    expect(toastSuccess).toHaveBeenCalledWith(
      "OS 1932/2026 excluída (2 andamento(s), também no MDB).",
    );
  });

  it("mostra os motivos e não oferece exclusão quando não é a última", async () => {
    fetchOsExclusaoPreview.mockResolvedValue(
      preview({
        pode_excluir: false,
        motivos: ["Só é permitido eliminar a última OS da faixa OS Atual (última: 1933/2026)."],
      }),
    );
    renderModal();
    expect(await screen.findByText("Esta OS não pode ser excluída")).toBeInTheDocument();
    expect(screen.getByText(/última: 1933\/2026/)).toBeInTheDocument();
    expect(screen.queryByTestId("os-excluir-input")).not.toBeInTheDocument();
    expect(screen.getByTestId("os-excluir-confirm")).toBeDisabled();
  });

  it("erro do servidor vira toast e o modal continua aberto", async () => {
    fetchOsExclusaoPreview.mockResolvedValue(preview());
    excluirOs.mockRejectedValue(
      new Error("Não foi possível excluir no MDB; nada foi excluído. Tente novamente."),
    );
    const { onDeleted } = renderModal();
    fireEvent.change(await screen.findByTestId("os-excluir-input"), {
      target: { value: "EXCLUIR 1932" },
    });
    fireEvent.click(screen.getByTestId("os-excluir-confirm"));
    await waitFor(() =>
      expect(toastError).toHaveBeenCalledWith(
        "Não foi possível excluir no MDB; nada foi excluído. Tente novamente.",
      ),
    );
    expect(onDeleted).not.toHaveBeenCalled();
    expect(screen.getByTestId("os-excluir-root")).toBeInTheDocument();
  });

  it("cancelar fecha sem excluir", async () => {
    fetchOsExclusaoPreview.mockResolvedValue(preview());
    const { onClose } = renderModal();
    await screen.findByText("Entrada Inicial");
    fireEvent.click(screen.getByTestId("os-excluir-cancel"));
    expect(onClose).toHaveBeenCalled();
    expect(excluirOs).not.toHaveBeenCalled();
  });
});
