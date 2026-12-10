/** Ação do menu de contexto da lista, consumida pelo painel da SP após a seleção. */

export type PapelariaPendingSpAction =
  | "abrir-pasta"
  | "gerar-corel"
  | "gerar-prova-corel"
  | "abrir-corel"
  | "imposicao"
  | "timbrado-digital"
  | "print-ficha";

type Pending = {
  action: PapelariaPendingSpAction;
  ano: number;
  nro: number;
};

let pending: Pending | null = null;

export function queuePapelariaSpAction(
  action: PapelariaPendingSpAction,
  row: { ano: number; nr_os: number },
): void {
  pending = { action, ano: row.ano, nro: row.nr_os };
}

export function takePapelariaSpAction(
  ano: number,
  nro: number,
): PapelariaPendingSpAction | null {
  if (!pending) return null;
  if (pending.ano !== ano || pending.nro !== nro) return null;
  const action = pending.action;
  pending = null;
  return action;
}

export function peekPapelariaSpAction(): Pending | null {
  return pending;
}

/** Testes. */
export function clearPapelariaSpAction(): void {
  pending = null;
}
