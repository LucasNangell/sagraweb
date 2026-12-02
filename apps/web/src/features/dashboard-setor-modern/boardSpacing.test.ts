import { describe, expect, it } from "vitest";
import { buildBoardSpacing } from "./boardSpacing";

describe("colunas vazias do painel moderno", () => {
  it("posiciona o espaço após o grupo inteiro sem criar uma etapa", () => {
    const layout = buildBoardSpacing([
      {
        id: "a",
        title: "Triagem",
        statuses: [],
        displayColumns: 3,
        spaceAfter: 140,
      },
      { id: "b", title: "Execução", statuses: [], spaceAfter: 80 },
      { id: "c", title: "Pronto", statuses: [], spaceAfter: 99 },
    ]);
    expect(layout.hasSpacing).toBe(true);
    expect(layout.tracks).toContain("140px");
    expect(layout.tracks).toContain("80px");
    expect(layout.positions).toEqual([
      "1 / span 5",
      "7 / span 1",
      "9 / span 1",
    ]);
  });

  it("não cria espaço ao final nem para largura zero", () => {
    expect(
      buildBoardSpacing([
        { id: "a", title: "Triagem", statuses: [], spaceAfter: 100 },
      ]).hasSpacing,
    ).toBe(false);
    expect(
      buildBoardSpacing([
        { id: "a", title: "Triagem", statuses: [] },
        { id: "b", title: "Fim", statuses: [] },
      ]).hasSpacing,
    ).toBe(false);
  });
});
