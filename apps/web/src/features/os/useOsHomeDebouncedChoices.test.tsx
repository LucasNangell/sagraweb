import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { defaultOsFilters } from "./osFiltersStore";
import { useOsHomeDebouncedChoices } from "./useOsHomeDebouncedChoices";

describe("useOsHomeDebouncedChoices", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("não mantém o loading ao limpar filtros com listas de mesmo conteúdo", () => {
    const initial = defaultOsFilters();
    const { result, rerender } = renderHook(
      ({ filters }) => useOsHomeDebouncedChoices(filters),
      { initialProps: { filters: initial } },
    );
    act(() => vi.advanceTimersByTime(200));
    rerender({ filters: defaultOsFilters() });
    act(() => vi.advanceTimersByTime(1000));
    expect(result.current.isChoiceFilterPending).toBe(false);
  });

  it("aguarda alterações reais do filtro antes de remover o loading", () => {
    const initial = defaultOsFilters();
    const { result, rerender } = renderHook(
      ({ filters }) => useOsHomeDebouncedChoices(filters),
      { initialProps: { filters: initial } },
    );
    rerender({ filters: { ...initial, categorias: ["Nova"] } });
    expect(result.current.isChoiceFilterPending).toBe(true);
    act(() => vi.advanceTimersByTime(200));
    expect(result.current.isChoiceFilterPending).toBe(false);
  });

  it("ignora mudanças locais de situação, mas aguarda quando não há ano", () => {
    const initial = defaultOsFilters();
    const { result, rerender } = renderHook(
      ({ filters }) => useOsHomeDebouncedChoices(filters),
      { initialProps: { filters: initial } },
    );
    rerender({ filters: { ...initial, situacao: ["Aberta"] } });
    expect(result.current.isChoiceFilterPending).toBe(false);
    const noYear = { ...initial, anos: [], situacao: ["Aberta"] };
    rerender({ filters: noYear });
    act(() => vi.advanceTimersByTime(200));
    rerender({ filters: { ...noYear, situacao: ["Fechada"] } });
    expect(result.current.isChoiceFilterPending).toBe(true);
    act(() => vi.advanceTimersByTime(200));
    expect(result.current.isChoiceFilterPending).toBe(false);
  });
});
