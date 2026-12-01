import { create } from "zustand";

import { applyOsListClick, type OsListSelectionMode } from "./osListMultiselect";
import { normalizeOsSelection } from "./osTableRows";
import type { OsSearchRow } from "./types";

interface OsSelectionState {
  /** OS principal (detalhes, modais de uma OS). */
  selected: OsSearchRow | null;
  /** Seleção múltipla da lista da home (Ctrl/Shift). Vazia = seleção simples. */
  multi: OsSearchRow[];
  /** Âncora do Shift na lista. */
  anchorKey: string | null;
  /** Seleção simples: descarta a múltipla. */
  setSelected: (row: OsSearchRow | null) => void;
  /** Clique com Ctrl (toggle) ou Shift (intervalo) na lista. */
  clickListRow: (
    row: OsSearchRow,
    mode: OsListSelectionMode,
    allRows: readonly OsSearchRow[],
  ) => void;
  /** Mantém só as OS ainda presentes na lista. */
  pruneMulti: (allRows: readonly OsSearchRow[]) => void;
  clearMulti: () => void;
}

export const useOsSelectionStore = create<OsSelectionState>((set, get) => ({
  selected: null,
  multi: [],
  anchorKey: null,
  setSelected: (row) => {
    const next = row ? normalizeOsSelection(row) : null;
    set({
      selected: next,
      multi: [],
      anchorKey: next && !next.is_sub_os ? `${next.ano}-${next.nr_os}` : null,
    });
  },
  clickListRow: (row, mode, allRows) => {
    const state = get();
    set(
      applyOsListClick(
        {
          selected: state.selected,
          multi: state.multi,
          anchorKey: state.anchorKey,
        },
        row,
        mode,
        allRows,
      ),
    );
  },
  pruneMulti: (allRows) => {
    const { multi, selected } = get();
    if (multi.length === 0) return;
    const present = new Set(allRows.map((r) => `${r.ano}-${r.nr_os}`));
    const kept = multi.filter((r) => present.has(`${r.ano}-${r.nr_os}`));
    if (kept.length === multi.length) return;
    if (kept.length >= 2) {
      const primaryKept =
        selected && kept.some((r) => r.ano === selected.ano && r.nr_os === selected.nr_os);
      set({ multi: kept, selected: primaryKept ? selected : kept[kept.length - 1]! });
      return;
    }
    set({ multi: [], selected: kept[0] ?? selected });
  },
  clearMulti: () => {
    if (get().multi.length === 0) return;
    set({ multi: [] });
  },
}));

/** Lista de OS selecionadas (múltipla ou a simples). */
export function selectedOsList(state: {
  selected: OsSearchRow | null;
  multi: OsSearchRow[];
}): OsSearchRow[] {
  if (state.multi.length > 0) return state.multi;
  return state.selected && !state.selected.is_sub_os ? [state.selected] : [];
}
