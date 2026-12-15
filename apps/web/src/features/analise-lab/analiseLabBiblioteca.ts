/** Helpers da biblioteca própria do Análise Lab. */
import type { AnaliseLabProblema } from "@/api/analiseLab";

export const ANALISE_LAB_BIBLIOTECA_QUERY_KEY = ["analise-lab-biblioteca"] as const;

function textoSimples(html: string): string {
  return html.replace(/<[^>]+>/g, " ");
}

/** Busca por título, descrição e providências, sem diferenciar acentos. */
export function filterProblemas(
  problemas: AnaliseLabProblema[],
  search: string,
): AnaliseLabProblema[] {
  const norm = (v: string) =>
    v.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const term = norm(search.trim());
  if (!term) return problemas;
  return problemas.filter((p) =>
    norm(
      [p.TituloPT, textoSimples(p.descricao || ""), ...p.providencias.map((x) => x.texto)].join(" "),
    ).includes(term),
  );
}

/** Agrupa na ordem de categoria definida no banco; títulos em ordem alfabética. */
export function groupByCategoria(
  problemas: AnaliseLabProblema[],
): [string, AnaliseLabProblema[]][] {
  const sorted = [...problemas].sort(
    (a, b) =>
      (a.categoriaOrdem || 9999) - (b.categoriaOrdem || 9999) ||
      (a.Categoria || "").localeCompare(b.Categoria || "", "pt-BR") ||
      (a.TituloPT || "").localeCompare(b.TituloPT || "", "pt-BR"),
  );
  const out = new Map<string, AnaliseLabProblema[]>();
  for (const p of sorted) {
    const key = p.Categoria || "Sem categoria";
    out.set(key, [...(out.get(key) ?? []), p]);
  }
  return [...out.entries()];
}
