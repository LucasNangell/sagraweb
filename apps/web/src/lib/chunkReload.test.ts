import { describe, expect, it, vi } from "vitest";

import {
  CHUNK_RELOAD_MIN_INTERVAL_MS,
  CHUNK_RELOAD_STORAGE_KEY,
  installChunkReloadHandler,
} from "@/lib/chunkReload";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

function setup(start = 1_000_000) {
  const target = new EventTarget();
  const storage = memoryStorage();
  const reload = vi.fn();
  let clock = start;
  installChunkReloadHandler({
    target: target as unknown as Window,
    storage,
    reload,
    now: () => clock,
  });
  const fire = () => {
    const ev = new Event("vite:preloadError", { cancelable: true });
    target.dispatchEvent(ev);
    return ev;
  };
  return { storage, reload, fire, advance: (ms: number) => (clock += ms) };
}

describe("installChunkReloadHandler", () => {
  it("recarrega uma vez quando um chunk antigo falha", () => {
    const { reload, fire, storage } = setup();
    const ev = fire();
    expect(reload).toHaveBeenCalledTimes(1);
    expect(ev.defaultPrevented).toBe(true);
    expect(storage.getItem(CHUNK_RELOAD_STORAGE_KEY)).toBe("1000000");
  });

  it("não recarrega enquanto a versão nova é preparada em segundo plano", () => {
    const { reload, fire } = setup();
    window.__SAGRA_PREPARANDO__ = true;
    fire();
    delete window.__SAGRA_PREPARANDO__;
    expect(reload).not.toHaveBeenCalled();
  });

  it("não entra em laço de recarga", () => {
    const { reload, fire, advance } = setup();
    fire();
    advance(5_000);
    const ev = fire();
    expect(reload).toHaveBeenCalledTimes(1);
    expect(ev.defaultPrevented).toBe(false);
    advance(CHUNK_RELOAD_MIN_INTERVAL_MS);
    fire();
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
