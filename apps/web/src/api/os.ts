import { apiFetch, apiUrl } from "@/api/client";

import type {
  HistoryPayload,
  OsAuditLogRow,
  OsComponenteRow,
  OsDetails,
  OsHistoryRow,
  OsSearchFilters,
  OsSearchResponse,
  OsVinculo,
  OsVinculoGrupoConfig,
  OsVinculoReplicacaoCheck,
  SubOsHistoryPayload,
  SubOsHistoryRow,
  SubOsRow,
} from "@/features/os/types";
import { getNrOsFilterValues } from "@/features/os/nrOsFilter";
import { digitsOnly } from "@/features/os/processoMask";

const osSearchEtagCache = new Map<string, { etag: string; body: OsSearchResponse }>();

function appendList(
  params: URLSearchParams,
  key: string,
  values: string[],
): void {
  for (const value of values) {
    if (value.trim()) {
      params.append(key, value.trim());
    }
  }
}

export function buildOsSearchQueryString(filters: OsSearchFilters): string {
  const params = new URLSearchParams();

  const nrOsValues = getNrOsFilterValues(filters);
  if (nrOsValues.length === 1) {
    params.append("nr_os", String(nrOsValues[0]));
  } else {
    for (const nr of nrOsValues) {
      params.append("nros", String(nr));
    }
  }
  const anos = filters.anos ?? [];
  if (anos.length > 0) {
    for (const y of anos) {
      if (y != null && !Number.isNaN(y)) {
        params.append("anos", String(y));
      }
    }
  } else if (filters.ano != null && !Number.isNaN(filters.ano)) {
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
  if (filters.processo?.trim()) {
    const processoDigits = digitsOnly(filters.processo);
    if (processoDigits) {
      params.append("processo", processoDigits);
    }
  }
  if (filters.solicitantes.length > 0) {
    appendList(params, "solicitantes", filters.solicitantes);
  } else if (filters.solicitante?.trim()) {
    params.append("solicitante", filters.solicitante.trim());
  }

  appendList(params, "categorias", filters.categorias ?? []);
  appendList(params, "maquinas", filters.maquinas ?? []);
  appendList(params, "situacao", filters.situacao);
  appendList(params, "setor", filters.setor);
  appendList(params, "prioridade", filters.prioridade);
  appendList(params, "formatos", filters.formatos ?? []);
  if (filters.papel?.trim()) {
    params.append("papel", filters.papel.trim());
  }
  if (filters.cores?.trim()) {
    params.append("cores", filters.cores.trim());
  }
  if (filters.acabamento?.trim()) {
    params.append("acabamento", filters.acabamento.trim());
  }
  if (filters.observacao?.trim()) {
    params.append("observacao", filters.observacao.trim());
  }
  if (filters.dataEntradaDe?.trim()) {
    params.append("data_entrada_de", filters.dataEntradaDe.trim());
  }
  if (filters.dataEntradaAte?.trim()) {
    params.append("data_entrada_ate", filters.dataEntradaAte.trim());
  }

  params.append("include_finished", String(filters.includeFinished));
  params.append("include_os", String(filters.includeOs));
  params.append("include_sp", String(filters.includeSp));
  // Paginação simples (limit+1 + has_next). COUNT só fora do lookup exato por Nr OS.
  params.append("simple_pagination", "true");
  if (!filters.exactOsLookup && filters.includeTotal !== false) {
    params.append("include_total", "true");
  }
  if (filters.fetchAll) {
    params.append("fetch_all", "true");
  }
  params.append("page", String(filters.page));
  params.append("limit", String(filters.limit));

  if (filters.sorts && filters.sorts.length > 0) {
    for (const item of filters.sorts) {
      params.append("sorts", `${item.column}:${item.dir}`);
    }
  }
  if (filters.sortBy) {
    params.append("sort_by", filters.sortBy);
  }
  if (filters.sortDir) {
    params.append("sort_dir", filters.sortDir);
  }
  if (filters.exactOsLookup) {
    params.append("exact_os_lookup", "true");
  }

  return params.toString();
}

export async function searchOs(
  filters: OsSearchFilters,
  init?: RequestInit,
): Promise<OsSearchResponse> {
  const qs = buildOsSearchQueryString(filters);
  const headers: Record<string, string> = {
    Accept: "application/json",
    "X-Requested-With": "XMLHttpRequest",
  };
  const cached = filters.fetchAll ? osSearchEtagCache.get(qs) : undefined;
  if (cached?.etag) {
    headers["If-None-Match"] = cached.etag;
  }
  const extraHeaders = init?.headers;
  if (extraHeaders && extraHeaders instanceof Headers) {
    extraHeaders.forEach((value, key) => {
      headers[key] = value;
    });
  } else if (extraHeaders && !Array.isArray(extraHeaders)) {
    Object.assign(headers, extraHeaders);
  }
  const res = await fetch(apiUrl(`/os/search?${qs}`), {
    credentials: "include",
    ...init,
    headers,
  });
  if (res.status === 304 && cached) {
    return cached.body;
  }
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text.trim() || `API ${res.status}`);
  }
  const body = (await res.json()) as OsSearchResponse;
  const etag = res.headers.get("ETag");
  if (filters.fetchAll && etag) {
    osSearchEtagCache.set(qs, { etag, body });
  }
  return body;
}

/** Query string para exportação — mesmos filtros da lista, sem paginação. */
export function buildOsExportQueryString(filters: OsSearchFilters): string {
  const params = new URLSearchParams(buildOsSearchQueryString(filters));
  params.delete("page");
  params.delete("limit");
  params.delete("simple_pagination");
  params.delete("include_total");
  params.delete("fetch_all");
  return params.toString();
}

async function parseOsExportError(res: Response): Promise<string> {
  const text = await res.text().catch(() => res.statusText);
  try {
    const data = JSON.parse(text) as { detail?: string };
    if (typeof data.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
  } catch {
    /* resposta não-JSON */
  }
  return text.trim() || `Erro HTTP ${res.status}`;
}

/** Exporta todas as OSs filtradas (não apenas a página atual) em XLSX. */
export async function exportOsListXlsx(
  filters: OsSearchFilters,
  init?: RequestInit,
): Promise<Blob> {
  const qs = buildOsExportQueryString(filters);
  const res = await fetch(apiUrl(`/os/search/export/xlsx?${qs}`), {
    ...init,
    credentials: "include",
    headers: {
      Accept:
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok) {
    throw new Error(await parseOsExportError(res));
  }
  return res.blob();
}

export function downloadOsListXlsx(blob: Blob): void {
  const url = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = `Lista_OS_${new Date()
    .toISOString()
    .slice(0, 19)
    .replace(/[:T]/g, "-")}.xlsx`;
  document.body.appendChild(anchor);
  anchor.click();
  window.URL.revokeObjectURL(url);
  anchor.remove();
}

export async function fetchOsPath(
  ano: number,
  id: number,
): Promise<{ path: string }> {
  return apiFetch<{ path: string }>(`/os/${ano}/${id}/path`);
}

export interface OsFolderBrowseEntry {
  name: string;
  type: "folder" | "file";
  relative: string;
  size?: number | null;
}

export interface OsFolderBrowseResponse {
  root_path: string;
  relative: string;
  entries: OsFolderBrowseEntry[];
  error?: string | null;
}

export async function fetchOsFolderBrowse(
  ano: number,
  id: number,
  relative = "",
): Promise<OsFolderBrowseResponse> {
  const params = new URLSearchParams();
  if (relative) {
    params.set("relative", relative);
  }
  const qs = params.toString();
  return apiFetch<OsFolderBrowseResponse>(
    `/os/${ano}/${id}/folder-browse${qs ? `?${qs}` : ""}`,
  );
}

export function osFolderFileUrl(
  ano: number,
  id: number,
  relative: string,
): string {
  const params = new URLSearchParams({ relative });
  return apiUrl(`/os/${ano}/${id}/folder-file?${params}`);
}

export interface OsFolderPlanResponse {
  exists: boolean;
  folder_name: string;
  base_path: string;
  full_path: string;
  subfolders: string[];
  solicitante: string;
  produto: string;
  titulo?: string;
}

export interface OsFolderCreateResponse {
  path: string;
  folder_name: string;
  created: boolean;
  subfolders: string[];
  message: string;
}

export async function fetchOsFolderPlan(
  ano: number,
  id: number,
): Promise<OsFolderPlanResponse> {
  return apiFetch<OsFolderPlanResponse>(`/os/${ano}/${id}/folder-plan`);
}

export async function createOsFolder(
  ano: number,
  id: number,
): Promise<OsFolderCreateResponse> {
  return apiFetch<OsFolderCreateResponse>(`/os/${ano}/${id}/folder-create`, {
    method: "POST",
  });
}

export interface OsFolderMoveFolderItem {
  from_name: string;
  to_name: string;
  dest_path?: string | null;
}

export interface OsFolderMoveAndamentoItem {
  situacao?: string | null;
  setor?: string | null;
  data?: string | null;
  ponto?: string | null;
  observacao?: string | null;
}

export interface OsFolderMovePreviewResponse {
  dest_solicitante: string;
  dest_produto: string;
  origem_solicitante: string;
  origem_produto: string;
  same_solicitante: boolean;
  same_produto: boolean;
  meta_mismatch: boolean;
  origem_folder_exists: boolean;
  origem_folder_path: string;
  dest_folder_exists: boolean;
  dest_folder_path: string;
  folders_to_move: OsFolderMoveFolderItem[];
  dest_conflicts: string[];
  can_execute: boolean;
  origem_situacao?: string | null;
  origem_concluida?: boolean;
  origem_andamentos?: OsFolderMoveAndamentoItem[];
}

export interface OsFolderMoveExecuteResponse {
  status: string;
  dest_folder_path: string;
  origem_folder_path: string;
  moved_folders: OsFolderMoveFolderItem[];
  transfer_suffix: string;
  dest_folder_created: boolean;
  meta_mismatch: boolean;
}

export interface OsFolderMoveExecutePayload {
  origem_ano: number;
  origem_id: number;
  confirm_meta_mismatch?: boolean;
  append_repeticao_observ?: boolean;
  confirm_origem_nao_concluida?: boolean;
}

export async function previewOsFolderMove(
  destAno: number,
  destId: number,
  origemAno: number,
  origemId: number,
): Promise<OsFolderMovePreviewResponse> {
  return apiFetch<OsFolderMovePreviewResponse>(
    `/os/${destAno}/${destId}/folder-move/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        origem_ano: origemAno,
        origem_id: origemId,
      }),
    },
  );
}

export async function executeOsFolderMove(
  destAno: number,
  destId: number,
  payload: OsFolderMoveExecutePayload,
): Promise<OsFolderMoveExecuteResponse> {
  return apiFetch<OsFolderMoveExecuteResponse>(
    `/os/${destAno}/${destId}/folder-move`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchOsDetails(
  ano: number,
  id: number,
): Promise<OsDetails> {
  return apiFetch<OsDetails>(`/os/${ano}/${id}/details`);
}

/** GET /os/{ano}/{id}/midia — mídias digitais (tabMidiaDigital) da OS. */
export interface OsMidiaDigital {
  tipos: string[];
  descricao: string;
  itens: { tipo: string; qtde: number; descricao: string }[];
  tipos_disponiveis: string[];
  fonte: "mdb" | "mysql";
  /** false quando o MDB está inacessível com dual-write ligado (só leitura). */
  editavel?: boolean;
}

export async function fetchOsMidia(
  ano: number,
  id: number,
): Promise<OsMidiaDigital> {
  return apiFetch<OsMidiaDigital>(`/os/${ano}/${id}/midia`);
}

export async function fetchGerenciaCotaAtual(params: {
  categoria?: string;
  nome_usuario: string;
  cod_usuario?: string;
  nro_os?: number;
}): Promise<{ saldo: number | null }> {
  const qs = new URLSearchParams();
  if (params.categoria?.trim()) qs.set("categoria", params.categoria.trim());
  qs.set("nome_usuario", params.nome_usuario.trim());
  if (params.cod_usuario?.trim()) qs.set("cod_usuario", params.cod_usuario.trim());
  if (params.nro_os != null && !Number.isNaN(params.nro_os)) {
    qs.set("nro_os", String(params.nro_os));
  }
  return apiFetch<{ saldo: number | null }>(`/gerencia/cota-atual?${qs.toString()}`);
}

export interface GerenciaCotaSemestre {
  semestre: string;
  periodo: "anterior" | "atual" | "proximo";
  limite: number;
  consumo: number;
  disponivel: number;
  /** Meses "AAAA-MM"; cada um vale 1/6 do disponível. */
  meses: string[];
}

export interface GerenciaCotaSemestres {
  tipo: "os" | "sp";
  saldo_atual: number;
  /** Consumo do semestre atual acima da cota dele: abate do total escolhido. */
  excedente: number;
  selecionados: string[];
  semestres: GerenciaCotaSemestre[];
}

export interface GerenciaCotaClienteParams {
  categoria: string;
  nome_usuario: string;
  nro_os?: number;
}

/** Cotas do semestre anterior, atual e próximo; null se o solicitante não tem cota. */
export async function fetchGerenciaCotaSemestres(
  params: GerenciaCotaClienteParams,
): Promise<{ cotas: GerenciaCotaSemestres | null }> {
  const qs = new URLSearchParams({
    categoria: params.categoria.trim(),
    nome_usuario: params.nome_usuario.trim(),
    nro_os: String(params.nro_os ?? 0),
  });
  return apiFetch(`/gerencia/cota-semestres?${qs.toString()}`);
}

/** Grava de quais meses vem a cota (valores calculados no servidor). */
export async function salvarGerenciaCotaSelecao(
  params: GerenciaCotaClienteParams,
  meses: string[],
): Promise<{ cotas: GerenciaCotaSemestres }> {
  return apiFetch("/gerencia/cota-selecao", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      categoria: params.categoria.trim(),
      nome_usuario: params.nome_usuario.trim(),
      nro_os: params.nro_os ?? 0,
      meses,
    }),
  });
}

export interface GerenciaCoefA4ProdutoItem {
  produto: string;
  coeficiente: number;
  amostras: number;
}

export async function fetchGerenciaCoefA4Produtos(): Promise<{
  items: GerenciaCoefA4ProdutoItem[];
}> {
  return apiFetch<{ items: GerenciaCoefA4ProdutoItem[] }>(
    "/gerencia/coef-a4-produtos",
  );
}

export type OsEditLockOrigem = "os_edit" | "andamento" | "papelaria";

export interface OsEditLockBody {
  token: string;
  origem?: OsEditLockOrigem;
}

export interface OsEditLockStatus {
  locked: boolean;
  expired: boolean;
  holder_ponto: number | null;
  holder_nome: string | null;
  origem: string | null;
  is_self: boolean;
  acquired_at?: string | null;
}

export async function acquireOsEditLock(
  ano: number,
  id: number,
  body: OsEditLockBody,
): Promise<{ held: boolean; token: string }> {
  return apiFetch(`/os/${ano}/${id}/edit-lock`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function heartbeatOsEditLock(
  ano: number,
  id: number,
  body: OsEditLockBody,
): Promise<{ held: boolean }> {
  return apiFetch(`/os/${ano}/${id}/edit-lock/heartbeat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function releaseOsEditLock(
  ano: number,
  id: number,
  body: OsEditLockBody,
): Promise<{ released: boolean }> {
  return apiFetch(`/os/${ano}/${id}/edit-lock/release`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function releaseOsEditLockKeepalive(
  ano: number,
  id: number,
  body: OsEditLockBody,
): void {
  const url = apiUrl(`/os/${ano}/${id}/edit-lock/release`);
  void fetch(url, {
    method: "POST",
    credentials: "include",
    keepalive: true,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify(body),
  });
}

export async function fetchOsEditLockStatus(
  ano: number,
  id: number,
): Promise<OsEditLockStatus> {
  return apiFetch<OsEditLockStatus>(`/os/${ano}/${id}/edit-lock`);
}

export async function fetchOsHistory(
  ano: number,
  id: number,
): Promise<OsHistoryRow[]> {
  return apiFetch<OsHistoryRow[]>(`/os/${ano}/${id}/history`);
}

export async function fetchOsAuditLog(
  ano: number,
  id: number,
): Promise<OsAuditLogRow[]> {
  return apiFetch<OsAuditLogRow[]>(`/os/${ano}/${id}/audit-log`);
}

export async function addOsHistory(
  ano: number,
  id: number,
  payload: HistoryPayload,
): Promise<{ new_id: string }> {
  return apiFetch<{ new_id: string }>(`/os/${ano}/${id}/history`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateOsHistory(
  ano: number,
  id: number,
  payload: HistoryPayload & { cod_status: string },
): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(`/os/${ano}/${id}/history/update`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export type HistoryReorderResponse = {
  status: string;
  mapping: Record<string, string>;
};

export async function reorderOsHistory(
  ano: number,
  id: number,
  orderedCodStatuses: string[],
): Promise<HistoryReorderResponse> {
  return apiFetch<HistoryReorderResponse>(`/os/${ano}/${id}/history/reorder`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ordered_cod_statuses: orderedCodStatuses }),
  });
}

export async function deleteOsHistory(
  ano: number,
  id: number,
  codStatus: string,
): Promise<{ status: string }> {
  return apiFetch<{ status: string }>(
    `/os/${ano}/${id}/history/${encodeURIComponent(codStatus)}/delete`,
    { method: "POST" },
  );
}

export async function replicateOsHistory(
  ano: number,
  id: number,
  payload: HistoryPayload,
): Promise<{ status: string; replicated_to: number }> {
  return apiFetch(`/os/${ano}/${id}/history/replicate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function createVinculoExcecao(
  ano: number,
  id: number,
  payload: {
    observacao: string;
    usuario_ponto?: string;
    situacao?: string;
    setor?: string;
  },
): Promise<{ status: string }> {
  return apiFetch(`/os/${ano}/${id}/vinculo/excecao`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchOsVinculoGrupoConfig(
  ano: number,
  id: number,
): Promise<OsVinculoGrupoConfig> {
  return apiFetch<OsVinculoGrupoConfig>(`/os/${ano}/${id}/vinculo/grupo-config`);
}

export async function checkOsVinculoReplicacao(
  ano: number,
  id: number,
  situacao: string,
  setor: string,
): Promise<OsVinculoReplicacaoCheck> {
  const qs = new URLSearchParams({ situacao, setor });
  return apiFetch<OsVinculoReplicacaoCheck>(
    `/os/${ano}/${id}/vinculo/replicacao-check?${qs}`,
  );
}

export async function fetchOsVinculos(
  ano: number,
  id: number,
): Promise<OsVinculo[]> {
  return apiFetch<OsVinculo[]>(`/os/${ano}/${id}/vinculos`);
}

export async function fetchOsComponentes(
  ano: number,
  id: number,
  options?: { includeInactive?: boolean },
): Promise<OsComponenteRow[]> {
  const qs = options?.includeInactive ? "?include_inactive=true" : "";
  return apiFetch<OsComponenteRow[]>(`/os/${ano}/${id}/componentes${qs}`);
}

/** Origem da especificação técnica devolvida pelo backend. */
export type OsEspecificacaoOrigem = "web" | "access" | "vazio";

/** TechSpec cru do backend (componentes trazem `componente_id`). */
export interface OsEspecificacaoTechSpec {
  version?: number;
  componentes: Array<Record<string, unknown>>;
  acabamentosGerais?: Array<Record<string, unknown>>;
}

export interface OsEspecificacaoResponse {
  techspec: OsEspecificacaoTechSpec;
  origem: OsEspecificacaoOrigem;
  /** Campos de tabDetalhesServico alterados fora da Web (ex.: no Access). */
  diferencas: string[];
  snapshot: boolean;
  /** Versão da Web antes de mesclar o Access (só quando origem = "access"). */
  techspec_web?: OsEspecificacaoTechSpec | null;
}

/** Especificação técnica (componentes) já conciliada com o que está no Access. */
export async function fetchOsEspecificacao(
  ano: number,
  id: number,
): Promise<OsEspecificacaoResponse> {
  return apiFetch<OsEspecificacaoResponse>(`/os/${ano}/${id}/especificacao`);
}

export async function fetchSubOsList(
  ano: number,
  id: number,
): Promise<SubOsRow[]> {
  return apiFetch<SubOsRow[]>(`/os/${ano}/${id}/sub-os`);
}

export async function fetchSubOsSummary(
  ano: number,
  id: number,
): Promise<{ count: number; has_sub_os: boolean }> {
  return apiFetch(`/os/${ano}/${id}/sub-os/summary`);
}

export async function createOrGetSubOs(
  ano: number,
  id: number,
  componenteId: number,
): Promise<{ id: number; display_name: string; created: boolean; congelada: boolean }> {
  return apiFetch(`/os/${ano}/${id}/sub-os`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ componente_id: componenteId }),
  });
}

export async function fetchSubOsHistory(
  ano: number,
  id: number,
  subOsId: number,
): Promise<SubOsHistoryRow[]> {
  return apiFetch<SubOsHistoryRow[]>(
    `/os/${ano}/${id}/sub-os/${subOsId}/history`,
  );
}

export async function addSubOsHistory(
  ano: number,
  id: number,
  subOsId: number,
  payload: SubOsHistoryPayload,
): Promise<{
  sub_history_id: number;
  mirror_cod_status: string;
  componente_nome: string;
  display_name: string;
}> {
  return apiFetch(`/os/${ano}/${id}/sub-os/${subOsId}/history`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function deleteSubOsHistory(
  ano: number,
  id: number,
  subOsId: number,
  historyId: number,
): Promise<{
  status: string;
  inherited: boolean;
  ultimo_status_id?: number | null;
  still_listable: boolean;
}> {
  return apiFetch(
    `/os/${ano}/${id}/sub-os/${subOsId}/history/${historyId}/delete`,
    { method: "POST" },
  );
}

export async function createOsVinculo(
  ano: number,
  id: number,
  numero: number,
  vano: number,
  options?: {
    situacao?: string;
    setor?: string;
    andamentos?: { situacao: string; setor: string }[];
    criado_por?: string;
  },
): Promise<{ status: string }> {
  return apiFetch(`/os/${ano}/${id}/vincular`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      numero,
      ano: vano,
      situacao: options?.situacao,
      setor: options?.setor,
      andamentos: options?.andamentos,
      criado_por: options?.criado_por,
    }),
  });
}

export interface OsExclusaoAndamento {
  cod_status: string | null;
  situacao: string | null;
  setor: string | null;
  data: string | null;
  ponto: string | null;
  observacao: string | null;
}

export interface OsExclusaoPreview {
  nro: number;
  ano: number;
  faixa: string;
  existe: boolean;
  titulo: string | null;
  solicitante: string | null;
  andamentos: OsExclusaoAndamento[];
  ultima_mysql: { nro: number; ano: number } | null;
  ultima_mdb: { nro: number; ano: number } | null;
  mdb_status: "desligado" | "ok" | "erro";
  mdb_erro: string | null;
  bloqueios: string[];
  motivos: string[];
  pode_excluir: boolean;
  confirmacao_esperada: string;
}

export interface OsExclusaoResultado {
  nro: number;
  ano: number;
  andamentos: number;
  mdb: "excluido" | "desligado";
}

/** O que a exclusão apagaria e se é permitida (só a última OS da faixa, como o Access). */
export async function fetchOsExclusaoPreview(
  ano: number,
  id: number,
): Promise<OsExclusaoPreview> {
  return apiFetch(`/os/${ano}/${id}/exclusao/preview`);
}

/** Exclui a OS no MySQL e no MDB; `confirmacao` deve ser "EXCLUIR <nro>". */
export async function excluirOs(
  ano: number,
  id: number,
  confirmacao: string,
): Promise<OsExclusaoResultado> {
  return apiFetch(`/os/${ano}/${id}/excluir`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirmacao }),
  });
}

/** Cria OS a partir da (id, ano) já vinculada a ela, com a nota "Grupo de OS's" no Observ. */
export async function createOsVinculoNovaOs(
  ano: number,
  id: number,
  options: {
    usuario: string;
    andamentos?: { situacao: string; setor: string }[];
    criado_por?: string;
  },
): Promise<{ new_id: number; new_year: number }> {
  return apiFetch(`/os/${ano}/${id}/vincular/nova-os`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      usuario: options.usuario,
      situacao: options.andamentos?.[0]?.situacao,
      setor: options.andamentos?.[0]?.setor,
      andamentos: options.andamentos,
      criado_por: options.criado_por,
    }),
  });
}

export async function updateOsVinculoGrupoAndamentos(
  ano: number,
  id: number,
  andamentos: { situacao: string; setor: string }[],
): Promise<OsVinculoGrupoConfig> {
  return apiFetch<OsVinculoGrupoConfig>(
    `/os/${ano}/${id}/vinculo/grupo-andamentos`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ andamentos }),
    },
  );
}

export async function deleteOsVinculo(
  ano: number,
  id: number,
  vNum: number,
  vAno: number,
): Promise<{ status: string }> {
  return apiFetch(`/os/${ano}/${id}/vinculo/${vNum}/${vAno}/delete`, {
    method: "POST",
  });
}

export interface SaveOsPayload {
  NroProtocolo?: number | null;
  AnoProtocolo?: number | null;
  CodigoRequisicao?: string | null;
  CategoriaLink?: string | null;
  NomeUsuario?: string | null;
  Titular?: string | null;
  OrgInteressado?: string | null;
  SiglaOrgao?: string | null;
  GabSalaUsuario?: string | null;
  Andar?: string | null;
  Localizacao?: string | null;
  RamalUsuario?: string | null;
  DataEntrada?: string | null;
  ProcessoSolicit?: string | null;
  CSnro?: string | null;
  TiragemSolicitada?: string | null;
  TiragemFinal?: string | null;
  DebitarCGRAF?: boolean;
  Titulo?: string | null;
  TipoPublicacaoLink?: string | null;
  FormatoLink?: string | null;
  MaquinaLink?: string | null;
  Tiragem?: string | null;
  Pags?: string | null;
  FrenteVerso?: boolean;
  ModelosArq?: string | null;
  EntregPrazoLink?: string | null;
  EntregData?: string | null;
  EntregPeriodo?: string | null;
  ResponsavelGrafLink?: string | null;
  EntregaFormaLink?: string | null;
  PapelLink?: string | null;
  PapelDescricao?: string | null;
  Cores?: string | null;
  CoresDescricao?: string | null;
  DescAcabamento?: string | null;
  Observ?: string | null;
  ContatoTrab?: string | null;
  MaterialFornecido?: boolean;
  Fotolito?: boolean;
  ModeloDobra?: boolean;
  ProvaImpressa?: boolean;
  InsumosFornecidos?: string | null;
  ElemGrafBrasao?: boolean;
  ElemGrafTimbre?: boolean;
  ElemGrafArteGab?: boolean;
  ElemGrafAssinatura?: boolean;
  Calculos?: Record<string, string | number>;
  SetorAndamento?: string | null;
  /** Aviso "Múltiplo de 4" (tabDetalhesServico.Mult4). */
  Mult4?: boolean;
  /** Ausente = não altera as mídias da OS (tabMidiaDigital). */
  MidiaDigital?: { tipos: string[]; descricao: string | null } | null;
  /**
   * Especificação como o editor a abriu (só em edição). Não é gravada: o backend compara
   * com `TechSpec` para reescrever no PapelDescricao/CoresDescricao só o que o usuário mudou.
   */
  TechSpecOriginal?: SaveOsPayload["TechSpec"];
  TechSpec?: {
    version?: number;
    acabamentosGerais?: Array<{
      catalog_id?: number;
      label?: string;
      variacao_id?: number;
      variacao_label?: string;
      obs?: string;
    }>;
    componentes?: Array<{
      componente_id?: number;
      nome?: string;
      tipo?: string;
      lotes?: Array<{
        id?: string;
        paginas?: number;
        maquina_link?: string;
        papel_link?: string;
        cores_link?: string;
        papel_desc?: string;
        cores_desc?: string;
        frente_verso?: boolean;
        acabamentos?: Array<{
          catalog_id?: number;
          label?: string;
          variacao_id?: number;
          variacao_label?: string;
          obs?: string;
        }>;
      }>;
      acabamentos?: Array<{
        catalog_id?: number;
        label?: string;
        variacao_id?: number;
        variacao_label?: string;
        obs?: string;
      }>;
    }>;
  };
  PontoUsuario?: string | null;
}

export interface SaveOsResponse {
  status: string;
  id?: number;
  ano?: number;
  message?: string;
}

export async function saveOs(payload: SaveOsPayload): Promise<SaveOsResponse> {
  return apiFetch<SaveOsResponse>("/os/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchNextOsId(
  year: number,
  type: "normal" | "papelaria",
): Promise<{ next_id: number; year: number }> {
  const q = new URLSearchParams({
    year: String(year),
    type,
  });
  return apiFetch(`/os/next_id?${q}`);
}
