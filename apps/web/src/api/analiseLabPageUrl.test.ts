import { describe, expect, it } from "vitest";

import { analiseLabPageUrl } from "./analiseLab";

describe("analiseLabPageUrl", () => {
  it("prefers per-page rev over global cacheKey", () => {
    const url = analiseLabPageUrl(2026, 10, 3, "global-key", { rev: 99 });
    expect(url).toContain("/pages/3.png");
    expect(url).toContain("v=99");
    expect(url).not.toContain("global-key");
  });

  it("adds view=original when requested", () => {
    const url = analiseLabPageUrl(2026, 10, 1, "k", {
      rev: 1,
      view: "original",
    });
    expect(url).toContain("view=original");
  });
});
