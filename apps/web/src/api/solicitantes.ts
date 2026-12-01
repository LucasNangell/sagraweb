import { apiFetch } from "@/api/client";

/** Categorias de solicitante (tabcategorias / tabProtocolos.CategoriaLink). */
export type SolicitanteCategoria = "Deputado" | "Orgao" | "Mesa";

export interface SolicitanteCampoMeta {
  nome: string;
  rotulo: string;
  /** Tamanho do campo Texto(n) no MDB. */
  tamanho: number;
}

export interface SolicitanteCategoriaMeta {
  chave: SolicitanteCategoria;
  rotulo: string;
  campo_cod: string;
  campo_nome: string;
  pode_criar: boolean;
  pode_excluir: boolean;
  tem_inativo: boolean;
  editaveis: string[];
  obrigatorios_criacao: string[];
  campos: SolicitanteCampoMeta[];
}

export interface SolicitantesMeta {
  categorias: SolicitanteCategoriaMeta[];
  motivos: string[];
  mdb_ligado: boolean;
}

export type SolicitanteValor = string | number | boolean | null;

export type SolicitanteItem = Record<string, SolicitanteValor> & {
  cod: string | null;
  nome: string | null;
  ultimo: boolean;
};

export interface SolicitantesLista {
  categoria: SolicitanteCategoria;
  /** mdb = AntigaCore; mysql = MYSQL_ONLY; mysql-espelho = MDB fora do ar (só leitura). */
  origem: "mdb" | "mysql" | "mysql-espelho";
  somente_leitura: boolean;
  itens: SolicitanteItem[];
}

export type SolicitanteValores = Record<string, string | null>;

const BASE = "/admin/system/solicitantes";

function caminho(categoria: SolicitanteCategoria, cod?: string, sufixo = ""): string {
  const base = `${BASE}/${encodeURIComponent(categoria)}`;
  return cod ? `${base}/${encodeURIComponent(cod)}${sufixo}` : base;
}

function json(method: string, body?: unknown): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  };
}

export function fetchSolicitantesMeta(): Promise<SolicitantesMeta> {
  return apiFetch<SolicitantesMeta>(`${BASE}/meta`);
}

export function fetchSolicitantes(categoria: SolicitanteCategoria): Promise<SolicitantesLista> {
  return apiFetch<SolicitantesLista>(caminho(categoria));
}

export function criarSolicitante(
  categoria: SolicitanteCategoria,
  payload: {
    valores: SolicitanteValores;
    substituir_cod?: string | null;
    motivo_substituido?: string | null;
  },
): Promise<{ cod: string }> {
  return apiFetch(caminho(categoria), json("POST", payload));
}

export function atualizarSolicitante(
  categoria: SolicitanteCategoria,
  cod: string,
  valores: SolicitanteValores,
): Promise<{ cod: string; alterados: string[] }> {
  return apiFetch(caminho(categoria, cod), json("PUT", { valores }));
}

export function gerarCodigoRs(
  categoria: SolicitanteCategoria,
  cod: string,
): Promise<{ cod: string; codigo_rs: string }> {
  return apiFetch(caminho(categoria, cod, "/codigo-rs"), json("POST"));
}

export function inativarSolicitante(
  categoria: SolicitanteCategoria,
  cod: string,
  motivo: string,
): Promise<{ cod: string; motivo: string }> {
  return apiFetch(caminho(categoria, cod, "/inativar"), json("POST", { motivo }));
}

export function ativarSolicitante(
  categoria: SolicitanteCategoria,
  cod: string,
  payload: { substituir_cod?: string | null; motivo_substituido?: string | null } = {},
): Promise<{ cod: string; substituido: string | null }> {
  return apiFetch(caminho(categoria, cod, "/ativar"), json("POST", payload));
}

export function excluirSolicitante(
  categoria: SolicitanteCategoria,
  cod: string,
): Promise<{ cod: string }> {
  return apiFetch(caminho(categoria, cod), json("DELETE"));
}
