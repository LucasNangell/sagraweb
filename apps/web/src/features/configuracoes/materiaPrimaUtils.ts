import type {
  MateriaPrimaInsumo,
  MateriaPrimaInsumoPayload,
  PapelStatus,
  PapelStatusKind,
} from "@/features/configuracoes/materiaPrimaTypes";

export const MATERIA_PRIMA_KEYS = {
  all: ["admin", "materia-prima"] as const,
  meta: ["admin", "materia-prima", "meta"] as const,
  insumos: ["admin", "materia-prima", "insumos"] as const,
  papeis: ["admin", "materia-prima", "papeis"] as const,
  papeisEmUso: (ano: number) => ["admin", "materia-prima", "papeis-em-uso", ano] as const,
  acabamentos: ["admin", "materia-prima", "acabamentos"] as const,
};

export const MP_INPUT_CLASS =
  "h-9 w-full rounded-lg border border-slate-300 bg-white px-3 text-xs outline-none ring-secondary-blue/30 focus:ring-2 disabled:bg-slate-50 disabled:text-slate-500";

export const CATEGORIA_LABELS: Record<string, string> = {
  papel: "Papel",
  chapa: "Chapa",
  filme: "Filme",
  tinta: "Tinta",
  bopp: "BOPP (laminação)",
  cola: "Cola",
  grampo: "Grampo",
  espiral: "Espiral",
  capa_pvc: "Capa PVC",
};

export function categoriaLabel(categoria: string): string {
  return CATEGORIA_LABELS[categoria] ?? categoria.charAt(0).toUpperCase() + categoria.slice(1);
}

export function formatBrl(n: number | null | undefined, digits = 2): string {
  if (n == null || Number.isNaN(n)) return "—";
  return n.toLocaleString("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: digits,
    maximumFractionDigits: Math.max(digits, 2),
  });
}

/** Aceita "1.234,56", "1234,56" e "1234.56". Vazio/inválido/negativo → null. */
export function parseDecimalBr(raw: string): number | null {
  const text = raw.trim();
  if (!text) return null;
  const normalized = text.includes(",") ? text.replace(/\./g, "").replace(",", ".") : text;
  const value = Number(normalized);
  if (!Number.isFinite(value) || value < 0) return null;
  return value;
}

export function toInputBr(n: number | null | undefined): string {
  if (n == null || Number.isNaN(n)) return "";
  return String(n).replace(".", ",");
}

/** Espelha `_unit_from` do backend (orcamento_admin_service): custo por unidade de consumo. */
export function precoUnitario(categoria: string, bruto: number, qtdEmbalagem: number): number {
  const qtd = qtdEmbalagem || 1;
  const cat = categoria.trim().toLowerCase();
  if (cat === "tinta") return bruto * qtd;
  if (cat === "bopp" || cat === "capa_pvc") return bruto;
  return qtd ? bruto / qtd : 0;
}

export function regraPrecoUnitario(categoria: string): string {
  const cat = categoria.trim().toLowerCase();
  if (cat === "tinta") return "preço por kg × kg da embalagem";
  if (cat === "bopp" || cat === "capa_pvc") return "preço da embalagem inteira";
  return "preço da embalagem ÷ quantidade";
}

/** Preço que o cálculo usa (cadastro); `preco_unitario` pode vir trocado pelo custo do estoque. */
export function precoCalculo(item: MateriaPrimaInsumo, tecnologia: "offset" | "digital"): number {
  const cadastro = item.preco_cadastro ?? item.preco_unitario;
  if (tecnologia === "digital") {
    const dig = item.preco_unitario_digital ?? 0;
    return dig > 0 ? dig : cadastro;
  }
  return cadastro;
}

export interface InsumoFormState {
  codigo: string;
  categoria: string;
  especificacao: string;
  unidade: string;
  qtdEmbalagem: string;
  precoBruto: string;
  precoBrutoDigital: string;
  rendimentoA4: string;
  formatoFolha: string;
  aliases: string;
  ativo: boolean;
}

export const EMPTY_INSUMO_FORM: InsumoFormState = {
  codigo: "",
  categoria: "papel",
  especificacao: "",
  unidade: "",
  qtdEmbalagem: "1",
  precoBruto: "",
  precoBrutoDigital: "",
  rendimentoA4: "",
  formatoFolha: "",
  aliases: "",
  ativo: true,
};

export function insumoToForm(item: MateriaPrimaInsumo): InsumoFormState {
  return {
    codigo: item.codigo,
    categoria: item.categoria,
    especificacao: item.especificacao,
    unidade: item.unidade ?? "",
    qtdEmbalagem: toInputBr(item.qtd_embalagem),
    precoBruto: toInputBr(item.preco_bruto),
    precoBrutoDigital: toInputBr(item.preco_bruto_digital ?? item.preco_bruto),
    rendimentoA4: toInputBr(item.rendimento_a4 ?? null),
    formatoFolha: item.formato_folha ?? "",
    aliases: (item.aliases ?? []).join(", "),
    ativo: item.ativo,
  };
}

export function parseAliases(raw: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of raw.split(/[,;\n]/)) {
    const alias = part.trim();
    const key = alias.toLowerCase();
    if (alias && !seen.has(key)) {
      seen.add(key);
      out.push(alias);
    }
  }
  return out;
}

/**
 * Monta o payload completo. A API regrava todos os campos, então apelidos, rendimento e
 * preço Digital precisam ir sempre (omitir apagaria os apelidos e igualaria o Digital ao Offset).
 */
export function formToInsumoPayload(form: InsumoFormState): MateriaPrimaInsumoPayload {
  const codigo = form.codigo.trim();
  const categoria = form.categoria.trim().toLowerCase();
  const especificacao = form.especificacao.trim();
  if (!codigo) throw new Error("Informe o código do insumo.");
  if (codigo.length > 32) throw new Error("Código: no máximo 32 caracteres.");
  if (!categoria) throw new Error("Informe a categoria.");
  if (!especificacao) throw new Error("Informe a especificação.");
  const qtd = parseDecimalBr(form.qtdEmbalagem);
  if (qtd == null || qtd <= 0) throw new Error("Quantidade da embalagem deve ser maior que zero.");
  const bruto = parseDecimalBr(form.precoBruto);
  if (bruto == null) throw new Error("Informe o preço Offset (≥ 0).");
  const brutoDigital = form.precoBrutoDigital.trim() ? parseDecimalBr(form.precoBrutoDigital) : bruto;
  if (brutoDigital == null) throw new Error("Preço Digital inválido.");
  const rendimento = form.rendimentoA4.trim() ? parseDecimalBr(form.rendimentoA4) : null;
  if (form.rendimentoA4.trim() && rendimento == null) throw new Error("Rendimento A4 inválido.");
  return {
    codigo,
    categoria,
    especificacao,
    unidade: form.unidade.trim() || null,
    qtd_embalagem: qtd,
    preco_bruto: bruto,
    preco_bruto_digital: brutoDigital,
    rendimento_a4: rendimento,
    formato_folha: form.formatoFolha.trim() || null,
    aliases: parseAliases(form.aliases),
    ativo: form.ativo,
  };
}

export function contarStatusPapeis(items: PapelStatus[]): Record<PapelStatusKind | "total", number> {
  const out = { total: items.length, vinculado: 0, sugerido: 0, sem_vinculo: 0 };
  for (const item of items) out[item.status] += 1;
  return out;
}

export function normalizarBusca(text: string): string {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}
