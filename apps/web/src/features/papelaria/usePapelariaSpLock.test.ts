import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { createApiError } from "@/lib/api";

import {
  PAPELARIA_SP_LOCK_INTERVAL_MS,
  papelariaBloqueioTexto,
  usePapelariaSpLock,
} from "./usePapelariaSpLock";

const acquireOsEditLock = vi.fn();
const releaseOsEditLockKeepalive = vi.fn();

vi.mock("@/api/os", () => ({
  acquireOsEditLock: (...args: unknown[]) => acquireOsEditLock(...args),
  releaseOsEditLockKeepalive: (...args: unknown[]) => releaseOsEditLockKeepalive(...args),
}));

const emUsoPorAna = () =>
  createApiError("O usuário Ana (ponto 111) está trabalhando nesta SP na Papelaria.", 409, {
    code: "os_edit_locked",
    holder_nome: "Ana",
    holder_ponto: 111,
    acquired_at: "2026-12-14T09:30:00",
  });

describe("usePapelariaSpLock", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    acquireOsEditLock.mockReset();
    releaseOsEditLockKeepalive.mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("adquire com origem papelaria e libera ao trocar de SP", async () => {
    acquireOsEditLock.mockResolvedValue({ held: true });
    const { result, rerender } = renderHook(({ nro }) => usePapelariaSpLock(2026, nro), {
      initialProps: { nro: 6000 },
    });
    await act(async () => {});
    expect(result.current).toBeNull();
    expect(acquireOsEditLock).toHaveBeenCalledWith(2026, 6000, expect.objectContaining({ origem: "papelaria" }));

    rerender({ nro: 6001 });
    expect(releaseOsEditLockKeepalive).toHaveBeenCalledWith(2026, 6000, expect.anything());
  });

  it("bloqueado mostra quem usa e libera sozinho quando a trava sai", async () => {
    acquireOsEditLock.mockRejectedValueOnce(emUsoPorAna());
    acquireOsEditLock.mockResolvedValue({ held: true });
    const { result } = renderHook(() => usePapelariaSpLock(2026, 6000));
    await act(async () => {});
    expect(result.current).toEqual({ nome: "Ana", desde: "2026-12-14T09:30:00" });

    await act(async () => {
      vi.advanceTimersByTime(PAPELARIA_SP_LOCK_INTERVAL_MS);
    });
    expect(result.current).toBeNull();
  });

  it("erro de rede não bloqueia a tela", async () => {
    acquireOsEditLock.mockRejectedValue(createApiError("sem rede", 0));
    const { result } = renderHook(() => usePapelariaSpLock(2026, 6000));
    await act(async () => {});
    expect(result.current).toBeNull();
  });

  it("sem SP não chama a API", () => {
    renderHook(() => usePapelariaSpLock(null, null));
    expect(acquireOsEditLock).not.toHaveBeenCalled();
  });
});

describe("papelariaBloqueioTexto", () => {
  it("formata nome e hora", () => {
    expect(papelariaBloqueioTexto({ nome: "Ana", desde: "2026-12-14T09:30:00" })).toBe(
      "Em uso por Ana desde 09:30",
    );
    expect(papelariaBloqueioTexto({ nome: "Ana", desde: null })).toBe("Em uso por Ana");
  });
});
