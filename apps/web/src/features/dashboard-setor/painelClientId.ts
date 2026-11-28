const STORAGE_KEY = "sagra_painel_client_id";
const CLIENT_ID_RE = /^[A-Za-z0-9._-]{8,64}$/;
const MIRROR_QUERY_PARAM = "mirror";

/**
 * Slot por aba: cada aba/janela de painel aberta no mesmo navegador recebe um
 * número (1, 2, 3…). O slot 1 usa o clientId do navegador (compatível com os
 * painéis já cadastrados); os demais usam `<clientId>-p<N>`, então dois painéis
 * no mesmo computador aparecem e são configurados separadamente no admin.
 *
 * Cada slot é reservado numa chave do localStorage com heartbeat; a reserva
 * some ao fechar a aba (pagehide) ou expira se o navegador cair.
 */
const SLOT_KEY_PREFIX = "sagra_painel_tab_slot:";
const SLOT_SESSION_KEY = "sagra_painel_tab_slot";
const SLOT_HEARTBEAT_MS = 5_000;
/** Aba em segundo plano tem timers limitados a ~1/min; acima disso é aba morta. */
export const SLOT_TTL_MS = 90_000;
const MAX_SLOTS = 50;

interface SlotClaim {
  token: string;
  ts: number;
  since: number;
}

interface TabSlotState {
  slot: number;
  token: string;
  since: number;
}

let tabSlot: TabSlotState | null = null;

function randomClientId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `painel-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function isValidPainelClientId(value: string): boolean {
  return CLIENT_ID_RE.test(value.trim());
}

/** Lê `?mirror=<clientId>` para espelhar a config de outro computador. */
export function readPainelMirrorClientId(
  search = typeof window !== "undefined" ? window.location.search : "",
): string | null {
  const value =
    new URLSearchParams(search).get(MIRROR_QUERY_PARAM)?.trim() ?? "";
  return isValidPainelClientId(value) ? value : null;
}

/** clientId do navegador (localStorage), igual para todas as abas. */
export function getPainelClientId(): string {
  const existing = localStorage.getItem(STORAGE_KEY)?.trim() ?? "";
  if (CLIENT_ID_RE.test(existing)) {
    return existing;
  }
  const created = randomClientId();
  localStorage.setItem(STORAGE_KEY, created);
  return created;
}

/** clientId de um slot: slot 1 = clientId do navegador; demais `-p<N>`. */
export function painelClientIdForSlot(baseClientId: string, slot: number): string {
  if (slot <= 1) {
    return baseClientId;
  }
  const suffix = `-p${slot}`;
  return `${baseClientId.slice(0, 64 - suffix.length)}${suffix}`;
}

function slotKey(slot: number): string {
  return `${SLOT_KEY_PREFIX}${slot}`;
}

function readClaim(slot: number): SlotClaim | null {
  try {
    const raw = localStorage.getItem(slotKey(slot));
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as Partial<SlotClaim>;
    if (
      typeof parsed.token !== "string" ||
      typeof parsed.ts !== "number" ||
      typeof parsed.since !== "number"
    ) {
      return null;
    }
    return parsed as SlotClaim;
  } catch {
    return null;
  }
}

function isClaimLive(claim: SlotClaim | null, now: number): boolean {
  return claim != null && now - claim.ts <= SLOT_TTL_MS;
}

function writeClaim(state: TabSlotState, now: number): void {
  try {
    localStorage.setItem(
      slotKey(state.slot),
      JSON.stringify({ token: state.token, ts: now, since: state.since }),
    );
  } catch {
    // localStorage cheio/bloqueado: segue sem reserva.
  }
}

function readPreferredSlot(): number | null {
  try {
    const value = Number(sessionStorage.getItem(SLOT_SESSION_KEY));
    return Number.isInteger(value) && value >= 1 && value <= MAX_SLOTS
      ? value
      : null;
  } catch {
    return null;
  }
}

/**
 * Escolhe o slot desta aba: o da sessão anterior (recarregar a página) se
 * estiver livre, senão o menor livre. Exportada para testes.
 */
export function pickPainelTabSlot(now = Date.now()): number {
  const preferred = readPreferredSlot();
  if (preferred != null && !isClaimLive(readClaim(preferred), now)) {
    return preferred;
  }
  for (let slot = 1; slot <= MAX_SLOTS; slot += 1) {
    if (!isClaimLive(readClaim(slot), now)) {
      return slot;
    }
  }
  return MAX_SLOTS;
}

/**
 * Outra aba tomou o mesmo slot (aberturas simultâneas, aba em segundo plano
 * que perdeu o heartbeat): fica quem reservou antes; a outra recarrega e pega
 * um slot livre. Retorna true se esta aba perdeu o slot.
 */
export function resolvePainelSlotConflict(
  mine: TabSlotState,
  other: SlotClaim,
): boolean {
  if (other.token === mine.token) {
    return false;
  }
  if (other.since !== mine.since) {
    return other.since < mine.since;
  }
  return other.token < mine.token;
}

function startSlotKeeper(state: TabSlotState): void {
  if (typeof window === "undefined") {
    return;
  }
  const check = (writeHeartbeat: boolean) => {
    if (tabSlot !== state) {
      return;
    }
    const now = Date.now();
    const current = readClaim(state.slot);
    if (current && current.token !== state.token && isClaimLive(current, now)) {
      if (resolvePainelSlotConflict(state, current)) {
        tabSlot = null;
        try {
          sessionStorage.removeItem(SLOT_SESSION_KEY);
        } catch {
          // ignore
        }
        window.location.reload();
        return;
      }
      writeClaim(state, now);
      return;
    }
    if (!current || current.token !== state.token || writeHeartbeat) {
      writeClaim(state, now);
    }
  };
  window.setInterval(() => check(true), SLOT_HEARTBEAT_MS);
  window.addEventListener("storage", (event) => {
    if (event.key === slotKey(state.slot) || event.key === null) {
      check(false);
    }
  });
  window.addEventListener("pagehide", () => {
    if (tabSlot !== state) {
      return;
    }
    const current = readClaim(state.slot);
    if (current?.token === state.token) {
      try {
        localStorage.removeItem(slotKey(state.slot));
      } catch {
        // ignore
      }
    }
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) {
      check(true);
    }
  });
}

/** Slot desta aba (reserva na primeira chamada). */
export function getPainelTabSlot(): number {
  if (tabSlot) {
    return tabSlot.slot;
  }
  const now = Date.now();
  const slot = pickPainelTabSlot(now);
  const state: TabSlotState = { slot, token: randomClientId(), since: now };
  tabSlot = state;
  writeClaim(state, now);
  try {
    sessionStorage.setItem(SLOT_SESSION_KEY, String(slot));
  } catch {
    // ignore
  }
  startSlotKeeper(state);
  return slot;
}

/** Só para testes: esquece o slot reservado desta aba. */
export function resetPainelTabSlotForTests(): void {
  tabSlot = null;
}

/** clientId efetivo do runtime: espelho da URL ou identidade desta aba. */
export function resolvePainelRuntimeClientId(): {
  clientId: string;
  mirroring: boolean;
  slot: number;
} {
  const mirror = readPainelMirrorClientId();
  if (mirror) {
    return { clientId: mirror, mirroring: true, slot: 1 };
  }
  const slot = getPainelTabSlot();
  return {
    clientId: painelClientIdForSlot(getPainelClientId(), slot),
    mirroring: false,
    slot,
  };
}

export function isPainelConfigUpdateMessage(
  data: unknown,
  clientId: string,
): data is {
  type: "painel_config_update";
  target_client_id?: string;
  payload?: unknown;
  sector?: string;
} {
  if (!data || typeof data !== "object") {
    return false;
  }
  const message = data as {
    type?: string;
    target_client_id?: string;
    payload?: unknown;
    sector?: string;
  };
  if (message.type !== "painel_config_update") {
    return false;
  }
  return String(message.target_client_id || "").trim() === clientId;
}
