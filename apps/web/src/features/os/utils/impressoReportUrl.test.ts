import { afterEach, describe, expect, it, vi } from "vitest";

import {
  IMPRESSOS,
  IMPRESSO_EVENT,
  abrirImpresso,
  buildImpressoUrl,
  impressoInfo,
  normalizarItens,
} from "./impressoReportUrl";

vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => `/api${path}`,
}));

describe("impressoReportUrl", () => {
  afterEach(() => vi.restoreAllMocks());

  it("cada impresso tem a própria permissão da categoria Impressos", () => {
    expect(IMPRESSOS.map((i) => [i.tipo, i.permission])).toEqual([
      ["checklist", "ctx_imprimir_checklist"],
      ["guia", "ctx_imprimir_guia"],
      ["boneca_ficha", "ctx_imprimir_boneca_ficha"],
      ["boneca_rs", "ctx_imprimir_boneca_rs"],
    ]);
    expect(impressoInfo("guia").titulo).toBe("Guia SECOG/SEDIR");
  });

  it("normaliza itens: descarta inválidos e duplicadas, mantém a ordem", () => {
    expect(
      normalizarItens([
        { ano: 2026, nro: 1932 },
        { ano: 2026, nro: 1921 },
        { ano: 2026, nro: 1932 },
        { ano: 2026, nro: 0 },
        { ano: Number.NaN, nro: 5 },
      ]),
    ).toEqual([
      { ano: 2026, nro: 1932 },
      { ano: 2026, nro: 1921 },
    ]);
  });

  it("monta a URL com uma OS por parâmetro", () => {
    expect(
      buildImpressoUrl({
        tipo: "boneca_rs",
        itens: [
          { ano: 2026, nro: 1932 },
          { ano: 2025, nro: 7 },
        ],
      }),
    ).toBe("/api/reports/impressos/boneca_rs?os=2026-1932&os=2025-7");
  });

  it("só a Guia envia encaminhado_por / para", () => {
    const guia = buildImpressoUrl({
      tipo: "guia",
      itens: [{ ano: 2026, nro: 1 }],
      encaminhadoPor: " SEFOC ",
      para: "SECOG & SEDIR",
    });
    expect(guia).toBe(
      "/api/reports/impressos/guia?os=2026-1&encaminhado_por=SEFOC&para=SECOG+%26+SEDIR",
    );
    const chk = buildImpressoUrl({
      tipo: "checklist",
      itens: [{ ano: 2026, nro: 1 }],
      encaminhadoPor: "X",
      para: "Y",
    });
    expect(chk).toBe("/api/reports/impressos/checklist?os=2026-1");
  });

  it("abrirImpresso dispara o evento do host", () => {
    const handler = vi.fn();
    window.addEventListener(IMPRESSO_EVENT, handler);
    abrirImpresso("checklist", [{ ano: 2026, nro: 3 }]);
    window.removeEventListener(IMPRESSO_EVENT, handler);
    expect(handler).toHaveBeenCalledTimes(1);
    const ev = handler.mock.calls[0]?.[0] as CustomEvent;
    expect(ev.detail).toEqual({ tipo: "checklist", itens: [{ ano: 2026, nro: 3 }] });
  });
});
