import { describe, expect, it } from "vitest";

import {
  CAMPOS_ESTILO_DADOS_KEY,
  camposEstiloParaDados,
  normalizarCamposEstilo,
} from "./papelariaCamposEstilo";

describe("papelariaCamposEstilo", () => {
  it("serializa e normaliza estilos de campo do modelo", () => {
    const raw = camposEstiloParaDados({
      "7:1:NOME": { tamanho_pt: 14, align_h: "centro", align_v: "meio" },
    });
    expect(raw).toBeTruthy();
    expect(CAMPOS_ESTILO_DADOS_KEY).toBe("__campos_estilo");
    const mapa = normalizarCamposEstilo(raw);
    expect(mapa["7:1:NOME"]).toEqual({
      tamanho_pt: 14,
      align_h: "centro",
      align_v: "meio",
    });
  });

  it("serializa posição absoluta x_pt/y_pt", () => {
    const raw = camposEstiloParaDados({
      "7:1:NOME": { x_pt: 120.5, y_pt: 40 },
    });
    expect(normalizarCamposEstilo(raw)["7:1:NOME"]).toEqual({
      x_pt: 120.5,
      y_pt: 40,
    });
  });

  it("ignora tamanho fora da faixa", () => {
    expect(normalizarCamposEstilo({ "7:1:NOME": { tamanho_pt: 200 } })).toEqual({});
  });
});

it("escala do objeto gráfico vai e volta, limitada à faixa do servidor", () => {
  const json = camposEstiloParaDados({ "0:2:#objeto 1,2,3,4": { escala: 1.5 }, "0:2:x": { escala: 99 } });
  expect(normalizarCamposEstilo(json)).toEqual({ "0:2:#objeto 1,2,3,4": { escala: 1.5 }, "0:2:x": { escala: 20 } });
});
