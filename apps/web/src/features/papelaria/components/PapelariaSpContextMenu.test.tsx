import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render as rtlRender, screen } from "@testing-library/react";
import type { ReactElement } from "react";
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

const cdrPathMock = vi.fn();
vi.mock("@/api/papelaria", () => ({
  fetchPapelariaCdrPath: (...a: unknown[]) => cdrPathMock(...a),
}));

import { PapelariaSpContextMenu } from "./PapelariaSpContextMenu";

function render(ui: ReactElement) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return rtlRender(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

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
    cdrPathMock.mockReset();
    cdrPathMock.mockResolvedValue({ filename: "", files: [] });
  });

  it("com Corel na pasta troca Gerar Corel por Gerar prova do Corel", async () => {
    cdrPathMock.mockResolvedValue({
      filename: "x-BaseSefoc.cdr",
      files: [{ filename: "x-BaseSefoc.cdr", relative_path: "Sefoc/x-BaseSefoc.cdr", mtime: 1 }],
    });
    render(
      <PapelariaSpContextMenu row={row()} onSelect={vi.fn()}>
        <button type="button">linha</button>
      </PapelariaSpContextMenu>,
    );
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));
    const item = await screen.findByTestId("papelaria-sp-ctx-gerar-prova-corel");
    expect(item).toHaveTextContent("Gerar prova do Corel");
    expect(screen.queryByTestId("papelaria-sp-ctx-gerar-corel")).toBeNull();
    fireEvent.click(item);
    expect(peekPapelariaSpAction()).toEqual({ action: "gerar-prova-corel", ano: 2026, nro: 6001 });
  });

  it("sem Corel na pasta mantém Gerar Corel", async () => {
    render(
      <PapelariaSpContextMenu row={row()} onSelect={vi.fn()}>
        <button type="button">linha</button>
      </PapelariaSpContextMenu>,
    );
    fireEvent.contextMenu(screen.getByRole("button", { name: "linha" }));
    expect(await screen.findByTestId("papelaria-sp-ctx-gerar-corel")).toHaveTextContent("Gerar Corel");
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
