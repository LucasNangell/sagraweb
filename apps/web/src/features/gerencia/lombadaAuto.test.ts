import { describe, expect, it } from "vitest";

import {
  aplicarLombadaAutomatica,
  calcularLombadaObs,
  specExigeMult4,
} from "./lombadaAuto";
import {
  buildDescAcabamentoFromTechSpec,
  createComponente,
  type TechSpec,
} from "./techSpec";

const PAPEIS = [
  { codPapel: 1, papel: "CF 250g", espessura: 250 },
  { codPapel: 2, papel: "Offset 90", espessura: 110 },
];
const CATALOG = [
  { id: 3, label: "Lombada", variacoes: [] },
  { id: 4, label: "Grampo", variacoes: [{ id: 41, label: "Canoa" }] },
];

function livro(mioloPg: number, papeis = true): TechSpec {
  const capa = createComponente("CAPA");
  const miolo = createComponente("MIOLO", { paginasInicial: mioloPg });
  if (papeis) {
    capa.lotes[0]!.papel_link = "CF 250g";
    miolo.lotes[0]!.papel_link = "Offset 90";
  }
  return { version: 1, componentes: [capa, miolo] };
}

describe("lombada automática", () => {
  it("calcula a medida como a calculadora (100 pg, Offset 90 + CF 250g)", () => {
    // (100/2)*0,110 + 250/500 + F Cola 0,5 + F Cad 1 = 7,5 → sugerida 8 mm
    expect(calcularLombadaObs(livro(100), PAPEIS)).toBe("8 mm");
    expect(calcularLombadaObs(livro(100, false), PAPEIS)).toBeNull();
  });

  it("miolo > 80 pg inclui Lombada nos acabamentos do produto com a medida", () => {
    const next = aplicarLombadaAutomatica(livro(100), { catalog: CATALOG, papeis: PAPEIS })!;
    expect(next.acabamentosGerais).toEqual([
      { catalog_id: 3, label: "Lombada", obs: "8 mm", auto: true },
    ]);
    expect(next.componentes[0]!.lotes[0]!.acabamentos).toEqual([]);
    expect(buildDescAcabamentoFromTechSpec(next)).toBe("- Lombada 8 mm");
    expect(aplicarLombadaAutomatica(next, { catalog: CATALOG, papeis: PAPEIS })).toBeNull();
  });

  it("sem especificação suficiente fica Lombada xx mm e depois é recalculada", () => {
    const sem = aplicarLombadaAutomatica(livro(100, false), { catalog: CATALOG, papeis: PAPEIS })!;
    expect(sem.acabamentosGerais?.[0].obs).toBe("xx mm");
    sem.componentes[0]!.lotes[0]!.papel_link = "CF 250g";
    sem.componentes[1]!.lotes[0]!.papel_link = "Offset 90";
    const com = aplicarLombadaAutomatica(sem, { catalog: CATALOG, papeis: PAPEIS })!;
    expect(com.acabamentosGerais).toEqual([
      { catalog_id: 3, label: "Lombada", obs: "8 mm", auto: true },
    ]);
  });

  it("até 80 pg não inclui; e remove a automática se o miolo diminuir", () => {
    expect(aplicarLombadaAutomatica(livro(80), { catalog: CATALOG, papeis: PAPEIS })).toBeNull();
    const com = aplicarLombadaAutomatica(livro(100), { catalog: CATALOG, papeis: PAPEIS })!;
    com.componentes[1]!.lotes[0]!.paginas = 60;
    const sem = aplicarLombadaAutomatica(com, { catalog: CATALOG, papeis: PAPEIS })!;
    expect(sem.acabamentosGerais).toEqual([]);
  });

  it("respeita lombada do usuário, inclusive texto do Access, e a dispensa", () => {
    const manual = livro(100);
    manual.componentes[0]!.lotes[0]!.acabamentos = [{ catalog_id: 3, label: "Lombada", obs: "10 mm" }];
    expect(aplicarLombadaAutomatica(manual, { catalog: CATALOG, papeis: PAPEIS })).toBeNull();
    const access = { ...livro(100), acabamentosGerais: [{ label: "Lombada de 33mm\r\nRefile" }] };
    expect(aplicarLombadaAutomatica(access, { catalog: CATALOG, papeis: PAPEIS })).toBeNull();
    expect(
      aplicarLombadaAutomatica(livro(100), { catalog: CATALOG, papeis: PAPEIS, dispensada: true }),
    ).toBeNull();
  });

  it("move a automática antiga da Capa para o produto", () => {
    const antiga = livro(100);
    antiga.componentes[0]!.lotes[0]!.acabamentos = [
      { catalog_id: 3, label: "Lombada", obs: "xx mm", auto: true },
    ];
    const next = aplicarLombadaAutomatica(antiga, { catalog: CATALOG, papeis: PAPEIS })!;
    expect(next.componentes[0]!.lotes[0]!.acabamentos).toEqual([]);
    expect(next.acabamentosGerais).toEqual([
      { catalog_id: 3, label: "Lombada", obs: "8 mm", auto: true },
    ]);
  });
});

describe("badge múltiplo de 4", () => {
  it("só com lombada ou grampo canoa", () => {
    const spec = livro(40);
    expect(specExigeMult4(spec)).toBe(false);
    spec.componentes[1]!.lotes[0]!.acabamentos = [
      { catalog_id: 4, label: "Grampo", variacao_id: 41, variacao_label: "Canoa" },
    ];
    expect(specExigeMult4(spec)).toBe(true);
  });
});
