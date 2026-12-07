import { describe, expect, it } from "vitest";

import type { MateriaPrimaInsumo, PapelStatus } from "./materiaPrimaTypes";
import {
  contarStatusPapeis,
  EMPTY_INSUMO_FORM,
  formToInsumoPayload,
  insumoToForm,
  parseAliases,
  parseDecimalBr,
  precoCalculo,
  precoUnitario,
} from "./materiaPrimaUtils";

const P21: MateriaPrimaInsumo = {
  id: 21,
  codigo: "p21",
  categoria: "papel",
  especificacao: "Papel Couchê fosco 115gr (66x96cm)",
  unidade: "Rm",
  qtd_embalagem: 500,
  preco_bruto: 297,
  preco_unitario: 0.9,
  preco_cadastro: 0.594,
  preco_bruto_digital: 625,
  preco_unitario_digital: 1.25,
  rendimento_a4: 8,
  formato_folha: "66x96",
  aliases: ["cf 115", "couchê fosco 115"],
  ativo: true,
};

describe("parseDecimalBr", () => {
  it.each([
    ["1.234,56", 1234.56],
    ["1234,56", 1234.56],
    ["1234.56", 1234.56],
    ["0", 0],
  ])("%s → %s", (raw, value) => expect(parseDecimalBr(raw)).toBe(value));

  it.each(["", "  ", "abc", "-1"])("rejeita %j", (raw) => expect(parseDecimalBr(raw)).toBeNull());
});

describe("precoUnitario (espelho do backend)", () => {
  it("papel divide a resma", () => expect(precoUnitario("papel", 297, 500)).toBeCloseTo(0.594));
  it("tinta multiplica pela embalagem", () => expect(precoUnitario("tinta", 49.9, 0.3)).toBeCloseTo(14.97));
  it("bopp e capa PVC usam o preço inteiro", () => {
    expect(precoUnitario("bopp", 848.5, 1)).toBe(848.5);
    expect(precoUnitario("capa_pvc", 0.4, 1)).toBe(0.4);
  });
  it("embalagem zero não divide por zero", () => expect(precoUnitario("papel", 10, 0)).toBe(10));
});

describe("precoCalculo", () => {
  it("usa o preço do cadastro, não o do estoque", () => {
    expect(precoCalculo(P21, "offset")).toBe(0.594);
    expect(precoCalculo(P21, "digital")).toBe(1.25);
    expect(precoCalculo({ ...P21, preco_unitario_digital: 0 }, "digital")).toBe(0.594);
  });
});

describe("formulário de insumo", () => {
  it("ida e volta preserva apelidos, rendimento e preço Digital", () => {
    const payload = formToInsumoPayload(insumoToForm(P21));
    expect(payload).toEqual({
      codigo: "p21",
      categoria: "papel",
      especificacao: "Papel Couchê fosco 115gr (66x96cm)",
      unidade: "Rm",
      qtd_embalagem: 500,
      preco_bruto: 297,
      preco_bruto_digital: 625,
      rendimento_a4: 8,
      formato_folha: "66x96",
      aliases: ["cf 115", "couchê fosco 115"],
      ativo: true,
    });
  });

  it("Digital vazio herda o Offset", () => {
    const payload = formToInsumoPayload({
      ...EMPTY_INSUMO_FORM,
      codigo: "x1",
      especificacao: "Teste",
      precoBruto: "10,50",
    });
    expect(payload.preco_bruto_digital).toBe(10.5);
    expect(payload.rendimento_a4).toBeNull();
    expect(payload.aliases).toEqual([]);
  });

  it.each([
    [{ codigo: "" }, "código"],
    [{ especificacao: " " }, "especificação"],
    [{ qtdEmbalagem: "0" }, "embalagem"],
    [{ precoBruto: "" }, "Offset"],
    [{ precoBrutoDigital: "x" }, "Digital"],
    [{ rendimentoA4: "abc" }, "Rendimento"],
    [{ codigo: "x".repeat(33) }, "32"],
  ])("valida %j", (over, msg) => {
    const base = { ...EMPTY_INSUMO_FORM, codigo: "x1", especificacao: "Teste", precoBruto: "1" };
    expect(() => formToInsumoPayload({ ...base, ...over })).toThrow(msg);
  });

  it("apelidos sem repetição", () => {
    expect(parseAliases("cf 115; CF 115, couche\n , ")).toEqual(["cf 115", "couche"]);
  });
});

it("conta status dos papéis", () => {
  const p = (status: PapelStatus["status"]) => ({ status }) as PapelStatus;
  expect(contarStatusPapeis([p("vinculado"), p("sugerido"), p("sugerido"), p("sem_vinculo")])).toEqual({
    total: 4,
    vinculado: 1,
    sugerido: 2,
    sem_vinculo: 1,
  });
});
