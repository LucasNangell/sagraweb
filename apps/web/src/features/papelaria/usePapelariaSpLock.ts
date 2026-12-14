import { useEffect, useRef, useState } from "react";

import { acquireOsEditLock, releaseOsEditLockKeepalive } from "@/api/os";
import { newOsEditLockToken } from "@/features/os/hooks/useOsEditLock";
import { getApiErrorDetail } from "@/lib/api";

/** Quem está com a SP aberta na Papelaria (trava de outro usuário). */
export type PapelariaSpBloqueio = {
  nome: string;
  /** ISO local (`acquired_at` da trava), ou null se o servidor não informou. */
  desde: string | null;
};

/**
 * Renova a trava e, se bloqueado, tenta de novo neste intervalo. Bem abaixo do
 * TTL de 90 s do servidor (`os_edit_lock_service.TTL_SECONDS`).
 */
export const PAPELARIA_SP_LOCK_INTERVAL_MS = 15_000;

/**
 * Trava de trabalho da SP aberta na Papelaria (mesma `tab_os_edit_lock` da OS,
 * origem «papelaria»).
 *
 * - Ao abrir a SP adquire a trava; quem chega depois recebe 409 e vê
 *   «Em uso por …» (o retorno é o bloqueio).
 * - A cada intervalo readquire com o mesmo token: renova a trava e a retoma se o
 *   editor de andamento da própria tela trocou o token ou a liberou.
 * - Bloqueado, tenta de novo no mesmo intervalo: quando o outro sai (libera ao
 *   trocar de SP/fechar a aba) ou a trava expira (90 s sem renovação), a tela
 *   libera sozinha.
 * - Renova também com a aba oculta: quem edita no Corel com o navegador
 *   minimizado continua com a SP. Navegador fechado/travado expira em 90 s.
 * - `retomarEm` (ex.: `dataUpdatedAt` do histórico de andamentos): ao mudar,
 *   quem detém a trava a readquire na hora. Lançar andamento libera a trava no
 *   servidor (`release_lock_for_request`); sem isso, outro usuário poderia
 *   pegá-la antes do próximo ciclo.
 */
export function usePapelariaSpLock(
  ano: number | null,
  nro: number | null,
  retomarEm?: number,
): PapelariaSpBloqueio | null {
  const [bloqueio, setBloqueio] = useState<PapelariaSpBloqueio | null>(null);
  const bloqueadoRef = useRef(false);
  bloqueadoRef.current = bloqueio !== null;
  const tentarRef = useRef<(() => Promise<void>) | null>(null);

  useEffect(() => {
    setBloqueio(null);
    if (!ano || !nro) return;
    const body = { token: newOsEditLockToken(), origem: "papelaria" as const };
    let held = false;
    let stopped = false;

    const release = () => {
      if (!held) return;
      held = false;
      releaseOsEditLockKeepalive(ano, nro, body);
    };

    const tentar = async () => {
      try {
        await acquireOsEditLock(ano, nro, body);
        held = true;
        if (stopped) {
          release();
          return;
        }
        setBloqueio(null);
      } catch (err) {
        if (stopped) return;
        const detail = getApiErrorDetail(err);
        if (detail?.code !== "os_edit_locked") return; // rede/5xx: tenta no próximo ciclo
        held = false;
        setBloqueio({
          nome: detail.holder_nome?.trim() || "outro usuário",
          desde: detail.acquired_at ?? null,
        });
      }
    };

    tentarRef.current = tentar;
    void tentar();
    const timer = window.setInterval(() => void tentar(), PAPELARIA_SP_LOCK_INTERVAL_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") void tentar();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("pagehide", release);
    return () => {
      stopped = true;
      tentarRef.current = null;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pagehide", release);
      release();
    };
  }, [ano, nro]);

  useEffect(() => {
    // Só quem detém: o bloqueado espera o ciclo (não disputa a trava no WS refetch).
    if (retomarEm && !bloqueadoRef.current) void tentarRef.current?.();
  }, [retomarEm]);

  return bloqueio;
}

/** «Em uso por Ana desde 09:30» (hora local da trava). */
export function papelariaBloqueioTexto(bloqueio: PapelariaSpBloqueio): string {
  const hora = bloqueio.desde?.match(/T(\d{2}:\d{2})/)?.[1];
  return hora ? `Em uso por ${bloqueio.nome} desde ${hora}` : `Em uso por ${bloqueio.nome}`;
}
