import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/pdfOrientacao", () => ({
  usePdfOrientacao: () => ({ orientacao: null, pronta: true }),
}));

import type { PapelariaViewMode } from "../papelariaViewMode";
import type { PapelariaProvaStatus } from "../types";
import { PapelariaProofPanel } from "./PapelariaProofPanel";

Object.defineProperty(window, "matchMedia", {
  configurable: true,
  value: (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }),
});

function renderPainel(opts: {
  viewMode: PapelariaViewMode;
  provaStatus?: PapelariaProvaStatus | null;
  criarProva?: { onClick: () => void; disabled: boolean; pending: boolean } | null;
  arquivo?: string;
}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <PapelariaProofPanel
        activeJob={null}
        isJobGenerating={false}
        produto="Ct Visita"
        previa={null}
        selectedModelId={null}
        modelLoading={false}
        viewMode={opts.viewMode}
        onViewModeChange={() => {}}
        folderProofPdfUrl="/api/email/os/2026/5954/proof-file?filename=x.pdf"
        folderProofLabel={opts.arquivo ?? "05954-Ana-Prova2.pdf"}
        provaStatus={opts.provaStatus ?? null}
        criarProva={opts.criarProva ?? null}
      />
    </QueryClientProvider>,
  );
}

describe("PapelariaProofPanel — aprovação da prova", () => {
  it("prova aprovada pelo cliente: badge verde «Aprovada» ao lado da versão", () => {
    renderPainel({ viewMode: "prova", provaStatus: { phase: "approved", versao: 2 } });
    expect(screen.getByTestId("papelaria-prova-version-badge")).toHaveTextContent("Prova 2");
    const badge = screen.getByTestId("papelaria-prova-aprovacao-badge");
    expect(badge).toHaveTextContent("Aprovada");
    expect(badge).toHaveAttribute("data-aprovada", "true");
  });

  it("aprovação de uma versão anterior não vale para a prova nova", () => {
    renderPainel({ viewMode: "prova", provaStatus: { phase: "approved", versao: 1 } });
    expect(screen.getByTestId("papelaria-prova-aprovacao-badge")).toHaveTextContent("Pendente de aprovação");
  });

  it("sem aprovação: badge âmbar «Pendente de aprovação»", () => {
    renderPainel({ viewMode: "prova", provaStatus: { phase: "waiting_client", versao: 2 } });
    const badge = screen.getByTestId("papelaria-prova-aprovacao-badge");
    expect(badge).toHaveTextContent("Pendente de aprovação");
    expect(badge).toHaveAttribute("data-aprovada", "false");
  });
});

describe("PapelariaProofPanel — «Criar prova» flutuante", () => {
  it("aparece na prévia e dispara a criação", () => {
    const onClick = vi.fn();
    renderPainel({ viewMode: "previa", criarProva: { onClick, disabled: false, pending: false } });
    fireEvent.click(screen.getByTestId("papelaria-criar-prova-flutuante"));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("respeita o bloqueio e some fora da prévia", () => {
    const { unmount } = renderPainel({
      viewMode: "previa",
      criarProva: { onClick: vi.fn(), disabled: true, pending: false },
    });
    expect(screen.getByTestId("papelaria-criar-prova-flutuante")).toBeDisabled();
    unmount();
    renderPainel({ viewMode: "prova", criarProva: { onClick: vi.fn(), disabled: false, pending: false } });
    expect(screen.queryByTestId("papelaria-criar-prova-flutuante")).not.toBeInTheDocument();
  });
});

function renderComJob(job: Record<string, unknown>, extra: Record<string, unknown> = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <PapelariaProofPanel
        activeJob={job as never}
        isJobGenerating={false}
        produto="Ct Visita"
        previa={null}
        selectedModelId={null}
        modelLoading={false}
        viewMode="prova"
        onViewModeChange={() => {}}
        {...(extra as object)}
      />
    </QueryClientProvider>,
  );
}

describe("PapelariaProofPanel — textos da revisão e do erro", () => {
  it("revisão pendente: «Aprovar prova…» e «Descartar PDF», com a consequência escrita", () => {
    const onApproveProva = vi.fn();
    const onDiscardProva = vi.fn();
    renderComJob(
      { id: 42, status: "completed", prova_revisao: "pending", tem_arquivo_pdf: true, arquivo_pdf: "x.pdf" },
      { onApproveProva, onDiscardProva },
    );
    expect(screen.getByText(/cria a pendência de e-mail em SEFOC/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "OK" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /^Aprovar prova/ }));
    expect(onApproveProva).toHaveBeenCalledWith(42);
    fireEvent.click(screen.getByRole("button", { name: "Descartar PDF" }));
    expect(onDiscardProva).toHaveBeenCalledWith(42);
  });

  it("falha na geração: mensagem em pt-BR, tentar de novo e detalhe técnico recolhido", () => {
    const onClick = vi.fn();
    renderComJob(
      { id: 7, status: "failed", erro: "COM 0x800706BA: RPC server unavailable" },
      { criarProva: { onClick, disabled: false, pending: false } },
    );
    expect(screen.getByText(/A prova não foi gerada/)).toBeInTheDocument();
    expect(screen.getByTestId("papelaria-generation-error-detail").closest("details")).not.toHaveAttribute("open");
    fireEvent.click(screen.getByTestId("papelaria-generation-retry"));
    expect(onClick).toHaveBeenCalledTimes(1);
  });
});
