import { nextHistorySelectionRows } from "./osHistoryMultiselect";
import { isSubOsRow, normalizeOsSelection, osRowKey } from "./osTableRows";
import type { OsSearchRow } from "./types";

/**
 * Multiseleção da lista da home (substitui a "Lista Auxiliar" do Access):
 * - Ctrl/Meta + clique inclui ou remove a OS;
 * - Shift + clique seleciona o intervalo a partir da âncora.
 * Linhas de Sub OS não entram na seleção múltipla.
 */
export type OsListSelectionMode = "toggle" | "range";

export interface OsListSelectionState {
  selected: OsSearchRow | null;
  multi: OsSearchRow[];
  anchorKey: string | null;
}

function currentSet(state: OsListSelectionState): OsSearchRow[] {
  if (state.multi.length > 0) return state.multi;
  if (state.selected && !isSubOsRow(state.selected)) return [state.selected];
  return [];
}

export function applyOsListClick(
  state: OsListSelectionState,
  clicked: OsSearchRow,
  mode: OsListSelectionMode,
  allRows: readonly OsSearchRow[],
): OsListSelectionState {
  const row = normalizeOsSelection(clicked);
  if (isSubOsRow(row)) {
    return { selected: row, multi: [], anchorKey: null };
  }
  const mainRows = allRows.filter((r) => !isSubOsRow(r));
  const current = currentSet(state);
  const anchorKey =
    state.anchorKey ?? (current.length > 0 ? osRowKey(current[current.length - 1]!) : null);
  const result = nextHistorySelectionRows(current, row, osRowKey, mode, {
    allRows: mainRows,
    anchorKey,
  });
  const rows = result.rows.map(normalizeOsSelection);
  if (rows.length === 0) {
    return { selected: null, multi: [], anchorKey: null };
  }
  if (rows.length === 1) {
    return { selected: rows[0]!, multi: [], anchorKey: result.nextAnchorKey };
  }
  const clickedKey = osRowKey(row);
  const clickedIn = rows.find((r) => osRowKey(r) === clickedKey);
  return {
    selected: clickedIn ?? rows[rows.length - 1]!,
    multi: rows,
    anchorKey: result.nextAnchorKey,
  };
}

export function resolveOsListSelectionMode(event: {
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
}): OsListSelectionMode | null {
  if (event.shiftKey) return "range";
  if (event.ctrlKey || event.metaKey) return "toggle";
  return null;
}

export function multiSelectionKeys(rows: readonly OsSearchRow[]): Set<string> {
  return new Set(rows.map(osRowKey));
}

/** Rótulo curto "1932/2026, 1933/2026 e mais 3". */
export function describeOsList(rows: readonly OsSearchRow[], max = 3): string {
  const labels = rows.slice(0, max).map((r) => `${r.nr_os}/${r.ano}`);
  const resto = rows.length - labels.length;
  return resto > 0 ? `${labels.join(", ")} e mais ${resto}` : labels.join(", ");
}
