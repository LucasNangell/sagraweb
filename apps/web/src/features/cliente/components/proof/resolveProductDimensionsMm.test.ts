import { describe, expect, it } from "vitest";

import { PAPELARIA_MOCKUP_CONFIGS } from "@/features/papelaria/mockup";

import {
  formatDimensionMm,
  resolveProductDimensionsMm,
  resolveProofMockupDimensionsMm,
} from "./resolveProductDimensionsMm";

describe("resolveProductDimensionsMm", () => {
  it("usa dimensões fechadas quando existem", () => {
    expect(
      resolveProductDimensionsMm({
        larguraAbertaMm: 210,
        alturaAbertaMm: 296,
        larguraFechadaMm: 105,
        alturaFechadaMm: 148,
      }),
    ).toEqual({ widthMm: 105, heightMm: 148 });
  });

  it("cai para dimensões abertas quando fechadas não existem", () => {
    expect(
      resolveProductDimensionsMm({
        larguraAbertaMm: 90,
        alturaAbertaMm: 50,
      }),
    ).toEqual({ widthMm: 90, heightMm: 50 });
  });
});

describe("resolveProofMockupDimensionsMm", () => {
  it("Bloco A5 com JSON de folha A4 exibe 148x210", () => {
    expect(
      resolveProofMockupDimensionsMm({
        produto: "Bloco A5",
        arquivoModelo: "BlocoA5.cdr",
        pageCount: 1,
        mockupConfigJson: JSON.stringify(PAPELARIA_MOCKUP_CONFIGS.folha_a4_simples),
      }),
    ).toEqual({ widthMm: 148, heightMm: 210 });
  });

  it("Timbrado A4 mantém 210x297 do próprio preset", () => {
    expect(
      resolveProofMockupDimensionsMm({
        produto: "Timbrado A4",
        arquivoModelo: "TimbradoA4.cdr",
        pageCount: 1,
        mockupConfigJson: JSON.stringify(PAPELARIA_MOCKUP_CONFIGS.folha_a4_simples),
      }),
    ).toEqual({ widthMm: 210, heightMm: 297 });
  });

  it("tamanho editado no JSON continua valendo mesmo com match de outro produto", () => {
    const pasta = {
      ...PAPELARIA_MOCKUP_CONFIGS.cartao_duplo_retrato_lateral,
      larguraAbertaMm: 220,
      alturaAbertaMm: 310,
      larguraFechadaMm: 220,
      alturaFechadaMm: 310,
    };
    expect(
      resolveProofMockupDimensionsMm({
        produto: "Pasta Avulso c/ Bolso",
        arquivoModelo: "PastaCBolso.cdr",
        pageCount: 1,
        mockupConfigJson: JSON.stringify(pasta),
      }),
    ).toEqual({ widthMm: 220, heightMm: 310 });
  });

  it("cartão de visita com medida própria do modelo não volta ao preset 90x50", () => {
    const visita = {
      ...PAPELARIA_MOCKUP_CONFIGS.cartao_visita_frente,
      larguraAbertaMm: 85,
      alturaAbertaMm: 50,
      larguraFechadaMm: 85,
      alturaFechadaMm: 50,
    };
    expect(
      resolveProofMockupDimensionsMm({
        produto: "Ct Visita",
        arquivoModelo: "CtVisita.cdr",
        pageCount: 1,
        mockupConfigJson: JSON.stringify(visita),
      }),
    ).toEqual({ widthMm: 85, heightMm: 50 });
  });
});

describe("formatDimensionMm", () => {
  it("formata inteiros e decimais", () => {
    expect(formatDimensionMm(90)).toBe("90");
    expect(formatDimensionMm(90.5)).toBe("90.5");
    expect(formatDimensionMm(0)).toBe("—");
  });
});
