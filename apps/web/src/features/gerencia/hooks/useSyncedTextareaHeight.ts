import { useCallback, useLayoutEffect, useRef, type RefObject } from "react";

function borderHeight(el: HTMLTextAreaElement): number {
  const style = window.getComputedStyle(el);
  const top = Number.parseFloat(style.borderTopWidth) || 0;
  const bottom = Number.parseFloat(style.borderBottomWidth) || 0;
  return top + bottom;
}

/**
 * Altura automática compartilhada: todas as textareas crescem até caber o conteúdo
 * da que tiver mais texto e ficam sempre com a mesma altura. O mínimo vem de
 * `rows`/`min-height` de cada campo.
 */
export function useSyncedTextareaHeight(
  count: number,
  deps: readonly unknown[],
): RefObject<HTMLTextAreaElement | null>[] {
  const refsRef = useRef<RefObject<HTMLTextAreaElement | null>[]>([]);
  if (refsRef.current.length !== count) {
    refsRef.current = Array.from({ length: count }, (_, i) => refsRef.current[i] ?? { current: null });
  }
  const refs = refsRef.current;

  const sync = useCallback(() => {
    const els = refs.map((r) => r.current).filter((el): el is HTMLTextAreaElement => el != null);
    if (els.length === 0) {
      return;
    }
    for (const el of els) {
      el.style.height = "auto";
    }
    let max = 0;
    let conteudo = 0;
    for (const el of els) {
      conteudo = Math.max(conteudo, el.scrollHeight);
      max = Math.max(max, el.scrollHeight + borderHeight(el));
    }
    if (conteudo <= 0) {
      // campo oculto (aba inativa): mantém a altura natural até ficar visível
      for (const el of els) {
        el.style.height = "";
      }
      return;
    }
    for (const el of els) {
      el.style.height = `${Math.ceil(max)}px`;
    }
  }, [refs]);

  useLayoutEffect(() => {
    sync();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sync, ...deps]);

  // a largura muda a quebra de linha (redimensionar janela, aba que fica visível)
  useLayoutEffect(() => {
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const widths = new Map<Element, number>();
    const observer = new ResizeObserver((entries) => {
      let changed = false;
      for (const entry of entries) {
        const width = Math.round(entry.contentRect.width);
        if (widths.get(entry.target) !== width) {
          widths.set(entry.target, width);
          changed = true;
        }
      }
      if (changed) {
        sync();
      }
    });
    for (const r of refs) {
      if (r.current) {
        observer.observe(r.current);
      }
    }
    return () => observer.disconnect();
  }, [refs, sync]);

  return refs;
}
