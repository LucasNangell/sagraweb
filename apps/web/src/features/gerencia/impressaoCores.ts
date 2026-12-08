/**
 * Sincronia Impressão ↔ Cores ↔ F/V na tabela de variações.
 *
 * Cores do Access (tabCores): Policromia, Preto, Duas Cores, Pantone, Azul, Relev Seco,
 * Sem Cor… Só trocamos a cor quando a impressão a determina sem ambiguidade e a cor
 * atual é uma das "automáticas" — uma cor especial escolhida pelo usuário (Pantone,
 * Azul, Relevo Seco…) nunca é sobrescrita.
 */
import {
  classifyCoresKind,
  formatImpressao,
  impressaoAfterCoresChange,
  impressaoAfterFvChange,
  loteCoresValue,
  parseImpressao,
  type TechSpecLote,
} from "./techSpec";

type Lote = Pick<
  TechSpecLote,
  "impressao" | "frente_verso" | "cores_link" | "cores_desc"
>;

function norm(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

const COR_POR_CORES: Record<number, string> = {
  1: "Preto",
  2: "Duas Cores",
  4: "Policromia",
};

const AUTOMATICAS = new Set(Object.values(COR_POR_CORES).map(norm));

function findInCatalog(nome: string, catalog: string[]): string | null {
  const key = norm(nome);
  return catalog.find((c) => norm(c) === key) ?? null;
}

/** Cor gerenciada pela impressão: vazia, Preto/Duas Cores/Policromia ou "4x4"/"1/0". */
function isCorAutomatica(value: string): boolean {
  const v = value.trim();
  return !v || AUTOMATICAS.has(norm(v)) || parseImpressao(v) != null;
}

/**
 * Cor do catálogo para a impressão (ex.: 4/4 → Policromia, 1/0 → Preto, 2/2 → Duas Cores).
 * `null` = não determinável (4/1, 3/x…), cor especial do usuário ou cor já equivalente.
 */
export function coresForImpressao(
  impressao: string,
  coresAtual: string,
  catalog: string[],
): string | null {
  const parsed = parseImpressao(impressao);
  if (!parsed) return null;
  const lados = parsed.verso > 0 ? [parsed.frente, parsed.verso] : [parsed.frente];
  if (new Set(lados).size !== 1) return null;
  const nome = COR_POR_CORES[parsed.frente];
  if (!nome) return null;
  const alvo = findInCatalog(nome, catalog);
  if (!alvo) return null;
  if (!isCorAutomatica(coresAtual)) return null;
  return norm(coresAtual) === norm(alvo) ? null : alvo;
}

/** Ao escolher a cor: Preto → 1/x, Policromia → 4/x, Duas Cores → 2/x (mantém o verso). */
export function impressaoForCores(lote: Lote, coresValue: string): string {
  if (norm(coresValue) === norm(COR_POR_CORES[2])) {
    const atual = parseImpressao(lote.impressao);
    const verso = atual ? (atual.verso > 0 ? 2 : 0) : lote.frente_verso ? 2 : 0;
    return formatImpressao(2, verso);
  }
  return impressaoAfterCoresChange(lote, coresValue);
}

/**
 * F/V Não → verso 0 (4/4 → 4/0); Sim → verso igual à frente (4/0 → 4/4).
 * Sem impressão nem cor conhecida, só marca o F/V (não inventa 1/1).
 */
export function impressaoForFv(lote: Lote, fv: boolean): string {
  const conhecida =
    parseImpressao(lote.impressao) ||
    parseImpressao(loteCoresValue(lote)) ||
    classifyCoresKind(loteCoresValue(lote));
  if (!conhecida) return lote.impressao ?? "";
  return impressaoAfterFvChange(lote, fv);
}
