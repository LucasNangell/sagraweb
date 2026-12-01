import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { homeTestIds } from "@/lib/testId";
import { abrirFichasLote } from "../utils/fichasLote";
import { OsFichasLoteHost } from "./OsFichasLoteHost";

const perms = new Set<string>();
const toastWarning = vi.fn();

vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({ can: (k: string) => perms.has(k) }),
}));
vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: <T,>(selector: (s: { user: { ponto: string } }) => T) =>
    selector({ user: { ponto: "6214" } }),
}));
vi.mock("@/lib/api", () => ({ apiUrl: (p: string) => `/api${p}` }));
vi.mock("@/components/ui/toastStore", () => ({
  toast: {
    warning: (...a: unknown[]) => toastWarning(...a),
    success: vi.fn(),
    error: vi.fn(),
  },
}));

const src = () => document.querySelector("iframe")?.getAttribute("src");

describe("OsFichasLoteHost", () => {
  beforeEach(() => {
    perms.clear();
    toastWarning.mockReset();
  });

  it("percorre as fichas das OS selecionadas", () => {
    perms.add("ctx_imprimir_ficha");
    render(<OsFichasLoteHost />);
    act(() =>
      abrirFichasLote([
        { ano: 2026, nro: 10 },
        { ano: 2026, nro: 11 },
      ]),
    );
    expect(src()).toBe("/api/reports/requisicao/2026/10?ponto=6214");
    expect(screen.getByText("1/2")).toBeTruthy();
    fireEvent.click(screen.getByTestId(homeTestIds.osFichasLoteNext));
    expect(src()).toBe("/api/reports/requisicao/2026/11?ponto=6214");
    expect(screen.getByTestId(homeTestIds.osFichasLoteNext)).toBeDisabled();
    fireEvent.click(screen.getByTestId(homeTestIds.osFichasLotePrev));
    expect(screen.getByText("1/2")).toBeTruthy();
  });

  it("exige a permissão de imprimir ficha", () => {
    render(<OsFichasLoteHost />);
    act(() => abrirFichasLote([{ ano: 2026, nro: 10 }]));
    expect(document.querySelector("iframe")).toBeNull();
    expect(toastWarning).toHaveBeenCalled();
  });
});
