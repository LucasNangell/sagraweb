import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MontarApp } from "./passagem";
import { lerPagina, trocarVersao } from "./trocarVersao";

const html = (build: string) =>
  `<html><head><meta name="sagra-versao" content="${build}" data-css="b.css">
   <script type="module" src="/assets/b.js"></script></head><body><div id="root"></div></body></html>`;

function abrirVersaoA() {
  document.head.innerHTML = '<meta name="sagra-versao" content="A" data-css="a.css">';
  document.body.innerHTML = '<div id="root"><input value="abc"></div>';
  const container = document.getElementById("root")!;
  container.querySelector("input")!.focus();
  return { container, queryClient: new QueryClient(), desmontar: vi.fn() };
}

const registrar = (montar: MontarApp) => (window.__SAGRA_VERSOES__ = { B: montar });
const responder = (corpo: string, status = 200) =>
  vi.spyOn(window, "fetch").mockImplementation(async () => new Response(corpo, { status }));

async function trocar(app: ReturnType<typeof abrirVersaoA>) {
  const resultado = trocarVersao("B", app);
  await vi.advanceTimersByTimeAsync(3_000);
  return resultado;
}

describe("trocarVersao", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(Date.now() + 60 * 60_000);
    vi.spyOn(console, "warn").mockImplementation(() => undefined);
    window.history.replaceState(null, "", "/");
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
    delete window.__SAGRA_VERSOES__;
    document.head.innerHTML = "";
    document.body.innerHTML = "";
  });

  it("põe a versão nova no lugar, com foco, e encerra a antiga", async () => {
    const app = abrirVersaoA();
    const ativar = vi.fn();
    responder(html("B"));
    registrar((passagem) => {
      passagem!.container.innerHTML = '<input value="abc">';
      return { ocupado: () => false, ativar, desmontar: vi.fn() };
    });

    expect(await trocar(app)).toBe("trocada");
    expect(document.querySelectorAll("#root")).toHaveLength(1);
    expect(app.container.isConnected).toBe(false);
    expect(app.desmontar).toHaveBeenCalledTimes(1);
    expect(ativar).toHaveBeenCalledTimes(1);
    expect(document.activeElement).toBe(document.querySelector("#root input"));
    expect(document.querySelector<HTMLMetaElement>("meta[name=sagra-versao]")!.content).toBe("B");
  });

  it("mantém a navegação da versão nova depois que a antiga se encerra", async () => {
    const app = abrirVersaoA();
    app.desmontar.mockImplementation(() => Reflect.deleteProperty(window.history, "pushState"));
    const daNova = vi.fn();
    responder(html("B"));
    registrar((passagem) => {
      passagem!.container.innerHTML = "<p>nova</p>";
      window.history.pushState = daNova;
      return { ocupado: () => false, ativar: vi.fn(), desmontar: vi.fn() };
    });
    try {
      expect(await trocar(app)).toBe("trocada");
      expect(window.history.pushState).toBe(daNova);
    } finally {
      Reflect.deleteProperty(window.history, "pushState");
      Reflect.deleteProperty(window.history, "replaceState");
    }
  });

  it.each([
    ["com a API respondendo", 200, "falhou"],
    ["com a API fora do ar", 502, "indisponivel"],
  ] as const)("falha %s mantém a versão antiga na tela", async (_nome, status, esperado) => {
    const app = abrirVersaoA();
    const desmontar = vi.fn();
    const rede = responder(html("B"));
    registrar((passagem) => {
      rede.mockImplementation(async () => new Response("", { status }));
      void window.fetch("/api/auth/me").then(() => passagem!.falhou(new Error("x")));
      return { ocupado: () => false, ativar: vi.fn(), desmontar };
    });

    expect(await trocar(app)).toBe(esperado);
    expect(document.getElementById("root")).toBe(app.container);
    expect(document.body.childElementCount).toBe(1);
    expect(app.desmontar).not.toHaveBeenCalled();
    expect(desmontar).toHaveBeenCalledTimes(1);
    expect(window.__SAGRA_PREPARANDO__).toBeUndefined();
  });

  it.each([
    ["conta como falha com a API respondendo", 200, "falhou"],
    ["só espera com a API fora do ar", 502, "indisponivel"],
  ] as const)("versão nova que nunca termina de carregar %s", async (_nome, status, esperado) => {
    const app = abrirVersaoA();
    const rede = responder(html("B"));
    registrar((passagem) => {
      rede.mockImplementation(async () => new Response("", { status }));
      void window.fetch("/api/os/search");
      passagem!.container.innerHTML = "<p>nova</p>";
      return { ocupado: () => true, ativar: vi.fn(), desmontar: vi.fn() };
    });
    const resultado = trocarVersao("B", app);
    await vi.advanceTimersByTimeAsync(32_000);
    expect(await resultado).toBe(esperado);
    expect(document.getElementById("root")).toBe(app.container);
    expect(app.desmontar).not.toHaveBeenCalled();
  });

  it("desiste se um modal abrir durante o preparo", async () => {
    const app = abrirVersaoA();
    responder(html("B"));
    registrar((passagem) => {
      passagem!.container.innerHTML = "<p>nova</p>";
      app.container.dataset["impedeAtualizacao"] = "true";
      return { ocupado: () => false, ativar: vi.fn(), desmontar: vi.fn() };
    });
    expect(await trocar(app)).toBe("adiada");
    expect(document.getElementById("root")).toBe(app.container);
  });

  it("distingue servidor fora do ar, publicação incompleta e versão sem suporte", async () => {
    const app = abrirVersaoA();
    responder("", 502);
    expect(await trocar(app)).toBe("indisponivel");
    vi.mocked(window.fetch).mockImplementation(async () => new Response(html("A")));
    expect(await trocar(app)).toBe("indisponivel");
    vi.mocked(window.fetch).mockImplementation(async () => new Response("<html></html>"));
    expect(await trocar(app)).toBe("sem-suporte");
  });
});

describe("lerPagina", () => {
  it("lê build, script e estilos do HTML publicado", () => {
    const pagina = lerPagina(html("B").replace("</head>", '<link rel="stylesheet" href="/b.css"></head>'));
    expect(pagina).toMatchObject({ build: "B", script: "/assets/b.js", estilos: ["/b.css"] });
  });
});
