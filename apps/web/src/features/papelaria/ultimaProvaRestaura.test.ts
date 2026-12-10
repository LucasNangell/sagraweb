import { describe, expect, it } from "vitest";

import { abrirNaRepeticao, internosCliente, lerExclusoes } from "./applyPapelariaPrefill";

describe("próxima prova abre como a última saiu", () => {
  const base = { repeticao: { base: { faces: [] } } };

  it("segue a última prova: repetição só se ela saiu da repetição", () => {
    expect(abrirNaRepeticao({ ...base, ultima_prova: { internos: { __repeticao: "2026-6345" } } })).toBe(true);
    expect(abrirNaRepeticao({ ...base, ultima_prova: { internos: null } })).toBe(false);
    // Com pedido do cliente também (antes a repetição era descartada).
    expect(
      abrirNaRepeticao({
        ...base,
        cliente_alteracao: { pendente: true },
        ultima_prova: { internos: { __repeticao: "2026-6345" } },
      }),
    ).toBe(true);
  });

  it("sem prova anterior: repetição se o cliente não pediu nada; padrão antigo sempre", () => {
    expect(abrirNaRepeticao(base)).toBe(true);
    expect(abrirNaRepeticao({ ...base, cliente_alteracao: {} })).toBe(false);
    expect(abrirNaRepeticao({ repeticao: { base: {}, propria: true }, ultima_prova: { internos: null } })).toBe(true);
    expect(abrirNaRepeticao({ repeticao: null })).toBe(false);
  });

  it("textos editados voltam intactos, até um espaço", () => {
    expect(internosCliente({ __textos: '{"0:1:LINHA":"Texto  com espaço "}' }).textos).toEqual({
      "0:1:LINHA": "Texto  com espaço ",
    });
  });

  it("lê os campos omitidos", () => {
    expect(lerExclusoes('["email","ramal"]')).toEqual(["email", "ramal"]);
    expect(lerExclusoes("xx")).toEqual([]);
    expect(lerExclusoes(undefined)).toEqual([]);
  });
});
