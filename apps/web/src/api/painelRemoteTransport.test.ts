import { afterEach, expect, it, vi } from "vitest";

import { DEFAULT_DASHBOARD_CONFIG } from "@/features/dashboard-setor/constants";
import { addOsHistory } from "./os";
import { savePainelAdminConfig, savePainelAdminInstance } from "./painelRemote";

afterEach(() => vi.unstubAllGlobals());

it("envia os salvamentos de painéis pelo mesmo transporte dos andamentos da Home", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    text: async () => "{}",
  });
  vi.stubGlobal("fetch", fetchMock);

  await addOsHistory(2026, 1234, {
    situacao: "Recebido",
    setor: "SEFOC",
    obs: "",
    usuario: "Teste",
  });
  await savePainelAdminConfig("client-abc-1234", DEFAULT_DASHBOARD_CONFIG);
  await savePainelAdminInstance("client-abc-1234", { nome: "TV" });

  expect(fetchMock).toHaveBeenCalledTimes(3);
  for (const [, options] of fetchMock.mock.calls) {
    expect(options).toMatchObject({
      method: "POST",
      credentials: "include",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        "X-Requested-With": "XMLHttpRequest",
      },
    });
  }
});
