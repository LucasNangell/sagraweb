import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/api/analiseLab", () => ({
  prepareAnaliseLabRender: vi.fn(),
  reportAnaliseLabRenderProgress: vi.fn(),
  commitAnaliseLabRender: vi.fn(),
  fallbackAnaliseLabRender: vi.fn(),
}));

vi.mock("@/lib/sagraLocalOpener", () => ({
  probeLocalAnaliseLab: vi.fn(),
  startLocalAnaliseLabRender: vi.fn(),
  fetchLocalAnaliseLabProgress: vi.fn(),
}));

import {
  commitAnaliseLabRender,
  fallbackAnaliseLabRender,
  prepareAnaliseLabRender,
} from "@/api/analiseLab";
import {
  probeLocalAnaliseLab,
  startLocalAnaliseLabRender,
} from "@/lib/sagraLocalOpener";

import { startAnaliseLabRender } from "./analiseLabLocalRender";

describe("startAnaliseLabRender", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("falls back to server when health lacks analise_lab", async () => {
    vi.mocked(prepareAnaliseLabRender).mockResolvedValue({
      ok: true,
      plan: {
        token: "t1",
        kind: "pdf-raster",
        cacheDir: "C:/tmp/AnaliseLab",
        pages: [{ number: 1 }],
      },
      session: null,
    });
    vi.mocked(probeLocalAnaliseLab).mockResolvedValue({
      ok: false,
      error: "update",
    });
    vi.mocked(fallbackAnaliseLabRender).mockResolvedValue({
      ok: true,
      session: null,
      execution: "server",
    });

    const out = await startAnaliseLabRender(2026, 1);
    expect(out.execution).toBe("server");
    expect(startLocalAnaliseLabRender).not.toHaveBeenCalled();
    expect(fallbackAnaliseLabRender).toHaveBeenCalled();
  });

  it("falls back when local start throws", async () => {
    vi.mocked(prepareAnaliseLabRender).mockResolvedValue({
      ok: true,
      plan: {
        token: "t2",
        kind: "image-crop",
        cacheDir: "C:/tmp/AnaliseLab",
        pages: [{ number: 1 }],
      },
      session: null,
    });
    vi.mocked(probeLocalAnaliseLab).mockResolvedValue({
      ok: true,
      version: "1.4.0",
    });
    vi.mocked(startLocalAnaliseLabRender).mockRejectedValue(
      new Error("busy"),
    );
    vi.mocked(fallbackAnaliseLabRender).mockResolvedValue({
      ok: true,
      session: null,
      execution: "server",
    });

    const out = await startAnaliseLabRender(2026, 2);
    expect(out.execution).toBe("server");
    expect(commitAnaliseLabRender).not.toHaveBeenCalled();
  });
});
