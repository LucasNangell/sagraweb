import { act, renderHook } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createComponente, type TechSpec } from "../techSpec";
import type { GerenciaSearchParams } from "../types";

vi.mock("@/api/hooks/useGerenciaAux", () => ({
  useGerenciaAuxLookups: () => ({
    loading: false,
    formatos: [],
    produtos: [],
    maquinas: [],
    papeis: [],
    cores: [],
    acabamentos: [],
    categorias: [],
  }),
}));

import { useGerenciaOsEditor } from "./useGerenciaOsEditor";

function alterarPaginas(spec: TechSpec, compIdx: number, paginas: number): TechSpec {
  return {
    ...spec,
    componentes: spec.componentes.map((c, i) =>
      i === compIdx ? { ...c, lotes: c.lotes.map((l) => ({ ...l, paginas })) } : c,
    ),
  };
}

describe("useGerenciaOsEditor — cota estimada automática", () => {
  it("recalcula ao alterar páginas, tiragem e formato", () => {
    const { result } = renderHook(() =>
      useGerenciaOsEditor({ search: {} as GerenciaSearchParams, enabled: false }),
    );
    act(() =>
      result.current.handleTechSpecChange({
        version: 1,
        componentes: [createComponente("CAPA"), createComponente("MIOLO", { paginasInicial: 8 })],
      }),
    );
    act(() => result.current.update({ op_tiragem_final: "100", val_tiragem: "100", calc_tiragem: "100" }));
    act(() => result.current.update({ calc_altura: "210", calc_largura: "297" }));
    const comTiragem = result.current.form.calc_cota_total;
    expect(comTiragem).not.toBe("");

    act(() =>
      result.current.handleTechSpecChange(alterarPaginas(result.current.techSpec, 1, 40), {
        syncValPgs: true,
      }),
    );
    expect(result.current.form.val_pgs).toBe("44");
    const comPaginas = result.current.form.calc_cota_total;
    expect(comPaginas).not.toBe(comTiragem);

    act(() => result.current.update({ calc_tiragem: "200" }));
    expect(result.current.form.calc_cota_total).not.toBe(comPaginas);
  });

  it("mantém a cota digitada quando a edição não afeta a fórmula", () => {
    const { result } = renderHook(() =>
      useGerenciaOsEditor({ search: {} as GerenciaSearchParams, enabled: false }),
    );
    act(() => result.current.update({ calc_tiragem: "100", calc_altura: "210", calc_largura: "297" }));
    act(() => result.current.update({ calc_cota_total: "999" }));
    act(() => result.current.update({ txt_obs: "qualquer coisa" }));
    expect(result.current.form.calc_cota_total).toBe("999");
  });
});
