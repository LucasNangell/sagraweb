import { describe, expect, it } from "vitest";

import { blankPageDataUrl } from "./analiseLabBlankPage";

describe("blankPageDataUrl", () => {
  it("gera SVG no formato da página com EM BRANCO na diagonal", () => {
    const svg = decodeURIComponent(blankPageDataUrl(400, 300).split(",")[1]!);
    expect(svg).toContain('viewBox="0 0 400 300"');
    expect(svg).toContain(">EM BRANCO</text>");
    expect(svg).toContain("rotate(-36.87 200 150)");
  });

  it("cai em A4 sem dimensões", () => {
    expect(decodeURIComponent(blankPageDataUrl(0, null))).toContain('viewBox="0 0 595 842"');
  });
});
