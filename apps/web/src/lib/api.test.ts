import { afterEach, describe, expect, it, vi } from "vitest";

import { apiFetch } from "@/lib/api";
import { fetchCurrentSession } from "@/features/auth/api";

describe("apiFetch", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("preserva a identificação da OS no bloqueio de máquina obrigatória", async () => {
    const detail = {
      code: "MAQUINA_OBRIGATORIA", message: "Defina a máquina.", nr_os: 42, ano: 2026, produto: "Folder",
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({
      ok: false, status: 400, text: async () => JSON.stringify({ detail }),
    }));
    await expect(apiFetch("/os/2026/42/history", { method: "POST" })).rejects.toMatchObject({
      message: "Defina a máquina.", status: 400, apiDetail: detail,
    });
  });

  it("403 propaga mensagem de bloqueio", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        statusText: "Forbidden",
        text: async () => JSON.stringify({ detail: "Acesso não autorizado." }),
      }),
    );

    await expect(apiFetch("/permissions")).rejects.toThrow(
      "Acesso não autorizado.",
    );
  });

  it("500 lança Error tratável (não lança exceção não capturável)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 500,
        statusText: "Error",
        text: async () => "Internal error",
      }),
    );

    await expect(apiFetch("/os/search")).rejects.toBeInstanceOf(Error);
    await expect(apiFetch("/os/search")).rejects.toThrow(/500/);
  });
});

describe("fetchCurrentSession", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("401 retorna null (sessão inválida)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 401,
        statusText: "Unauthorized",
      }),
    );

    const me = await fetchCurrentSession();
    expect(me).toBeNull();
  });

  it("403 retorna null", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        statusText: "Forbidden",
      }),
    );

    expect(await fetchCurrentSession()).toBeNull();
  });
});

describe("apiFetch — sessão e rede", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("403 com code de sessão notifica o recuperador e expõe o code", async () => {
    const { onSessionProblem, isSessionError } = await import("@/lib/sessionEvents");
    const seen: string[] = [];
    const off = onSessionProblem((code) => seen.push(code));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        statusText: "Forbidden",
        text: async () =>
          JSON.stringify({ detail: "Sessão ausente", code: "session_invalid" }),
      }),
    );

    const err = await apiFetch("/os/search").catch((e: unknown) => e);
    off();
    expect(isSessionError(err)).toBe(true);
    expect(seen).toEqual(["session_invalid"]);
    expect((err as Error).message).toMatch(/sessão expirou/i);
  });

  it("falha de rede vira mensagem clara com code network", async () => {
    const { isNetworkError } = await import("@/lib/sessionEvents");
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([0, 0, 0]);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const err = await apiFetch("/os/search")
      .catch((e: unknown) => e)
      .finally(() => setApiRetryDelaysForTests(null));
    expect(isNetworkError(err)).toBe(true);
    expect((err as Error).message).toMatch(/conectar ao servidor/i);
  });

  it("403 de permissão não é tratado como sessão", async () => {
    const { isSessionError } = await import("@/lib/sessionEvents");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        status: 403,
        statusText: "Forbidden",
        text: async () => JSON.stringify({ detail: "Acesso não autorizado." }),
      }),
    );
    const err = await apiFetch("/permissions").catch((e: unknown) => e);
    expect(isSessionError(err)).toBe(false);
    expect((err as { status?: number }).status).toBe(403);
  });
});

describe("fetchCurrentSession — falha transitória", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("500 lança erro (não desloga o usuário)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: false, status: 500, statusText: "Error" }),
    );
    await expect(fetchCurrentSession()).rejects.toThrow(/500/);
  });
});

describe("apiFetch durante troca de release", () => {
  afterEach(async () => {
    vi.unstubAllGlobals();
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests(null);
  });

  const okJson = (body: unknown) => ({
    ok: true,
    status: 200,
    statusText: "OK",
    text: async () => JSON.stringify(body),
  });
  const gateway = (status: number) => ({
    ok: false,
    status,
    statusText: "Bad Gateway",
    text: async () => "<html>bad gateway</html>",
  });

  it("GET repete em 502/503/504 e erro de rede até a API voltar", async () => {
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([0, 0, 0]);
    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(gateway(502))
      .mockResolvedValueOnce(gateway(503))
      .mockResolvedValueOnce(okJson({ ok: 1 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch<{ ok: number }>("/os/search")).resolves.toEqual({ ok: 1 });
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it("GET desiste depois das tentativas e mostra o erro de sempre", async () => {
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([0, 0]);
    const fetchMock = vi.fn().mockResolvedValue(gateway(504));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/os/search")).rejects.toThrow(/504/);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("POST nunca repete (pode já ter gravado)", async () => {
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([0, 0, 0]);
    const fetchMock = vi.fn().mockResolvedValue(gateway(502));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/os/1/2026/history", { method: "POST", body: "{}" })).rejects.toThrow();
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const netMock = vi.fn().mockRejectedValue(new TypeError("Failed to fetch"));
    vi.stubGlobal("fetch", netMock);
    await expect(apiFetch("/os", { method: "PUT", body: "{}" })).rejects.toThrow();
    expect(netMock).toHaveBeenCalledTimes(1);
  });

  it("não repete 500 (erro real do servidor)", async () => {
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([0, 0, 0]);
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      statusText: "Error",
      text: async () => "Internal error",
    });
    vi.stubGlobal("fetch", fetchMock);
    await expect(apiFetch("/os/search")).rejects.toThrow(/500/);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("cancelar durante a espera interrompe sem nova tentativa", async () => {
    const { setApiRetryDelaysForTests } = await import("@/lib/api");
    setApiRetryDelaysForTests([10_000]);
    const fetchMock = vi.fn().mockResolvedValue(gateway(502));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();
    const pending = apiFetch("/os/search", { signal: controller.signal });
    await Promise.resolve();
    await new Promise((r) => setTimeout(r, 0));
    controller.abort();
    await expect(pending).rejects.toMatchObject({ name: "AbortError" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
