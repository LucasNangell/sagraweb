import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getVisibleContextMenuItems } from "../contextMenuActions";
import { useOsSelectionStore } from "../osSelectionStore";
import type { OsSearchRow } from "../types";
import { OsRowContextMenu } from "./OsContextMenu";

vi.mock("@/api/hooks/useOsPath", () => ({ useOsPathMutation: () => ({ mutateAsync: vi.fn() }) }));
vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({
    can: () => true,
    isReady: true,
    contextMenuForRow: (row: OsSearchRow) => getVisibleContextMenuItems(() => true, row),
  }),
}));

const row = { ano: 2026, nr_os: 2532 } as OsSearchRow;

describe("menu de contexto da lista de OS", () => {
  beforeEach(() => useOsSelectionStore.setState({ multi: [], selected: null }));

  it("mostra as ações restantes para uma OS", () => {
    render(<OsRowContextMenu row={row} onSelectRow={vi.fn()}><button>linha</button></OsRowContextMenu>);
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));

    for (const label of ["Nova OS", "Duplicar OS", "Editar OS", "Detalhes da OS", "Vincular OS", "Impressos", "Mover Pastas", "Orçamento"]) {
      expect(screen.queryByText(label)).not.toBeInTheDocument();
    }
    expect(screen.getByText("Histórico")).toBeInTheDocument();
    expect(screen.getByText("Imprimir Ficha")).toBeInTheDocument();
    expect(screen.getByText("Separador")).toBeInTheDocument();
  });

  it("mantém as ações em lote sem o submenu Impressos", () => {
    useOsSelectionStore.setState({ multi: [row, { ...row, nr_os: 2533 }] });
    render(<OsRowContextMenu row={row} onSelectRow={vi.fn()}><button>linha</button></OsRowContextMenu>);
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));

    expect(screen.queryByText("Impressos")).not.toBeInTheDocument();
    expect(screen.getByText("Lançar andamento")).toBeInTheDocument();
    expect(screen.getByText("Imprimir Fichas")).toBeInTheDocument();
    expect(screen.getByText("Limpar seleção")).toBeInTheDocument();
  });
});
