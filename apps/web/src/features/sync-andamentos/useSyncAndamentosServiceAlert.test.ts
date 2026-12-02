import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { act, renderHook } from "@testing-library/react";

import {
  SYNC_ANDAMENTOS_STATUS_POLL_MS,
  useSyncAndamentosServiceAlert,
} from "./useSyncAndamentosServiceAlert";

const fetchMock = vi.fn();
const THREE_MINUTES_MS = 180_000;

async function advance(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

vi.mock("./api", () => ({
  fetchSyncAndamentosServiceStatus: () => fetchMock(),
}));

describe("useSyncAndamentosServiceAlert", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "performance"] });
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("liga alerta quando a API retorna alert:true", async () => {
    fetchMock.mockResolvedValue({
      service_name: "SAGRA-SyncAndamentos",
      exists: true,
      status: "Stopped",
      query_ok: true,
      healthy: false,
      alert: true,
    });

    const { result } = renderHook(() => useSyncAndamentosServiceAlert());

    await advance();
    expect(result.current).toBe(true);
  });

  it("aguarda mais de três minutos de alertas consecutivos e limpa ao normalizar", async () => {
    fetchMock.mockResolvedValue({ alert: true });
    const { result } = renderHook(() =>
      useSyncAndamentosServiceAlert(true, THREE_MINUTES_MS),
    );

    await advance();
    expect(result.current).toBe(false);

    await advance(THREE_MINUTES_MS);
    expect(result.current).toBe(false);

    await advance(SYNC_ANDAMENTOS_STATUS_POLL_MS);
    expect(result.current).toBe(true);

    fetchMock.mockResolvedValue({ alert: false });
    await advance(SYNC_ANDAMENTOS_STATUS_POLL_MS);
    expect(result.current).toBe(false);
  });

  it("reinicia a contagem quando a sincronização normaliza entre falhas", async () => {
    fetchMock.mockResolvedValue({ alert: true });
    const { result } = renderHook(() =>
      useSyncAndamentosServiceAlert(true, THREE_MINUTES_MS),
    );

    await advance(THREE_MINUTES_MS - SYNC_ANDAMENTOS_STATUS_POLL_MS);
    fetchMock.mockResolvedValueOnce({ alert: false });
    await advance(SYNC_ANDAMENTOS_STATUS_POLL_MS);

    await advance(THREE_MINUTES_MS + SYNC_ANDAMENTOS_STATUS_POLL_MS);
    expect(result.current).toBe(false);

    await advance(SYNC_ANDAMENTOS_STATUS_POLL_MS);
    expect(result.current).toBe(true);
  });

  it("reinicia a contagem quando uma consulta fica sem resposta", async () => {
    fetchMock.mockResolvedValue({ alert: true });
    const { result } = renderHook(() =>
      useSyncAndamentosServiceAlert(true, THREE_MINUTES_MS),
    );

    await advance(THREE_MINUTES_MS - SYNC_ANDAMENTOS_STATUS_POLL_MS);
    fetchMock.mockRejectedValueOnce(new Error("network"));
    await advance(2 * SYNC_ANDAMENTOS_STATUS_POLL_MS);

    expect(result.current).toBe(false);
  });

  it("não liga alerta quando a API falha", async () => {
    fetchMock.mockRejectedValue(new Error("network"));

    const { result } = renderHook(() => useSyncAndamentosServiceAlert());

    await advance();
    expect(fetchMock).toHaveBeenCalled();
    expect(result.current).toBe(false);
  });

  it("desliga quando enabled=false", async () => {
    fetchMock.mockResolvedValue({
      alert: true,
      healthy: false,
      exists: false,
      status: null,
      query_ok: true,
      service_name: "SAGRA-SyncAndamentos",
    });

    const { result } = renderHook(() => useSyncAndamentosServiceAlert(false));

    expect(result.current).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
