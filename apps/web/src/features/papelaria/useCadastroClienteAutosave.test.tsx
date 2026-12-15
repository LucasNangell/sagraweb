import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { queryKeys } from "@/api/query-keys";

import { applyCamaraCorelEnrichment } from "./deputadoCorelPrefill";
import { useCadastroClienteAutosave } from "./useCadastroClienteAutosave";

const save = vi.fn();
vi.mock("@/api/papelaria", () => ({
  savePapelariaCadastroCliente: (...args: unknown[]) => save(...args),
}));

function setup(ativo = true) {
  const queryClient = new QueryClient();
  queryClient.setQueryData(queryKeys.papelaria.contexto(2026, 6000), { prefill: { email: "dep@camara.leg.br" } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const hook = renderHook(() => useCadastroClienteAutosave(2026, 6000, ativo), { wrapper });
  return { queryClient, ...hook };
}

describe("useCadastroClienteAutosave", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    save.mockReset();
    save.mockResolvedValue({ cadastro_cliente: { email: "ana@gmail.com" } });
  });
  afterEach(() => vi.useRealTimers());

  it("digitação vira uma só gravação, com o último valor", async () => {
    const { result, queryClient } = setup();
    act(() => {
      result.current("email", "ana@");
      result.current("email", "ana@gmail.com");
      result.current("__exclusoes", "x");
    });
    expect(save).not.toHaveBeenCalled();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(800);
    });
    expect(save).toHaveBeenCalledTimes(1);
    expect(save).toHaveBeenCalledWith(2026, 6000, { email: "ana@gmail.com" });
    expect(queryClient.getQueryData(queryKeys.papelaria.contexto(2026, 6000))).toEqual({
      prefill: { email: "ana@gmail.com" },
      cadastro_cliente: { email: "ana@gmail.com" },
    });
  });

  it("SP bloqueada ou prova travada não grava", async () => {
    const { result } = setup(false);
    act(() => result.current("email", "ana@gmail.com"));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(save).not.toHaveBeenCalled();
  });

  it("sair da SP grava o que estava esperando", () => {
    const { result, unmount } = setup();
    act(() => result.current("gabinete", "210"));
    unmount();
    expect(save).toHaveBeenCalledWith(2026, 6000, { gabinete: "210" });
  });
});

describe("cadastro do cliente x Câmara", () => {
  it("correção do cadastro não é sobrescrita pelo enriquecimento", () => {
    const out = applyCamaraCorelEnrichment(
      { email: "ana@gmail.com" },
      { email: "dep.ana@camara.leg.br", partido: "PT" },
      { email: "ana@gmail.com" },
    );
    expect(out).toEqual({ email: "ana@gmail.com", partido: "PT" });
  });
});
