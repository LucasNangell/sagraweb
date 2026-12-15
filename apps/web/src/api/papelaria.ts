import { apiFetch, apiUrl } from "@/api/client";

import type {
  PapelariaApproveProvaResponse,
  PapelariaCompararCorelResponse,
  PapelariaCorelModelDetail,
  PapelariaCorelModelSummary,
  PapelariaCreateJobPayload,
  PapelariaField,
  PapelariaJob,
  PapelariaModel,
  PapelariaOsContext,
  PapelariaOsCdrPath,
  PapelariaPreviewPagesResponse,
  PapelariaPreviewPayload,
} from "@/features/papelaria/types";
import type { PapelariaSpStatusResumoItem } from "@/features/papelaria/papelariaSpPipelineUi";

async function parsePapelariaError(res: Response): Promise<string> {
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

/** @deprecated legado — usar fetchPapelariaCorelModelos */
export async function fetchPapelariaModelos(): Promise<PapelariaModel[]> {
  const rows = await fetchPapelariaCorelModelos();
  return rows.map((m) => ({ id: String(m.id), nome: m.nome_exibicao }));
}

/** @deprecated legado — usar fetchPapelariaCorelModelo */
export async function fetchPapelariaModelFields(
  modelId: string,
): Promise<PapelariaField[]> {
  const id = parseInt(modelId, 10);
  if (Number.isNaN(id)) return [];
  const detail = await fetchPapelariaCorelModelo(id);
  return detail.campos_formulario ?? [];
}

export async function fetchPapelariaCorelModelos(params?: {
  produto?: string;
  cores?: string;
  frente_versao?: string;
}): Promise<PapelariaCorelModelSummary[]> {
  const search = new URLSearchParams();
  if (params?.produto) search.set("produto", params.produto);
  if (params?.cores) search.set("cores", params.cores);
  if (params?.frente_versao) search.set("frente_verso", params.frente_versao);
  const qs = search.toString();
  return apiFetch<PapelariaCorelModelSummary[]>(
    `/papelaria/modelos${qs ? `?${qs}` : ""}`,
  );
}

export async function fetchPapelariaCorelModelo(
  modeloId: number,
): Promise<PapelariaCorelModelDetail> {
  return apiFetch<PapelariaCorelModelDetail>(`/papelaria/modelos/${modeloId}`);
}

export async function fetchPapelariaOsContext(
  ano: number,
  nro: number,
): Promise<PapelariaOsContext> {
  return apiFetch<PapelariaOsContext>(`/papelaria/os/${ano}/${nro}/contexto`);
}

/** Grava no cadastro do cliente da SP os campos editados (vazio volta ao automático). */
export async function savePapelariaCadastroCliente(
  ano: number,
  nro: number,
  campos: Record<string, string>,
): Promise<{ cadastro_cliente: Record<string, string> }> {
  return apiFetch(`/papelaria/os/${ano}/${nro}/cadastro-cliente`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ campos }),
  });
}

export async function generatePapelariaPreview(
  _payload: PapelariaPreviewPayload,
): Promise<Blob> {
  throw new Error(
    "Pré-visualização PDF via Corel não está disponível nesta fase. Use a prévia textual.",
  );
}

export async function createPapelariaJob(
  payload: PapelariaCreateJobPayload,
): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>("/papelaria/jobs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

/** Prova a partir do .cdr da pasta da SP, exportado sem alterar nada nele. */
export async function gerarProvaDoCorelPapelariaOs(payload: {
  ano: number;
  nro: number;
  modelo_id: number;
  lancar_andamento: boolean;
}): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(
    `/papelaria/os/${payload.ano}/${payload.nro}/gerar-prova-cdr-existente`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ ...payload, dados: {} }),
    },
  );
}

/** Pede ao worker a leitura dos textos do Corel já existente na pasta da SP. */
export async function iniciarComparacaoCorelPapelariaOs(
  ano: number,
  nro: number,
  modeloId?: number | null,
): Promise<PapelariaCompararCorelResponse> {
  return apiFetch<PapelariaCompararCorelResponse>(
    `/papelaria/os/${ano}/${nro}/comparar-corel`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      // O modelo dá o formato do produto (worker separa Frente/Verso).
      body: JSON.stringify({ modelo_id: modeloId ?? null }),
    },
  );
}

/** Estado da leitura; concluída, traz as diferenças Corel × formulário. */
export async function resultadoComparacaoCorelPapelariaOs(
  ano: number,
  nro: number,
  inspectId: string,
  payload: { modelo_id: number; dados: Record<string, string> },
): Promise<PapelariaCompararCorelResponse> {
  return apiFetch<PapelariaCompararCorelResponse>(
    `/papelaria/os/${ano}/${nro}/comparar-corel/${encodeURIComponent(inspectId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function createPapelariaTimbradoA4DigitalJob(
  payload: PapelariaCreateJobPayload,
): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>("/papelaria/jobs/timbrado-a4-digital", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchPapelariaCdrPath(
  ano: number,
  nro: number,
): Promise<PapelariaOsCdrPath> {
  return apiFetch<PapelariaOsCdrPath>(
    `/papelaria/os/${ano}/${nro}/cdr-path`,
  );
}

export async function abrirCorelPapelariaOs(
  ano: number,
  nro: number,
  lancarAndamento: boolean,
): Promise<{ path: string; filename: string }> {
  return apiFetch<{ path: string; filename: string }>(
    `/papelaria/os/${ano}/${nro}/abrir-corel`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lancar_andamento: lancarAndamento }),
    },
  );
}

export async function finalizarCorelPapelariaOs(payload: {
  ano: number;
  nro: number;
  modelo_id: number;
  dados: Record<string, string>;
}): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(`/papelaria/os/${payload.ano}/${payload.nro}/finalizar-corel`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export type PapelariaImposicaoCandidata = {
  ano: number;
  nro: number;
  produto: string;
  tiragem: number;
  label: string;
  slots_com_ancora?: number[];
  total_slots_com_ancora?: number;
};

export type PapelariaImposicaoJuntada = {
  ancora: {
    ano: number;
    nro: number;
    produto?: string;
    tiragem?: number;
    label?: string;
  };
  situacao: string;
  max_slots: number;
  candidatas: PapelariaImposicaoCandidata[];
};

export type PapelariaImposicaoOpcoes = {
  produto: string;
  digital: Record<string, unknown> | null;
  offset: Record<string, unknown> | null;
  fontes: {
    digital: "modelo" | "produto" | null;
    offset: "modelo" | "produto" | null;
  };
  variantes_disponiveis: Array<"digital" | "offset">;
  juntada?: PapelariaImposicaoJuntada;
};

export async function fetchPapelariaImposicaoOpcoes(
  ano: number,
  nro: number,
  modeloId: number,
): Promise<PapelariaImposicaoOpcoes> {
  const qs = new URLSearchParams({ modelo_id: String(modeloId) });
  return apiFetch<PapelariaImposicaoOpcoes>(
    `/papelaria/os/${ano}/${nro}/imposicao-opcoes?${qs}`,
  );
}

export async function criarPapelariaImposicaoJob(payload: {
  ano: number;
  nro: number;
  arquivo_cdr?: string;
  modelo_id?: number | null;
  variante?: "digital" | "offset";
  imposicao_config?: Record<string, unknown>;
  juntada_os?: Array<{ ano: number; nro: number }>;
  slot_os?: Array<{ slot: number; ano: number; nro: number }>;
}): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(
    `/papelaria/os/${payload.ano}/${payload.nro}/imposicao`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export type PapelariaImposicaoResultadoStatus = "waiting_apogee" | "ready";

export interface PapelariaImposicaoResultado {
  status: PapelariaImposicaoResultadoStatus;
  message: string;
  job: PapelariaJob;
}

export async function pollPapelariaImposicaoResultado(
  jobId: number,
): Promise<PapelariaImposicaoResultado> {
  return apiFetch<PapelariaImposicaoResultado>(
    `/papelaria/jobs/${jobId}/imposicao-resultado`,
  );
}

export async function reenviarPapelariaImposicaoJdf(
  jobId: number,
): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(`/papelaria/jobs/${jobId}/reenviar-jdf`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
}

export async function fetchPapelariaJob(jobId: number): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(`/papelaria/jobs/${jobId}`);
}

export async function fetchPapelariaJobsForOs(
  ano: number,
  nro: number,
): Promise<PapelariaJob[]> {
  return apiFetch<PapelariaJob[]>(`/papelaria/os/${ano}/${nro}/jobs`);
}

export type PapelariaSpStatusResumoResponse = {
  items: PapelariaSpStatusResumoItem[];
};

export async function fetchPapelariaSpStatusResumo(
  items: Array<{ ano: number; nro: number }>,
): Promise<PapelariaSpStatusResumoResponse> {
  return apiFetch<PapelariaSpStatusResumoResponse>(
    `/papelaria/sp-status-resumo`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items }),
    },
  );
}

export async function cancelPapelariaJob(jobId: number): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(`/papelaria/jobs/${jobId}/cancel`, {
    method: "POST",
  });
}

export async function approvePapelariaJobProva(
  jobId: number,
): Promise<PapelariaApproveProvaResponse> {
  return apiFetch<PapelariaApproveProvaResponse>(
    `/papelaria/jobs/${jobId}/aprovar-prova`,
    { method: "POST" },
  );
}

export async function discardPapelariaJobProva(
  jobId: number,
): Promise<PapelariaJob> {
  return apiFetch<PapelariaJob>(`/papelaria/jobs/${jobId}/descartar-prova`, {
    method: "POST",
  });
}

export function papelariaJobFileUrl(jobId: number, tipo: "pdf" | "cdr"): string {
  return apiUrl(`/papelaria/jobs/${jobId}/arquivo/${tipo}`);
}

export async function fetchPapelariaJobPreviewPages(
  jobId: number,
): Promise<PapelariaPreviewPagesResponse> {
  return apiFetch<PapelariaPreviewPagesResponse>(
    `/papelaria/jobs/${jobId}/preview-pages`,
  );
}

export function papelariaJobPreviewPageUrl(jobId: number, page: number): string {
  return apiUrl(`/papelaria/jobs/${jobId}/preview-pages/${page}.png`);
}


/** Frentes e versos combináveis no produto + cores do modelo (modo Prova PDF). */
export async function fetchPapelariaFaces(
  modeloId: number,
): Promise<import("@/features/papelaria/types").PapelariaFacesResponse> {
  return apiFetch(`/papelaria/modelos/${modeloId}/faces`);
}
