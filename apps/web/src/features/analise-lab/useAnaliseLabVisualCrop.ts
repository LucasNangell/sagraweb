import { useCallback, useEffect, useRef, useState } from "react";
import type { ProvaWebPageMeta } from "@/api/provaWeb";

const EMPTY_PAGE = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7";

async function cropMaster(source: string, rect: NonNullable<ProvaWebPageMeta["visualCrop"]>, signal: AbortSignal) {
  const response = await fetch(source, { signal, credentials: "same-origin" });
  if (!response.ok) throw new Error("Imagem mestra indisponível.");
  const master = await createImageBitmap(await response.blob());
  try {
    const [left, top, width, height] = rect;
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * master.width));
    canvas.height = Math.max(1, Math.round(height * master.height));
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Visualização de crop indisponível.");
    context.drawImage(master, left * master.width, top * master.height, width * master.width, height * master.height,
      0, 0, canvas.width, canvas.height);
    return await new Promise<Blob>((resolve, reject) => canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("Não foi possível preparar a prévia do crop."));
    }));
  } finally {
    master.close();
  }
}

export function useAnaliseLabVisualCrop() {
  const cache = useRef(new Map<string, string>());
  const pending = useRef(new Map<string, AbortController>());
  const failures = useRef(new Set<string>());
  const [revision, setRevision] = useState(0);
  const [cropError, setCropError] = useState<string | null>(null);

  useEffect(() => () => {
    pending.current.forEach((controller) => controller.abort());
    pending.current.clear();
    cache.current.forEach((url) => URL.revokeObjectURL(url));
    cache.current.clear();
    failures.current.clear();
  }, []);

  const visualUrl = useCallback((source: string, rect: ProvaWebPageMeta["visualCrop"]): string => {
    if (!rect || (rect[0] === 0 && rect[1] === 0 && rect[2] === 1 && rect[3] === 1)) return source;
    const key = JSON.stringify([source, rect]);
    const hit = cache.current.get(key);
    if (hit) return hit;
    if (!pending.current.has(key) && !failures.current.has(key) && pending.current.size < 4) {
      const controller = new AbortController();
      pending.current.set(key, controller);
      queueMicrotask(() => {
        if (controller.signal.aborted) return;
        void cropMaster(source, rect, controller.signal).then((blob) => {
          if (controller.signal.aborted) return;
          cache.current.set(key, URL.createObjectURL(blob));
          if (cache.current.size > 32) {
            const first = cache.current.entries().next().value;
            if (first) {
              URL.revokeObjectURL(first[1]);
              cache.current.delete(first[0]);
            }
          }
        }).catch(() => {
          if (!controller.signal.aborted) {
            failures.current.add(key);
            setCropError("Não foi possível exibir uma página recortada. Você pode consultar a imagem original.");
          }
        }).finally(() => {
          if (!controller.signal.aborted) {
            pending.current.delete(key);
            setRevision((value) => value + 1);
          }
        });
      });
    }
    return EMPTY_PAGE;
  }, []);
  return { visualUrl, revision, cropError };
}
