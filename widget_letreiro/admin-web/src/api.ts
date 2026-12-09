const TOKEN_KEY = "letreiro_admin_t";

function readToken(): string {
  const fromUrl = new URLSearchParams(window.location.search).get("t") ?? "";
  if (fromUrl) {
    sessionStorage.setItem(TOKEN_KEY, fromUrl);
    const url = new URL(window.location.href);
    url.searchParams.delete("t");
    window.history.replaceState({}, "", url.pathname + url.search + url.hash);
    return fromUrl;
  }
  return sessionStorage.getItem(TOKEN_KEY) ?? "";
}

const token = readToken();

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export class HtmlApiResponse extends Error {
  constructor() {
    super("O servidor retornou uma página HTML em vez de uma resposta da API.");
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (token) headers.set("X-Letreiro-Admin-Token", token);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers });
  } catch (error) {
    if (error instanceof TypeError) throw new Error("Não foi possível conectar ao letreiro neste computador. Abra o SAGRA Letreiro e volte a abrir a administração.");
    throw error;
  }
  const text = await res.text();
  if (!res.ok) {
    let detail = text;
    try {
      const parsed = JSON.parse(text) as { detail?: string };
      if (parsed.detail) detail = parsed.detail;
    } catch {
      /* keep raw */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch (error) {
    if (/^\s*(?:<!doctype\s+html|<html\b)/i.test(text)) throw new HtmlApiResponse();
    throw new Error("O servidor retornou uma resposta inválida da API.", { cause: error });
  }
}

/**
 * Gravações usam POST (regra da API). Enquanto o servidor ainda não tiver as rotas POST
 * (release anterior), repete com o método antigo.
 */
async function write<T>(postPath: string, legacyPath: string, legacyMethod: "PUT" | "DELETE", body?: unknown): Promise<T> {
  // windowsUser vazio: exigido pelo servidor anterior; o atual ignora e usa a sessão.
  const payload = JSON.stringify({ windowsUser: "", ...(body as object | undefined) });
  try {
    return await request<T>(postPath, { method: "POST", body: payload });
  } catch (error) {
    const missing = error instanceof HtmlApiResponse || (error instanceof ApiError && (error.status === 404 || error.status === 405));
    if (!missing) throw error;
    if (legacyMethod === "DELETE") return request<T>(`${legacyPath}?windowsUser=`, { method: "DELETE" });
    return request<T>(legacyPath, { method: legacyMethod, body: payload });
  }
}

export type Instance = {
  hostName: string;
  windowsUser: string;
  nome: string;
  setor: string;
  version: string;
  ponto: string;
  lastSeen?: string | null;
  online: boolean;
  hasConfig: boolean;
};

export type StationGroupMember = {
  hostName: string;
  windowsUser: string;
};

export type StationGroup = {
  id: number;
  name: string;
  members: StationGroupMember[];
};

export type BoardColumn = {
  id?: string;
  title?: string;
  statuses?: string[];
  sector?: string;
  source?: string;
  hideWhenEmpty?: boolean;
  notify?: boolean;
  ponto?: string;
  observacao?: string;
  animation?: string;
  sound?: string;
};

export type AppConfig = {
  apiBaseUrl?: string;
  ponto?: string;
  nome?: string;
  password?: string;
  pollIntervalSec?: number;
  window?: {
    width?: number;
    x?: number | null;
    opacity?: number;
    speedPxPerSec?: number;
    transparentBg?: boolean;
    notificationsEnabled?: boolean;
    notificationWidth?: number;
    notificationHeight?: number;
    notificationTitleFontSize?: number;
    notificationSituationFontSize?: number;
    notificationPadX?: number;
    notificationTextGap?: number;
    notificationOffsetRight?: number;
    notificationOffsetBottom?: number;
    notificationAnimation?: string;
    notificationSound?: string;
    notificationVisual?: import("./notificationStyle").NotificationVisual;
    tickerHtml?: boolean;
    tickerCardModel?: string;
  };
  board?: {
    sector?: string;
    columnCount?: number;
    columns?: BoardColumn[];
    showOs?: boolean;
    showSp?: boolean;
  };
};

export type LetreiroDevice = {
  id: number;
  hostName: string;
  windowsUser: string;
  status: "pendente" | "aprovado" | "revogado" | string;
  version: string;
  createdAt?: string | null;
  createdIp?: string;
  decidedAt?: string | null;
  decidedBy?: string;
  lastSeen?: string | null;
  lastIp?: string;
};

export type DeviceList = {
  devices: LetreiroDevice[];
  approvalMode: string;
  legacyLogin: boolean;
};

export type ConfigProfile = {
  id: number;
  name: string;
  payload: AppConfig;
};

export type ConfigProfileAssignment = {
  hostName: string;
  windowsUser: string;
  profileId: number;
  profileName: string;
};

export const api = {
  instances: () => request<{ instances: Instance[] }>("/api/letreiro/instances"),
  saveProfile: (hostName: string, targetUser: string, nome: string, setor: string) =>
    write("/api/letreiro/instances/update", "/api/letreiro/instances", "PUT", { hostName, targetUser, nome, setor, byUser: true }),
  getConfig: (host: string, user: string) =>
    request<{ payload: AppConfig | null }>(
      `/api/letreiro/config?host=${encodeURIComponent(host)}&user=${encodeURIComponent(user)}`,
    ),
  putConfig: (payload: AppConfig, hostName?: string, targetUser?: string, applyToAll = false) =>
    write("/api/letreiro/config/update", "/api/letreiro/config", "PUT", { payload, hostName, targetUser, applyToAll }),
  groups: () => request<{ groups: StationGroup[]; identityGroups?: boolean }>("/api/letreiro/groups"),
  createGroup: (name: string, members: StationGroupMember[]) =>
    request<{ id: number }>("/api/letreiro/groups", {
      method: "POST",
      body: JSON.stringify({ windowsUser: "", name, members }),
    }),
  updateGroup: (id: number, name: string, members: StationGroupMember[]) =>
    write(`/api/letreiro/groups/${id}/update`, `/api/letreiro/groups/${id}`, "PUT", { name, members }),
  deleteGroup: (id: number) =>
    write(`/api/letreiro/groups/${id}/delete`, `/api/letreiro/groups/${id}`, "DELETE"),
  devices: () => request<DeviceList>("/api/letreiro/dispositivos"),
  approveDevices: (ids: number[]) =>
    request<{ updated: number }>("/api/letreiro/dispositivos/aprovar", { method: "POST", body: JSON.stringify({ ids }) }),
  revokeDevices: (ids: number[]) =>
    request<{ updated: number }>("/api/letreiro/dispositivos/revogar", { method: "POST", body: JSON.stringify({ ids }) }),
  me: () => request<{ isAdmin: boolean }>("/local/me"),
  localConfig: () => request<AppConfig>("/local/config"),
  saveLocalConfig: (payload: AppConfig) =>
    request<AppConfig>("/local/config", { method: "PUT", body: JSON.stringify(payload) }),
  restoreBoard: () => request<AppConfig>("/local/restore-board", { method: "POST", body: "{}" }),
  configProfiles: () => request<{ profiles: ConfigProfile[] }>("/local/config-profiles"),
  saveConfigProfile: (name: string, payload?: AppConfig) =>
    request<ConfigProfile>("/local/config-profiles", {
      method: "POST",
      body: JSON.stringify({ name, payload }),
    }),
  updateConfigProfile: (id: number, name: string, payload?: AppConfig) =>
    request<ConfigProfile>(`/local/config-profiles/${id}`, {
      method: "PUT",
      body: JSON.stringify({ name, payload }),
    }),
  deleteConfigProfile: (id: number) =>
    request("/local/config-profiles/" + id, { method: "DELETE" }),
  configProfileAssignments: () =>
    request<{ assignments: ConfigProfileAssignment[] }>("/local/config-profile-assignments"),
  setConfigProfileAssignment: (hostName: string, windowsUser: string, profileId: number) =>
    request<ConfigProfileAssignment>("/local/config-profile-assignments", {
      method: "PUT",
      body: JSON.stringify({ hostName, windowsUser, profileId }),
    }),
  previewNotification: (size?: {
    width?: number;
    height?: number;
    titleFontSize?: number;
    situationFontSize?: number;
    padX?: number;
    textGap?: number;
    priority?: string;
    offsetRight?: number;
    offsetBottom?: number;
    animation?: string;
    sound?: string;
    visual?: import("./notificationStyle").NotificationVisual;
  }) =>
    request<{ status: string }>("/local/preview-notification", {
      method: "POST",
      body: JSON.stringify(size ?? {}),
    }),
  painelPresets: () =>
    request<{ presets: { id: number; nome: string; payload: unknown }[] }>("/api/letreiro/painel-presets"),
  listSounds: () => request<{ sounds: import("./notificationSounds").LetreiroSound[] }>("/api/letreiro/sounds"),
  uploadSound: async (file: File) => {
    const contentBase64 = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Falha ao ler o arquivo."));
      reader.onload = () => {
        const raw = String(reader.result ?? "");
        const comma = raw.indexOf(",");
        resolve(comma >= 0 ? raw.slice(comma + 1) : raw);
      };
      reader.readAsDataURL(file);
    });
    return request<{ status: string; sound: import("./notificationSounds").LetreiroSound }>("/api/letreiro/sounds", {
      method: "POST",
      body: JSON.stringify({
        filename: file.name || "som.mp3",
        contentBase64,
        windowsUser: "",
      }),
    });
  },
  deleteSound: (id: string) =>
    write(`/api/letreiro/sounds/${encodeURIComponent(id)}/delete`, `/api/letreiro/sounds/${encodeURIComponent(id)}`, "DELETE"),
  soundUrl: (id: string) => `/api/letreiro/sounds/${encodeURIComponent(id)}`,
  setores: () => request<{ setores: string[] }>("/local/setores"),
  situacoes: () => request<{ situacoes: string[] }>("/local/situacoes"),
};
