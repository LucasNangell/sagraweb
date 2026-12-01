import { beforeEach, describe, expect, it } from "vitest";

import {
  applyOsListClick,
  describeOsList,
  resolveOsListSelectionMode,
  type OsListSelectionState,
} from "./osListMultiselect";
import { selectedOsList, useOsSelectionStore } from "./osSelectionStore";
import type { OsSearchRow } from "./types";

function os(nr_os: number, extra: Partial<OsSearchRow> = {}): OsSearchRow {
  return { ano: 2026, nr_os, ...extra } as OsSearchRow;
}

const lista = [os(1), os(2), os(3), os(4), os(5)];
const nros = (rows: OsSearchRow[]) => rows.map((r) => r.nr_os);
const inicial = (sel: OsSearchRow | null): OsListSelectionState => ({
  selected: sel,
  multi: [],
  anchorKey: sel ? `${sel.ano}-${sel.nr_os}` : null,
});

describe("resolveOsListSelectionMode", () => {
  it("Ctrl/Meta alterna, Shift faz intervalo, sem modificador é simples", () => {
    expect(resolveOsListSelectionMode({ ctrlKey: true, metaKey: false, shiftKey: false })).toBe("toggle");
    expect(resolveOsListSelectionMode({ ctrlKey: false, metaKey: true, shiftKey: false })).toBe("toggle");
    expect(resolveOsListSelectionMode({ ctrlKey: true, metaKey: false, shiftKey: true })).toBe("range");
    expect(resolveOsListSelectionMode({ ctrlKey: false, metaKey: false, shiftKey: false })).toBeNull();
  });
});

describe("applyOsListClick", () => {
  it("Ctrl + clique junta à OS já selecionada", () => {
    const r = applyOsListClick(inicial(os(2)), os(4), "toggle", lista);
    expect(nros(r.multi)).toEqual([2, 4]);
    expect(r.selected?.nr_os).toBe(4);
  });

  it("Ctrl + clique numa selecionada remove; sobrando uma volta à seleção simples", () => {
    const dois = applyOsListClick(inicial(os(2)), os(4), "toggle", lista);
    const r = applyOsListClick(dois, os(4), "toggle", lista);
    expect(r.multi).toEqual([]);
    expect(r.selected?.nr_os).toBe(2);
  });

  it("Shift + clique seleciona o intervalo desde a âncora", () => {
    const r = applyOsListClick(inicial(os(2)), os(5), "range", lista);
    expect(nros(r.multi)).toEqual([2, 3, 4, 5]);
    const back = applyOsListClick(r, os(1), "range", lista);
    expect(nros(back.multi)).toEqual([1, 2]);
  });

  it("Sub OS não entra na seleção múltipla", () => {
    const sub = os(3, { kind: "sub_os", is_sub_os: true, sub_os_id: 9 });
    const r = applyOsListClick(inicial(os(2)), sub, "toggle", [...lista, sub]);
    expect(r.multi).toEqual([]);
    expect(r.selected?.is_sub_os).toBe(true);
    const range = applyOsListClick(inicial(os(1)), os(5), "range", [os(1), sub, os(5)]);
    expect(nros(range.multi)).toEqual([1, 5]);
  });

  it("descreve a lista resumida", () => {
    expect(describeOsList([os(1), os(2)])).toBe("1/2026, 2/2026");
    expect(describeOsList(lista, 2)).toBe("1/2026, 2/2026 e mais 3");
  });
});

describe("useOsSelectionStore", () => {
  beforeEach(() => useOsSelectionStore.getState().setSelected(null));

  it("clique simples descarta a seleção múltipla", () => {
    const st = useOsSelectionStore.getState();
    st.setSelected(os(1));
    st.clickListRow(os(3), "toggle", lista);
    expect(nros(useOsSelectionStore.getState().multi)).toEqual([1, 3]);
    expect(nros(selectedOsList(useOsSelectionStore.getState()))).toEqual([1, 3]);
    useOsSelectionStore.getState().setSelected(os(5));
    expect(useOsSelectionStore.getState().multi).toEqual([]);
    expect(nros(selectedOsList(useOsSelectionStore.getState()))).toEqual([5]);
  });

  it("poda as OS que saíram da lista", () => {
    const st = useOsSelectionStore.getState();
    st.setSelected(os(1));
    st.clickListRow(os(4), "range", lista);
    expect(nros(useOsSelectionStore.getState().multi)).toEqual([1, 2, 3, 4]);
    useOsSelectionStore.getState().pruneMulti([os(2), os(4), os(5)]);
    expect(nros(useOsSelectionStore.getState().multi)).toEqual([2, 4]);
    expect(useOsSelectionStore.getState().selected?.nr_os).toBe(4);
    useOsSelectionStore.getState().pruneMulti([os(2)]);
    expect(useOsSelectionStore.getState().multi).toEqual([]);
    expect(useOsSelectionStore.getState().selected?.nr_os).toBe(2);
  });
});
