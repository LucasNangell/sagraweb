import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { acompanharUso, podeAtualizarAgora, tipoDePagina } from "./momentoSeguro";

describe("tipoDePagina", () => {
  it.each([
    ["/sagra/", "home"],
    ["/sagra", "home"],
    ["/sagra/painel/setor-moderno", "painel"],
    ["/sagra/painel/tablet/", "painel"],
    ["/sagra/painel/preview-admin", null],
    ["/sagra/papelaria", null],
    ["/sagra/painelx", null],
    ["/sagrada/", null],
  ])("%s → %s", (rota, esperado) => {
    expect(tipoDePagina(rota, "/sagra/")).toBe(esperado);
  });

  it("aceita a base na raiz", () => {
    expect(tipoDePagina("/", "/")).toBe("home");
    expect(tipoDePagina("/painel/global", "/")).toBe("painel");
  });
});

describe("podeAtualizarAgora", () => {
  let parar: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    // jsdom não calcula layout: todo elemento conta como visível.
    vi.spyOn(Element.prototype, "getClientRects").mockReturnValue([{}] as unknown as DOMRectList);
    window.history.replaceState(null, "", "/");
    parar = acompanharUso();
    window.dispatchEvent(new Event("pointerdown"));
    vi.advanceTimersByTime(31_000);
  });

  afterEach(() => {
    parar();
    document.body.innerHTML = "";
    window.history.replaceState(null, "", "/");
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("libera a home ociosa e bloqueia logo após o uso", () => {
    expect(podeAtualizarAgora(false)).toBe(true);
    window.dispatchEvent(new Event("keydown"));
    expect(podeAtualizarAgora(false)).toBe(false);
  });

  it("bloqueia durante uma gravação e fora da home e dos painéis", () => {
    expect(podeAtualizarAgora(true)).toBe(false);
    window.history.replaceState(null, "", "/papelaria");
    expect(podeAtualizarAgora(false)).toBe(false);
  });

  it.each([
    '<div role="dialog"></div>',
    '<div aria-modal="true"></div>',
    '<ul role="listbox"></ul>',
    '<div data-impede-atualizacao="true"></div>',
  ])("bloqueia com %s aberto, mesmo muito tempo parado", (html) => {
    document.body.innerHTML = html;
    vi.advanceTimersByTime(60 * 60_000);
    expect(podeAtualizarAgora(false)).toBe(false);
  });

  it("card em destaque só adia por alguns minutos", () => {
    document.body.innerHTML = '<div class="is-new"></div>';
    expect(podeAtualizarAgora(false)).toBe(false);
    vi.advanceTimersByTime(5 * 60_000);
    expect(podeAtualizarAgora(false)).toBe(true);
  });
});
