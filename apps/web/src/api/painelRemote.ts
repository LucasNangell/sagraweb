import { apiFetch } from "@/lib/api";
import type {
  DashboardCardStyle,
  DashboardConfig,
} from "@/features/dashboard-setor/types";

export type PainelOsRoute = "setor" | "setor-moderno" | "tablet" | "celular";

export interface PainelRemoteInstance {
  clientId: string;
  online: boolean;
  nome: string;
  setor: string;
  descricao: string;
  ip: string;
  route: string;
  /** Aba/janela do painel no mesmo navegador (1 = primeira). */
  slot?: number;
  /** Como o painel está conectado: WebSocket ou só heartbeat HTTP. */
  via?: "ws" | "http";
  lastSeen: string | null;
}

export interface PainelRemoteConfigResponse {
  payload: DashboardConfig | null;
  updatedAt: string | null;
  updatedBy: string;
}

export function postPainelHello(body: {
  clientId: string;
  route: PainelOsRoute;
  sector: string;
  slot?: number;
}): Promise<{ status: string; clientId: string }> {
  return apiFetch("/painel/hello", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/** ⚙ do painel: grava a config deste dispositivo (mesma que o admin edita). */
export function savePainelDeviceConfig(
  clientId: string,
  payload: DashboardConfig,
): Promise<PainelRemoteConfigResponse & { status: string }> {
  return apiFetch("/painel/config", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clientId, payload }),
  });
}

/** Aba fechando: `keepalive` deixa o POST sair mesmo com a página descarregando. */
export function postPainelBye(clientId: string): void {
  try {
    void apiFetch("/painel/bye", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clientId }),
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    // ignore
  }
}

export function fetchPainelRemoteConfig(
  clientId: string,
): Promise<PainelRemoteConfigResponse> {
  const params = new URLSearchParams({ clientId });
  return apiFetch(`/painel/config?${params.toString()}`);
}

export function fetchPainelAdminInstances(): Promise<{
  instances: PainelRemoteInstance[];
}> {
  return apiFetch("/admin/painel/instances");
}

export function savePainelAdminInstance(
  clientId: string,
  body: { nome?: string; setor?: string; descricao?: string },
): Promise<{ status: string; instance: PainelRemoteInstance }> {
  return apiFetch(`/admin/painel/instances/${encodeURIComponent(clientId)}/atualizar`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function savePainelAdminConfig(
  clientId: string,
  payload: DashboardConfig,
): Promise<PainelRemoteConfigResponse & { status: string }> {
  return apiFetch(`/admin/painel/config/${encodeURIComponent(clientId)}/atualizar`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ payload }),
  });
}

export interface PainelCardPreset {
  id: number;
  nome: string;
  payload: DashboardConfig | DashboardCardStyle;
  updatedAt: string | null;
  updatedBy: string;
}

export function fetchPainelPresets(): Promise<{ presets: PainelCardPreset[] }> {
  return apiFetch("/admin/painel/presets");
}

export function createPainelPreset(
  nome: string,
  payload: DashboardConfig | DashboardCardStyle,
): Promise<{ status: string; preset: PainelCardPreset }> {
  return apiFetch("/admin/painel/presets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ nome, payload }),
  });
}

export function deletePainelPreset(
  id: number,
): Promise<{ status: string }> {
  return apiFetch(`/admin/painel/presets/${id}`, {
    method: "DELETE",
  });
}
