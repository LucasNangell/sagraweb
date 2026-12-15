import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";

import { savePapelariaCadastroCliente } from "@/api/papelaria";
import { queryKeys } from "@/api/query-keys";

import type { PapelariaOsContext } from "./types";

const ESPERA_MS = 800;

/**
 * Grava no cadastro do cliente o que o operador digita em «Informações do
 * cliente». Só edições do usuário passam por aqui: o pré-preenchimento nunca
 * chama `registrar`, senão os dados da Câmara ficariam congelados no cadastro.
 */
export function useCadastroClienteAutosave(ano: number, nro: number, ativo: boolean) {
  const queryClient = useQueryClient();
  const pendentes = useRef<Record<string, string>>({});
  const timer = useRef<number | null>(null);

  const enviar = useCallback(() => {
    if (timer.current != null) window.clearTimeout(timer.current);
    timer.current = null;
    const campos = pendentes.current;
    pendentes.current = {};
    if (!Object.keys(campos).length) return;
    void savePapelariaCadastroCliente(ano, nro, campos)
      .then(({ cadastro_cliente }) => {
        queryClient.setQueryData<PapelariaOsContext>(queryKeys.papelaria.contexto(ano, nro), (ctx) =>
          ctx ? { ...ctx, prefill: { ...ctx.prefill, ...campos }, cadastro_cliente } : ctx,
        );
      })
      .catch(() => {
        // shortcut: falha (SP em uso, rede) não avisa; a prova ainda leva o valor digitado.
      });
  }, [ano, nro, queryClient]);

  const registrar = useCallback(
    (key: string, value: string) => {
      if (!ativo || key.startsWith("__")) return;
      pendentes.current[key] = value;
      if (timer.current != null) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(enviar, ESPERA_MS);
    },
    [ativo, enviar],
  );

  // Troca de SP ou saída da página: grava o que ainda estava esperando.
  useEffect(() => enviar, [enviar]);

  return registrar;
}
