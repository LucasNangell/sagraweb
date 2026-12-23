/** Rolagem, foco e <head> da tela, para a versão nova aparecer exatamente igual. */

type Caminho = { indices: number[]; tag: string };

export interface QuadroDaTela {
  rolagens: { caminho: Caminho; topo: number; esquerda: number }[];
  foco: { caminho: Caminho; inicio: number | null; fim: number | null } | null;
}

function caminhoDe(raiz: Element, alvo: Element): Caminho {
  const indices: number[] = [];
  for (let no: Element = alvo; no !== raiz && no.parentElement; no = no.parentElement) {
    indices.unshift([...no.parentElement.children].indexOf(no));
  }
  return { indices, tag: alvo.tagName };
}

function localizar(raiz: Element, { indices, tag }: Caminho): HTMLElement | null {
  let no: Element | undefined = raiz;
  for (const indice of indices) no = no?.children[indice];
  return no instanceof HTMLElement && no.tagName === tag ? no : null;
}

function selecaoDe(elemento: Element): [number | null, number | null] {
  if (!(elemento instanceof HTMLInputElement || elemento instanceof HTMLTextAreaElement)) {
    return [null, null];
  }
  return [elemento.selectionStart, elemento.selectionEnd];
}

export function capturarQuadro(raiz: HTMLElement): QuadroDaTela {
  const rolagens = [...raiz.querySelectorAll("*")]
    .filter((el) => el.scrollTop !== 0 || el.scrollLeft !== 0)
    .map((el) => ({ caminho: caminhoDe(raiz, el), topo: el.scrollTop, esquerda: el.scrollLeft }));
  const ativo = document.activeElement;
  if (!ativo || ativo === raiz || !raiz.contains(ativo)) return { rolagens, foco: null };
  const [inicio, fim] = selecaoDe(ativo);
  return { rolagens, foco: { caminho: caminhoDe(raiz, ativo), inicio, fim } };
}

export function aplicarRolagens(raiz: HTMLElement, quadro: QuadroDaTela): void {
  for (const { caminho, topo, esquerda } of quadro.rolagens) {
    const el = localizar(raiz, caminho);
    if (!el || (el.scrollTop === topo && el.scrollLeft === esquerda)) continue;
    el.scrollTop = topo;
    el.scrollLeft = esquerda;
    // Aba em segundo plano não emite "scroll"; a lista virtualizada depende dele.
    el.dispatchEvent(new Event("scroll"));
  }
}

export function aplicarFoco(raiz: HTMLElement, { foco }: QuadroDaTela): void {
  const el = foco && localizar(raiz, foco.caminho);
  if (!el) return;
  el.focus({ preventScroll: true });
  if (
    foco.inicio !== null &&
    (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)
  ) {
    el.setSelectionRange(foco.inicio, foco.fim);
  }
}

/** Ao desmontar, a versão antiga devolve título, ícone e manifesto ao padrão; isto os repõe. */
export function guardarCabecalho(): () => void {
  const titulo = document.title;
  const itens = [
    ...document.head.querySelectorAll("link[rel=manifest], link[rel~=icon], link[rel=apple-touch-icon], meta[name]"),
  ].map((el) => {
    const atributo = el instanceof HTMLLinkElement ? "href" : "content";
    return { el, atributo, valor: el.getAttribute(atributo) };
  });
  return () => {
    document.title = titulo;
    for (const { el, atributo, valor } of itens) {
      if (valor !== null && el.getAttribute(atributo) !== valor) el.setAttribute(atributo, valor);
    }
  };
}
