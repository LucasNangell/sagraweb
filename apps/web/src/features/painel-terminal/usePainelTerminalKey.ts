import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import {
  requestPainelTerminalChave,
  type PainelTerminalChaveResponse,
  type PainelTerminalStatus,
} from "@/api/painelTerminal";
import {
  getPainelClientId,
  readPainelMirrorClientId,
} from "@/features/dashboard-setor/painelClientId";

/** Enquanto espera o admin, consulta com mais frequência para liberar logo. */
export const PAINEL_TERMINAL_PENDING_POLL_MS = 15_000;
/** Com chave ativa, revalida de tempos em tempos (detecta troca de IP). */
export const PAINEL_TERMINAL_ACTIVE_POLL_MS = 5 * 60_000;

export interface PainelTerminalState {
  /** `idle` = desligado/ainda não consultado; `erro` = falha de rede/servidor. */
  status: PainelTerminalStatus | "idle" | "erro";
  codigo?: string;
  aviso?: string;
  motivo?: string;
  /** Chave ativa no IP do cadastro com permissão de painel tablet. */
  podeLancar?: boolean;
  /** Aumenta a cada mudança que pode alterar o acesso por IP (liberação, troca de IP). */
  revision: number;
}

const INITIAL_STATE: PainelTerminalState = { status: "idle", revision: 0 };

export const PainelTerminalContext = createContext<PainelTerminalState | null>(null);

export function usePainelTerminalState(): PainelTerminalState | null {
  return useContext(PainelTerminalContext);
}

function nextState(
  prev: PainelTerminalState,
  res: PainelTerminalChaveResponse,
): PainelTerminalState {
  const accessMayChange =
    res.status !== prev.status || Boolean(res.ipMigrado);
  return {
    status: res.status,
    codigo: res.codigo,
    aviso: res.aviso,
    motivo: res.motivo,
    podeLancar: res.status === "ativa" && res.podeLancar === true,
    revision: accessMayChange ? prev.revision + 1 : prev.revision,
  };
}

/**
 * Chave do terminal de painel aberto sem login. Nunca bloqueia a página: se a
 * consulta falhar, `ready` fica true e o acesso segue só pela regra de IP.
 * Desligado em janelas espelhadas (`?mirror=`), que não são o terminal real.
 */
export function usePainelTerminalKey(enabled: boolean): {
  state: PainelTerminalState;
  ready: boolean;
} {
  const active = enabled && readPainelMirrorClientId() === null;
  const [state, setState] = useState<PainelTerminalState>(INITIAL_STATE);
  const [ready, setReady] = useState(!active);
  const inFlight = useRef(false);

  const check = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      const res = await requestPainelTerminalChave(getPainelClientId());
      setState((prev) => nextState(prev, res));
    } catch (err) {
      console.warn("[painel-terminal] chave:", err);
      setState((prev) =>
        prev.status === "idle" ? { ...prev, status: "erro" } : prev,
      );
    } finally {
      inFlight.current = false;
      setReady(true);
    }
  }, []);

  useEffect(() => {
    if (!active) {
      setReady(true);
      return;
    }
    setReady(false);
    void check();
  }, [active, check]);

  const pollMs =
    state.status === "pendente"
      ? PAINEL_TERMINAL_PENDING_POLL_MS
      : PAINEL_TERMINAL_ACTIVE_POLL_MS;

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => {
      void check();
    }, pollMs);
    return () => window.clearInterval(timer);
  }, [active, check, pollMs]);

  return { state, ready };
}
