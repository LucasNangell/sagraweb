import { apiFetch } from "@/lib/api";

import type { CotasGrafSearchFilters } from "@/features/cotas-graf/types";

export interface CotasGrafItem {
  nr_os: number;
  ano: number;
  produto?: string | null;
  solicitante?: string | null;
  titulo?: string | null;
  cotas_graf_atualizado: boolean;
}

export interface CotasGrafListResponse {
  items: CotasGrafItem[];
  total: number;
  limit: number;
  offset: number;
  page: number;
}

function appendList(params: URLSearchParams, key: string, values: string[]) {
  for (const value of values) {
    if (value.trim()) {
      params.append(key, value.trim());
    }
  }
}

export function buildCotasGrafQueryString(
  filters: CotasGrafSearchFilters,
  options?: { includePagination?: boolean },
): string {
  const params = new URLSearchParams();
  const includePagination = options?.includePagination ?? true;

  if (filters.nrOs != null && !Number.isNaN(filters.nrOs)) {
    params.append("nr_os", String(filters.nrOs));
  }
  if (filters.ano != null && !Number.isNaN(filters.ano)) {
    params.append("ano", String(filters.ano));
    params.append("ano_mode", filters.anoMode ?? "specific");
  }
  if (filters.produtos.length > 0) {
    appendList(params, "produtos", filters.produtos);
  } else if (filters.produto?.trim()) {
    params.append("produto", filters.produto.trim());
  }
  if (filters.titulo?.trim()) {
    params.append("titulo", filters.titulo.trim());
  }
  if (filters.solicitantes.length > 0) {
    appendList(params, "solicitantes", filters.solicitantes);
  } else if (filters.solicitante?.trim()) {
    params.append("solicitante", filters.solicitante.trim());
  }
  appendList(params, "situacao_cotas", filters.situacaoCotas);

  params.append("include_finished", String(filters.includeFinished));
  params.append("include_os", String(filters.includeOs));
  params.append("include_sp", String(filters.includeSp));
  if (includePagination) {
    params.append("page", String(filters.page));
    params.append("limit", String(filters.limit));
  }

  return params.toString();
}

export interface CotasGrafSolicitanteCotasItem {
  solicitante?: string | null;
  categoria?: string | null;
  cod_usuario?: string | null;
  nome_usuario?: string | null;
  consumo_os: number;
  limite_os?: number | null;
  saldo_os?: number | null;
  consumo_sp: number;
  limite_sp?: number | null;
  saldo_sp?: number | null;
  semestre_ano?: number | null;
  semestre_numero?: number | null;
}

export interface CotasGrafSolicitantesCotasResponse {
  items: CotasGrafSolicitanteCotasItem[];
  total: number;
  semestre_ano?: number | null;
  semestre_numero?: number | null;
}

export interface CotasGrafConsumoHistoricoItem {
  nr_os: number;
  ano: number;
  tipo: string;
  produto?: string | null;
  titulo?: string | null;
  cota_consumida: number;
  data_entrada?: string | null;
  origem?: string | null;
  referencia_externa?: string | null;
}

export interface CotasGrafConsumoHistoricoResponse {
  items: CotasGrafConsumoHistoricoItem[];
  total: number;
}

export interface CotasGrafSolicitanteClienteKey {
  cod_usuario: string;
  categoria: string;
  nome_usuario: string;
}

export async function fetchCotasGrafSolicitantesCotas(
  filters: CotasGrafSearchFilters,
): Promise<CotasGrafSolicitantesCotasResponse> {
  const qs = buildCotasGrafQueryString(filters, { includePagination: false });
  return apiFetch<CotasGrafSolicitantesCotasResponse>(
    `/cotas-graf/solicitantes-cotas?${qs}`,
  );
}

export async function fetchSolicitanteConsumoHistorico(
  cliente: CotasGrafSolicitanteClienteKey,
): Promise<CotasGrafConsumoHistoricoResponse> {
  const params = new URLSearchParams({
    cod_usuario: cliente.cod_usuario,
    categoria: cliente.categoria,
    nome_usuario: cliente.nome_usuario,
  });
  return apiFetch<CotasGrafConsumoHistoricoResponse>(
    `/cotas-graf/solicitantes-cotas/historico?${params.toString()}`,
  );
}

export async function fetchCotasGrafList(
  filters: CotasGrafSearchFilters,
): Promise<CotasGrafListResponse> {
  const qs = buildCotasGrafQueryString(filters);
  return apiFetch<CotasGrafListResponse>(`/cotas-graf/list?${qs}`);
}

export async function lancarCotasGraf(
  ano: number,
  nrOs: number,
): Promise<{ nr_os: number; ano: number; cotas_graf_atualizado: boolean }> {
  return apiFetch(`/cotas-graf/${ano}/${nrOs}/lancar`, { method: "POST" });
}

export type CotasGrafDashboardTipo = "os" | "sp" | "ambos";

export interface CotasGrafDashboardSemestre {
  id: number;
  rotulo: string;
  ano: number;
  numero: number;
  atual: boolean;
  data_inicio: string;
  data_fim: string;
  limite_os: number;
  limite_sp: number;
  dias_total: number;
  dias_decorridos: number;
}

export interface CotasGrafDashboardResumo {
  rotulo: string;
  consumo_os: number;
  consumo_sp: number;
  consumo_dep_os: number;
  consumo_dep_sp: number;
  pct_os: number;
  pct_sp: number;
  deputados_usuarios: number;
  pct_adesao: number;
}

export interface CotasGrafDashboardGrupo {
  sigla: string;
  consumo: number;
  usuarios: number;
  bancada: number;
  media: number;
}

export interface CotasGrafDashboard {
  tipo: CotasGrafDashboardTipo;
  semestre: CotasGrafDashboardSemestre;
  comparado: CotasGrafDashboardSemestre | null;
  semestres: { id: number; rotulo: string; atual: boolean }[];
  total_deputados: number;
  deputados_sem_vinculo: number;
  kpis: {
    cota_total_os: number;
    cota_total_sp: number;
    consumo_dep_os: number;
    consumo_dep_sp: number;
    pct_os: number;
    pct_sp: number;
    projecao_pct_os: number;
    projecao_pct_sp: number;
    consumo_total_os: number;
    consumo_total_sp: number;
    consumo_cgraf_os: number;
    consumo_cgraf_sp: number;
    qtd_cgraf: number;
    consumo_cgraf_comparado: number | null;
    qtd_os: number;
    qtd_sp: number;
    deputados_usuarios: number;
    pct_adesao: number;
    deputados_alerta: number;
    deputados_esgotados: number;
    deputados_saldo_acumulado: number;
    excedente_saldo_acumulado: number;
    comparado: CotasGrafDashboardResumo | null;
  };
  evolucao: {
    semanas: number[];
    atual_os: (number | null)[];
    atual_sp: (number | null)[];
    comparado_os: (number | null)[];
    comparado_sp: (number | null)[];
    ritmo_linear: number[];
  };
  top_deputados: {
    cod: string;
    nome: string;
    partido: string;
    uf: string;
    foto: string;
    consumo_os: number;
    consumo_sp: number;
    pct_os: number;
    pct_sp: number;
  }[];
  faixas_uso: { faixa: string; deputados: number }[];
  participacao: { categoria: string; consumo: number }[];
  por_orgao: { nome: string; cod: string | null; nome_usuario: string; categoria: string; consumo: number }[];
  por_produto: { produto: string; consumo: number; quantidade: number }[];
  por_partido: CotasGrafDashboardGrupo[];
  por_uf: CotasGrafDashboardGrupo[];
  comparativo: CotasGrafDashboardResumo[];
}

export interface CotasGrafDashboardParams {
  semestreId?: number;
  compararCom?: number;
  tipo: CotasGrafDashboardTipo;
}

export interface CotasGrafOp {
  nr: number;
  ano: number;
  data: string;
  solicitante: string;
  titulo: string;
  produto: string;
  cota: number;
}

/** Drill-down dos gráficos: órgão por (cod, nome), deputado por cod, produto pelo nome. */
export type CotasGrafOpsFiltro =
  | { filtro: "orgao"; cod: string | null; nome: string }
  | { filtro: "deputado"; cod: string }
  | { filtro: "produto"; produto: string };

export type CotasGrafOpsParams = CotasGrafOpsFiltro & { semestreId: number; tipo: CotasGrafDashboardTipo };

export async function fetchCotasGrafOps(params: CotasGrafOpsParams): Promise<CotasGrafOp[]> {
  const qs = new URLSearchParams({ semestre_id: String(params.semestreId), tipo: params.tipo, filtro: params.filtro });
  if (params.filtro === "produto") qs.set("produto", params.produto);
  else if (params.cod) qs.set("cod", params.cod);
  if (params.filtro === "orgao") qs.set("nome", params.nome);
  const data = await apiFetch<{ ops: CotasGrafOp[] }>(`/cotas-graf/dashboard/ops?${qs.toString()}`);
  return data.ops;
}

export async function fetchCotasGrafDashboard(
  params: CotasGrafDashboardParams,
): Promise<CotasGrafDashboard> {
  const qs = new URLSearchParams({ tipo: params.tipo });
  if (params.semestreId) qs.set("semestre_id", String(params.semestreId));
  if (params.compararCom) qs.set("comparar_com", String(params.compararCom));
  return apiFetch<CotasGrafDashboard>(`/cotas-graf/dashboard?${qs.toString()}`);
}
