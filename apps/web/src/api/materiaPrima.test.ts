import { beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("@/api/client", () => ({ apiFetch: (...args: unknown[]) => apiFetch(...args) }));

import * as api from "./materiaPrima";

const INSUMO = {
  codigo: "p21",
  categoria: "papel",
  especificacao: "Couchê",
  unidade: null,
  qtd_embalagem: 500,
  preco_bruto: 297,
  preco_bruto_digital: 625,
  rendimento_a4: 8,
  formato_folha: null,
  aliases: [],
  ativo: true,
};

const ACAB = {
  catalog_id: 5,
  variacao_id: null,
  insumo_id: 2,
  regra: "laminacao_bopp" as const,
  fator: 1,
  tecnologia: "qualquer" as const,
  ativo: true,
};

describe("api/materiaPrima", () => {
  beforeEach(() => {
    apiFetch.mockReset();
    apiFetch.mockResolvedValue({});
  });

  it("toda gravação é POST na aba Custos (regra api-write-post)", async () => {
    await api.createMateriaPrimaInsumo(INSUMO);
    await api.updateMateriaPrimaInsumo(3, INSUMO);
    await api.setMateriaPrimaInsumoAtivo(3, false);
    await api.salvarVinculoPapel({ papel_rotulo: "CF 115", insumo_id: 1 });
    await api.salvarVinculosPapelLote([{ papel_rotulo: "CF 115", insumo_id: 1, origem: "sugerido" }]);
    await api.excluirVinculoPapel(4);
    await api.criarVinculoAcabamento(ACAB);
    await api.atualizarVinculoAcabamento(6, ACAB);
    await api.setVinculoAcabamentoAtivo(6, true);
    await api.excluirVinculoAcabamento(6);
    expect(apiFetch).toHaveBeenCalledTimes(10);
    for (const [path, init] of apiFetch.mock.calls) {
      expect(path).toMatch(/^\/admin\/system\/custos\/materia-prima\//);
      expect((init as RequestInit).method).toBe("POST");
    }
    expect(apiFetch.mock.calls.map(([path]) => path)).toEqual([
      "/admin/system/custos/materia-prima/insumos",
      "/admin/system/custos/materia-prima/insumos/3",
      "/admin/system/custos/materia-prima/insumos/3/desativar",
      "/admin/system/custos/materia-prima/papeis/vinculos",
      "/admin/system/custos/materia-prima/papeis/vinculos/lote",
      "/admin/system/custos/materia-prima/papeis/vinculos/4/excluir",
      "/admin/system/custos/materia-prima/acabamentos/vinculos",
      "/admin/system/custos/materia-prima/acabamentos/vinculos/6",
      "/admin/system/custos/materia-prima/acabamentos/vinculos/6/ativar",
      "/admin/system/custos/materia-prima/acabamentos/vinculos/6/excluir",
    ]);
    expect(JSON.parse((apiFetch.mock.calls[4]![1] as RequestInit).body as string)).toEqual({
      itens: [{ papel_rotulo: "CF 115", insumo_id: 1, origem: "sugerido" }],
    });
  });

  it("leituras são GET", async () => {
    await api.fetchMateriaPrimaInsumos(false);
    await api.fetchPapeisEmUso(2025);
    expect(apiFetch.mock.calls).toEqual([
      ["/admin/system/custos/materia-prima/insumos?include_inactive=false"],
      ["/admin/system/custos/materia-prima/papeis/em-uso?desde_ano=2025"],
    ]);
  });
});
