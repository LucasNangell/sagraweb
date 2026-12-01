import { isGravacaoPendenteSituacao } from "@/features/gravacao-externa/constants";

import type { HistoryPayload } from "./types";

export interface AndamentoLoteAlvo {
  ano: number;
  nro: number;
}

export interface AndamentoLoteResultado {
  ok: AndamentoLoteAlvo[];
  falhas: Array<AndamentoLoteAlvo & { erro: string }>;
}

/**
 * Situações que no fluxo individual abrem um formulário próprio (protocolo de
 * entrega, arquivos da gravação pendente) e por isso não podem ir em lote.
 */
export function motivoBloqueioLote(situacao: string): string | null {
  const s = situacao.trim();
  if (s === "Entregue") {
    return "“Entregue” pede o protocolo de entrega de cada OS — lance individualmente.";
  }
  if (isGravacaoPendenteSituacao(s)) {
    return "“Gravação Pendente” pede os arquivos de cada OS — lance individualmente.";
  }
  return null;
}

/**
 * Lança o mesmo andamento em cada OS, em sequência (a API grava MySQL e MDB e
 * trava a OS durante o lançamento). Uma falha não interrompe as demais.
 */
export async function lancarAndamentoEmLote(
  alvos: readonly AndamentoLoteAlvo[],
  payload: HistoryPayload,
  adicionar: (ano: number, nro: number, payload: HistoryPayload) => Promise<unknown>,
  onProgresso?: (feitos: number, total: number) => void,
): Promise<AndamentoLoteResultado> {
  const resultado: AndamentoLoteResultado = { ok: [], falhas: [] };
  let feitos = 0;
  for (const alvo of alvos) {
    try {
      await adicionar(alvo.ano, alvo.nro, { ...payload, confirm_main_os_target: true });
      resultado.ok.push(alvo);
    } catch (e) {
      resultado.falhas.push({
        ...alvo,
        erro: e instanceof Error ? e.message : "falha",
      });
    }
    feitos += 1;
    onProgresso?.(feitos, alvos.length);
  }
  return resultado;
}

export function resumoFalhasLote(falhas: AndamentoLoteResultado["falhas"]): string {
  return falhas
    .slice(0, 5)
    .map((f) => `${f.nro}/${f.ano}: ${f.erro}`)
    .join("\n")
    .concat(falhas.length > 5 ? `\n… e mais ${falhas.length - 5}` : "");
}
