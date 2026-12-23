/**
 * Passagem de estado entre a versão aberta e a versão nova do sistema.
 *
 * As duas versões convivem na mesma página por alguns segundos, então este contrato
 * é lido por builds diferentes: só acrescente campos opcionais. Mudou o formato de um
 * valor transferido? Mude a chave dele.
 */
import { dehydrate, hydrate, type DehydratedState, type QueryClient } from "@tanstack/react-query";
import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

import { fetchCurrentSession, fetchPermissions } from "@/features/auth/api";
import { useAuthStore } from "@/features/auth/authStore";
import { parsePermissionsFromApi } from "@/features/auth/permissions";
import { defaultOsFilters, useOsFiltersStore } from "@/features/os/osFiltersStore";
import { useOsSelectionStore } from "@/features/os/osSelectionStore";

export interface EstadoTransferido {
  /** Estado local de telas (ver `useEstadoTransferivel`). */
  valores: Record<string, unknown>;
  consultas: DehydratedState;
  sessao: Pick<
    ReturnType<typeof useAuthStore.getState>,
    "user" | "permissions" | "isAuthenticated"
  >;
  filtros: Pick<
    ReturnType<typeof useOsFiltersStore.getState>,
    "filters" | "globalSearch" | "filtersExpanded"
  >;
  selecao: Pick<
    ReturnType<typeof useOsSelectionStore.getState>,
    "selected" | "multi" | "anchorKey"
  >;
}

export interface Passagem {
  container: HTMLElement;
  estado: EstadoTransferido;
  /** A versão nova não conseguiu montar: a antiga continua na tela. */
  falhou: (motivo: unknown, temporaria?: boolean) => void;
}

export interface AppMontado {
  /** Ainda buscando dados. */
  ocupado: () => boolean;
  /** Chamado quando este app passa a ser o visível. */
  ativar: () => void;
  desmontar: () => void;
}

export type MontarApp = (passagem: Passagem | null) => AppMontado;

declare global {
  interface Window {
    /** Versões já carregadas nesta página, por build id. */
    __SAGRA_VERSOES__?: Record<string, MontarApp>;
    /** Presente enquanto a versão nova é preparada: ela não monta sozinha nem recarrega a página. */
    __SAGRA_PREPARANDO__?: boolean;
  }
}

let passagemAtual: Passagem | null = null;
let entrouPorTroca = false;
const valores = new Map<string, unknown>();

/** True se este app entrou no lugar de uma versão anterior, sem carregar a página. */
export function abriuPorTroca(): boolean {
  return entrouPorTroca;
}

/** True enquanto este app monta escondido, antes de substituir a versão anterior. */
export function recebendoPassagem(): boolean {
  return passagemAtual !== null;
}

export function capturarEstado(queryClient: QueryClient): EstadoTransferido {
  const { user, permissions, isAuthenticated } = useAuthStore.getState();
  const { filters, globalSearch, filtersExpanded } = useOsFiltersStore.getState();
  const { selected, multi, anchorKey } = useOsSelectionStore.getState();
  return {
    valores: Object.fromEntries(valores),
    // Só o que está na tela: dado antigo de outra página não deve chegar a uma tela nova.
    consultas: dehydrate(queryClient, {
      shouldDehydrateQuery: (query) => query.state.status === "success" && query.isActive(),
    }),
    sessao: { user, permissions, isAuthenticated },
    filtros: { filters, globalSearch, filtersExpanded },
    selecao: { selected, multi, anchorKey },
  };
}

export function receberPassagem(passagem: Passagem, queryClient: QueryClient): void {
  passagemAtual = passagem;
  entrouPorTroca = true;
  const { consultas, sessao, filtros, selecao } = passagem.estado;
  useAuthStore.setState({ ...sessao, isHydrating: false });
  useOsFiltersStore.setState({
    ...filtros,
    filters: { ...defaultOsFilters(), ...filtros.filters },
  });
  useOsSelectionStore.setState(selecao);
  hydrate(queryClient, consultas);
  // Mostra os dados atuais e busca de novo, no formato que a versão nova espera.
  void queryClient.invalidateQueries({ refetchType: "none" });
}

export function encerrarPassagem(): void {
  passagemAtual = null;
}

/** Confere a sessão recebida sem passar por "Validando sessão…". */
export async function iniciarSessao(): Promise<void> {
  const passagem = passagemAtual;
  const { user, isAuthenticated, hydrate: validar } = useAuthStore.getState();
  if (!passagem) return validar();
  if (!isAuthenticated) return;
  try {
    const atual = await fetchCurrentSession();
    if (!atual || Number(atual.ponto) !== Number(user?.ponto)) {
      throw new Error("Sessão mudou durante a atualização.");
    }
    useAuthStore.setState({ permissions: parsePermissionsFromApi(await fetchPermissions()) });
  } catch (motivo) {
    passagem.falhou(motivo, true);
  }
}

/** `useState` cujo valor acompanha o usuário para a versão nova do sistema. */
export function useEstadoTransferivel<T>(
  chave: string,
  inicial: T | (() => T),
): [T, Dispatch<SetStateAction<T>>] {
  const [valor, setValor] = useState<T>(() => {
    const recebidos = passagemAtual?.estado.valores;
    if (recebidos && chave in recebidos) return recebidos[chave] as T;
    return typeof inicial === "function" ? (inicial as () => T)() : inicial;
  });
  useEffect(() => {
    valores.set(chave, valor);
    return () => {
      valores.delete(chave);
    };
  }, [chave, valor]);
  return [valor, setValor];
}
