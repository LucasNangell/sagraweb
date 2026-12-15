import { describe, expect, it } from "vitest";

import { alinharAreas, deslocarArea, distribuirAreas } from "./papelariaAlinhamento";
import type { AreaFrac } from "./papelariaPreviaOtimista";

const perto = (a: AreaFrac, b: AreaFrac) =>
  a.forEach((v, i) => expect(v).toBeCloseTo(b[i]!, 6));

describe("deslocarArea", () => {
  it("move em pt e não sai da página", () => {
    perto(deslocarArea([0.1, 0.1, 0.2, 0.2], 10, -5, 100, 50), [0.2, 0, 0.3, 0.1]);
    perto(deslocarArea([0.9, 0.5, 1, 0.6], 50, 0, 100, 100), [0.9, 0.5, 1, 0.6]);
  });
});

describe("alinharAreas", () => {
  const areas: AreaFrac[] = [
    [0.1, 0.1, 0.3, 0.2],
    [0.4, 0.5, 0.5, 0.7],
  ];
  it("esquerda, direita e centro pela caixa do conjunto", () => {
    perto(alinharAreas(areas, "esquerda")[1]!, [0.1, 0.5, 0.2, 0.7]);
    perto(alinharAreas(areas, "direita")[0]!, [0.3, 0.1, 0.5, 0.2]);
    perto(alinharAreas(areas, "centro")[1]!, [0.25, 0.5, 0.35, 0.7]);
  });
  it("topo, base e meio", () => {
    perto(alinharAreas(areas, "topo")[1]!, [0.4, 0.1, 0.5, 0.3]);
    perto(alinharAreas(areas, "base")[0]!, [0.1, 0.6, 0.3, 0.7]);
    perto(alinharAreas(areas, "meio")[0]!, [0.1, 0.35, 0.3, 0.45]);
  });
  it("uma área só não muda", () => {
    expect(alinharAreas([areas[0]!], "esquerda")).toEqual([areas[0]]);
  });
});

describe("distribuirAreas", () => {
  it("vão igual na horizontal, pontas fixas, ordem da entrada mantida", () => {
    const out = distribuirAreas(
      [
        [0.8, 0, 0.9, 0.1],
        [0, 0, 0.1, 0.1],
        [0.2, 0, 0.4, 0.1],
      ],
      "h",
    );
    perto(out[1]!, [0, 0, 0.1, 0.1]);
    perto(out[0]!, [0.8, 0, 0.9, 0.1]);
    // ocupado 0.4 em 0.9 → vão 0.25
    perto(out[2]!, [0.35, 0, 0.55, 0.1]);
  });
  it("menos de 3 não muda", () => {
    const duas: AreaFrac[] = [
      [0, 0, 0.1, 0.1],
      [0.5, 0, 0.6, 0.1],
    ];
    expect(distribuirAreas(duas, "v")).toBe(duas);
  });
});
