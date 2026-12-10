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

describe("prévia: grupo como região única e campos apagados", () => {
  const reg = (chave: string, texto: string, y: number, extra: Record<string, unknown> = {}) =>
    ({
      chave,
      modelo_id: 0,
      pagina: 1,
      pagina_saida: 0,
      marcador: chave,
      area: [0.1, y, 0.5, y + 0.05],
      texto,
      negrito: [],
      template: "",
      valores: {},
      editado: true,
      ...extra,
    }) as import("@/api/papelariaProvaPdf").ProvaPdfRegiao;

  it("grupo vira uma região com a área das linhas vivas e o alinhamento do grupo", async () => {
    const { regioesParaExibir } = await import("./papelariaTextosEditados");
    const g = { grupo: "g1", grupo_align_v: "base", grupo_align_h: "esquerda" };
    const out = regioesParaExibir([
      reg("b", "Anexo", 0.3, g),
      reg("a", "Gabinete", 0.2, g),
      reg("c", "", 0.4, g),
      reg("x", "", 0.6),
      reg("y", "Livre", 0.7),
    ]);
    expect(out.map((r) => [r.chave, r.texto, r.area[1], r.area[3], r.align_v])).toEqual([
      ["a", "Gabinete\nAnexo", 0.2, 0.35, "base"],
      ["y", "Livre", 0.7, 0.75, undefined],
    ]);
  });

  it("restaurar apagados: campos soltos e grupos vazios por inteiro", async () => {
    const { apagadosDaPagina } = await import("./papelariaTextosEditados");
    const regs = [
      reg("a", "Gabinete", 0.2, { grupo: "g1" }),
      reg("b", "", 0.3, { grupo: "g1" }),
      reg("c", "", 0.4, { grupo: "g2" }),
      reg("x", "", 0.6),
    ];
    expect(apagadosDaPagina(regs, 0).map((r) => r.chave)).toEqual(["c", "x"]);
  });
});

describe("bloco detectado na réplica", () => {
  it("bloco sem edição aparece como um campo; editado se qualquer linha foi editada", async () => {
    const { regioesParaExibir } = await import("./papelariaTextosEditados");
    const reg = (chave: string, texto: string, y: number, editado: boolean) =>
      ({
        chave, modelo_id: 0, pagina: 1, pagina_saida: 0, marcador: chave,
        area: [0.1, y, 0.5, y + 0.05], texto, negrito: [], template: "", valores: {},
        editado, grupo: "auto-1", grupo_align_h: "centro",
      }) as import("@/api/papelariaProvaPdf").ProvaPdfRegiao;
    const [so] = regioesParaExibir([reg("a", "Linha 1", 0.1, false), reg("b", "Linha 2", 0.2, false)]);
    expect([so.texto, so.editado, so.align_h]).toEqual(["Linha 1\nLinha 2", false, "centro"]);
    const [ed] = regioesParaExibir([reg("a", "Linha 1", 0.1, false), reg("b", "Linha 2b", 0.2, true)]);
    expect(ed.editado).toBe(true);
  });
});
