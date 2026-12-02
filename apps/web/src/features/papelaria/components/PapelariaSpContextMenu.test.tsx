import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { OsSearchRow } from "@/features/os/types";
import {
  clearPapelariaSpAction,
  peekPapelariaSpAction,
} from "../papelariaPendingSpAction";

const canMock = vi.fn(() => true);
vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({ can: canMock, isReady: true }),
}));

vi.mock("@/features/os/osSelectionStore", () => ({
  useOsSelectionStore: (sel: (s: { setSelected: () => void }) => unknown) =>
    sel({ setSelected: vi.fn() }),
}));

import { PapelariaSpContextMenu } from "./PapelariaSpContextMenu";

function row(over: Partial<OsSearchRow> = {}): OsSearchRow {
  return {
    ano: 2026,
    nr_os: 6001,
    produto: "Timbrado A4",
    solicitante: "Fulano",
    situacao: "Aguard. Juntada",
    ...over,
  } as OsSearchRow;
}

describe("PapelariaSpContextMenu", () => {
  beforeEach(() => {
    clearPapelariaSpAction();
    canMock.mockReset();
    canMock.mockReturnValue(true);
  });

  it("mostra Imposição para Timbrado A4 e enfileira a ação", () => {
    const onSelect = vi.fn();
    render(
      <PapelariaSpContextMenu row={row()} onSelect={onSelect}>
        <button type="button">linha</button>
      </PapelariaSpContextMenu>,
    );
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));
    expect(screen.getByTestId("papelaria-sp-ctx-imposicao")).toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-sp-ctx-timbrado-digital")).toBeNull();
    expect(screen.getByTestId("papelaria-sp-ctx-print")).toHaveTextContent(
      "Imprimir Ficha",
    );
    fireEvent.click(screen.getByTestId("papelaria-sp-ctx-imposicao"));
    expect(onSelect).toHaveBeenCalled();
    expect(peekPapelariaSpAction()).toEqual({
      action: "imposicao",
      ano: 2026,
      nro: 6001,
    });
  });

  it("mostra Timb A4 Digital no lugar de Imposição", () => {
    render(
      <PapelariaSpContextMenu
        row={row({ produto: "Timbrado A4 (Digital)" })}
        onSelect={vi.fn()}
      >
        <button type="button">linha</button>
      </PapelariaSpContextMenu>,
    );
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));
    expect(screen.getByTestId("papelaria-sp-ctx-timbrado-digital")).toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-sp-ctx-imposicao")).toBeNull();
  });
});
