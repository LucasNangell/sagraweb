import { describe, expect, it } from "vitest";

import {
  escolherPresetPorPaginas,
  getPapelariaMockupConfig,
  mockupConfigMatchesRequest,
} from "./getPapelariaMockupConfig";
import { PAPELARIA_MOCKUP_CONFIGS } from "./papelariaMockupConfigs";

describe("escolherPresetPorPaginas", () => {
  const frente = PAPELARIA_MOCKUP_CONFIGS.cartao_visita_frente;
  const fv = PAPELARIA_MOCKUP_CONFIGS.cartao_visita_frente_verso;

  it("com 2+ paginas prefere maxPaginas >= 2", () => {
    expect(escolherPresetPorPaginas([frente, fv], true)?.id).toBe(
      "cartao_visita_frente_verso",
    );
  });

  it("com 1 pagina prefere maxPaginas <= 1", () => {
    expect(escolherPresetPorPaginas([frente, fv], false)?.id).toBe(
      "cartao_visita_frente",
    );
  });
});

describe("getPapelariaMockupConfig", () => {
  it("prioriza match por arquivoModelo", () => {
    const r = getPapelariaMockupConfig({
      arquivoModelo: "CtVisitaFV.cdr",
      produto: "Ct Duplo Retrato Lateral",
    });
    expect(r.config.id).toBe("cartao_visita_frente_verso");
    expect(r.isFallback).toBe(false);
  });

  it("CtVisita com 2 paginas usa frente e verso (nao so frente)", () => {
    const r = getPapelariaMockupConfig({
      arquivoModelo: "06600-CtVisita_BaseSefoc.cdr",
      produto: "Cartão de Visita",
      pageCount: 2,
    });
    expect(r.config.id).toBe("cartao_visita_frente_verso");
  });

  it("CtVisita com 1 pagina usa so frente", () => {
    const r = getPapelariaMockupConfig({
      arquivoModelo: "CtVisita.cdr",
      pageCount: 1,
    });
    expect(r.config.id).toBe("cartao_visita_frente");
  });

  it("produto generico Frente e Verso nao herda preset de cartao", () => {
    const r = getPapelariaMockupConfig({
      produto: "Folheto Frente e Verso",
      frenteVerso: "Frente e Verso",
      pageCount: 2,
    });
    expect(r.config.id).not.toBe("cartao_visita_frente_verso");
    expect(r.config.id).toBe("cartao_duplo_retrato_lateral");
    expect(r.isFallback).toBe(true);
  });

  it("resolve Ct Duplo Retrato Lateral por produto", () => {
    const r = getPapelariaMockupConfig({
      produto: "Ct Duplo Retrato Lateral",
      pageCount: 2,
    });
    expect(r.config.id).toBe("cartao_duplo_retrato_lateral");
    expect(r.isFallback).toBe(false);
  });

  it("resolve Timbrado A4", () => {
    const r = getPapelariaMockupConfig({ produto: "Timbrado A4" });
    expect(r.config.id).toBe("folha_a4_simples");
  });

  it("fallback com 2 paginas usa cartao dobrado generico", () => {
    const r = getPapelariaMockupConfig({
      produto: "Produto Desconhecido",
      pageCount: 2,
    });
    expect(r.config.id).toBe("cartao_duplo_retrato_lateral");
    expect(r.isFallback).toBe(true);
  });

  it("fallback final folha_simples", () => {
    const r = getPapelariaMockupConfig({ produto: "X", pageCount: 1 });
    expect(r.config.id).toBe("folha_simples");
    expect(r.isFallback).toBe(true);
  });

  it("prioriza MockupConfigJson do banco", () => {
    const custom = JSON.stringify({
      id: "custom",
      nome: "Custom",
      modo: "folha_simples",
      larguraAbertaMm: 210,
      alturaAbertaMm: 297,
      orientacao: "retrato",
      faces: [{ id: "p", nome: "P", pageIndex: 0, style3d: {} }],
    });
    const r = getPapelariaMockupConfig({
      mockupConfigJson: custom,
      produto: "Ct Duplo Retrato Lateral",
    });
    expect(r.config.id).toBe("custom");
    expect(r.source).toBe("db");
    expect(r.isFallback).toBe(false);
  });

  it("JSON de folha A4 nao corresponde ao Bloco A5", () => {
    expect(
      mockupConfigMatchesRequest(PAPELARIA_MOCKUP_CONFIGS.folha_a4_simples, {
        produto: "Bloco A5",
        arquivoModelo: "BlocoA5.cdr",
      }),
    ).toBe(false);
  });

  it("JSON de folha A4 corresponde ao Timbrado A4", () => {
    expect(
      mockupConfigMatchesRequest(PAPELARIA_MOCKUP_CONFIGS.folha_a4_simples, {
        produto: "Timbrado A4",
        arquivoModelo: "TimbradoA4.cdr",
      }),
    ).toBe(true);
  });

  it("json invalido do banco usa fallback generico", () => {
    const r = getPapelariaMockupConfig({ mockupConfigJson: "{invalid" });
    expect(r.isInvalid).toBe(true);
    expect(r.isFallback).toBe(true);
    expect(r.config.id).toBe("folha_simples");
  });
});
