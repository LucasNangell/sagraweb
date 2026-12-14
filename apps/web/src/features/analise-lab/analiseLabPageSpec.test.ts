import { describe, expect, it } from "vitest";

import {
  formatPageSpec,
  ensurePageInSpec,
  isMarkVisibleOnPage,
  itemPagesSpecFromMarks,
  itemPanelPageSpecError,
  itemPanelScope,
  parsePageSpec,
  pageSpecIncludes,
  pagesSpecToItemScope,
  togglePagePickSpec,
  validatePageSpec,
} from "./analiseLabPageSpec";

describe("analiseLabPageSpec", () => {
  it("parses mixed ranges and singles", () => {
    expect(parsePageSpec("1-15,20,23,25-30")).toEqual([
      1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 20, 23, 25, 26, 27, 28,
      29, 30,
    ]);
  });

  it("canonicalizes overlaps", () => {
    expect(formatPageSpec(parsePageSpec("1-5,3-8"))).toBe("1-8");
  });

  it("togglePagePickSpec começa vazio e alterna páginas", () => {
    let spec = togglePagePickSpec("", 3);
    expect(spec).toBe("3");
    spec = togglePagePickSpec(spec, 1);
    spec = togglePagePickSpec(spec, 2);
    expect(spec).toBe("1-3");
    spec = togglePagePickSpec(spec, 2);
    expect(spec).toBe("1,3");
    spec = togglePagePickSpec(spec, 1);
    spec = togglePagePickSpec(spec, 3);
    expect(spec).toBe("");
  });

  it("ensurePageInSpec faz union sem remover", () => {
    expect(ensurePageInSpec("7", 7)).toBe("7");
    expect(ensurePageInSpec("5", 8)).toBe("5,8");
    expect(ensurePageInSpec("", 3)).toBe("3");
    expect(ensurePageInSpec("1-3", 2)).toBe("1-3");
  });

  it("itemPagesSpecFromMarks usa só páginas com marcas (não o spec livre do item)", () => {
    expect(
      itemPagesSpecFromMarks(
        [
          {
            itemId: 1,
            pagina: 5,
            paginaOrigem: 5,
            paginas: null,
          },
          {
            itemId: 1,
            pagina: 8,
            paginaOrigem: 8,
            paginas: null,
          },
          {
            itemId: 2,
            pagina: 1,
            paginaOrigem: 1,
            paginas: null,
          },
        ],
        1,
        [5],
      ),
    ).toBe("5,8");
    expect(itemPagesSpecFromMarks([], 1, [3])).toBe("3");
  });

  it("pagesSpecToItemScope deriva escopo", () => {
    expect(pagesSpecToItemScope("7", 1)).toEqual({
      escopo: "pagina",
      pagina: 7,
      paginas: "",
    });
    expect(pagesSpecToItemScope("5,8", 1)).toEqual({
      escopo: "paginas",
      pagina: 1,
      paginas: "5,8",
    });
    expect(pagesSpecToItemScope("", 4)).toEqual({
      escopo: "pagina",
      pagina: 4,
      paginas: "",
    });
  });

  it("itemPanelScope mantém problema de arquivo inteiro sem páginas", () => {
    expect(itemPanelScope("", 1, true)).toEqual({
      escopo: "arquivo",
      pagina: 0,
      paginas: "",
    });
    expect(itemPanelScope("  ", 1, true).escopo).toBe("arquivo");
    expect(itemPanelScope("5,8", 1, true)).toEqual({
      escopo: "paginas",
      pagina: 1,
      paginas: "5,8",
    });
    expect(itemPanelScope("", 4, false)).toEqual({
      escopo: "pagina",
      pagina: 4,
      paginas: "",
    });
  });

  it("itemPanelPageSpecError só exige páginas fora do escopo arquivo", () => {
    const base = { fileScope: false, pagePickActive: false };
    expect(itemPanelPageSpecError("", base)).toBe("Informe as páginas.");
    expect(itemPanelPageSpecError("", { ...base, fileScope: true })).toBeNull();
    expect(
      itemPanelPageSpecError("", { ...base, pagePickActive: true }),
    ).toBeNull();
    expect(itemPanelPageSpecError("3-1", { ...base, fileScope: true })).toMatch(
      /inválido/i,
    );
    expect(itemPanelPageSpecError("1-3", base)).toBeNull();
  });

  it("formatPageSpec de todas as páginas", () => {
    expect(formatPageSpec([1, 2, 3, 4, 5])).toBe("1-5");
  });

  it("rejects invalid specs", () => {
    expect(validatePageSpec("0")).toMatch(/>= 1/);
    expect(validatePageSpec("5-1")).toMatch(/inválido/i);
    expect(validatePageSpec("abc")).toMatch(/inválid/i);
    expect(validatePageSpec("")).toMatch(/Informe/);
  });

  it("checks visibility for all / single / spec", () => {
    expect(isMarkVisibleOnPage({ pagina: 0 }, 7)).toBe(true);
    expect(isMarkVisibleOnPage({ pagina: 3 }, 3)).toBe(true);
    expect(isMarkVisibleOnPage({ pagina: 3 }, 4)).toBe(false);
    expect(
      isMarkVisibleOnPage({ pagina: 1, paginas: "1-3,10" }, 2),
    ).toBe(true);
    expect(
      isMarkVisibleOnPage({ pagina: 1, paginas: "1-3,10" }, 4),
    ).toBe(false);
    expect(pageSpecIncludes("1-3,10", 10)).toBe(true);
  });
});
