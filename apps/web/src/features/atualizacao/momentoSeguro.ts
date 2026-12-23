/** Quando a versão nova pode entrar sem atrapalhar quem está usando. */

const OCIOSO_HOME_MS = 30_000;
const OCIOSO_PAINEL_MS = 10_000;
/** Destaque de card novo e texto selecionado adiam a troca, mas não para sempre. */
const ADIAMENTO_MAXIMO_MS = 5 * 60_000;

const ABERTO =
  '[role="dialog"], [role="alertdialog"], [aria-modal="true"], dialog[open], [role="menu"], [role="listbox"], [data-testid="sagra-toast-host"]';
const EVENTOS_DE_USO = ["pointerdown", "keydown", "wheel", "touchstart", "input", "drop"] as const;

let ultimoUso = Date.now();
let usos = 0;

export function acompanharUso(): () => void {
  const registrar = () => {
    ultimoUso = Date.now();
    usos += 1;
  };
  for (const evento of EVENTOS_DE_USO) {
    window.addEventListener(evento, registrar, { capture: true, passive: true });
  }
  return () => {
    for (const evento of EVENTOS_DE_USO) {
      window.removeEventListener(evento, registrar, { capture: true });
    }
  };
}

/** Muda a cada clique, tecla ou rolagem do usuário. */
export function contagemDeUso(): number {
  return usos;
}

export function tipoDePagina(pathname: string, base: string): "home" | "painel" | null {
  const raiz = base.replace(/\/$/, "");
  if (raiz && pathname !== raiz && !pathname.startsWith(`${raiz}/`)) return null;
  const rota = pathname.slice(raiz.length).replace(/\/+$/, "") || "/";
  if (rota === "/") return "home";
  if (rota.startsWith("/painel/") && rota !== "/painel/preview-admin") return "painel";
  return null;
}

function visivel(elemento: Element): boolean {
  return elemento.getClientRects().length > 0;
}

export function podeAtualizarAgora(gravando: boolean): boolean {
  const pagina = tipoDePagina(window.location.pathname, import.meta.env.BASE_URL);
  if (!pagina || gravando || window.self !== window.top) return false;

  const ocioso = Date.now() - ultimoUso;
  if (ocioso < (pagina === "home" ? OCIOSO_HOME_MS : OCIOSO_PAINEL_MS)) return false;

  if (document.querySelector('[data-impede-atualizacao="true"]')) return false;
  if ([...document.querySelectorAll(ABERTO)].some(visivel)) return false;

  if (ocioso < ADIAMENTO_MAXIMO_MS && !document.hidden) {
    if (window.getSelection()?.isCollapsed === false) return false;
    if (document.querySelector(".is-new")) return false;
  }
  return true;
}
