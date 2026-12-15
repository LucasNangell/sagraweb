import { describe, expect, it } from "vitest";
import { defaultOsFilters } from "@/features/os/osFiltersStore";
import { buildReportFilters, reportSearchFilters } from "./utils";

describe("filtros do relatório", () => {
  it("envia múltiplas OS, anos e seleções como na busca da home", () => {
    const filters = {
      ...defaultOsFilters(), nrOs: 2244, nrOsList: [2244, 2250], anos: [2024, 2025],
      produtos: ["Livro", "Cartaz"], solicitantes: ["Solicitante A", "Solicitante B"],
      situacao: ["Em andamento"], categorias: ["Interno"], formatos: ["A4"],
      includeSp: false,
    };
    expect(buildReportFilters(filters)).toMatchObject({
      home_search: true, nros: ["2244", "2250"], anos: ["2024", "2025"],
      produtos: ["Cartaz", "Livro"], solicitantes: ["Solicitante A", "Solicitante B"],
      situacao: ["Em andamento"], categorias: ["Interno"], formatos: ["A4"],
      include_os: true, include_sp: false, exact_os_lookup: true,
    });
    expect(reportSearchFilters(filters).nrOsList).toEqual([2244, 2250]);
  });

  it("aplica a mesma regra de texto mínimo da home", () => {
    const filters = { ...defaultOsFilters(), titulo: "ab", papel: "pa" };
    expect(reportSearchFilters(filters)).toMatchObject({ titulo: "", papel: "" });
    expect(buildReportFilters(filters)).not.toHaveProperty("titulo");
  });

  it("só envia debitar_cgraf quando o checkbox está marcado", () => {
    expect(buildReportFilters(defaultOsFilters())).not.toHaveProperty("debitar_cgraf");
    expect(buildReportFilters(defaultOsFilters(), true)).toMatchObject({ debitar_cgraf: true });
  });
});
