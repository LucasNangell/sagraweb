/**
 * Depois de uma troca de release, quem já estava com o sistema aberto pode pedir um
 * pedaço (chunk) do app que não existe mais. A API guarda os chunks antigos, mas se
 * mesmo assim faltar, recarregamos a página uma vez (no máximo uma vez por minuto)
 * para pegar a versão nova, em vez de mostrar erro de carregamento.
 */
export const CHUNK_RELOAD_STORAGE_KEY = "sagra:chunk-reload-at";
export const CHUNK_RELOAD_MIN_INTERVAL_MS = 60_000;

interface ChunkReloadDeps {
  target: Pick<Window, "addEventListener">;
  storage: Pick<Storage, "getItem" | "setItem"> | null;
  reload: () => void;
  now: () => number;
}

export function shouldReloadAfterChunkError(
  storage: ChunkReloadDeps["storage"],
  now: number,
): boolean {
  try {
    const last = Number(storage?.getItem(CHUNK_RELOAD_STORAGE_KEY) ?? 0);
    if (Number.isFinite(last) && last > 0 && now - last < CHUNK_RELOAD_MIN_INTERVAL_MS) {
      return false;
    }
    storage?.setItem(CHUNK_RELOAD_STORAGE_KEY, String(now));
    return true;
  } catch {
    return false;
  }
}

export function installChunkReloadHandler(deps?: Partial<ChunkReloadDeps>): void {
  if (typeof window === "undefined" && !deps?.target) return;
  const target = deps?.target ?? window;
  let storage: ChunkReloadDeps["storage"] = null;
  try {
    storage = deps?.storage ?? window.sessionStorage;
  } catch {
    storage = null;
  }
  const reload = deps?.reload ?? (() => window.location.reload());
  const now = deps?.now ?? (() => Date.now());
  target.addEventListener("vite:preloadError", (event: Event) => {
    // Troca silenciosa em andamento: features/atualizacao trata a falha.
    if (window.__SAGRA_PREPARANDO__) return;
    if (!shouldReloadAfterChunkError(storage, now())) return;
    event.preventDefault();
    reload();
  });
}
