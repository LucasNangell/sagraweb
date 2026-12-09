import { describe, expect, it } from "vitest";

import { provaAprovadaTravada, resolveDefaultPapelariaViewMode } from "./papelariaViewMode";

describe("resolveDefaultPapelariaViewMode", () => {
  it("abre prova quando já existe PDF (assinatura legada)", () => {
    expect(resolveDefaultPapelariaViewMode(true)).toBe("prova");
  });

  it("abre prévia quando não há prova (assinatura legada)", () => {
    expect(resolveDefaultPapelariaViewMode(false)).toBe("previa");
  });

  it("prioriza imposição quando há arquivo Digital", () => {
    expect(
      resolveDefaultPapelariaViewMode({
        hasImposicao: true,
        hasProof: true,
      }),
    ).toBe("imposicao");
  });

  it("prioriza imposição quando aguarda Apogee", () => {
    expect(
      resolveDefaultPapelariaViewMode({
        waitingApogee: true,
        hasProof: true,
      }),
    ).toBe("imposicao");
  });

  it("abre prova quando há prova e não há imposição", () => {
    expect(
      resolveDefaultPapelariaViewMode({
        hasProof: true,
        hasImposicao: false,
      }),
    ).toBe("prova");
  });

  it("abre prévia quando não há prova nem imposição", () => {
    expect(resolveDefaultPapelariaViewMode({})).toBe("previa");
  });
});

describe("provaAprovadaTravada", () => {
  const job = (versao: number, extra: Record<string, unknown> = {}) => ({
    status: "completed",
    versao,
    tipo_job: "create",
    prova_revisao: "",
    ...extra,
  });

  it("prova aprovada sem prova mais nova trava a edição", () => {
    expect(provaAprovadaTravada({ phase: "approved", versao: 2 }, [job(2), job(1)])).toBe(true);
    expect(provaAprovadaTravada({ phase: "approved", versao: null }, [])).toBe(true);
  });

  it("prova mais nova depois da aprovação ou fase diferente não trava", () => {
    expect(provaAprovadaTravada({ phase: "approved", versao: 2 }, [job(3)])).toBe(false);
    expect(provaAprovadaTravada({ phase: "alteracao", versao: 2 }, [job(2)])).toBe(false);
    expect(provaAprovadaTravada(null, [])).toBe(false);
  });

  it("prova descartada ou imposição não contam como prova nova", () => {
    expect(
      provaAprovadaTravada({ phase: "approved", versao: 2 }, [
        job(3, { prova_revisao: "discarded" }),
        job(4, { tipo_job: "imposicao" }),
      ]),
    ).toBe(true);
  });
});
