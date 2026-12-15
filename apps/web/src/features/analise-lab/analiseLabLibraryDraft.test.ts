import { describe, expect, it } from "vitest";

import type { AnaliseLabProblema } from "@/api/analiseLab";

import { filterProblemas, groupByCategoria } from "./analiseLabBiblioteca";
import { buildLibraryDraft } from "./analiseLabLibraryDraft";

const baseProblema = (over: Partial<AnaliseLabProblema> = {}): AnaliseLabProblema => ({
  ID: 12,
  TituloPT: "Sangria insuficiente",
  ProbTecHTML: "<p>Texto do problema</p>",
  Categoria: "Sangria",
  categoriaId: 7,
  categoriaOrdem: 70,
  descricao: "<p>Texto do problema</p>",
  observacoes: "",
  notaInterna: "",
  resolucaoObrigatoriaPadrao: false,
  ativo: true,
  origemProblemaPadraoId: 80,
  providencias: [],
  ...over,
});

describe("buildLibraryDraft", () => {
  it("builds a draft from library problem without persisting", () => {
    const draft = buildLibraryDraft({
      problema: baseProblema(),
      escopo: "pagina",
      pagina: 7,
      pageSpec: "1-3",
    });
    expect(draft.idProblemaLab).toBe(12);
    expect(draft.idProblemaPadrao).toBe(80);
    expect(draft.titulo).toBe("Sangria insuficiente");
    expect(draft.escopo).toBe("pagina");
    expect(draft.pagina).toBe(7);
    expect(draft.paginas).toBe("7");
    expect(draft.htmlSnapshot).toContain("Texto do problema");
    expect(draft.id).toBeUndefined();
    expect(draft.resolucaoObrigatoria).toBe(false);
  });

  it("copies structured providencias with tipo and default selection", () => {
    const draft = buildLibraryDraft({
      problema: baseProblema({
        ProbTecHTML: `<p>Desc</p><ul class="action-list"><li class="action-item">Revisar PDF; ou</li></ul>`,
        notaInterna: "Zoom de 150%",
        resolucaoObrigatoriaPadrao: true,
        providencias: [
          { texto: "Enviar novo PDF\nCom sangria de 5mm", tipo: "cliente_corrige", ordem: 0, selecionadaPadrao: true },
          { texto: "Autorizar a impressão", tipo: "imprimir_como_esta", ordem: 1, selecionadaPadrao: false },
        ],
      }),
      escopo: "pagina",
      pagina: 1,
      pageSpec: "1",
    });
    expect(draft.htmlSnapshot.toLowerCase()).not.toContain("revisar pdf");
    expect(draft.providencias?.map((p) => [p.texto, p.tipo, p.selecionada])).toEqual([
      ["Enviar novo PDF\nCom sangria de 5mm", "cliente_corrige", true],
      ["Autorizar a impressão", "imprimir_como_esta", false],
    ]);
    expect(draft.notaInterna).toBe("Zoom de 150%");
    expect(draft.resolucaoObrigatoria).toBe(true);
  });

  it("uses pageSpec for multi-page escopo", () => {
    const draft = buildLibraryDraft({
      problema: baseProblema({ ID: 3, TituloPT: "Marca", ProbTecHTML: "<p>X</p>" }),
      escopo: "paginas",
      pagina: 2,
      pageSpec: "1-15,20",
    });
    expect(draft.pagina).toBe(1);
    expect(draft.paginas).toBe("1-15,20");
  });
});

describe("biblioteca do Lab", () => {
  const lista = [
    baseProblema({ ID: 1, TituloPT: "Cores - RGB", Categoria: "Cores", categoriaOrdem: 100 }),
    baseProblema({ ID: 2, TituloPT: "Arquivo desmembrado", Categoria: "Arquivo", categoriaOrdem: 10 }),
    baseProblema({
      ID: 3,
      TituloPT: "Cores - Overprint",
      Categoria: "Cores",
      categoriaOrdem: 100,
      providencias: [{ texto: "Aplicar sobreimpressão", tipo: "cliente_corrige", ordem: 0, selecionadaPadrao: true }],
    }),
  ];

  it("agrupa pela ordem da categoria e título", () => {
    expect(groupByCategoria(lista).map(([c, ps]) => [c, ps.map((p) => p.ID)])).toEqual([
      ["Arquivo", [2]],
      ["Cores", [3, 1]],
    ]);
  });

  it("busca em título e providências sem acento", () => {
    expect(filterProblemas(lista, "sobreimpressao").map((p) => p.ID)).toEqual([3]);
    expect(filterProblemas(lista, "  ").length).toBe(3);
  });
});
