/** Preferência local das situações exibidas na lista de SPs da Papelaria. */
export const PAPELARIA_SP_SITUACOES_KEY = "sagra_papelaria_sp_situacoes";

const EXIBIR_OS_KEY = "sagra_papelaria_exibir_os";

export function loadExibirOs(): boolean {
  try {
    return localStorage.getItem(EXIBIR_OS_KEY) === "true";
  } catch {
    return false;
  }
}

export function saveExibirOs(enabled: boolean): void {
  if (enabled) localStorage.setItem(EXIBIR_OS_KEY, "true");
  else localStorage.removeItem(EXIBIR_OS_KEY);
}

export function loadPapelariaSpSituacoes(): string[] {
  try {
    const raw = localStorage.getItem(PAPELARIA_SP_SITUACOES_KEY);
    if (!raw) return [];
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((item): item is string => typeof item === "string")
      .map((item) => item.trim())
      .filter(Boolean);
  } catch {
    return [];
  }
}

/** Andamentos fora da lista padrão: tudo o mais no setor SEFOC aparece sem configurar nada. */
export const PAPELARIA_SP_SITUACOES_EXCLUIDAS_PADRAO = [
  "Entregue",
  "Cancelado",
  "Aguard. Aprovação",
  "Pendência Usuário",
  "Produção Suspensa",
] as const;

const normalizar = (s: string) => s.trim().toLocaleLowerCase("pt-BR");
const EXCLUIDAS = new Set(PAPELARIA_SP_SITUACOES_EXCLUIDAS_PADRAO.map(normalizar));

/** Situações da lista padrão, a partir de todas as situações cadastradas. */
export function situacoesPadraoPapelaria(todas: readonly string[]): string[] {
  return todas.filter((s) => s.trim() && !EXCLUIDAS.has(normalizar(s)));
}

/** Volta à lista padrão (remove a escolha pessoal). */
export function clearPapelariaSpSituacoes(): void {
  localStorage.removeItem(PAPELARIA_SP_SITUACOES_KEY);
}

export function savePapelariaSpSituacoes(situacoes: string[]): void {
  const cleaned = [
    ...new Set(
      situacoes
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  ];
  localStorage.setItem(PAPELARIA_SP_SITUACOES_KEY, JSON.stringify(cleaned));
}
