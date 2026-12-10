import { apiFetch, apiUrl } from "@/api/client";

import type {
  EmailTemplateModelRecord,
  EmailTemplateModelsListResponse,
  EmailTemplatesConfigResponse,
  GravacaoEmailNotificationSettings,
  EmailTemplateRecord,
  GerenciaSettings,
  PapelariaProvaModoSettings,
  DevFeaturesConfig,
  CotasGrafSemestreInfo,
  CotasGrafProximoSemestreInfo,
  IniciarNovoSemestrePayload,
  ImportGraficaRapidaResult,
  RecalcularCotasResult,
  PapelariaAdminModelRecord,
  PapelariaAdminWorkerQueueSnapshot,
  PreAnaliseCheckConfig,
  SystemCatalogCategoryKey,
  SystemCatalogCategoryMeta,
  SystemCatalogItemRecord,
  SystemCatalogListResponse,
  SystemCatalogVariacao,
  MachineCatalogConfigResponse,
  MachineConfigRecord,
  MachineGroupRecord,
  MachineGroupType,
  CustoFuncaoCreatePayload,
  CustoFuncaoListResponse,
  CustoFuncaoRecord,
  CustoFuncaoUpdatePayload,
  OrcamentoFaixaRecord,
  OrcamentoFormatoRecord,
  OrcamentoInsumoRecord,
  OrcamentoParametroRecord,
  ProdutoPassosResponse,
  ProdutoPassoRecord,
} from "@/features/configuracoes/types";

export async function fetchPreAnaliseChecksConfig(): Promise<PreAnaliseCheckConfig[]> {
  const data = await apiFetch<{ checks: PreAnaliseCheckConfig[] }>(
    "/admin/system/pre-analise-checks",
  );
  return data.checks ?? [];
}

export async function savePreAnaliseChecksConfig(disabled: string[]) {
  return apiFetch<{ checks: PreAnaliseCheckConfig[] }>(
    "/admin/system/pre-analise-checks",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ disabled }),
    },
  );
}

export async function fetchGerenciaSettingsConfig(): Promise<GerenciaSettings> {
  return apiFetch<GerenciaSettings>("/admin/system/gerencia-settings");
}

export async function saveGerenciaSettingsConfig(
  payload: GerenciaSettings,
): Promise<GerenciaSettings> {
  return apiFetch<GerenciaSettings>("/admin/system/gerencia-settings", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchPapelariaProvaModo(): Promise<PapelariaProvaModoSettings> {
  return apiFetch<PapelariaProvaModoSettings>("/admin/system/papelaria-prova-modo");
}

export async function savePapelariaProvaModo(
  payload: PapelariaProvaModoSettings,
): Promise<PapelariaProvaModoSettings> {
  return apiFetch<PapelariaProvaModoSettings>("/admin/system/papelaria-prova-modo", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchDevFeaturesConfig(): Promise<DevFeaturesConfig> {
  return apiFetch<DevFeaturesConfig>("/admin/system/dev-features");
}

export async function saveDevFeaturesConfig(payload: {
  enabled: Record<string, boolean>;
}): Promise<DevFeaturesConfig> {
  return apiFetch<DevFeaturesConfig>("/admin/system/dev-features", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchCotasGrafSemestreConfig(): Promise<{
  semestre: CotasGrafSemestreInfo | null;
  proximo_semestre: CotasGrafProximoSemestreInfo | null;
}> {
  return apiFetch<{
    semestre: CotasGrafSemestreInfo | null;
    proximo_semestre: CotasGrafProximoSemestreInfo | null;
  }>("/admin/system/cotas-graf-semestre");
}

export async function iniciarNovoSemestreCotasGraf(
  payload: IniciarNovoSemestrePayload,
): Promise<{
  ok: boolean;
  semestre_anterior_id: number;
  semestre: CotasGrafSemestreInfo;
}> {
  return apiFetch("/admin/system/cotas-graf/iniciar-novo-semestre", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function importCotasGraficaRapidaXls(
  file: File,
  force = false,
): Promise<ImportGraficaRapidaResult> {
  const form = new FormData();
  form.append("arquivo", file);
  form.append("force", force ? "true" : "false");
  return apiFetch<ImportGraficaRapidaResult>(
    "/admin/system/cotas-graf/importar-grafica-rapida",
    {
      method: "POST",
      body: form,
    },
  );
}

export async function recalcularCotasGrafSemestre(): Promise<RecalcularCotasResult> {
  return apiFetch<RecalcularCotasResult>("/admin/system/cotas-graf/recalcular", {
    method: "POST",
  });
}

export async function fetchPapelariaWorkerQueueAdmin(): Promise<PapelariaAdminWorkerQueueSnapshot> {
  return apiFetch<PapelariaAdminWorkerQueueSnapshot>(
    "/admin/system/papelaria-worker-queue",
  );
}

export async function cancelPapelariaJobAdmin(jobId: number) {
  return apiFetch(`/admin/system/papelaria-jobs/${jobId}/cancel`, {
    method: "POST",
  });
}

export async function movePapelariaJobAdmin(
  jobId: number,
  direction: "up" | "down",
) {
  return apiFetch(`/admin/system/papelaria-jobs/${jobId}/move`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ direction }),
  });
}

export async function fetchEmailTemplatesConfig(): Promise<EmailTemplatesConfigResponse> {
  return apiFetch<EmailTemplatesConfigResponse>("/admin/system/email-templates");
}

export async function saveEmailTemplate(
  templateId: string,
  payload: {
    subject: string;
    html: string;
    use_custom: boolean;
    content_mode: "preset" | "custom";
    preset_id: string;
  },
): Promise<{ template: EmailTemplateRecord }> {
  return apiFetch<{ template: EmailTemplateRecord }>(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function resetEmailTemplate(
  templateId: string,
): Promise<{ template: EmailTemplateRecord }> {
  return apiFetch<{ template: EmailTemplateRecord }>(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}/reset`,
    { method: "POST" },
  );
}

export async function saveEmailSendMailboxes(payload: {
  os_lt_5000: string;
  os_gte_5000: string;
  activation: string;
}) {
  return apiFetch<{ send_mailboxes: EmailTemplatesConfigResponse["send_mailboxes"] }>(
    "/admin/system/email-send-mailboxes",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function saveEmailAutoReceive(payload: {
  enabled_os: boolean;
  enabled_sp: boolean;
  ponto: string;
}) {
  return apiFetch<{ auto_receive: EmailTemplatesConfigResponse["auto_receive"] }>(
    "/admin/system/email-auto-receive",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function saveEmailAutoSend(payload: {
  enabled_os: boolean;
  enabled_sp: boolean;
  ponto: string;
}) {
  return apiFetch<{ auto_send: EmailTemplatesConfigResponse["auto_send"] }>(
    "/admin/system/email-auto-send",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function saveGravacaoEmailNotifications(
  payload: GravacaoEmailNotificationSettings,
) {
  return apiFetch<{ gravacao_notifications: GravacaoEmailNotificationSettings }>(
    "/admin/system/email-gravacao-notifications",
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function uploadEmailTemplatePreset(
  templateId: string,
  file: File,
  options?: { label?: string; apply?: boolean; subject?: string },
): Promise<{
  preset: { id: string; label: string; template_id: string };
  template: EmailTemplateRecord | null;
  storage: string;
}> {
  const fd = new FormData();
  fd.append("file", file);
  if (options?.label?.trim()) {
    fd.append("label", options.label.trim());
  }
  fd.append("apply", options?.apply === false ? "false" : "true");
  if (options?.subject?.trim()) {
    fd.append("subject", options.subject.trim());
  }
  return apiFetch(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}/presets/upload`,
    {
      method: "POST",
      body: fd,
    },
  );
}

export async function deleteEmailTemplatePreset(
  templateId: string,
  presetId: string,
): Promise<{ deleted: string; template: EmailTemplateRecord; storage: string }> {
  return apiFetch(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}/presets/${encodeURIComponent(presetId)}/delete`,
    { method: "POST" },
  );
}

export async function previewEmailTemplate(
  templateId: string,
  payload: {
    subject: string;
    html: string;
    use_custom: boolean;
    content_mode: "preset" | "custom";
    preset_id: string;
  },
): Promise<{ subject: string; html: string; label: string }> {
  return apiFetch<{ subject: string; html: string; label: string }>(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}/preview`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchEmailTemplateModels(params?: {
  grupo?: string;
  variante?: string;
}): Promise<EmailTemplateModelsListResponse> {
  const qs = new URLSearchParams();
  if (params?.grupo) qs.set("grupo", params.grupo);
  if (params?.variante) qs.set("variante", params.variante);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<EmailTemplateModelsListResponse>(
    `/admin/system/email-template-models${suffix}`,
  );
}

export async function createEmailTemplateModel(payload: {
  grupo: string;
  variante: string;
  nome: string;
  assunto: string;
  html: string;
  anexar_pdf?: boolean;
  preferir_prova_web?: boolean;
  content_mode?: "custom" | "preset";
  preset_id?: string;
  ordem?: number;
}): Promise<{ model: EmailTemplateModelRecord }> {
  return apiFetch(`/admin/system/email-template-models`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateEmailTemplateModel(
  modelId: number,
  payload: Partial<{
    nome: string;
    assunto: string;
    html: string;
    anexar_pdf: boolean;
    preferir_prova_web: boolean;
    content_mode: "custom" | "preset";
    preset_id: string;
    ordem: number;
  }>,
): Promise<{ model: EmailTemplateModelRecord }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function activateEmailTemplateModel(
  modelId: number,
): Promise<{ model: EmailTemplateModelRecord }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}/activate`, {
    method: "POST",
  });
}

export async function deactivateEmailTemplateModel(
  modelId: number,
): Promise<{ model: EmailTemplateModelRecord }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}/deactivate`, {
    method: "POST",
  });
}

export async function deleteEmailTemplateModel(modelId: number): Promise<{ success: boolean }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}/delete`, {
    method: "POST",
  });
}

export async function previewEmailTemplateModel(
  modelId: number,
): Promise<{ subject: string; html: string; nome: string }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}/preview`, {
    method: "POST",
  });
}

export async function sendTestEmailTemplateModel(
  modelId: number,
  to: string,
): Promise<{ success: boolean; to: string; subject: string; from_mailbox: string }> {
  return apiFetch(`/admin/system/email-template-models/${modelId}/send-test`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ to }),
  });
}

export async function sendTestEmailTemplate(
  templateId: string,
  payload: {
    to: string;
    subject: string;
    html: string;
    use_custom: boolean;
    content_mode: "preset" | "custom";
    preset_id: string;
  },
): Promise<{
  success: boolean;
  to: string;
  subject: string;
  from_mailbox: string;
  label: string;
}> {
  return apiFetch(
    `/admin/system/email-templates/${encodeURIComponent(templateId)}/send-test`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function fetchPapelariaAdminModelos(): Promise<
  PapelariaAdminModelRecord[]
> {
  return apiFetch<PapelariaAdminModelRecord[]>("/papelaria/admin/modelos");
}

export async function fetchPapelariaAdminModelo(
  modeloId: number,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}`,
  );
}

export type PapelariaMockupHerdado = { modelo_id: number; arquivo: string; ativo: boolean } | null;

export type PapelariaProdutoMockup = {
  produto: string;
  /** Configuração em vigor: a salva no produto ou, sem ela, a herdada dos modelos. */
  frente: string | null;
  frente_verso: string | null;
  /** Variações gravadas no produto. */
  salvo?: { frente?: boolean; frente_verso?: boolean };
  /** De qual modelo veio a configuração herdada (só quando não há salva). */
  herdado?: { frente?: PapelariaMockupHerdado; frente_verso?: PapelariaMockupHerdado };
};

/** Mockup 3D do produto (variações «frente» e «frente_verso»). */
export async function fetchPapelariaProdutoMockup(produto: string): Promise<PapelariaProdutoMockup> {
  return apiFetch<PapelariaProdutoMockup>(
    `/papelaria/admin/produtos/mockup?produto=${encodeURIComponent(produto)}`,
  );
}

export async function savePapelariaProdutoMockup(
  produto: string,
  variante: "frente" | "frente_verso",
  mockupConfigJson: string | null,
): Promise<PapelariaProdutoMockup> {
  return apiFetch<PapelariaProdutoMockup>("/papelaria/admin/produtos/mockup", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ produto, variante, mockup_config_json: mockupConfigJson }),
  });
}

export async function savePapelariaAdminMockupConfig(
  modeloId: number,
  mockupConfigJson: string | null,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/mockup-config`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mockup_config_json: mockupConfigJson }),
    },
  );
}

export async function savePapelariaAdminNomeExibicao(
  modeloId: number,
  nomeExibicao: string | null,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/nome-exibicao`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nome_exibicao: nomeExibicao }),
    },
  );
}

/** Marca/desmarca o modelo como frente ou verso padrão do produto + cores. */
export async function savePapelariaAdminModeloPadrao(
  modeloId: number,
  face: "frente" | "verso",
  padrao: boolean,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(`/papelaria/admin/modelos/${modeloId}/padrao`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ face, padrao }),
  });
}

/** Remove a frente ou o verso (exclui o modelo quando não sobra outra face). */
export async function removerPapelariaModeloFace(
  modeloId: number,
  face: "frente" | "verso",
): Promise<{ excluido: boolean; modelo_id: number }> {
  return apiFetch(`/papelaria/admin/modelos/${modeloId}/faces/${face}`, { method: "DELETE" });
}

export async function savePapelariaAdminPastaImposicao(
  modeloId: number,
  pastaImposicao: string | null,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/pasta-imposicao`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pasta_imposicao: pastaImposicao }),
    },
  );
}

export async function uploadPapelariaProvaEmailTemplate(
  modeloId: number,
  file: File,
): Promise<PapelariaAdminModelRecord> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(
    apiUrl(`/papelaria/admin/modelos/${modeloId}/prova-email-template`),
    {
      method: "POST",
      body: form,
      credentials: "include",
    },
  );
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `Upload falhou (${res.status})`);
  }
  return res.json() as Promise<PapelariaAdminModelRecord>;
}

export async function clearPapelariaProvaEmailTemplate(
  modeloId: number,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/prova-email-template`,
    { method: "DELETE" },
  );
}

export async function savePapelariaAdminImposicaoConfig(
  modeloId: number,
  imposicaoConfigJson: string | null,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/imposicao-config`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ imposicao_config_json: imposicaoConfigJson }),
    },
  );
}

export async function validatePapelariaAdminImposicaoConfig(
  imposicaoConfigJson: string | null,
): Promise<{ valid: boolean; message: string }> {
  return apiFetch<{ valid: boolean; message: string }>(
    "/papelaria/admin/modelos/imposicao-config/validate",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ imposicao_config_json: imposicaoConfigJson }),
    },
  );
}

export type PapelariaProdutoImposicaoMap = {
  digital: Record<string, unknown> | null;
  offset: Record<string, unknown> | null;
};

export async function fetchPapelariaProdutoImposicaoConfigs(
  produto: string,
): Promise<{
  produto: string;
  configs: Array<{
    id: number;
    produto: string;
    variante: string;
    imposicao_config_json: string | null;
    pasta_imposicao: string | null;
  }>;
  mapa: PapelariaProdutoImposicaoMap;
}> {
  return apiFetch(
    `/papelaria/admin/produtos/${encodeURIComponent(produto)}/imposicao-configs`,
  );
}

export async function savePapelariaProdutoImposicaoConfig(payload: {
  produto: string;
  variante: "digital" | "offset";
  imposicao_config_json: string | null;
  pasta_imposicao?: string | null;
}): Promise<Record<string, unknown>> {
  return apiFetch("/papelaria/admin/produtos/imposicao-config", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function deletePapelariaAdminModelo(
  modeloId: number,
): Promise<{ success: boolean }> {
  return apiFetch<{ success: boolean }>(
    `/papelaria/admin/modelos/${modeloId}/delete`,
    { method: "POST" },
  );
}

export async function validatePapelariaAdminMockupConfig(
  mockupConfigJson: string | null,
): Promise<{ valid: boolean; message: string }> {
  return apiFetch<{ valid: boolean; message: string }>(
    "/papelaria/admin/modelos/mockup-config/validate",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mockup_config_json: mockupConfigJson }),
    },
  );
}

export async function savePapelariaAdminPreviewConfig(
  modeloId: number,
  previewConfigJson: string | null,
): Promise<PapelariaAdminModelRecord> {
  return apiFetch<PapelariaAdminModelRecord>(
    `/papelaria/admin/modelos/${modeloId}/preview-config`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_config_json: previewConfigJson }),
    },
  );
}

export async function validatePapelariaAdminPreviewConfig(
  previewConfigJson: string | null,
): Promise<{ valid: boolean; message: string }> {
  return apiFetch<{ valid: boolean; message: string }>(
    "/papelaria/admin/modelos/preview-config/validate",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preview_config_json: previewConfigJson }),
    },
  );
}

export async function fetchPapelariaPreviewConfigExample(): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>(
    "/papelaria/admin/modelos/preview-config/example",
  );
}

export async function uploadPapelariaPreviewBase(
  modeloId: number,
  faceId: string,
  file: File,
): Promise<{ ok: boolean; face_id: string; filename: string }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(
    apiUrl(`/papelaria/admin/modelos/${modeloId}/preview-base/${faceId}`),
    {
      method: "POST",
      body: form,
      credentials: "include",
    },
  );
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `Upload falhou (${res.status})`);
  }
  return res.json() as Promise<{ ok: boolean; face_id: string; filename: string }>;
}

export async function fetchPapelariaAdminProdutos(): Promise<{ produtos: string[] }> {
  return apiFetch<{ produtos: string[] }>("/papelaria/admin/produtos");
}

export type PapelariaCdrInspectStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

export interface PapelariaCdrInspectResult {
  inspect_id: string;
  filename: string;
  status: PapelariaCdrInspectStatus;
  campos: Record<string, string>;
  variaveis: string[];
  preview_layout?: PapelariaCdrPreviewLayout | null;
  erro?: string | null;
}

export type PapelariaCdrPreviewLayout = {
  canvas: { width: number; height: number };
  pages?: Array<{ page: number; width: number; height: number }>;
  elementos: Array<{
    campo: string;
    page?: number;
    pageWidth?: number;
    pageHeight?: number;
    x: number;
    y: number;
    width: number;
    height: number;
    fontFamily?: string;
    fontSize?: number;
    fontWeight?: number;
    fontStyle?: string;
    color?: string;
    align?: string;
    anchor?: string;
    lineHeight?: number;
  }>;
};

export async function inspectPapelariaCdr(file: File): Promise<PapelariaCdrInspectResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(apiUrl("/papelaria/admin/modelos/inspecionar-cdr"), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(text || `Inspeção falhou (${res.status})`);
  }
  return res.json() as Promise<PapelariaCdrInspectResult>;
}

export async function fetchPapelariaCdrInspect(
  inspectId: string,
): Promise<PapelariaCdrInspectResult> {
  return apiFetch<PapelariaCdrInspectResult>(
    `/papelaria/admin/modelos/inspecionar-cdr/${encodeURIComponent(inspectId)}`,
  );
}

export interface PapelariaCreateModeloFromCdrResult extends PapelariaAdminModelRecord {
  variaveis_extraidas?: string[];
}

export async function createPapelariaModeloFromCdr(payload: {
  produto: string;
  frenteVerso: string;
  cores: string;
  nomeExibicao?: string;
  inspectId?: string;
  mockupConfigJson?: string;
  previewConfigJson?: string;
  file: File;
}): Promise<PapelariaCreateModeloFromCdrResult> {
  const form = new FormData();
  form.append("produto", payload.produto);
  form.append("frente_verso", payload.frenteVerso);
  form.append("cores", payload.cores);
  if (payload.nomeExibicao) form.append("nome_exibicao", payload.nomeExibicao);
  if (payload.inspectId) form.append("inspect_id", payload.inspectId);
  if (payload.mockupConfigJson) form.append("mockup_config_json", payload.mockupConfigJson);
  if (payload.previewConfigJson) form.append("preview_config_json", payload.previewConfigJson);
  form.append("file", payload.file);

  const res = await fetch(apiUrl("/papelaria/admin/modelos/criar-de-cdr"), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `Criação falhou (${res.status})`;
    try {
      const payload = JSON.parse(text) as { detail?: unknown };
      if (typeof payload.detail === "string") {
        message = payload.detail;
      }
    } catch {
      // mantém message como texto bruto
    }
    throw new Error(message);
  }
  return res.json() as Promise<PapelariaCreateModeloFromCdrResult>;
}

// --- Catálogo do sistema ---

export async function fetchSystemCatalogCategories(): Promise<SystemCatalogCategoryMeta[]> {
  const data = await apiFetch<{ categories: SystemCatalogCategoryMeta[] }>(
    "/admin/system/catalog/categories",
  );
  return data.categories ?? [];
}

export async function fetchSystemCatalogItems(
  category: SystemCatalogCategoryKey,
): Promise<SystemCatalogListResponse> {
  return apiFetch<SystemCatalogListResponse>(
    `/admin/system/catalog/${encodeURIComponent(category)}`,
  );
}

export async function createSystemCatalogItem(
  category: SystemCatalogCategoryKey,
  payload: { label: string; ordem?: number },
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(`/admin/system/catalog/${encodeURIComponent(category)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateSystemCatalogItem(
  category: SystemCatalogCategoryKey,
  itemId: number,
  payload: { label?: string; ordem?: number },
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/${itemId}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export async function activateSystemCatalogItem(
  category: SystemCatalogCategoryKey,
  itemId: number,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/${itemId}/activate`,
    { method: "POST" },
  );
}

export async function deactivateSystemCatalogItem(
  category: SystemCatalogCategoryKey,
  itemId: number,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/${itemId}/deactivate`,
    { method: "POST" },
  );
}

export async function activateSystemCatalogByLabel(
  category: SystemCatalogCategoryKey,
  label: string,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/activate-by-label`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label }),
    },
  );
}

export async function deactivateSystemCatalogByLabel(
  category: SystemCatalogCategoryKey,
  label: string,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/deactivate-by-label`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ label }),
    },
  );
}

export async function deleteSystemCatalogItem(
  category: SystemCatalogCategoryKey,
  itemId: number,
): Promise<{ success: boolean }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/${itemId}/delete`,
    { method: "POST" },
  );
}

/** Tenta de novo gravar no Access um item cuja inclusão falhou (nunca exclui nada lá). */
export async function reenviarSystemCatalogItemAccess(
  category: SystemCatalogCategoryKey,
  itemId: number,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch(
    `/admin/system/catalog/${encodeURIComponent(category)}/${itemId}/reenviar-access`,
    { method: "POST" },
  );
}

export async function fetchMachineCatalogConfig(): Promise<MachineCatalogConfigResponse> {
  return apiFetch<MachineCatalogConfigResponse>("/admin/system/maquinas/configuracao");
}

export async function createMachineGroup(payload: {
  nome: string;
  tipo: MachineGroupType;
  ordem?: number;
}): Promise<{ group: MachineGroupRecord }> {
  return apiFetch("/admin/system/maquinas/grupos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateMachineConfig(
  maquinaRotulo: string,
  payload: MachineConfigRecord,
): Promise<{ config: MachineConfigRecord & { maquina_rotulo: string } }> {
  return apiFetch(
    `/admin/system/maquinas/configuracao/${encodeURIComponent(maquinaRotulo)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

// --- Variações de acabamento ---

export async function fetchAcabamentoVariacoes(
  itemId: number,
): Promise<{ variacoes: SystemCatalogVariacao[] }> {
  return apiFetch(`/admin/system/catalog/acabamento/${itemId}/variacoes`);
}

export async function createAcabamentoVariacao(
  itemId: number,
  payload: { label: string; ordem?: number },
): Promise<{ variacao: SystemCatalogVariacao }> {
  return apiFetch(`/admin/system/catalog/acabamento/${itemId}/variacoes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function activateAcabamentoVariacao(
  itemId: number,
  variacaoId: number,
): Promise<{ variacao: SystemCatalogVariacao }> {
  return apiFetch(
    `/admin/system/catalog/acabamento/${itemId}/variacoes/${variacaoId}/activate`,
    { method: "POST" },
  );
}

export async function deactivateAcabamentoVariacao(
  itemId: number,
  variacaoId: number,
): Promise<{ variacao: SystemCatalogVariacao }> {
  return apiFetch(
    `/admin/system/catalog/acabamento/${itemId}/variacoes/${variacaoId}/deactivate`,
    { method: "POST" },
  );
}

export async function deleteAcabamentoVariacao(
  itemId: number,
  variacaoId: number,
): Promise<{ success: boolean }> {
  return apiFetch(
    `/admin/system/catalog/acabamento/${itemId}/variacoes/${variacaoId}/delete`,
    { method: "POST" },
  );
}

// --- Custos: funções (mão de obra) ---

export async function fetchCustoFuncoes(
  includeInactive = true,
): Promise<CustoFuncaoListResponse> {
  const qs = includeInactive ? "" : "?include_inactive=false";
  return apiFetch<CustoFuncaoListResponse>(`/admin/system/custos/funcoes${qs}`);
}

export async function createCustoFuncao(
  payload: CustoFuncaoCreatePayload,
): Promise<{ item: CustoFuncaoRecord }> {
  return apiFetch("/admin/system/custos/funcoes", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateCustoFuncao(
  funcaoId: number,
  payload: CustoFuncaoUpdatePayload,
): Promise<{ item: CustoFuncaoRecord }> {
  return apiFetch(`/admin/system/custos/funcoes/${funcaoId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function activateCustoFuncao(
  funcaoId: number,
): Promise<{ item: CustoFuncaoRecord }> {
  return apiFetch(`/admin/system/custos/funcoes/${funcaoId}/ativar`, {
    method: "POST",
  });
}

export async function deactivateCustoFuncao(
  funcaoId: number,
): Promise<{ item: CustoFuncaoRecord }> {
  return apiFetch(`/admin/system/custos/funcoes/${funcaoId}/desativar`, {
    method: "POST",
  });
}

export async function fetchOrcamentoInsumos(
  includeInactive = true,
): Promise<{ items: OrcamentoInsumoRecord[] }> {
  const qs = includeInactive ? "" : "?include_inactive=false";
  return apiFetch(`/admin/system/orcamento/insumos${qs}`);
}

export async function createOrcamentoInsumo(
  payload: Omit<OrcamentoInsumoRecord, "id" | "preco_unitario">,
): Promise<{ item: OrcamentoInsumoRecord }> {
  return apiFetch("/admin/system/orcamento/insumos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function updateOrcamentoInsumo(
  id: number,
  payload: Omit<OrcamentoInsumoRecord, "id" | "preco_unitario">,
): Promise<{ item: OrcamentoInsumoRecord }> {
  return apiFetch(`/admin/system/orcamento/insumos/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function setOrcamentoInsumoAtivo(
  id: number,
  ativo: boolean,
): Promise<{ item: OrcamentoInsumoRecord }> {
  const action = ativo ? "ativar" : "desativar";
  return apiFetch(`/admin/system/orcamento/insumos/${id}/${action}`, {
    method: "POST",
  });
}

export async function fetchOrcamentoParametros(): Promise<{
  items: OrcamentoParametroRecord[];
}> {
  return apiFetch("/admin/system/orcamento/parametros");
}

export async function updateOrcamentoParametros(
  valores: Record<string, string>,
): Promise<{ items: OrcamentoParametroRecord[] }> {
  return apiFetch("/admin/system/orcamento/parametros", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ valores }),
  });
}

export async function fetchOrcamentoFormatos(): Promise<{
  items: OrcamentoFormatoRecord[];
}> {
  return apiFetch("/admin/system/orcamento/formatos");
}

export async function updateOrcamentoFormato(
  id: number,
  payload: Partial<OrcamentoFormatoRecord>,
): Promise<{ items: OrcamentoFormatoRecord[] }> {
  return apiFetch(`/admin/system/orcamento/formatos/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function fetchOrcamentoFaixas(): Promise<{
  items: OrcamentoFaixaRecord[];
}> {
  return apiFetch("/admin/system/orcamento/faixas");
}

export async function updateOrcamentoFaixa(
  id: number,
  payload: Partial<OrcamentoFaixaRecord>,
): Promise<{ items: OrcamentoFaixaRecord[] }> {
  return apiFetch(`/admin/system/orcamento/faixas/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function setProdutoMaquinaObrigatoria(
  label: string,
  maquinaObrigatoria: boolean,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch("/admin/system/catalog/produto/maquina-obrigatoria", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ label, maquina_obrigatoria: maquinaObrigatoria }),
  });
}

export async function ensureProdutoCatalogItem(
  label: string,
): Promise<{ item: SystemCatalogItemRecord }> {
  return apiFetch("/admin/system/catalog/produto/ensure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ label }),
  });
}

export async function fetchProdutoPassos(
  catalogId: number,
): Promise<ProdutoPassosResponse> {
  return apiFetch(`/admin/system/catalog/produto/${catalogId}/passos`);
}

export async function saveProdutoPassos(
  catalogId: number,
  payload: { rotulo: string; passos: ProdutoPassoRecord[] },
): Promise<{ passos: ProdutoPassoRecord[] }> {
  return apiFetch(`/admin/system/catalog/produto/${catalogId}/passos`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function copyProdutoPassos(
  catalogId: number,
  origemCatalogId: number,
  rotulo: string,
): Promise<{ passos: ProdutoPassoRecord[] }> {
  return apiFetch(`/admin/system/catalog/produto/${catalogId}/passos/copiar`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ origem_catalog_id: origemCatalogId, rotulo }),
  });
}

export async function fetchAcabamentoPassos(
  catalogId: number,
): Promise<ProdutoPassosResponse> {
  return apiFetch(`/admin/system/catalog/acabamento/${catalogId}/passos`);
}

export async function saveAcabamentoPassos(
  catalogId: number,
  payload: { rotulo: string; passos: ProdutoPassoRecord[] },
): Promise<{ passos: ProdutoPassoRecord[] }> {
  return apiFetch(`/admin/system/catalog/acabamento/${catalogId}/passos`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export async function copyAcabamentoPassos(
  catalogId: number,
  origemCatalogId: number,
  rotulo: string,
): Promise<{ passos: ProdutoPassoRecord[] }> {
  return apiFetch(`/admin/system/catalog/acabamento/${catalogId}/passos/copiar`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ origem_catalog_id: origemCatalogId, rotulo }),
  });
}

export type OrcamentoPassosPriorsResult = {
  applied: boolean;
  versao: number;
  versao_codigo: number;
  produtos: number;
  acabamentos: number;
};

export async function seedOrcamentoPassosPriors(
  force = true,
): Promise<OrcamentoPassosPriorsResult> {
  return apiFetch("/admin/system/orcamento/passos/priors", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ force }),
  });
}

/** Nova frente ou novo verso só com o PDF do modelo (sem .cdr). */
export async function createPapelariaModeloFromPdf(payload: {
  produto: string;
  frenteVerso: "Frente" | "Verso";
  cores: string;
  nomeExibicao?: string;
  file: File;
}): Promise<PapelariaAdminModelRecord> {
  const form = new FormData();
  form.append("produto", payload.produto);
  form.append("frente_verso", payload.frenteVerso);
  form.append("cores", payload.cores);
  if (payload.nomeExibicao) form.append("nome_exibicao", payload.nomeExibicao);
  form.append("file", payload.file);
  const res = await fetch(apiUrl("/papelaria/admin/modelos/criar-de-pdf"), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `Criação falhou (${res.status})`;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* resposta não-JSON */
    }
    throw new Error(message);
  }
  return (await res.json()) as PapelariaAdminModelRecord;
}

// --- Variáveis universais da Papelaria ---

export type PapelariaVariavelTipo = "text" | "textarea" | "email";

export interface PapelariaVariavel {
  chave: string;
  rotulo: string;
  /** Fonte de preenchimento automático; null = informado pelo usuário. */
  fonte: string | null;
  tipo: PapelariaVariavelTipo;
  obrigatorio: boolean;
}

export interface PapelariaVariavelFonte {
  id: string;
  rotulo: string;
  grupo: string;
  exemplo: string;
}

export interface PapelariaVariaveisCadastro {
  variaveis: PapelariaVariavel[];
  fontes: PapelariaVariavelFonte[];
  /** Variáveis automáticas (concordância a partir de {genero}). */
  reservadas: string[];
  /** Quantos modelos usam cada variável nos textos do PDF. */
  uso: Record<string, number>;
}

export async function fetchPapelariaVariaveis(): Promise<PapelariaVariaveisCadastro> {
  return apiFetch<PapelariaVariaveisCadastro>("/papelaria/admin/variaveis");
}

export async function savePapelariaVariaveis(
  variaveis: PapelariaVariavel[],
): Promise<PapelariaVariaveisCadastro> {
  return apiFetch<PapelariaVariaveisCadastro>("/papelaria/admin/variaveis", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ variaveis }),
  });
}

// --- Redes sociais (catálogo universal) ---

export type PapelariaRedeEstilo = "quadrado_policromia" | "quadrado_pb" | "policromia" | "pb";

export interface PapelariaRedeEstiloInfo {
  id: PapelariaRedeEstilo;
  rotulo: string;
}

export interface PapelariaRedeSocial {
  chave: string;
  nome: string;
  exemplo: string;
  logo: string | null;
  /** Arquivo de logo por estilo (nem toda rede tem os 4). */
  logos: Partial<Record<PapelariaRedeEstilo, string>>;
  /** PNG do primeiro logo disponível (relativo à API). */
  logo_url: string | null;
  /** PNG de cada estilo (relativo à API). */
  logos_url: Partial<Record<PapelariaRedeEstilo, string>>;
  ativo: boolean;
}

export interface PapelariaRedesResposta {
  redes: PapelariaRedeSocial[];
  estilos: PapelariaRedeEstiloInfo[];
}

export async function fetchPapelariaRedes(): Promise<PapelariaRedesResposta> {
  return apiFetch("/papelaria/admin/redes");
}

/** Remove o logo de um estilo da rede. */
export async function removerPapelariaRedeLogo(
  chave: string,
  estilo: PapelariaRedeEstilo,
): Promise<PapelariaRedesResposta> {
  return apiFetch(`/papelaria/admin/redes/${encodeURIComponent(chave)}/logo?estilo=${estilo}`, {
    method: "DELETE",
  });
}

export async function savePapelariaRedes(
  redes: Array<Pick<PapelariaRedeSocial, "chave" | "nome" | "exemplo" | "ativo">>,
): Promise<PapelariaRedesResposta> {
  return apiFetch("/papelaria/admin/redes", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ redes }),
  });
}

export async function uploadPapelariaRedeLogo(
  chave: string,
  file: File,
  estilo: PapelariaRedeEstilo = "quadrado_policromia",
): Promise<PapelariaRedesResposta> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(apiUrl(`/papelaria/admin/redes/${encodeURIComponent(chave)}/logo?estilo=${estilo}`), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `Envio falhou (${res.status})`;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* resposta não-JSON */
    }
    throw new Error(message);
  }
  return res.json() as Promise<PapelariaRedesResposta>;
}

/* ---- Logos de partidos (aba Redes sociais) ---- */

export interface PapelariaPartidoLogo {
  id: string;
  arquivo: string;
  rotulo: string;
  /** Logo usada quando o operador não escolhe outra. */
  padrao: boolean;
  /** PNG da logo (relativo à API, ex.: `/papelaria/partidos/PT/logos/<id>.png`). */
  url: string;
}

export interface PapelariaPartido {
  /** Sigla normalizada (UNIAO, PCDOB) — identificador. */
  chave: string;
  /** Sigla de exibição (UNIÃO, PCdoB). */
  sigla: string;
  nome: string;
  /** Siglas alternativas que também identificam o partido. */
  aliases: string[];
  ativo: boolean;
  logos: PapelariaPartidoLogo[];
}

export interface PapelariaPartidosResposta {
  partidos: PapelariaPartido[];
}

export async function fetchPapelariaPartidos(): Promise<PapelariaPartidosResposta> {
  return apiFetch("/papelaria/admin/partidos");
}

export async function savePapelariaPartidos(
  partidos: Array<Pick<PapelariaPartido, "sigla" | "nome" | "aliases" | "ativo"> & { chave?: string }>,
): Promise<PapelariaPartidosResposta> {
  return apiFetch("/papelaria/admin/partidos", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ partidos }),
  });
}

export async function uploadPapelariaPartidoLogo(
  chave: string,
  file: File,
  rotulo?: string,
): Promise<PapelariaPartidosResposta> {
  const form = new FormData();
  form.append("file", file);
  const qs = rotulo ? `?rotulo=${encodeURIComponent(rotulo)}` : "";
  const res = await fetch(apiUrl(`/papelaria/admin/partidos/${encodeURIComponent(chave)}/logos${qs}`), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `Envio falhou (${res.status})`;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* resposta não-JSON */
    }
    throw new Error(message);
  }
  return res.json() as Promise<PapelariaPartidosResposta>;
}

export async function atualizarPapelariaPartidoLogo(
  chave: string,
  logoId: string,
  patch: { rotulo?: string; padrao?: boolean },
): Promise<PapelariaPartidosResposta> {
  return apiFetch(
    `/papelaria/admin/partidos/${encodeURIComponent(chave)}/logos/${encodeURIComponent(logoId)}`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    },
  );
}

export async function excluirPapelariaPartidoLogo(
  chave: string,
  logoId: string,
): Promise<PapelariaPartidosResposta> {
  return apiFetch(
    `/papelaria/admin/partidos/${encodeURIComponent(chave)}/logos/${encodeURIComponent(logoId)}/excluir`,
    { method: "POST" },
  );
}

export interface PapelariaFonte {
  arquivo: string;
  /** Nome PostScript (o que aparece no PDF). */
  nome: string;
  nome_exibido: string;
  tamanho_kb: number;
}

export async function fetchPapelariaFontes(): Promise<{ fontes: PapelariaFonte[] }> {
  return apiFetch("/papelaria/admin/fontes");
}

export async function uploadPapelariaFonte(file: File): Promise<{ fontes: PapelariaFonte[] }> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(apiUrl("/papelaria/admin/fontes"), { method: "POST", body: form, credentials: "include" });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    let message = text || `Envio falhou (${res.status})`;
    try {
      const data = JSON.parse(text) as { detail?: unknown };
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      /* texto puro */
    }
    throw new Error(message);
  }
  return res.json();
}

export async function excluirPapelariaFonte(arquivo: string): Promise<{ fontes: PapelariaFonte[] }> {
  return apiFetch(`/papelaria/admin/fontes/${encodeURIComponent(arquivo)}/excluir`, { method: "POST" });
}

/** Partido (e logos) que corresponde ao texto do campo «partido» da prova. */
export async function resolverPapelariaPartido(
  valor: string,
): Promise<{ partido: PapelariaPartido | null }> {
  return apiFetch(`/papelaria/partidos/resolver?valor=${encodeURIComponent(valor)}`);
}
