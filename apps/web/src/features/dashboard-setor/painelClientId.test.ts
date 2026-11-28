import { afterEach, beforeEach, describe, expect, it } from "vitest";

import {
  getPainelClientId,
  getPainelTabSlot,
  painelClientIdForSlot,
  pickPainelTabSlot,
  resetPainelTabSlotForTests,
  resolvePainelRuntimeClientId,
  resolvePainelSlotConflict,
  SLOT_TTL_MS,
} from "./painelClientId";
import {
  loadDashboardConfig,
  PAINEL_OS_CONFIG_STORAGE_KEY,
  saveDashboardConfig,
} from "./configStorage";

function claim(slot: number, ts: number, token = `tok-${slot}`, since = ts) {
  localStorage.setItem(
    `sagra_painel_tab_slot:${slot}`,
    JSON.stringify({ token, ts, since }),
  );
}

describe("slot do painel por aba", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    resetPainelTabSlotForTests();
  });
  afterEach(() => {
    resetPainelTabSlotForTests();
  });

  it("primeira aba usa o clientId do navegador", () => {
    const base = getPainelClientId();
    const runtime = resolvePainelRuntimeClientId();
    expect(runtime.slot).toBe(1);
    expect(runtime.clientId).toBe(base);
    expect(runtime.mirroring).toBe(false);
  });

  it("segunda aba aberta no mesmo navegador ganha outro clientId", () => {
    const now = Date.now();
    claim(1, now);
    expect(pickPainelTabSlot(now)).toBe(2);
    const runtime = resolvePainelRuntimeClientId();
    expect(runtime.slot).toBe(2);
    expect(runtime.clientId).toBe(`${getPainelClientId()}-p2`);
  });

  it("reaproveita slot de aba que caiu (reserva expirada)", () => {
    const now = Date.now();
    claim(1, now - SLOT_TTL_MS - 1);
    claim(2, now);
    expect(pickPainelTabSlot(now)).toBe(1);
  });

  it("ao recarregar a página mantém o slot anterior se estiver livre", () => {
    const now = Date.now();
    sessionStorage.setItem("sagra_painel_tab_slot", "3");
    expect(pickPainelTabSlot(now)).toBe(3);
    claim(3, now);
    expect(pickPainelTabSlot(now)).toBe(1);
  });

  it("conflito no mesmo slot: fica quem reservou antes", () => {
    const mine = { slot: 1, token: "b", since: 200 };
    expect(resolvePainelSlotConflict(mine, { token: "a", ts: 300, since: 100 })).toBe(true);
    expect(resolvePainelSlotConflict(mine, { token: "a", ts: 300, since: 300 })).toBe(false);
    expect(resolvePainelSlotConflict(mine, { token: "b", ts: 300, since: 100 })).toBe(false);
    expect(resolvePainelSlotConflict(mine, { token: "a", ts: 300, since: 200 })).toBe(true);
  });

  it("clientId do slot respeita o limite de 64 caracteres", () => {
    const base = "x".repeat(64);
    const id = painelClientIdForSlot(base, 12);
    expect(id).toHaveLength(64);
    expect(id.endsWith("-p12")).toBe(true);
    expect(painelClientIdForSlot("client-abc-1234", 1)).toBe("client-abc-1234");
  });

  it("reserva o slot no localStorage", () => {
    expect(getPainelTabSlot()).toBe(1);
    const raw = localStorage.getItem("sagra_painel_tab_slot:1");
    expect(raw).toBeTruthy();
    expect(sessionStorage.getItem("sagra_painel_tab_slot")).toBe("1");
  });

  it("segunda aba guarda a config local separada e começa da primeira", () => {
    localStorage.setItem(
      PAINEL_OS_CONFIG_STORAGE_KEY,
      JSON.stringify({ sector: "SEFOC" }),
    );
    claim(1, Date.now());
    expect(loadDashboardConfig().sector).toBe("SEFOC");
    saveDashboardConfig({ ...loadDashboardConfig(), sector: "SEIMP" });
    expect(
      JSON.parse(localStorage.getItem(`${PAINEL_OS_CONFIG_STORAGE_KEY}:p2`)!)
        .sector,
    ).toBe("SEIMP");
    expect(
      JSON.parse(localStorage.getItem(PAINEL_OS_CONFIG_STORAGE_KEY)!).sector,
    ).toBe("SEFOC");
  });
});
