import { normalizeCardStyle } from "@/features/dashboard-setor-modern/cardStyle";

import { DEFAULT_DASHBOARD_CONFIG, INBOX_COLUMN_SOURCE } from "./constants";
import {
  normalizeNotificationSound,
  normalizeNotificationSounds,
} from "./notificationSounds";
import type {
  DashboardCardLaunch,
  DashboardColumnConfig,
  DashboardConfig,
  DashboardTheme,
} from "./types";

export const DASHBOARD_SPACE_AFTER_MAX = 1000;

export function normalizeDashboardSpaceAfter(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value)) return 0;
  return Math.min(DASHBOARD_SPACE_AFTER_MAX, Math.max(0, Math.round(value)));
}

function normalizeColumn(
  col: Partial<DashboardColumnConfig>,
  index: number,
): DashboardColumnConfig {
  const sector = typeof col.sector === "string" ? col.sector.trim() : "";
  const isInbox = col.source === INBOX_COLUMN_SOURCE;
  const headerBg = asThemeColor(col.headerBg);
  const headerBg2 = asThemeColor(col.headerBg2);
  const count = typeof col.displayColumns === "number" && Number.isFinite(col.displayColumns)
    ? Math.min(5, Math.max(1, Math.floor(col.displayColumns)))
    : 1;
  const spaceAfter = normalizeDashboardSpaceAfter(col.spaceAfter);
  return {
    id: col.id || `col_${index + 1}`,
    title: col.title || `Coluna ${index + 1}`,
    statuses: Array.isArray(col.statuses) ? col.statuses : [],
    ...(sector && !isInbox ? { sector } : {}),
    ...(col.hideWhenEmpty === true ? { hideWhenEmpty: true } : {}),
    ...(count > 1 ? { displayColumns: count } : {}),
    ...(spaceAfter > 0 ? { spaceAfter } : {}),
    ...(isInbox ? { source: INBOX_COLUMN_SOURCE } : {}),
    ...(headerBg ? { headerBg } : {}),
    ...(headerBg && headerBg2 ? { headerBg2 } : {}),
  };
}

export function normalizeDashboardColumns(
  columns: Partial<DashboardColumnConfig>[] | undefined,
): DashboardColumnConfig[] {
  const source =
    columns && columns.length > 0
      ? columns
      : DEFAULT_DASHBOARD_CONFIG.columns;
  return source.map((col, index) => normalizeColumn(col, index));
}

const DEFAULT_CARD_GAP = 8;

function asThemeColor(value: unknown): string {
  const text = String(value ?? "").trim();
  return /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(text)
    ? text
    : "";
}

function asCardGap(value: unknown): number | undefined {
  const n = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(n)) {
    return undefined;
  }
  return Math.min(48, Math.max(0, Math.round(n)));
}

export function normalizeDashboardTheme(
  raw: unknown,
): DashboardTheme | undefined {
  if (!raw || typeof raw !== "object") {
    return undefined;
  }
  const parsed = raw as DashboardTheme;
  const cardGap = asCardGap(parsed.cardGap);
  const pageBg = asThemeColor(parsed.pageBg);
  const columnBg = asThemeColor(parsed.columnBg);
  const headerBg = asThemeColor(parsed.headerBg);
  const headerBg2 = asThemeColor(parsed.headerBg2);
  const theme: DashboardTheme = {
    ...(cardGap != null && cardGap !== DEFAULT_CARD_GAP ? { cardGap } : {}),
    ...(pageBg ? { pageBg } : {}),
    ...(columnBg ? { columnBg } : {}),
    ...(headerBg ? { headerBg } : {}),
    ...(headerBg2 ? { headerBg2 } : {}),
  };
  return Object.keys(theme).length > 0 ? theme : undefined;
}

export const DASHBOARD_HEADER_TITLE_MAX = 120;

/** Título do header informado pelo admin (trim + limite); vazio = padrão. */
export function normalizeDashboardHeaderTitle(raw: unknown): string {
  if (typeof raw !== "string") {
    return "";
  }
  return raw.trim().slice(0, DASHBOARD_HEADER_TITLE_MAX);
}

/** Texto exibido no header: título personalizado ou “OPs na {setor}”. */
export function resolveDashboardHeading(
  config: Pick<DashboardConfig, "sector" | "headerTitle">,
): string {
  return (
    normalizeDashboardHeaderTitle(config.headerTitle) ||
    `OPs na ${config.sector}`
  );
}

/** Omitido ou qualquer valor que não seja `false` mantém o relógio visível. */
export function showsAndamentoTime(
  config: Pick<DashboardConfig, "showAndamentoTime">,
): boolean {
  return config.showAndamentoTime !== false;
}

export function normalizeDashboardCardLaunch(
  raw: unknown,
): DashboardCardLaunch | undefined {
  if (!raw || typeof raw !== "object") return undefined;
  const value = raw as Partial<DashboardCardLaunch>;
  if (value.enabled !== true) return undefined;
  return {
    enabled: true,
    identityMode: value.identityMode === "ponto" ? "ponto" : "face",
  };
}

export function normalizeDashboardConfigFromRemote(
  remote: unknown,
  fallbackSector?: string | null,
): DashboardConfig {
  const parsed = (remote ?? {}) as Partial<DashboardConfig>;
  const columns = normalizeDashboardColumns(parsed.columns);
  const cardStyle = normalizeCardStyle(parsed.cardStyle);
  const theme = normalizeDashboardTheme(parsed.theme);
  const notificationSound = normalizeNotificationSound(parsed.notificationSound);
  const notificationSounds = normalizeNotificationSounds(
    parsed.notificationSounds,
  );
  const headerTitle = normalizeDashboardHeaderTitle(parsed.headerTitle);
  const cardLaunch = normalizeDashboardCardLaunch(parsed.cardLaunch);
  const rawTerminal = parsed.terminalConsulta;
  const defaults = ["F1", "F2", "F3"];
  const used = new Set<string>();
  const keys = [rawTerminal?.titulo, rawTerminal?.solicitante, rawTerminal?.numero].map((key) => {
    const value = typeof key === "string" && /^F(?:[1-9]|1[0-2])$/.test(key) && !used.has(key)
      ? key : defaults.find((candidate) => !used.has(candidate)) ?? "F1";
    used.add(value);
    return value;
  });
  const terminalConsulta = rawTerminal ? {
    enabled: rawTerminal.enabled === true,
    titulo: keys[0]!, solicitante: keys[1]!, numero: keys[2]!,
  } : undefined;
  return {
    sector:
      parsed.sector ||
      fallbackSector ||
      DEFAULT_DASHBOARD_CONFIG.sector,
    ...(headerTitle ? { headerTitle } : {}),
    columnCount: columns.length,
    columns,
    ...(parsed.showAndamentoTime === false ? { showAndamentoTime: false } : {}),
    ...(cardStyle ? { cardStyle } : {}),
    ...(theme ? { theme } : {}),
    ...(notificationSound ? { notificationSound } : {}),
    ...(notificationSounds ? { notificationSounds } : {}),
    ...(cardLaunch ? { cardLaunch } : {}),
    ...(terminalConsulta ? { terminalConsulta } : {}),
  };
}
