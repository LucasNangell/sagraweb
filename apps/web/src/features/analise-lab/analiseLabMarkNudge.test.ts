import { describe, expect, it } from "vitest";

import { isTypingTarget, nudgeMarkGeometry } from "./analiseLabMarkNudge";

describe("nudgeMarkGeometry", () => {
  it("move retângulo e seta mantendo os demais campos", () => {
    expect(
      nudgeMarkGeometry(
        { tipo: "retangulo", geometria: { xMm: 10, yMm: 20, wMm: 5, hMm: 5, originLeftMm: 3 } },
        0.5,
        -5,
      ),
    ).toEqual({ xMm: 10.5, yMm: 15, wMm: 5, hMm: 5, originLeftMm: 3 });
    expect(
      nudgeMarkGeometry(
        { tipo: "seta", geometria: { x1Mm: 1, y1Mm: 1, x2Mm: 4, y2Mm: 4, espessura: 2 } },
        1,
        1,
      ),
    ).toEqual({ x1Mm: 2, y1Mm: 2, x2Mm: 5, y2Mm: 5, espessura: 2 });
  });

  it("move todos os pontos do traço livre", () => {
    expect(
      nudgeMarkGeometry({ tipo: "livre", geometria: { points: [[0, 0], [1, 2]] } }, 0.5, 0.5),
    ).toEqual({ points: [[0.5, 0.5], [1.5, 2.5]] });
  });

  it("não move marcas presas à borda", () => {
    expect(
      nudgeMarkGeometry({ tipo: "faixa", geometria: { edge: "top", fromMm: 0, toMm: 3 } }, 1, 1),
    ).toBeNull();
  });
});

describe("isTypingTarget", () => {
  it("ignora atalhos em campos de texto, mas não em rádios", () => {
    const text = document.createElement("input");
    const radio = document.createElement("input");
    radio.type = "radio";
    expect(isTypingTarget(text)).toBe(true);
    expect(isTypingTarget(document.createElement("textarea"))).toBe(true);
    expect(isTypingTarget(radio)).toBe(false);
    expect(isTypingTarget(document.body)).toBe(false);
  });
});
