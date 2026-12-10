import { describe, expect, it } from "vitest";

import { agruparCampos, distribuirGrupo, textoDoGrupo } from "./papelariaTextosEditados";

const r = (chave: string, texto: string, y: number, negrito: Array<[number, number]> = []) => ({
  chave,
  texto,
  negrito,
  area: [0.1, y, 0.5, y + 0.05] as [number, number, number, number],
});

describe("agrupar campos da prévia mantendo a fonte de cada linha", () => {
  it("agrupar marca todos como editados com o próprio texto (negrito incluso)", () => {
    expect(agruparCampos([r("a", "Nome", 0.1, [[0, 4]]), r("b", "Cargo", 0.2)], { b: "Cargo X" })).toEqual({
      a: "**Nome**",
      b: "Cargo X",
    });
    expect(agruparCampos([r("a", "x", 0)], {})).toBeNull();
  });

  it("o editor vê um texto só, de cima para baixo, sem as linhas apagadas", () => {
    expect(
      textoDoGrupo([r("c", "Telefone", 0.3), r("a", "Gabinete", 0.1, [[0, 3]]), r("b", "", 0.2)]),
    ).toEqual({ texto: "Gabinete\nTelefone", negrito: [[0, 3]] });
  });

  it("cada linha volta para o seu campo; linhas a mais ficam no último", () => {
    const grupo = [r("a", "Gabinete", 0.1), r("b", "Anexo", 0.2), r("c", "Telefone", 0.3)];
    expect(distribuirGrupo(grupo, "Gabinete 1\nAnexo\nTel\nRamal", [[0, 8]])).toEqual({
      a: "**Gabinete** 1",
      b: "Anexo",
      c: "Tel\nRamal",
    });
    // Menos linhas: os de baixo ficam vazios.
    expect(distribuirGrupo(grupo, "Gabinete")).toEqual({ a: "Gabinete", b: "", c: "" });
  });

  it("campo já apagado continua vazio", () => {
    const grupo = [r("a", "Gabinete", 0.1), r("b", "", 0.2), r("c", "Telefone", 0.3)];
    expect(distribuirGrupo(grupo, "G\nT")).toEqual({ a: "G", b: "", c: "T" });
  });
});

describe("grupo no __campos_estilo", () => {
  it("vai para o servidor e volta da última prova", async () => {
    const { camposEstiloParaDados, normalizarCamposEstilo } = await import("./papelariaCamposEstilo");
    const dados = camposEstiloParaDados({ "0:1:A": { grupo: "g1" }, "0:1:B": { grupo: "../x" } });
    expect(dados).toBe(JSON.stringify({ "0:1:A": { grupo: "g1" } }));
    expect(normalizarCamposEstilo(dados)).toEqual({ "0:1:A": { grupo: "g1" } });
  });
});
