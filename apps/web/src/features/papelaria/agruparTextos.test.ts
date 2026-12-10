import { describe, expect, it } from "vitest";

import { agruparTextos } from "./papelariaTextosEditados";

const r = (chave: string, texto: string, y: number) => ({
  chave,
  texto,
  area: [0.1, y, 0.5, y + 0.05] as [number, number, number, number],
});

describe("agrupar campos da prévia", () => {
  it("junta de cima para baixo no primeiro campo e esvazia os outros", () => {
    const out = agruparTextos(
      [r("0:1:Anexo III", "Anexo III", 0.4), r("0:1:Gabinete 773", "Gabinete 773", 0.3)],
      { "0:1:Outro": "x" },
    );
    expect(out).toEqual({
      cabeca: "0:1:Gabinete 773",
      textos: { "0:1:Outro": "x", "0:1:Gabinete 773": "Gabinete 773\nAnexo III", "0:1:Anexo III": "" },
    });
  });

  it("usa o texto já editado (com negrito) e ignora campo já apagado", () => {
    const out = agruparTextos(
      [r("a", "Nome", 0.1), r("b", "", 0.2), r("c", "Cargo", 0.3)],
      { a: "**Nome**", b: "" },
    );
    expect(out?.textos.a).toBe("**Nome**\nCargo");
    expect(out?.textos.c).toBe("");
  });

  it("precisa de dois campos", () => {
    expect(agruparTextos([r("a", "x", 0)], {})).toBeNull();
  });
});
