import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it, vi } from "vitest";

import { createEmptyTechSpec } from "@/features/gerencia/techSpec";
import { stubOrcamentoResponse } from "../orcamentoTestFixtures";
import { useOrcamentoEditor } from "./useOrcamentoEditor";

const api = vi.hoisted(() => ({ fetchOrcamentoOs: vi.fn(), calcularOrcamento: vi.fn() }));
vi.mock("@/api/orcamento", () => ({
  ...api,
  gerarOrcamentoPdf: vi.fn(),
  downloadOrcamentoPdf: vi.fn(),
}));

it("atualiza o orçamento quando os detalhes do modal mudam e mantém edições ao retornar à aba", async () => {
  const original = stubOrcamentoResponse();
  api.fetchOrcamentoOs.mockReset().mockImplementation(async (_ano, _id, rascunho) => ({
    ...original,
    entrada: { ...original.entrada, os: { ...original.entrada.os, titulo: rascunho.dados.Titulo } },
  }));
  api.calcularOrcamento.mockReset().mockImplementation(async (entrada) => ({ ...original, entrada }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  const dados = {
    Titulo: "Original", TipoPublicacaoLink: "", FormatoLink: "", MaquinaLink: "",
    Tiragem: 100, Pags: 2, PapelLink: "", Cores: "", FrenteVerso: false, DescAcabamento: "",
  };
  const initial = { enabled: true, rascunho: { techspec: createEmptyTechSpec(), dados } };
  const { result, rerender } = renderHook(
    ({ enabled, rascunho }) => useOrcamentoEditor({ ano: 2026, id: 100, enabled, rascunho }),
    { wrapper, initialProps: initial },
  );
  await waitFor(() => expect(result.current.entrada?.os.titulo).toBe("Original"));
  act(() => result.current.setEntrada({ ...result.current.entrada!, tiragem: 500 }));
  rerender({ ...initial, enabled: false });
  rerender(initial);
  expect(result.current.entrada?.tiragem).toBe(500);
  expect(api.fetchOrcamentoOs).toHaveBeenCalledTimes(1);

  const atualizado = { ...initial, rascunho: { ...initial.rascunho, dados: { ...dados, Titulo: "Atualizado" } } };
  rerender(atualizado);
  await waitFor(() => expect(result.current.entrada?.os.titulo).toBe("Atualizado"));
  expect(api.fetchOrcamentoOs).toHaveBeenLastCalledWith(2026, 100, atualizado.rascunho);
});
