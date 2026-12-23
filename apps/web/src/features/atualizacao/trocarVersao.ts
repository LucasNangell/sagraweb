/**
 * Coloca a versão nova no lugar da atual sem recarregar a página: monta a nova
 * escondida, espera os dados e só então troca. Recarregar tiraria o painel da tela
 * cheia e bloquearia o som dele até alguém tocar na tela.
 *
 * shortcut: o código da versão antiga continua na memória da aba até um F5; se um
 * painel passar meses aberto e pesar, recarregar a cada N trocas.
 */
import type { QueryClient } from "@tanstack/react-query";

import { contagemDeUso, podeAtualizarAgora } from "./momentoSeguro";
import { capturarEstado, type AppMontado, type MontarApp, type Passagem } from "./passagem";
import { aplicarFoco, aplicarRolagens, capturarQuadro, guardarCabecalho } from "./quadroDaTela";

export type ResultadoTroca =
  | "trocada"
  /** O usuário voltou a usar a tela. */
  | "adiada"
  /** Rede, API ou publicação incompleta: tentar de novo mais tarde. */
  | "indisponivel"
  /** A versão nova quebrou ao montar. */
  | "falhou"
  | "sem-suporte";

export interface AppEmUso {
  container: HTMLElement;
  queryClient: QueryClient;
  desmontar: () => void;
}

/** Lida no index.html publicado; gravada por `sagraVersaoNoHtmlPlugin` (vite.config.ts). */
const META = 'meta[name="sagra-versao"]';
const CARREGANDO = '[aria-busy="true"], .animate-spin, .loader-spinner, .setor-modern-skeleton';
const TEXTO_CARREGANDO = /Carregando|Validando sessão|Verificando/;
const PASSO_MS = 400;
const LIMITE_MS = 30_000;
/** Em segundo plano o navegador chega a rodar um timer por minuto. */
const LIMITE_OCULTA_MS = 6 * 60_000;

const esperar = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

export interface PaginaPublicada {
  meta: HTMLMetaElement;
  build: string;
  script: string;
  estilos: string[];
}

export function lerPagina(html: string): PaginaPublicada | null {
  const doc = new DOMParser().parseFromString(html, "text/html");
  const meta = doc.querySelector<HTMLMetaElement>(META);
  const script = doc.querySelector("script[type=module][src]")?.getAttribute("src");
  if (!meta || !script) return null;
  const estilos = [...doc.querySelectorAll('link[rel="stylesheet"]')]
    .map((link) => link.getAttribute("href"))
    .filter((href): href is string => Boolean(href));
  return { meta, build: meta.content, script, estilos };
}

async function buscarPagina(build: string): Promise<PaginaPublicada | "indisponivel" | "sem-suporte"> {
  // A própria rota (não /index.html): painéis sem login não têm acesso à home.
  // O parâmetro evita a cópia antiga guardada pelo service worker.
  const resposta = await fetch(
    `${window.location.pathname}?sagra-versao=${encodeURIComponent(build)}`,
    { cache: "no-store", credentials: "include", headers: { Accept: "text/html" } },
  );
  if (!resposta.ok || resposta.redirected) return "indisponivel";
  const pagina = lerPagina(await resposta.text());
  if (!pagina) return "sem-suporte";
  return pagina.build === build ? pagina : "indisponivel";
}

function folhasDoSistema(): HTMLLinkElement[] {
  return [
    ...document.head.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"][href*="/assets/"]'),
  ];
}

const nomeDoArquivo = (url: string) => url.split("?")[0]!.split("/").pop()!;

/** Tira as folhas que não são do build descrito em `meta`. */
function manterSoEstilosDe(meta: HTMLMetaElement): void {
  const doBuild = new Set((meta.dataset["css"] ?? "").split(" "));
  for (const link of folhasDoSistema()) {
    if (!doBuild.has(nomeDoArquivo(link.href))) link.remove();
  }
}

/** Entra logo após a folha principal atual, para não passar à frente das folhas de página. */
async function carregarEstilos(estilos: string[]): Promise<void> {
  const presentes = new Set(folhasDoSistema().map((link) => nomeDoArquivo(link.href)));
  await Promise.all(
    estilos
      .filter((href) => !presentes.has(nomeDoArquivo(href)))
      .map((href) => {
        const link = document.createElement("link");
        link.rel = "stylesheet";
        link.crossOrigin = "";
        link.href = href;
        const carregada = new Promise<void>((resolve, reject) => {
          link.onload = () => resolve();
          link.onerror = () => reject(new Error(`Falha ao carregar ${href}`));
        });
        const principal = folhasDoSistema()[0];
        if (principal) principal.after(link);
        else document.head.append(link);
        return carregada;
      }),
  );
}

async function carregarMontador(pagina: PaginaPublicada): Promise<MontarApp> {
  // O navegador só executa cada arquivo uma vez: nova tentativa reaproveita o registro.
  if (!window.__SAGRA_VERSOES__?.[pagina.build]) {
    await import(/* @vite-ignore */ new URL(pagina.script, window.location.href).href);
  }
  const montar = window.__SAGRA_VERSOES__?.[pagina.build];
  if (!montar) throw new Error("A versão nova não se registrou.");
  return montar;
}

function criarContainer(): HTMLElement {
  const el = document.createElement("div");
  // Mesmo tamanho da tela, para listas virtualizadas e gráficos já se medirem certo.
  el.style.cssText = "position:fixed;inset:0;overflow:hidden;opacity:0;z-index:-1;pointer-events:none";
  el.inert = true;
  return el;
}

/**
 * Cada roteador instala o seu `history.pushState` e, ao ser destruído, devolve o nativo,
 * derrubando o do outro. Quem fica na tela precisa do seu de volta.
 */
function guardarNavegacao(): () => void {
  const { pushState, replaceState } = window.history;
  return () => {
    window.history.pushState = pushState;
    window.history.replaceState = replaceState;
  };
}

/** Conta requisições em andamento: vários painéis buscam dados fora do React Query. */
function vigiarRede() {
  const original = window.fetch;
  let emVoo = 0;
  let instavel = false;
  const vigiado: typeof fetch = async (...args) => {
    emVoo += 1;
    try {
      const resposta = await original.apply(window, args);
      if (resposta.status >= 500) instavel = true;
      return resposta;
    } catch (motivo) {
      if (!(motivo instanceof DOMException && motivo.name === "AbortError")) instavel = true;
      throw motivo;
    } finally {
      emVoo -= 1;
    }
  };
  window.fetch = vigiado;
  return {
    ocupada: () => emVoo > 0,
    instavel: () => instavel,
    parar: () => {
      if (window.fetch === vigiado) window.fetch = original;
    },
  };
}

function telaPronta(nova: HTMLElement, antiga: HTMLElement): boolean {
  if (nova.childElementCount === 0 || nova.querySelector(CARREGANDO)) return false;
  const texto = nova.textContent ?? "";
  const atual = antiga.textContent ?? "";
  if (texto.includes("Acesso negado") && !atual.includes("Acesso negado")) {
    throw new Error("A versão nova abriu sem acesso.");
  }
  return !TEXTO_CARREGANDO.test(texto) || TEXTO_CARREGANDO.test(atual);
}

export async function trocarVersao(build: string, app: AppEmUso): Promise<ResultadoTroca> {
  const usoInicial = contagemDeUso();
  const enderecoInicial = window.location.href;
  const podeSeguir = () =>
    contagemDeUso() === usoInicial &&
    window.location.href === enderecoInicial &&
    podeAtualizarAgora(app.queryClient.isMutating() > 0);

  let falha: unknown = null;
  let quebrou = false;
  let novo: AppMontado | null = null;
  const container = criarContainer();
  const rede = vigiarRede();
  const reporNavegacao = guardarNavegacao();
  // Um pedaço ausente da versão nova não pode recarregar a página: o chunkReload respeita
  // __SAGRA_PREPARANDO__ e o preventDefault evita o recarregamento do TanStack Router.
  window.__SAGRA_PREPARANDO__ = true;
  const aoPerderPedaco = (evento: Event) => {
    evento.preventDefault();
    falha ??= new Error("Falta um arquivo da versão nova.");
  };
  window.addEventListener("vite:preloadError", aoPerderPedaco);

  const desistir = (resultado: ResultadoTroca): ResultadoTroca => {
    novo?.desmontar();
    reporNavegacao();
    container.remove();
    const metaAtual = document.querySelector<HTMLMetaElement>(META);
    if (metaAtual) manterSoEstilosDe(metaAtual);
    return resultado;
  };

  try {
    const pagina = await buscarPagina(build);
    if (typeof pagina === "string") return pagina;
    const montar = await carregarMontador(pagina);
    await carregarEstilos(pagina.estilos);
    if (!podeSeguir()) return desistir("adiada");

    app.container.after(container);
    const passagem: Passagem = {
      container,
      estado: capturarEstado(app.queryClient),
      falhou: (motivo, temporaria = false) => {
        if (falha) return;
        falha = motivo ?? new Error("A versão nova falhou ao montar.");
        quebrou = !temporaria;
      },
    };
    const reporCabecalho = guardarCabecalho();
    // Expõe as funções nativas, para o roteador novo não encadear no antigo.
    Reflect.deleteProperty(window.history, "pushState");
    Reflect.deleteProperty(window.history, "replaceState");
    novo = montar(passagem);

    const inicio = Date.now();
    let prontaDesde = 0;
    for (;;) {
      await esperar(PASSO_MS);
      if (falha) throw falha;
      if (!podeSeguir()) return desistir("adiada");
      if (telaPronta(container, app.container) && !novo.ocupado() && !rede.ocupada()) {
        // Uma folga: um painel pode encadear outra busca logo depois da primeira.
        if (prontaDesde && Date.now() - prontaDesde >= 2 * PASSO_MS) break;
        if (!prontaDesde) {
          prontaDesde = Date.now();
          aplicarRolagens(container, capturarQuadro(app.container));
        }
      } else {
        prontaDesde = 0;
        if (Date.now() - inicio > (document.hidden ? LIMITE_OCULTA_MS : LIMITE_MS)) {
          throw new Error("A versão nova demorou a carregar os dados.");
        }
      }
    }

    // Daqui em diante tudo ocorre antes do próximo quadro: a tela não pisca.
    const quadro = capturarQuadro(app.container);
    app.container.removeAttribute("id");
    app.container.style.display = "none";
    container.id = "root";
    container.removeAttribute("style");
    container.inert = false;
    aplicarRolagens(container, quadro);
    aplicarFoco(container, quadro);
    const reporNavegacaoNova = guardarNavegacao();
    try {
      app.desmontar();
    } catch (motivo) {
      console.warn("[atualizacao] Falha ao encerrar a versão anterior:", motivo);
    }
    reporNavegacaoNova();
    app.container.remove();
    reporCabecalho();
    document.querySelector(META)?.remove();
    document.head.append(document.importNode(pagina.meta, true));
    manterSoEstilosDe(pagina.meta);
    novo.ativar();
    return "trocada";
  } catch (motivo) {
    console.warn("[atualizacao] A versão nova não pôde entrar agora:", motivo);
    return desistir(quebrou && !rede.instavel() ? "falhou" : "indisponivel");
  } finally {
    rede.parar();
    window.removeEventListener("vite:preloadError", aoPerderPedaco);
    delete window.__SAGRA_PREPARANDO__;
  }
}
