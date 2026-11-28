import { useCallback, useEffect, useRef } from "react";

import {
  fetchPainelRemoteConfig,
  postPainelBye,
  postPainelHello,
  savePainelDeviceConfig,
  type PainelOsRoute,
} from "@/api/painelRemote";
import { useSagraWebSocket } from "@/hooks/useSagraWebSocket";
import { normalizeDashboardConfigFromRemote } from "../normalizeConfig";
import {
  isPainelConfigUpdateMessage,
  readPainelMirrorClientId,
  resolvePainelRuntimeClientId,
} from "../painelClientId";
import { saveDashboardConfig } from "../configStorage";
import { buildDashboardConfigSignature } from "../utils";
import type { DashboardConfig } from "../types";

/** Fallback quando o WS de config não chega no painel aberto. */
const PAINEL_REMOTE_CONFIG_POLL_MS = 8_000;
/**
 * Heartbeat HTTP do painel: mantém a aba na lista "Exibindo agora" do admin
 * mesmo sem WebSocket (acesso pela internet atrás de proxy sem Upgrade).
 */
export const PAINEL_HELLO_HEARTBEAT_MS = 30_000;

interface UsePainelOsRemoteConfigOptions {
  route: PainelOsRoute;
  config: DashboardConfig;
  setConfig: (next: DashboardConfig) => void;
  fallbackSector?: string | null;
}

/**
 * Config salva no ⚙ do painel ainda não confirmada no servidor. Enquanto
 * existir, o poll não aplica a config remota (senão desfaria o que acabou de
 * ser salvo) e tenta gravar de novo.
 */
let pendingDeviceConfig: DashboardConfig | null = null;
let deviceConfigSeq = 0;
let deviceConfigSaving: Promise<void> | null = null;

function flushDeviceConfig(): Promise<void> {
  if (deviceConfigSaving) {
    return deviceConfigSaving;
  }
  const pending = pendingDeviceConfig;
  if (!pending) {
    return Promise.resolve();
  }
  const { clientId, mirroring } = resolvePainelRuntimeClientId();
  if (mirroring) {
    pendingDeviceConfig = null;
    return Promise.resolve();
  }
  deviceConfigSaving = savePainelDeviceConfig(clientId, pending)
    .then(() => {
      if (pendingDeviceConfig === pending) {
        pendingDeviceConfig = null;
      }
    })
    .catch((err) => {
      console.warn("[painel-remoto] falha ao gravar config do dispositivo", err);
    })
    .finally(() => {
      deviceConfigSaving = null;
      deviceConfigSeq += 1;
    });
  return deviceConfigSaving;
}

/**
 * Grava a config salva no ⚙ do painel no servidor, por dispositivo (clientId
 * desta aba). É a mesma config editada em Admin → Painéis OS, então o poll de
 * config remota deixa de desfazer o que foi salvo no painel.
 */
export function persistPainelDeviceConfig(config: DashboardConfig): Promise<void> {
  if (readPainelMirrorClientId() !== null) {
    return Promise.resolve();
  }
  pendingDeviceConfig = normalizeDashboardConfigFromRemote(config);
  deviceConfigSeq += 1;
  return (deviceConfigSaving ?? Promise.resolve()).then(() => flushDeviceConfig());
}

/** Só para testes. */
export function resetPainelDeviceConfigForTests(): void {
  pendingDeviceConfig = null;
  deviceConfigSaving = null;
  deviceConfigSeq = 0;
}

export function applyPainelConfigUpdate(
  current: DashboardConfig,
  message: { payload?: unknown; sector?: string },
  fallbackSector?: string | null,
): DashboardConfig {
  if (message.payload != null) {
    return normalizeDashboardConfigFromRemote(message.payload, fallbackSector);
  }
  const sector = (message.sector ?? "").trim();
  if (!sector) {
    return current;
  }
  return normalizeDashboardConfigFromRemote(
    { ...current, sector },
    fallbackSector,
  );
}

export function usePainelOsRemoteConfig({
  route,
  config,
  setConfig,
  fallbackSector,
}: UsePainelOsRemoteConfigOptions): string {
  const { clientId, mirroring, slot } = resolvePainelRuntimeClientId();
  const configRef = useRef(config);
  configRef.current = config;
  const setConfigRef = useRef(setConfig);
  setConfigRef.current = setConfig;
  const fallbackRef = useRef(fallbackSector);
  fallbackRef.current = fallbackSector;
  const mirroringRef = useRef(mirroring);
  mirroringRef.current = mirroring;

  const applyRemote = useCallback((next: DashboardConfig) => {
    if (
      buildDashboardConfigSignature(next) ===
      buildDashboardConfigSignature(configRef.current)
    ) {
      const currentShows =
        configRef.current.showAndamentoTime !== false;
      const nextShows = next.showAndamentoTime !== false;
      if (currentShows === nextShows && next.sector === configRef.current.sector) {
        return;
      }
    }
    if (!mirroringRef.current) {
      saveDashboardConfig(next);
    }
    setConfigRef.current(next);
  }, []);

  const { send, status } = useSagraWebSocket({
    path: "/ws",
    onMessage: (data) => {
      if (!isPainelConfigUpdateMessage(data, clientId)) {
        return;
      }
      applyRemote(
        applyPainelConfigUpdate(configRef.current, data, fallbackRef.current),
      );
    },
  });

  const pullRemoteConfig = useCallback(() => {
    if (pendingDeviceConfig || deviceConfigSaving) {
      // Config do ⚙ ainda não gravada: tenta de novo em vez de sobrescrever.
      return flushDeviceConfig();
    }
    const seq = deviceConfigSeq;
    return fetchPainelRemoteConfig(clientId)
      .then((remote) => {
        if (remote.payload == null) {
          return;
        }
        if (seq !== deviceConfigSeq || pendingDeviceConfig) {
          // Painel salvou no meio da consulta: a resposta já está velha.
          return;
        }
        applyRemote(
          normalizeDashboardConfigFromRemote(
            remote.payload,
            fallbackRef.current,
          ),
        );
      })
      .catch((err) => {
        console.warn("[painel-remoto] falha ao carregar config", err);
      });
  }, [applyRemote, clientId]);

  useEffect(() => {
    let cancelled = false;
    const tick = () => {
      if (cancelled || document.hidden) {
        return;
      }
      void pullRemoteConfig();
    };
    tick();
    const timer = window.setInterval(tick, PAINEL_REMOTE_CONFIG_POLL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") {
        tick();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [pullRemoteConfig]);

  useEffect(() => {
    if (mirroring) {
      return;
    }
    const body = {
      clientId,
      route,
      sector: config.sector,
      slot,
    };
    const hello = () => {
      void postPainelHello(body).catch((err) => {
        console.warn("[painel-remoto] hello HTTP falhou", err);
      });
    };
    hello();
    const timer = window.setInterval(hello, PAINEL_HELLO_HEARTBEAT_MS);
    if (status === "connected") {
      send({
        type: "painel_hello",
        clientId,
        route,
        sector: config.sector,
        slot,
      });
    }
    return () => {
      window.clearInterval(timer);
    };
  }, [clientId, config.sector, mirroring, route, send, slot, status]);

  useEffect(() => {
    if (mirroring) {
      return;
    }
    // Aba fechada: some da lista do admin na hora (sem esperar o TTL).
    const onPageHide = () => postPainelBye(clientId);
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
    };
  }, [clientId, mirroring]);

  useEffect(() => {
    if (status !== "connected") {
      return;
    }
    void pullRemoteConfig();
  }, [pullRemoteConfig, status]);

  return clientId;
}
