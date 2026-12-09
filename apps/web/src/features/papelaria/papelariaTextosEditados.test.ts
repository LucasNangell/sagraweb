import { describe, expect, it } from "vitest";

import type { ProvaPdfRegiao } from "@/api/papelariaProvaPdf";

import {
  interpretarEdicao,
  manterNegrito,
  regiaoAlteradaPeloCliente,
  semNegrito,
  textosParaDados,
} from "./papelariaTextosEditados";

function regiao(over: Partial<ProvaPdfRegiao> = {}): ProvaPdfRegiao {
  return {
    chave: "7:1:NOME",
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    marcador: "NOME",
    area: [0.1, 0.2, 0.5, 0.3],
    texto: "Dep. Ana/SP",
    negrito: [],
    template: "Dep. {nome_deputado}/{uf}",
    valores: { nome_deputado: "Ana", uf: "SP" },
    editado: false,
    ...over,
  };
}

const editaveis = new Set(["nome_deputado", "uf", "telefone"]);

describe("interpretarEdicao", () => {
  it("mudança numa só variável atualiza o campo do formulário", () => {
    expect(interpretarEdicao(regiao(), "Dep. Ana Maria/SP", editaveis)).toEqual({
      tipo: "variavel",
      chave: "nome_deputado",
      valor: "Ana Maria",
    });
    expect(interpretarEdicao(regiao(), "Dep. Ana/RJ", editaveis)).toEqual({
      tipo: "variavel",
      chave: "uf",
      valor: "RJ",
    });
  });

  it("mudança no texto fixo vira texto livre", () => {
    expect(interpretarEdicao(regiao(), "Deputada Ana/SP", editaveis)).toEqual({
      tipo: "texto",
      texto: "Deputada Ana/SP",
    });
  });

  it("mudança em mais de uma variável atualiza cada campo", () => {
    expect(interpretarEdicao(regiao(), "Dep. Bia Souza/RJ", editaveis)).toEqual({
      tipo: "variaveis",
      valores: { nome_deputado: "Bia Souza", uf: "RJ" },
    });
  });

  it("divisão ambígua entre variáveis vira texto livre", () => {
    const r = regiao({
      template: "{nome_deputado} {telefone}",
      texto: "Ana 1234",
      valores: { nome_deputado: "Ana", telefone: "1234" },
    });
    expect(interpretarEdicao(r, "Bia Maria 5678", editaveis).tipo).toBe("texto");
  });

  it("texto já editado volta a ser campo pelo template original", () => {
    const r = regiao({
      editado: true,
      template: "",
      valores: {},
      texto: "Deputada Ana/SP",
      template_base: "Dep. {nome_deputado}/{uf}",
      valores_base: { nome_deputado: "Ana", uf: "SP" },
    });
    expect(interpretarEdicao(r, "Dep. Ana Maria/SP", editaveis)).toEqual({
      tipo: "variavel",
      chave: "nome_deputado",
      valor: "Ana Maria",
    });
    // Voltar ao texto do template só tira a edição livre.
    expect(interpretarEdicao(r, "Dep. Ana/SP", editaveis)).toEqual({ tipo: "variaveis", valores: {} });
  });

  it("variável que não é campo do formulário não é alterada", () => {
    const r = regiao({ template: "{genero_curto} {nome_deputado}", texto: "Deputado Ana", valores: { genero_curto: "Deputado", nome_deputado: "Ana" } });
    expect(interpretarEdicao(r, "Deputada Ana", editaveis)).toEqual({ tipo: "texto", texto: "Deputada Ana" });
  });

  it("texto já editado continua como texto livre", () => {
    const r = regiao({ editado: true, template: "", valores: {}, texto: "Livre" });
    expect(interpretarEdicao(r, "Outro", editaveis)).toEqual({ tipo: "texto", texto: "Outro" });
  });

  it("variável repetida recebe o mesmo valor", () => {
    const r = regiao({ template: "{uf} - {uf}", texto: "SP - SP", valores: { uf: "SP" } });
    expect(interpretarEdicao(r, "RJ - RJ", editaveis)).toEqual({ tipo: "variavel", chave: "uf", valor: "RJ" });
    expect(interpretarEdicao(r, "RJ - SP", editaveis).tipo).toBe("texto");
  });

  it("template com negrito e quebra de linha", () => {
    const r = regiao({
      template: "**{nome_deputado}**\nFone: {telefone}",
      texto: "Ana\nFone: 1234",
      negrito: [[0, 3]],
      valores: { nome_deputado: "Ana", telefone: "1234" },
    });
    expect(interpretarEdicao(r, "Ana\nFone: 5678", editaveis)).toEqual({
      tipo: "variavel",
      chave: "telefone",
      valor: "5678",
    });
    // Texto livre mantém o negrito do trecho que continua igual.
    expect(interpretarEdicao(r, "Ana\nRamal 9", editaveis)).toEqual({ tipo: "texto", texto: "**Ana**\nRamal 9" });
  });
});

describe("auxiliares", () => {
  it("semNegrito remove pares de **", () => {
    expect(semNegrito("**A** b **c")).toBe("A b **c");
  });
  it("manterNegrito só marca trechos presentes", () => {
    expect(manterNegrito("X Y", { texto: "Ana", negrito: [[0, 3]] })).toBe("X Y");
  });
  it("textosParaDados", () => {
    expect(textosParaDados({})).toBeNull();
    expect(textosParaDados({ "1:1:A": "x" })).toBe('{"1:1:A":"x"}');
  });
});

describe("regiaoAlteradaPeloCliente", () => {
  const alt = { campos: ["telefone"], textos: ["7:1:OBS"], redes: ["instagram"] };

  it("campo usado no template, texto editado e rede", () => {
    expect(regiaoAlteradaPeloCliente(regiao({ template: "Fone {telefone}" }), alt)).toBe(true);
    expect(regiaoAlteradaPeloCliente(regiao(), alt)).toBe(false);
    expect(regiaoAlteradaPeloCliente(regiao({ chave: "7:1:OBS", editado: true }), alt)).toBe(true);
    expect(regiaoAlteradaPeloCliente(regiao({ tipo: "rede", rede_chave: "instagram" }), alt)).toBe(true);
    expect(regiaoAlteradaPeloCliente(regiao({ tipo: "rede", rede_chave: "x" }), alt)).toBe(false);
  });

  it("texto livre do operador não mostra mudança de campo; sem alterações, nada", () => {
    expect(
      regiaoAlteradaPeloCliente(regiao({ editado: true, template: "", template_base: "Fone {telefone}" }), alt),
    ).toBe(false);
    expect(regiaoAlteradaPeloCliente(regiao({ template: "Fone {telefone}" }), null)).toBe(false);
  });
});
