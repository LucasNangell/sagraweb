import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  fetchPapelariaPartidos: vi.fn(),
  savePapelariaPartidos: vi.fn(),
  uploadPapelariaPartidoLogo: vi.fn(),
  atualizarPapelariaPartidoLogo: vi.fn(),
  excluirPapelariaPartidoLogo: vi.fn(),
}));
vi.mock("@/api/adminSystem", () => api);

import { PapelariaPartidosSection, aliasesDoTexto, normalizarSigla } from "./PapelariaPartidosSection";

const partidos = [
  {
    chave: "UNIAO",
    sigla: "UNIÃO",
    nome: "União Brasil",
    aliases: ["UNIÃO BRASIL"],
    ativo: true,
    logos: [
      { id: "aaaa01", arquivo: "a.png", rotulo: "Atual", padrao: true, url: "/papelaria/partidos/UNIAO/logos/aaaa01.png" },
      { id: "aaaa02", arquivo: "b.png", rotulo: "Antiga", padrao: false, url: "/papelaria/partidos/UNIAO/logos/aaaa02.png" },
    ],
  },
];

function renderSection() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <PapelariaPartidosSection />
    </QueryClientProvider>,
  );
}

describe("PapelariaPartidosSection", () => {
  beforeEach(() => {
    Object.values(api).forEach((f) => f.mockReset());
    api.fetchPapelariaPartidos.mockResolvedValue({ partidos });
    api.savePapelariaPartidos.mockImplementation(async (lista: Array<Record<string, unknown>>) => ({
      partidos: lista.map((p) => ({ ...p, chave: p["chave"] || normalizarSigla(String(p["sigla"])), logos: [] })),
    }));
    api.uploadPapelariaPartidoLogo.mockResolvedValue({ partidos });
    api.atualizarPapelariaPartidoLogo.mockResolvedValue({ partidos });
    api.excluirPapelariaPartidoLogo.mockResolvedValue({ partidos });
  });

  it("normaliza sigla e lista de siglas alternativas", () => {
    expect(normalizarSigla("UNIÃO/DF")).toBe("UNIAO");
    expect(normalizarSigla("PCdoB")).toBe("PCDOB");
    expect(aliasesDoTexto("UNIÃO BRASIL; UB, UB")).toEqual(["UNIÃO BRASIL", "UB"]);
  });

  it("mostra as logos e marca uma nova como padrão", async () => {
    renderSection();
    fireEvent.click(await screen.findByRole("button", { name: "Usar Antiga como padrão" }));
    await vi.waitFor(() =>
      expect(api.atualizarPapelariaPartidoLogo).toHaveBeenCalledWith("UNIAO", "aaaa02", { padrao: true, rotulo: undefined }),
    );
    expect(screen.getByRole("button", { name: "Atual é a logo padrão" })).toBeDisabled();
  });

  it("novo partido: enviar a logo salva a lista antes", async () => {
    renderSection();
    await screen.findByLabelText("Sigla do partido UNIAO");
    fireEvent.click(screen.getByRole("button", { name: /Novo partido/ }));
    fireEvent.change(screen.getByLabelText("Sigla do partido novo"), { target: { value: "Missão" } });
    fireEvent.click(screen.getByRole("button", { name: "Adicionar logo de Missão" }));
    const file = new File(["x"], "missao.png", { type: "image/png" });
    fireEvent.change(screen.getByTestId("pw-partido-logo-input"), { target: { files: [file] } });
    await vi.waitFor(() => expect(api.uploadPapelariaPartidoLogo).toHaveBeenCalledWith("MISSAO", file));
    expect(api.savePapelariaPartidos).toHaveBeenCalledWith(
      expect.arrayContaining([expect.objectContaining({ chave: "MISSAO", sigla: "Missão" })]),
    );
  });

  it("não salva com sigla repetida", async () => {
    renderSection();
    await screen.findByLabelText("Sigla do partido UNIAO");
    fireEvent.click(screen.getByRole("button", { name: /Novo partido/ }));
    fireEvent.change(screen.getByLabelText("Sigla do partido novo"), { target: { value: "União" } });
    fireEvent.click(screen.getByRole("button", { name: /Salvar partidos/ }));
    expect(await screen.findByText(/mesma sigla/)).toBeInTheDocument();
    expect(api.savePapelariaPartidos).not.toHaveBeenCalled();
  });
});
