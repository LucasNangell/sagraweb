import { act, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { homeTestIds } from "@/lib/testId";
import { useOsSelectionStore } from "../osSelectionStore";
import type { OsSearchRow } from "../types";
import { OsOrdersTable } from "./OsOrdersTable";

vi.mock("@/api/os", () => ({
  fetchSubOsList: vi.fn().mockResolvedValue([]),
}));

vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: <T,>(selector: (state: { user: { ponto: number } | null }) => T) =>
    selector({ user: { ponto: 999 } }),
}));

vi.mock("@/hooks/useUserPreferenceSync", () => ({
  useUserPreferenceSync: vi.fn(),
}));

vi.mock("./OsContextMenu", () => ({
  OsRowContextMenu: ({ children }: { children: ReactNode }) => children,
}));

vi.mock("@tanstack/react-virtual", () => ({
  useVirtualizer: ({ count }: { count: number }) => ({
    getVirtualItems: () =>
      Array.from({ length: count }, (_, index) => ({
        index,
        start: index * 28,
        end: (index + 1) * 28,
        size: 28,
        key: index,
      })),
    getTotalSize: () => count * 28,
  }),
}));

const rows: OsSearchRow[] = [1, 2, 3, 4].map((nr_os) => ({
  nr_os,
  ano: 2026,
  titulo: `OS ${nr_os}`,
}));

function Harness({ locked = false, lista = rows }: { locked?: boolean; lista?: OsSearchRow[] }) {
  const selected = useOsSelectionStore((s) => s.selected);
  const setSelected = useOsSelectionStore((s) => s.setSelected);
  return (
    <OsOrdersTable
      rows={lista}
      meta={{ page: 1, limit: 10, total_records: lista.length }}
      isLoading={false}
      isError={false}
      selectedRow={selected}
      onSelectRow={setSelected}
      onSortChange={vi.fn()}
      selectionLocked={locked}
    />
  );
}

function linha(nr: number): HTMLElement {
  return screen.getAllByTestId(homeTestIds.osTableRow(2026, nr))[0]!;
}

const multiNros = () => useOsSelectionStore.getState().multi.map((r) => r.nr_os);

describe("OsOrdersTable multiseleção", () => {
  beforeEach(() => {
    act(() => useOsSelectionStore.getState().setSelected(null));
  });

  it("Ctrl + clique seleciona várias OS e destaca as linhas", () => {
    render(<Harness />);
    fireEvent.click(linha(1));
    fireEvent.click(linha(3), { ctrlKey: true });
    expect(multiNros()).toEqual([1, 3]);
    expect(linha(1)).toHaveAttribute("aria-selected", "true");
    expect(linha(2)).toHaveAttribute("aria-selected", "false");
    expect(linha(3)).toHaveAttribute("aria-selected", "true");
    expect(screen.getByTestId(homeTestIds.osMultiSelectionInfo)).toHaveTextContent(
      "2 OS selecionadas",
    );
  });

  it("Shift + clique seleciona o intervalo; clique simples volta a uma OS", () => {
    render(<Harness />);
    fireEvent.click(linha(1));
    fireEvent.click(linha(4), { shiftKey: true });
    expect(multiNros()).toEqual([1, 2, 3, 4]);
    fireEvent.click(linha(2));
    expect(multiNros()).toEqual([]);
    expect(useOsSelectionStore.getState().selected?.nr_os).toBe(2);
    expect(screen.queryByTestId(homeTestIds.osMultiSelectionInfo)).toBeNull();
  });

  it("botão direito numa OS do grupo mantém a seleção múltipla", () => {
    render(<Harness />);
    fireEvent.click(linha(1));
    fireEvent.click(linha(2), { ctrlKey: true });
    fireEvent.contextMenu(linha(2));
    expect(multiNros()).toEqual([1, 2]);
    fireEvent.contextMenu(linha(4));
    expect(multiNros()).toEqual([]);
    expect(useOsSelectionStore.getState().selected?.nr_os).toBe(4);
  });

  it("limpar desfaz o grupo e seleção bloqueada ignora Ctrl", () => {
    const { rerender } = render(<Harness />);
    fireEvent.click(linha(1));
    fireEvent.click(linha(2), { ctrlKey: true });
    fireEvent.click(screen.getByTestId(homeTestIds.osMultiSelectionClear));
    expect(multiNros()).toEqual([]);
    rerender(<Harness locked />);
    fireEvent.click(linha(3), { ctrlKey: true });
    expect(multiNros()).toEqual([]);
  });

  it("poda as OS que saem da lista", () => {
    const { rerender } = render(<Harness />);
    fireEvent.click(linha(1));
    fireEvent.click(linha(3), { shiftKey: true });
    rerender(<Harness lista={[rows[1]!, rows[2]!]} />);
    expect(multiNros()).toEqual([2, 3]);
  });
});
