import { describe, expect, it, vi } from "vitest";

vi.mock("@/api/client", () => ({ apiFetch: vi.fn(), apiUrl: vi.fn() }));

import { apiFetch } from "@/api/client";
import { updateAnaliseMeta } from "./analise";

describe("updateAnaliseMeta", () => {
  it("sends the analysis metadata using POST", async () => {
    await updateAnaliseMeta(2026, 1818, { versao: "v1", componente: "Capa" });
    expect(apiFetch).toHaveBeenCalledWith("/analise/2026/1818/meta", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ versao: "v1", componente: "Capa" }),
    });
  });
});
