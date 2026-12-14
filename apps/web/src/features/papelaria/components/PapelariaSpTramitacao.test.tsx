import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const searchRow = {
  nr_os: 6100,
  ano: 2026,
  produto: "Timbrado",
  solicitante: "Fulano",
  tiragem: 1500,
  situacao: "Em execução",
  setor: "SEFOC",
  last_update: "2026-11-18",
  andamento_ponto: "918713",
};

const mocks = vi.hoisted(() => ({
  add: vi.fn(async () => ({})),
  history: vi.fn(async () => [{ CodStatus: "2", SituacaoLink: "Em execução" }]),
  size: { width: 595.2756, height: 841.8898 },
  situacao: "Em execução",
  pdf: vi.fn(),
}));

vi.mock("@/api/os", () => ({
  fetchOsHistory: mocks.history,
}));
vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: (selector: (state: unknown) => unknown) => selector({ user: { ponto: "918713" } }),
}));
vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: { workerSrc: "" },
  getDocument: (options: { url: string }) => {
    mocks.pdf(options.url);
    return {
    promise: Promise.resolve({ getPage: async () => ({ getViewport: () => mocks.size }) }),
    destroy: vi.fn(),
    };
  },
}));

vi.mock("@/api/hooks/useOsHistory", () => ({
  useOsHistoryMutations: () => ({ addMutation: { mutateAsync: mocks.add } }),
  useOsHistory: () => ({
    data: [
      {
        CodStatus: "1",
        SituacaoLink: "Recebido",
        SetorLink: "SEFOC",
        Data: "2026-11-01",
        Ponto: "111111",
        usuario_nome: "Ana",
        Observaçao: "Primeira observação",
      },
      {
        CodStatus: "2",
        SituacaoLink: mocks.situacao,
        SetorLink: "SEFOC",
        Data: "2026-11-18",
        Ponto: "918713",
        usuario_nome: "Paulo",
        Observaçao: "Aguardando prova",
      },
    ],
    isPending: false,
    isFetching: false,
    refetch: vi.fn(async () => ({})),
  }),
}));

vi.mock("@/features/os/components/OsAndamentoEditor", () => ({
  OsAndamentoEditor: ({
    historyRow,
    compact,
    ocultarDataPonto,
    presentation,
    extraActions,
  }: {
    historyRow: { Observaçao?: string | null } | null;
    compact?: boolean;
    ocultarDataPonto?: boolean;
    presentation?: string;
    extraActions?: React.ReactNode;
  }) => (
    <div
      data-testid="papelaria-sp-andamento-editor"
      data-compact={compact ? "true" : "false"}
      data-ocultar-data-ponto={ocultarDataPonto ? "true" : "false"}
      data-presentation={presentation ?? ""}
    >
      <span data-testid="papelaria-sp-obs-6100">
        {historyRow?.Observaçao?.trim() || "Sem observação."}
      </span>
      <button type="button" title="Excluir andamento selecionado">
        Excluir
      </button>
      {extraActions}
      <button type="button">Novo</button>
      <button type="button">Editar</button>
    </div>
  ),
}));

import { PapelariaSpTramitacao } from "./PapelariaSpTramitacao";

function renderTramitacao(row: typeof searchRow | null = searchRow, imposicaoPdfUrl?: string, imposicaoOffsetPdfUrl?: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <PapelariaSpTramitacao row={row} imposicaoPdfUrl={imposicaoPdfUrl} imposicaoOffsetPdfUrl={imposicaoOffsetPdfUrl} />
    </QueryClientProvider>,
  );
}

describe("PapelariaSpTramitacao layout fixo", () => {
  beforeEach(() => {
    mocks.situacao = "Em execução";
    mocks.add.mockClear();
    mocks.pdf.mockClear();
    mocks.history.mockReset();
    mocks.history.mockResolvedValue([{ CodStatus: "2", SituacaoLink: "Em execução" }]);
  });

  it("envia para Gravação quando aguardando juntada e há PDF Offset", async () => {
    mocks.situacao = "Aguard. Juntada";
    mocks.history.mockResolvedValue([{ CodStatus: "2", SituacaoLink: "Aguard. Juntada" }]);
    renderTramitacao(searchRow, "/digital.pdf", "/offset.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ Gravação" }));
    await waitFor(() => expect(mocks.add).toHaveBeenCalledWith(expect.objectContaining({
      situacao: "Saída p/", setor: "Gravação", obs: "A4", usuario: "918713",
    })));
    expect(mocks.pdf).toHaveBeenCalledWith("/offset.pdf");
  });

  it("mostra Gravação quando o PDF Offset aparece", () => {
    mocks.situacao = "Aguard. Juntada";
    const { rerender } = renderTramitacao(searchRow, "/digital.pdf");
    expect(screen.queryByRole("button", { name: "Enviar p/ Gravação" })).not.toBeInTheDocument();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    rerender(
      <QueryClientProvider client={client}>
        <PapelariaSpTramitacao row={searchRow} imposicaoPdfUrl="/digital.pdf" imposicaoOffsetPdfUrl="/offset.pdf" />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: "Enviar p/ Gravação" })).toBeInTheDocument();
  });

  it("não mostra Gravação se houver apenas PDF Digital", () => {
    mocks.situacao = "Aguard. Juntada";
    renderTramitacao(searchRow, "/digital.pdf");
    expect(screen.queryByRole("button", { name: "Enviar p/ Gravação" })).not.toBeInTheDocument();
  });

  it("não envia para Gravação se a situação tiver mudado", async () => {
    mocks.situacao = "Aguard. Juntada";
    renderTramitacao(searchRow, undefined, "/offset.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ Gravação" }));
    await waitFor(() => expect(mocks.history).toHaveBeenCalled());
    expect(mocks.add).not.toHaveBeenCalled();
  });
  it("envia para SIELT com o formato do PDF exibido", async () => {
    mocks.add.mockClear();
    renderTramitacao(searchRow, "/imposicao.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ SIELT" }));
    await waitFor(() => expect(mocks.add).toHaveBeenCalledWith(expect.objectContaining({
      situacao: "Saída p/", setor: "SIELT", obs: "A4", usuario: "918713",
    })));
  });

  it("registra dimensões personalizadas do PDF", async () => {
    mocks.add.mockClear();
    mocks.size = { width: 450 * 72 / 25.4, height: 328 * 72 / 25.4 };
    renderTramitacao(searchRow, "/imposicao.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ SIELT" }));
    await waitFor(() => expect(mocks.add).toHaveBeenCalledWith(expect.objectContaining({ obs: "450x328mm" })));
    mocks.size = { width: 595.2756, height: 841.8898 };
  });

  it("não registra saída se o andamento mudou", async () => {
    mocks.add.mockClear();
    mocks.history.mockResolvedValueOnce([{ CodStatus: "3", SituacaoLink: "Recebido" }]);
    renderTramitacao(searchRow, "/imposicao.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ SIELT" }));
    await waitFor(() => expect(mocks.history).toHaveBeenCalled());
    expect(mocks.add).not.toHaveBeenCalled();
  });

  it("oculta o botão quando não há PDF de imposição", () => {
    renderTramitacao();
    expect(screen.queryByRole("button", { name: "Enviar p/ SIELT" })).not.toBeInTheDocument();
  });
  it("mostra placeholder sem SP selecionada", () => {
    renderTramitacao(null);
    expect(screen.getByTestId("papelaria-sp-tramitacao-empty")).toHaveTextContent(
      "Selecione uma SP na lista para ver o histórico.",
    );
  });

  it("lista Situação, Setor e Data; editor sem Data e Ponto", () => {
    renderTramitacao();
    expect(screen.getByTestId("papelaria-sp-tramitacao-6100")).toBeInTheDocument();

    const headers = screen.getAllByRole("columnheader").map((el) => el.textContent);
    expect(headers).toEqual(["Situação", "Setor", "Data"]);

    const lastRow = screen.getByTestId("papelaria-sp-andamento-6100-2");
    expect(lastRow).toHaveTextContent("Em execução");
    expect(lastRow).toHaveTextContent("SEFOC");
    expect(lastRow).toHaveTextContent("18/11/2026");
    expect(lastRow).not.toHaveTextContent("918713");

    const editor = screen.getByTestId("papelaria-sp-andamento-editor");
    expect(editor).toHaveAttribute("data-compact", "true");
    expect(editor).toHaveAttribute("data-presentation", "panel");
    expect(editor).toHaveAttribute("data-ocultar-data-ponto", "true");
    expect(screen.getByTestId("papelaria-sp-obs-6100")).toHaveTextContent(
      "Aguardando prova",
    );
    expect(screen.getByRole("button", { name: "Novo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Excluir" })).toBeInTheDocument();
  });

  it("andamentos navegáveis por teclado: ↑/↓ movem o foco, Enter seleciona", () => {
    renderTramitacao();
    const primeira = screen.getByTestId("papelaria-sp-andamento-6100-1");
    const segunda = screen.getByTestId("papelaria-sp-andamento-6100-2");
    expect(primeira).toHaveAttribute("tabindex", "0");
    segunda.focus();
    fireEvent.keyDown(segunda, { key: "ArrowUp" });
    expect(primeira).toHaveFocus();
    fireEvent.keyDown(primeira, { key: "Enter" });
    expect(primeira).toHaveAttribute("aria-selected", "true");
  });

  it("SP em uso por outro: vê os andamentos, mas não lança nem envia", () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <PapelariaSpTramitacao row={searchRow} imposicaoPdfUrl="/imposicao.pdf" bloqueado />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("button", { name: "Enviar p/ SIELT" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Novo" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Editar" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Enviar p/ SIELT" }));
    expect(mocks.add).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("papelaria-sp-andamento-6100-1"));
    expect(screen.getByTestId("papelaria-sp-obs-6100")).toHaveTextContent("Primeira observação");
  });

  it("troca a observação ao selecionar outro andamento", () => {
    renderTramitacao();
    fireEvent.click(screen.getByTestId("papelaria-sp-andamento-6100-1"));
    expect(screen.getByTestId("papelaria-sp-obs-6100")).toHaveTextContent(
      "Primeira observação",
    );
  });
});
