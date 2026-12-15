import { useCallback, useEffect, useRef, useState } from "react";

/**
 * Desfazer/refazer da edição na prévia. Cada passo guarda o estado da prévia
 * (referências: tudo é atualizado de forma imutável) e, se a ação mexeu em
 * campos do formulário, só o valor anterior desses campos — o resto do
 * formulário (e o cadastro do cliente) não volta junto.
 */
export type PassoHistorico<E> = { estado: E; campos?: Record<string, string> };
export type Historico<E> = { passado: PassoHistorico<E>[]; futuro: PassoHistorico<E>[] };

export const HISTORICO_LIMITE = 100;

export function historicoVazio<E>(): Historico<E> {
  return { passado: [], futuro: [] };
}

export function empilhar<E>(h: Historico<E>, passo: PassoHistorico<E>): Historico<E> {
  return { passado: [...h.passado, passo].slice(-HISTORICO_LIMITE), futuro: [] };
}

/** Ações no mesmo tique (ex.: alinhar 3 campos) viram um passo só. */
export function juntarNoUltimo<E>(h: Historico<E>, campos: Record<string, string>): Historico<E> {
  const ultimo = h.passado[h.passado.length - 1];
  if (!ultimo) return h;
  const novos = Object.entries(campos).filter(([k]) => !(k in (ultimo.campos ?? {})));
  if (!novos.length) return h;
  const passado = h.passado.slice();
  passado[passado.length - 1] = {
    ...ultimo,
    campos: { ...(ultimo.campos ?? {}), ...Object.fromEntries(novos) },
  };
  return { ...h, passado };
}

function camposAtuais(
  campos: Record<string, string> | undefined,
  valores: Record<string, string>,
): Record<string, string> | undefined {
  if (!campos) return undefined;
  return Object.fromEntries(Object.keys(campos).map((k) => [k, valores[k] ?? ""]));
}

/** Volta um passo: o atual vai para o futuro. */
export function voltar<E>(
  h: Historico<E>,
  atual: E,
  valores: Record<string, string>,
): { historico: Historico<E>; alvo: PassoHistorico<E> } | null {
  const alvo = h.passado[h.passado.length - 1];
  if (!alvo) return null;
  return {
    historico: {
      passado: h.passado.slice(0, -1),
      futuro: [...h.futuro, { estado: atual, campos: camposAtuais(alvo.campos, valores) }],
    },
    alvo,
  };
}

/** Avança um passo desfeito: o atual volta para o passado. */
export function avancar<E>(
  h: Historico<E>,
  atual: E,
  valores: Record<string, string>,
): { historico: Historico<E>; alvo: PassoHistorico<E> } | null {
  const alvo = h.futuro[h.futuro.length - 1];
  if (!alvo) return null;
  return {
    historico: {
      passado: [...h.passado, { estado: atual, campos: camposAtuais(alvo.campos, valores) }],
      futuro: h.futuro.slice(0, -1),
    },
    alvo,
  };
}

export type ControleHistorico = {
  podeDesfazer: boolean;
  podeRefazer: boolean;
  desfazer: () => void;
  refazer: () => void;
};

/**
 * Histórico ligado ao painel. `registrar` é chamado pelas ações do usuário
 * ANTES de mudar o estado (nunca pelos efeitos que carregam a SP).
 */
export function usePapelariaHistorico<E>(opts: {
  estado: E;
  valores: Record<string, string>;
  aplicar: (estado: E, campos?: Record<string, string>) => void;
  /** Troca de SP/modelo começa um histórico novo. */
  chave: string;
  ativo: boolean;
}) {
  const [historico, setHistorico] = useState<Historico<E>>(historicoVazio);
  const atualRef = useRef(opts);
  atualRef.current = opts;
  const mesmoTique = useRef(false);
  const ultimaSerie = useRef<{ chave: string; em: number } | null>(null);

  const limpar = useCallback(() => setHistorico(historicoVazio<E>()), []);
  useEffect(limpar, [opts.chave, limpar]);

  /**
   * `serie`: ações seguidas da mesma série (ex.: digitar no seletor de redes,
   * setas) em até 1,5 s viram um passo só.
   */
  const registrar = useCallback((camposAlterados: string[] = [], serie?: string) => {
    const { estado, valores, ativo } = atualRef.current;
    if (!ativo) return;
    const agora = Date.now();
    const anterior = ultimaSerie.current;
    ultimaSerie.current = serie ? { chave: serie, em: agora } : null;
    if (serie && anterior?.chave === serie && agora - anterior.em < 1500) return;
    const campos = camposAlterados.length
      ? Object.fromEntries(camposAlterados.map((k) => [k, valores[k] ?? ""]))
      : undefined;
    if (mesmoTique.current) {
      if (campos) setHistorico((h) => juntarNoUltimo(h, campos));
      return;
    }
    mesmoTique.current = true;
    queueMicrotask(() => {
      mesmoTique.current = false;
    });
    setHistorico((h) => empilhar(h, { estado, campos }));
  }, []);

  const mover = useCallback(
    (fn: typeof voltar) => {
      const { estado, valores, aplicar, ativo } = atualRef.current;
      if (!ativo) return;
      const r = fn(historico, estado, valores);
      if (!r) return;
      setHistorico(r.historico);
      aplicar(r.alvo.estado, r.alvo.campos);
    },
    [historico],
  );

  const controle: ControleHistorico | null = opts.ativo
    ? {
        podeDesfazer: historico.passado.length > 0,
        podeRefazer: historico.futuro.length > 0,
        desfazer: () => mover(voltar),
        refazer: () => mover(avancar),
      }
    : null;

  return { registrar, limpar, controle };
}
