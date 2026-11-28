import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const savePainelDeviceConfig = vi.fn();

vi.mock("@/api/painelRemote", () => ({
  fetchPainelRemoteConfig: vi.fn(),
  postPainelBye: vi.fn(),
  postPainelHello: vi.fn(),
  savePainelDeviceConfig: (...args: unknown[]) => savePainelDeviceConfig(...args),
}));

import { DEFAULT_DASHBOARD_CONFIG } from "../constants";
import { resetPainelTabSlotForTests } from "../painelClientId";
import { buildDashboardConfigSignature } from "../utils";
import {
  persistPainelDeviceConfig,
  resetPainelDeviceConfigForTests,
} from "./usePainelOsRemoteConfig";

describe("persistPainelDeviceConfig", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    resetPainelTabSlotForTests();
    resetPainelDeviceConfigForTests();
    savePainelDeviceConfig.mockReset();
    window.history.replaceState(null, "", "/painel/setor-moderno");
  });
  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });

  it("grava a config do ⚙ no servidor com o clientId deste dispositivo", async () => {
    savePainelDeviceConfig.mockResolvedValue({ status: "ok" });
    await persistPainelDeviceConfig({
      ...DEFAULT_DASHBOARD_CONFIG,
      cardLaunch: { enabled: true, identityMode: "ponto" },
    });
    expect(savePainelDeviceConfig).toHaveBeenCalledTimes(1);
    const [clientId, payload] = savePainelDeviceConfig.mock.calls[0]!;
    expect(clientId).toBe(localStorage.getItem("sagra_painel_client_id"));
    expect(payload.cardLaunch).toEqual({ enabled: true, identityMode: "ponto" });
  });

  it("janela espelho do admin não grava no dispositivo espelhado", async () => {
    window.history.replaceState(
      null,
      "",
      "/painel/setor-moderno?mirror=client-abc-1234",
    );
    await persistPainelDeviceConfig(DEFAULT_DASHBOARD_CONFIG);
    expect(savePainelDeviceConfig).not.toHaveBeenCalled();
  });

  it("falha na gravação não perde a config (tenta de novo na próxima)", async () => {
    savePainelDeviceConfig
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce({ status: "ok" });
    const config = {
      ...DEFAULT_DASHBOARD_CONFIG,
      cardLaunch: { enabled: true, identityMode: "face" as const },
    };
    await persistPainelDeviceConfig(config);
    await persistPainelDeviceConfig(config);
    expect(savePainelDeviceConfig).toHaveBeenCalledTimes(2);
  });
});

describe("assinatura da config", () => {
  it("muda quando o lançamento pelo card é ligado ou troca a identificação", () => {
    const base = DEFAULT_DASHBOARD_CONFIG;
    const face = {
      ...base,
      cardLaunch: { enabled: true, identityMode: "face" as const },
    };
    const ponto = {
      ...base,
      cardLaunch: { enabled: true, identityMode: "ponto" as const },
    };
    expect(buildDashboardConfigSignature(face)).not.toBe(
      buildDashboardConfigSignature(base),
    );
    expect(buildDashboardConfigSignature(ponto)).not.toBe(
      buildDashboardConfigSignature(face),
    );
  });
});
