import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { homeTestIds } from "@/lib/testId";

import { abrirImpresso } from "../utils/impressoReportUrl";
import { OsImpressosHost } from "./OsImpressosHost";

const perms = new Set<string>();
const toastWarning = vi.fn();

vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({ can: (k: string) => perms.has(k) }),
}));

vi.mock("@/components/ui/toastStore", () => ({
  toast: {
    warning: (...args: unknown[]) => toastWarning(...args),
    error: vi.fn(),
    success: vi.fn(),
  },
}));

vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => `/api${path}`,
}));

function iframeSrc(): string {
  const iframe = document.querySelector("iframe");
  return iframe?.getAttribute("src") ?? "";
}

describe("OsImpressosHost", () => {
  beforeEach(() => {
    perms.clear();
    toastWarning.mockReset();
    window.localStorage.clear();
  });

  it("abre o visualizador do impresso pedido", () => {
    perms.add("ctx_imprimir_boneca_rs");
    render(<OsImpressosHost />);
    act(() => abrirImpresso("boneca_rs", [{ ano: 2026, nro: 1932 }]));
    expect(iframeSrc()).toBe("/api/reports/impressos/boneca_rs?os=2026-1932");
    expect(screen.getByRole("dialog", { name: /Boneca - RS CGRAF — OS 1932\/2026/ })).toBeTruthy();
    expect(screen.getByText("Gerando impresso…")).toBeTruthy();
  });

  it("bloqueia sem a permissão do tipo", () => {
    perms.add("ctx_imprimir_ficha");
    render(<OsImpressosHost />);
    act(() => abrirImpresso("checklist", [{ ano: 2026, nro: 1 }]));
    expect(document.querySelector("iframe")).toBeNull();
    expect(toastWarning).toHaveBeenCalledWith("Você não tem permissão para esta ação.");
  });

  it("Guia pede Encaminhado por / Local destino e lembra os valores", () => {
    perms.add("ctx_imprimir_guia");
    const { unmount } = render(<OsImpressosHost />);
    act(() =>
      abrirImpresso("guia", [
        { ano: 2026, nro: 1 },
        { ano: 2026, nro: 2 },
      ]),
    );
    expect(document.querySelector("iframe")).toBeNull();
    expect(screen.getByText("2 OS selecionadas.")).toBeTruthy();
    fireEvent.change(screen.getByTestId(homeTestIds.osImpressoGuiaEncaminhado), {
      target: { value: "SEFOC" },
    });
    fireEvent.change(screen.getByTestId(homeTestIds.osImpressoGuiaPara), {
      target: { value: "SECOG" },
    });
    fireEvent.click(screen.getByTestId(homeTestIds.osImpressoGuiaConfirmar));
    expect(iframeSrc()).toBe(
      "/api/reports/impressos/guia?os=2026-1&os=2026-2&encaminhado_por=SEFOC&para=SECOG",
    );
    unmount();

    render(<OsImpressosHost />);
    act(() => abrirImpresso("guia", [{ ano: 2026, nro: 3 }]));
    expect(
      (screen.getByTestId(homeTestIds.osImpressoGuiaEncaminhado) as HTMLInputElement).value,
    ).toBe("SEFOC");
    expect((screen.getByTestId(homeTestIds.osImpressoGuiaPara) as HTMLInputElement).value).toBe(
      "SECOG",
    );
  });

  it("recusa lista vazia", () => {
    perms.add("ctx_imprimir_checklist");
    render(<OsImpressosHost />);
    act(() => abrirImpresso("checklist", []));
    expect(document.querySelector("iframe")).toBeNull();
    expect(toastWarning).toHaveBeenCalledWith("Selecione ao menos uma OS.");
  });
});
