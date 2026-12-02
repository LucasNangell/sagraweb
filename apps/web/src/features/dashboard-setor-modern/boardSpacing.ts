import { normalizeDashboardSpaceAfter } from "@/features/dashboard-setor/normalizeConfig";
import type { DashboardColumnConfig } from "@/features/dashboard-setor/types";

/** Posições explícitas deixam a coluna vazia sem conteúdo, cabeçalho ou foco. */
export function buildBoardSpacing(columns: DashboardColumnConfig[]) {
  let nextTrack = 1;
  const tracks: string[] = [];
  const positions: string[] = [];
  let hasSpacing = false;
  const defaultGap = "var(--sm-board-gap, clamp(0.5rem, 1vw, 1.5rem))";
  for (const [index, column] of columns.entries()) {
    const rawCount = column.displayColumns;
    const count =
      typeof rawCount === "number" && Number.isFinite(rawCount)
        ? Math.min(5, Math.max(1, Math.floor(rawCount)))
        : 1;
    positions.push(`${nextTrack} / span ${count * 2 - 1}`);
    for (let part = 0; part < count; part += 1) {
      tracks.push("minmax(130px, 1fr)");
      nextTrack += 1;
      if (part < count - 1) {
        tracks.push(defaultGap);
        nextTrack += 1;
      }
    }
    if (index < columns.length - 1) {
      const space = normalizeDashboardSpaceAfter(column.spaceAfter);
      tracks.push(space > 0 ? `${space}px` : defaultGap);
      nextTrack += 1;
      if (space > 0) hasSpacing = true;
    }
  }
  return { hasSpacing, tracks: tracks.join(" "), positions };
}
