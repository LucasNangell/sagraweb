import { describe, expect, it } from "vitest";

import {
  componentesPadraoParaProduto,
  parseFaixaPaginas,
  produtoTemCapa,
  renameComponenteAt,
  sanitizeComponenteNome,
} from "./componentesTabs";
import {
  createComponente,
  createGenericoComponente,
  createNamedComponente,
  type TechSpec,
} from "./techSpec";

const spec = (...componentes: TechSpec["componentes"]): TechSpec => ({
  version: 1,
  componentes,
});

describe("nome do componente (rótulo nos memos do Access)", () => {
  it("remove separadores dos memos e limita o tamanho", () => {
    expect(sanitizeComponenteNome("  Capa: dura | 2;\n")).toBe("Capa dura 2");
    expect(sanitizeComponenteNome("x".repeat(80))).toHaveLength(40);
  });

  it("nome igual a rótulo legado assume o tipo; renomear livremente mantém", () => {
    const s = spec(createComponente("CAPA"), createNamedComponente("Parte 2"));
    const r1 = renameComponenteAt(s, 1, "miolo");
    expect("spec" in r1 && r1.spec.componentes[1]).toMatchObject({ nome: "miolo", tipo: "MIOLO" });
    const r2 = renameComponenteAt(s, 0, "Capa dura");
    expect("spec" in r2 && r2.spec.componentes[0]).toMatchObject({ nome: "Capa dura", tipo: "CAPA" });
  });

  it("recusa vazio, duplicado e Arquivo com vários componentes", () => {
    const s = spec(createComponente("CAPA"), createComponente("MIOLO"));
    expect(renameComponenteAt(s, 0, "  ")).toHaveProperty("error");
    expect(renameComponenteAt(s, 0, "MIOLO")).toHaveProperty("error");
    expect(renameComponenteAt(s, 0, "Arquivo")).toHaveProperty("error");
  });
});

describe("abas padrão por produto", () => {
  it("reconhece produtos com capa", () => {
    expect(produtoTemCapa("livro")).toBe(true);
    expect(produtoTemCapa("Revista c/ capa")).toBe(true);
    expect(produtoTemCapa("Folder")).toBe(false);
  });

  it("produto com capa troca Arquivo vazio por Capa + Miolo", () => {
    const base = spec(createGenericoComponente({ paginas: 40, maquina: "Offset" }));
    const next = componentesPadraoParaProduto(base, "Livro");
    expect(next?.componentes.map((c) => [c.nome, c.tipo, c.lotes[0]!.paginas, c.lotes[0]!.maquina_link])).toEqual([
      ["Capa", "CAPA", 4, "Offset"],
      ["Miolo", "MIOLO", 36, "Offset"],
    ]);
  });

  it("produto sem capa volta Capa + Miolo vazios para Arquivo", () => {
    const base = componentesPadraoParaProduto(spec(createGenericoComponente({ paginas: 40 })), "Livro")!;
    const next = componentesPadraoParaProduto(base, "Folder");
    expect(next?.componentes.map((c) => [c.nome, c.lotes[0]!.paginas])).toEqual([["Arquivo", 40]]);
  });

  it("não reestrutura componentes já especificados", () => {
    const g = createGenericoComponente({ paginas: 40, papel: "Offset 90" });
    expect(componentesPadraoParaProduto(spec(g), "Livro")).toBeNull();
    const capa = createComponente("CAPA");
    capa.lotes[0]!.papel_link = "CF 250g";
    expect(componentesPadraoParaProduto(spec(capa, createComponente("MIOLO")), "Folder")).toBeNull();
  });
});

describe("coluna Páginas", () => {
  it("vazio ou Todas = todas as páginas", () => {
    expect(parseFaixaPaginas("")).toEqual({ ok: true, normalized: "", count: 0 });
    expect(parseFaixaPaginas(" todas ")).toEqual({ ok: true, normalized: "", count: 0 });
  });

  it("normaliza, ordena e junta intervalos", () => {
    expect(parseFaixaPaginas("9-12; 1 a 4, 5, 3")).toEqual({ ok: true, normalized: "1-5, 9-12", count: 9 });
  });

  it("recusa texto inválido, página 0 e intervalo invertido", () => {
    expect(parseFaixaPaginas("capa")).toMatchObject({ ok: false });
    expect(parseFaixaPaginas("0-3")).toMatchObject({ ok: false });
    expect(parseFaixaPaginas("8-3")).toMatchObject({ ok: false });
  });
});
