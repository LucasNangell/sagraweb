import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));

import { apiFetch } from "@/lib/api";
import { DEFAULT_DASHBOARD_CONFIG } from "@/features/dashboard-setor/constants";
import { savePainelAdminConfig, savePainelAdminInstance } from "./painelRemote";

describe("salvamento de painéis pelo acesso externo", () => {
  beforeEach(() => vi.clearAllMocks());

  it("envia a configuração como POST JSON", async () => {
    await savePainelAdminConfig("client-abc-1234", DEFAULT_DASHBOARD_CONFIG);
    expect(apiFetch).toHaveBeenCalledWith("/admin/painel/config/client-abc-1234/atualizar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ payload: DEFAULT_DASHBOARD_CONFIG }),
    });
  });

  it("envia os dados do painel como POST JSON", async () => {
    const profile = { nome: "TV", setor: "SEFOC", descricao: "Corredor" };
    await savePainelAdminInstance("client-abc-1234", profile);
    expect(apiFetch).toHaveBeenCalledWith("/admin/painel/instances/client-abc-1234/atualizar", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(profile),
    });
  });
});
