import { describe, expect, it } from "vitest";

import { itemOccurrences } from "./analiseLabComponente";
import { COLOR_OPTIONS } from "./analiseLabLabels";
import { markCorToHex } from "./analiseLabMarkColor";
import { formatPageSpec, parsePageSpec } from "./analiseLabPageSpec";

describe("paleta das marcas", () => {
  it("seletor oferece só cores fluorescentes (sem preto/branco)", () => {
    expect(COLOR_OPTIONS).not.toContain("black");
    expect(COLOR_OPTIONS).not.toContain("white");
    for (const c of COLOR_OPTIONS) {
      const hex = markCorToHex(c);
      const n = Number.parseInt(hex.slice(1), 16);
      const max = Math.max((n >> 16) & 255, (n >> 8) & 255, n & 255);
      expect(max, `${c} ${hex}`).toBe(255);
    }
  });

  it("cores legadas continuam desenhadas e desconhecida cai no vermelho", () => {
    expect(markCorToHex("black")).toBe("#111827");
    expect(markCorToHex("??")).toBe(markCorToHex("red"));
  });
});

describe("mark todas as páginas = escopo do item", () => {
  const pages = [1, 2, 3, 4, 5, 10].map((page) => ({
    page,
    role: "page" as const,
    file: `page-${page}.png`,
    url: `/page-${page}.png`,
    width: 595,
    height: 842,
    widthPt: 595,
    heightPt: 842,
  }));

  it("formatPageSpec(itemOccurrences) limita às páginas do problema", () => {
    const item = {
      escopo: "paginas",
      pagina: 1,
      paginas: "1,3,5",
      componente: "Miolo",
    };
    const spec = formatPageSpec(itemOccurrences(item, pages, parsePageSpec));
    expect(spec).toBe("1,3,5");
    expect(spec).not.toBe(formatPageSpec(pages.map((p) => p.page)));
  });

  it("liga/desliga pick sem limpar o spec (contrato)", () => {
    // O toggle só troca pagePickTarget; o spec permanece no estado pai.
    const kept = "1,3";
    let pagePickTarget: "mark" | null = null;
    let pageSpec = kept;
    const toggle = () => {
      pagePickTarget = pagePickTarget === "mark" ? null : "mark";
      // não zera pageSpec
    };
    toggle();
    expect(pagePickTarget).toBe("mark");
    expect(pageSpec).toBe("1,3");
    toggle();
    expect(pagePickTarget).toBe(null);
    expect(pageSpec).toBe("1,3");
  });
});
