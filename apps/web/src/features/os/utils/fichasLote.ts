import type { ImpressoOsRef } from "./impressoReportUrl";
import { normalizarItens } from "./impressoReportUrl";

export const FICHAS_LOTE_EVENT = "sagra:os-fichas-lote";

/** Pede ao OsFichasLoteHost a impressão das fichas de várias OS, uma a uma. */
export function abrirFichasLote(itens: ImpressoOsRef[]): void {
  window.dispatchEvent(
    new CustomEvent<{ itens: ImpressoOsRef[] }>(FICHAS_LOTE_EVENT, {
      detail: { itens: normalizarItens(itens) },
    }),
  );
}
