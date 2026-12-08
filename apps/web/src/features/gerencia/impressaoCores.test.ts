import { describe, expect, it } from "vitest";

import { coresForImpressao, impressaoForCores, impressaoForFv } from "./impressaoCores";

const CAT = ["Azul", "Duas Cores", "Pantone", "Policromia", "Preto", "Relev Seco", "Sem Cor"];
const lote = (p: Partial<{ impressao: string; frente_verso: boolean; cores_link: string; cores_desc: string }>) => ({
  impressao: "",
  frente_verso: false,
  cores_link: "",
  cores_desc: "",
  ...p,
});

describe("Impressão → Cores", () => {
  it("determina a cor quando os dois lados usam o mesmo número de cores", () => {
    expect(coresForImpressao("4/4", "", CAT)).toBe("Policromia");
    expect(coresForImpressao("4/0", "Preto", CAT)).toBe("Policromia");
    expect(coresForImpressao("1/0", "Policromia", CAT)).toBe("Preto");
    expect(coresForImpressao("1/1", "4x4", CAT)).toBe("Preto");
    expect(coresForImpressao("2/2", "", CAT)).toBe("Duas Cores");
  });

  it("não mexe quando é ambíguo, já equivalente ou cor especial", () => {
    expect(coresForImpressao("4/1", "", CAT)).toBeNull();
    expect(coresForImpressao("3/0", "", CAT)).toBeNull();
    expect(coresForImpressao("4/4", "Policromia", CAT)).toBeNull();
    expect(coresForImpressao("1/0", "Pantone", CAT)).toBeNull();
    expect(coresForImpressao("1/0", "Relev Seco", CAT)).toBeNull();
    expect(coresForImpressao("1/0", "", ["Policromia"])).toBeNull();
  });
});

describe("Cores → Impressão", () => {
  it("mantém o verso ao trocar a cor", () => {
    expect(impressaoForCores(lote({ impressao: "4/4" }), "Preto")).toBe("1/1");
    expect(impressaoForCores(lote({ impressao: "4/0" }), "Preto")).toBe("1/0");
    expect(impressaoForCores(lote({ impressao: "1/0" }), "Policromia")).toBe("4/0");
    expect(impressaoForCores(lote({ impressao: "4/4" }), "Duas Cores")).toBe("2/2");
  });
});

describe("F/V → Impressão", () => {
  it("Não zera o verso; Sim repete a frente", () => {
    expect(impressaoForFv(lote({ impressao: "4/4" }), false)).toBe("4/0");
    expect(impressaoForFv(lote({ impressao: "4/0" }), true)).toBe("4/4");
    expect(impressaoForFv(lote({ cores_link: "Preto" }), true)).toBe("1/1");
  });

  it("sem impressão nem cor conhecida, não inventa impressão", () => {
    expect(impressaoForFv(lote({}), true)).toBe("");
  });
});
