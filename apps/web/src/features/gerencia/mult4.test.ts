import { describe, expect, it } from "vitest";

import { createEmptyGerenciaForm } from "./defaults";
import { formToSavePayload } from "./mappers";
import { isMultiploDe4, mult4ParaSalvar, resolveMult4 } from "./mult4";
import {
  createComponente,
  createGenericoComponente,
  getComponenteKey,
  type TechSpec,
} from "./techSpec";
import { detailsToForm } from "./utils";

function spec(...componentes: TechSpec["componentes"]): TechSpec {
  return { version: 1, componentes };
}

describe("Múltiplo de 4", () => {
  it("isMultiploDe4", () => {
    expect(isMultiploDe4(0)).toBe(false);
    expect(isMultiploDe4(2)).toBe(false);
    expect(isMultiploDe4(4)).toBe(true);
    expect(isMultiploDe4(48)).toBe(true);
    expect(isMultiploDe4(50)).toBe(false);
  });

  it("com miolo usa só as páginas do miolo (capa não conta)", () => {
    const capa = createComponente("CAPA");
    const miolo = createComponente("MIOLO", { paginasInicial: 48 });
    const info = resolveMult4(spec(capa, miolo), "52");
    expect(info).toEqual({ alvoKey: getComponenteKey(miolo), paginas: 48, multiplo: true });
  });

  it("miolo que não fecha em 4", () => {
    const miolo = createComponente("MIOLO", { paginasInicial: 30 });
    expect(resolveMult4(spec(createComponente("CAPA"), miolo), "34")?.multiplo).toBe(false);
  });

  it("componente único usa o total de páginas, no card Arquivo", () => {
    const arquivo = createGenericoComponente({ paginas: 2 });
    const info = resolveMult4(spec(arquivo), "8");
    expect(info?.alvoKey).toBe(getComponenteKey(arquivo));
    expect(info?.paginas).toBe(8);
    expect(info?.multiplo).toBe(true);
  });

  it("sem páginas não mostra aviso e mantém o valor do banco ao salvar", () => {
    const arquivo = createGenericoComponente({ paginas: 0 });
    expect(resolveMult4(spec(arquivo), "")).toBeNull();
    expect(mult4ParaSalvar(spec(arquivo), "", true)).toBe(true);
    expect(mult4ParaSalvar(spec(arquivo), "", false)).toBe(false);
  });

  it("lê Mult4 dos detalhes e grava o resultado calculado (sem bloquear)", () => {
    expect(detailsToForm({ Mult4: "1" }).chk_mult4).toBe(true);
    expect(detailsToForm({ Mult4: "0" }).chk_mult4).toBe(false);

    const form = { ...createEmptyGerenciaForm(), chk_mult4: true, val_pgs: "6" };
    const payload = formToSavePayload(
      form,
      { ano: "2026", id: "10" },
      "1",
      spec(createGenericoComponente({ paginas: 6 })),
    );
    expect(payload.Mult4).toBe(false);
  });
});
