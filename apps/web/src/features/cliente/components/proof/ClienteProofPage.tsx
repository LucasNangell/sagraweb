import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Loader2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";

import { cn } from "@sagra/ui";

import type { ProvaPdfRegiao } from "@/api/papelariaProvaPdf";
import {
  fetchProofPortalData,
  fetchProofPreviewPages,
  previaPdfPortal,
  proofPdfUrl,
  proofPreviewBaseUrl,
  respondProof,
  uploadProofExampleFile,
} from "@/api/proof-portal";
import type { PapelariaField } from "@/features/papelaria/types";
import { parsePreviewConfigJson } from "@/features/papelaria/preview";
import { getPapelariaMockupConfig } from "@/features/papelaria/mockup";
import {
  interpretarEdicao,
  TEXTOS_DADOS_KEY,
  textosParaDados,
} from "@/features/papelaria/papelariaTextosEditados";
import { REDES_DADOS_KEY, REDES_ESTILO_DADOS_KEY } from "@/features/papelaria/components/PapelariaRedesPicker";
import { ClienteProofActions } from "./ClienteProofActions";
import { ClienteProofDecisionModal } from "./ClienteProofDecisionModal";
import { ClienteProofFlipbookPanel } from "./ClienteProofFlipbookPanel";
import { ClienteProofMockupPanel } from "./ClienteProofMockupPanel";
import { ClienteProofPapelariaEditPanel } from "./ClienteProofPapelariaEditPanel";
import {
  ClienteProofAlteracoesDescriptionForm,
  ClienteProofExampleFileModal,
  isRelevoSecoCores,
  PORTAL_ALTERACAO_CONFIRMACAO,
  primeirosDoisNomes,
} from "./ClienteProofPortalExtras";
import {
  ClienteProofPontoInput,
  formatProofPontoDisplay,
  formatProofPontoForApi,
} from "./ClienteProofPontoInput";
import { ClienteProofStatusBadge, type ProofUiStatus } from "./ClienteProofStatusBadge";
import { ClienteProofViewer } from "./ClienteProofViewer";
import { resolvePdfViewerFit } from "./resolvePdfViewerFit";
import { useProofGalNomeLookup } from "./useProofGalNomeLookup";

interface ClienteProofPageProps {
  token: string;
  osId: number;
  ano: number;
  embedded?: boolean;
  /** Portal público /portal/aprovacao — UI e fluxo específicos. */
  publicPortal?: boolean;
  onBack?: () => void;
  hideStatusHeader?: boolean;
  fillHeight?: boolean;
  leftPanel?: ReactNode;
}

interface ProofSubmissionSummary {
  tipo: "approved" | "rejected";
  nome: string;
  pontoDisplay: string;
  alteracoesAdicionais?: string;
  camposAlterados?: Array<{ label: string; antes: string; depois: string }>;
  arquivosExemplo?: string[];
}

function collectChangedFields(
  original: Record<string, string>,
  current: Record<string, string>,
): Record<string, string> {
  const changes: Record<string, string> = {};
  for (const [key, val] of Object.entries(current)) {
    if (String(val ?? "").trim() !== String(original[key] ?? "").trim()) {
      changes[key] = val;
    }
  }
  return changes;
}

function describeChangedFields(
  original: Record<string, string>,
  current: Record<string, string>,
  campos: PapelariaField[],
): Array<{ label: string; antes: string; depois: string }> {
  const labelByKey = new Map(campos.map((f) => [f.key, f.label]));
  return Object.entries(collectChangedFields(original, current)).map(([key, depois]) => ({
      label: labelByKey.get(key) ?? key,
      antes: String(original[key] ?? "").trim() || "—",
      depois: String(depois ?? "").trim() || "—",
  }));
}

function buildObservacaoPayload(
  alteracoesAdicionais: string,
  uploadedExampleFiles: string[],
  fallbackObservacao: string,
): string | undefined {
  const parts: string[] = [];
  const extra = alteracoesAdicionais.trim();
  if (extra) parts.push(extra);
  if (uploadedExampleFiles.length > 0) {
    parts.push(`Arquivo(s) de exemplo enviado(s): ${uploadedExampleFiles.join(", ")}`);
  }
  const merged = parts.join("\n\n").trim();
  return merged || fallbackObservacao.trim() || undefined;
}

const PREVIEW_DISCLAIMER_EDIT =
  "Esta é apenas uma visualização prévia aproximada e não constitui prova oficial. " +
  "Ao enviar a solicitação de alterações, você receberá uma nova prova para aprovação.";

const PREVIEW_DISCLAIMER_PDF =
  "A prévia usa o mesmo PDF e as mesmas fontes da prova. Clique nos textos da imagem para editá-los. " +
  "Ao enviar a solicitação, você receberá uma nova prova oficial para aprovação.";

function parseTextosExtras(raw: string | undefined): Record<string, string> {
  if (!raw?.trim()) return {};
  try {
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Record<string, string> = {};
    for (const [k, v] of Object.entries(parsed as Record<string, unknown>)) {
      if (typeof v === "string") out[k] = v;
    }
    return out;
  } catch {
    return {};
  }
}

function atualizarRedesJson(
  atual: string | undefined,
  chaveRede: string,
  valor: string,
): string {
  let lista: Array<{ chave: string; valor: string }> = [];
  try {
    const parsed = JSON.parse(atual || "[]") as unknown;
    if (Array.isArray(parsed)) {
      lista = parsed
        .filter((x): x is { chave: string; valor: string } =>
          Boolean(x && typeof x === "object" && typeof (x as { chave?: unknown }).chave === "string"),
        )
        .map((x) => ({ chave: x.chave, valor: String(x.valor ?? "") }));
    }
  } catch {
    lista = [];
  }
  const trimmed = valor.trim();
  const sem = lista.filter((r) => r.chave !== chaveRede);
  if (trimmed) sem.push({ chave: chaveRede, valor: trimmed });
  return JSON.stringify(sem);
}

export function ClienteProofPage({
  token,
  osId,
  ano,
  embedded = false,
  publicPortal = false,
  onBack,
  hideStatusHeader = false,
  fillHeight = false,
  leftPanel,
}: ClienteProofPageProps) {
  const qc = useQueryClient();
  const [nomeCliente, setNomeCliente] = useState("");
  const [ponto, setPonto] = useState("");
  const [observacao, setObservacao] = useState("");
  const [alteracoesAdicionais, setAlteracoesAdicionais] = useState("");
  const [fieldValues, setFieldValues] = useState<Record<string, string>>({});
  const [textosEditados, setTextosEditados] = useState<Record<string, string>>({});
  const [redesJson, setRedesJson] = useState<string | undefined>(undefined);
  const [redesEstilo, setRedesEstilo] = useState<string | undefined>(undefined);
  const [editMode, setEditMode] = useState(false);
  const [alteracoesRequestMode, setAlteracoesRequestMode] = useState(false);
  const [done, setDone] = useState<"approved" | "rejected" | null>(null);
  const [submissionSummary, setSubmissionSummary] = useState<ProofSubmissionSummary | null>(
    null,
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [modal, setModal] = useState<"approve" | "reject" | null>(null);
  const [exampleFileModalOpen, setExampleFileModalOpen] = useState(false);
  const [uploadedExampleFiles, setUploadedExampleFiles] = useState<string[]>([]);
  const [exampleUploadError, setExampleUploadError] = useState<string | null>(null);
  const [exampleUploadPending, setExampleUploadPending] = useState(false);
  const previewScrollRef = useRef<HTMLDivElement>(null);

  const proofQuery = useQuery({
    queryKey: ["portal", "aprovacao", token, osId, ano],
    queryFn: () => fetchProofPortalData(ano, osId, token),
    enabled: Boolean(token && osId && ano),
    retry: false,
  });

  const papelaria = proofQuery.data?.papelaria;
  const isPapelaria = Boolean(proofQuery.data?.isPapelaria && papelaria);
  const showMockup = isPapelaria && Boolean(proofQuery.data?.hasPdf);
  // Papelaria mantém o mockup 3D; os demais produtos folheiam as páginas.
  const showFlipbook = Boolean(proofQuery.data?.isProvaWeb) && !showMockup;
  const showRelevoSecoNotice =
    !showFlipbook &&
    isRelevoSecoCores(papelaria?.cores ?? proofQuery.data?.cores);
  const hasEditableFields =
    Boolean(isPapelaria && (papelaria?.campos_formulario?.length ?? 0) > 0);

  const { pending: nomeLookupPending, lockNome: nomeLocked } = useProofGalNomeLookup({
    enabled: Boolean(publicPortal && token && osId && ano && !done),
    ano,
    osId,
    token,
    pontoDigits: ponto,
    nomeCliente,
    onNomeChange: setNomeCliente,
  });

  const previewQuery = useQuery({
    queryKey: ["portal", "aprovacao", "preview-pages", token, osId, ano],
    queryFn: () => fetchProofPreviewPages(ano, osId, token),
    enabled: Boolean(token && osId && ano && showMockup && !editMode),
    staleTime: 120_000,
    retry: 1,
  });

  const livePreviewParsed = useMemo(() => {
    const raw = papelaria?.preview_config_json;
    if (!raw?.trim()) return null;
    return parsePreviewConfigJson(raw);
  }, [papelaria?.preview_config_json]);

  const temProvaPdf = Boolean(papelaria?.tem_prova_pdf && papelaria?.modelo_id);
  const hasLivePreview =
    Boolean(papelaria?.modelo_id) &&
    (temProvaPdf ||
      (livePreviewParsed?.ok === true && Object.keys(fieldValues).length > 0));

  const camposEditaveisPrevia = useMemo(
    () => new Set((papelaria?.campos_formulario ?? []).map((f) => f.key)),
    [papelaria?.campos_formulario],
  );

  const previaValues = useMemo(() => {
    const out: Record<string, string> = { ...fieldValues };
    const textos = textosParaDados(textosEditados);
    if (textos) out[TEXTOS_DADOS_KEY] = textos;
    if (redesJson?.trim()) out[REDES_DADOS_KEY] = redesJson;
    if (redesEstilo?.trim()) out[REDES_ESTILO_DADOS_KEY] = redesEstilo;
    return out;
  }, [fieldValues, textosEditados, redesJson, redesEstilo]);

  const fetchPreviaPortal = useMemo(
    () => previaPdfPortal(ano, osId, token),
    [ano, osId, token],
  );

  const handleEditarTextoPrevia = (regiao: ProvaPdfRegiao, texto: string) => {
    if (regiao.tipo === "rede" && regiao.rede_chave) {
      setRedesJson((prev) => atualizarRedesJson(prev, regiao.rede_chave!, texto));
      return;
    }
    const edicao = interpretarEdicao(regiao, texto, camposEditaveisPrevia);
    if (edicao.tipo !== "texto") {
      // Texto de campo do cliente: vai para o campo (a Papelaria marca como alterado pelo cliente).
      setTextosEditados((prev) => {
        const next = { ...prev };
        delete next[regiao.chave];
        return next;
      });
      const novos = edicao.tipo === "variavel" ? { [edicao.chave]: edicao.valor } : edicao.valores;
      if (Object.keys(novos).length) setFieldValues((prev) => ({ ...prev, ...novos }));
      return;
    }
    setTextosEditados((prev) => ({ ...prev, [regiao.chave]: edicao.texto }));
  };

  const handleRestaurarTextoPrevia = (regiao: ProvaPdfRegiao) => {
    if (regiao.tipo === "rede" && regiao.rede_chave) {
      setRedesJson((prev) => atualizarRedesJson(prev, regiao.rede_chave!, ""));
      return;
    }
    setTextosEditados((prev) => {
      const next = { ...prev };
      delete next[regiao.chave];
      return next;
    });
  };

  const pdfFit = useMemo(() => {
    const preview = previewQuery.data;
    if (!preview?.isPapelaria) {
      return "page-fit" as const;
    }
    const pageCount = preview.pages?.length ?? 0;
    const mockup = getPapelariaMockupConfig({
      produto: preview.produto ?? proofQuery.data?.produto,
      arquivoModelo: preview.arquivoModelo,
      frenteVerso: preview.frenteVerso,
      pageCount,
      mockupConfigJson: preview.mockupConfigJson,
    });
    return resolvePdfViewerFit(
      mockup.config.orientacao,
      mockup.config.larguraAbertaMm,
      mockup.config.alturaAbertaMm,
    );
  }, [previewQuery.data, proofQuery.data?.produto]);

  const pontoApiValue = publicPortal
    ? formatProofPontoForApi(ponto, true)
    : ponto.trim();

  const respondMutation = useMutation({
    mutationFn: (aprovado: boolean) => {
      const obsPayload = publicPortal
        ? buildObservacaoPayload(alteracoesAdicionais, uploadedExampleFiles, observacao)
        : observacao.trim() || undefined;

      let alteracoesPayload: Record<string, string> | undefined;
      if (!aprovado && isPapelaria && editMode) {
        if (publicPortal) {
          const changes = collectChangedFields(
            papelaria?.job_dados ?? {},
            fieldValues,
          );
          const textos = textosParaDados(textosEditados);
          const textosOrig = (papelaria?.previa_extras?.[TEXTOS_DADOS_KEY] ?? "").trim();
          if (textos) changes[TEXTOS_DADOS_KEY] = textos;
          // Texto livre que virou valor de campo: a prova não deve mais usá-lo.
          else if (textosOrig && textosOrig !== "{}") changes[TEXTOS_DADOS_KEY] = "{}";
          const redesOrig = papelaria?.previa_extras?.[REDES_DADOS_KEY] ?? "";
          if ((redesJson ?? "") !== redesOrig && redesJson !== undefined) {
            changes[REDES_DADOS_KEY] = redesJson;
          }
          if (Object.keys(changes).length > 0) {
            alteracoesPayload = changes;
          }
        } else {
          alteracoesPayload = { ...fieldValues };
          const textos = textosParaDados(textosEditados);
          if (textos) alteracoesPayload[TEXTOS_DADOS_KEY] = textos;
          if (redesJson?.trim()) alteracoesPayload[REDES_DADOS_KEY] = redesJson;
        }
      }

      return respondProof({
        token,
        os_id: osId,
        ano,
        aprovado,
        observacao: obsPayload,
        nome_cliente: nomeCliente.trim(),
        ponto: pontoApiValue,
        alteracoes_campos: alteracoesPayload,
      });
    },
    onSuccess: (_data, aprovado) => {
      const pontoDisplay = formatProofPontoDisplay(ponto, publicPortal);
      if (aprovado) {
        setSubmissionSummary({
          tipo: "approved",
          nome: nomeCliente.trim(),
          pontoDisplay,
        });
      } else {
        const camposAlterados =
          isPapelaria && papelaria
            ? describeChangedFields(
                papelaria.job_dados ?? {},
                fieldValues,
                papelaria.campos_formulario ?? [],
              )
            : [];
        setSubmissionSummary({
          tipo: "rejected",
          nome: nomeCliente.trim(),
          pontoDisplay,
          alteracoesAdicionais: alteracoesAdicionais.trim() || undefined,
          camposAlterados: camposAlterados.length > 0 ? camposAlterados : undefined,
          arquivosExemplo:
            uploadedExampleFiles.length > 0 ? [...uploadedExampleFiles] : undefined,
        });
      }
      setDone(aprovado ? "approved" : "rejected");
      setErrorMsg(null);
      setModal(null);
      setEditMode(false);
      setAlteracoesRequestMode(false);
      setExampleFileModalOpen(false);
      void qc.invalidateQueries({ queryKey: ["cliente", "dashboard"] });
    },
    onError: (err: Error) => {
      setErrorMsg(err.message);
      setModal(null);
    },
  });

  const exampleUploadMutation = useMutation({
    mutationFn: (file: File) =>
      uploadProofExampleFile({ token, os_id: osId, ano, file }),
    onSuccess: (data) => {
      setUploadedExampleFiles((prev) =>
        prev.includes(data.filename) ? prev : [...prev, data.filename],
      );
      setExampleUploadError(null);
    },
    onError: (err: Error) => {
      setExampleUploadError(err.message);
    },
    onSettled: () => {
      setExampleUploadPending(false);
    },
  });

  const handleRejectClick = () => {
    setErrorMsg(null);
    if (!nomeCliente.trim() || !ponto.replace(/\D/g, "")) {
      setErrorMsg("Preencha nome e ponto antes de solicitar alterações.");
      return;
    }
    if (isPapelaria && papelaria) {
      const seed: Record<string, string> = {};
      for (const [k, v] of Object.entries(papelaria.job_dados ?? {})) {
        seed[k] = v == null ? "" : String(v);
      }
      setFieldValues(seed);
      setTextosEditados(parseTextosExtras(papelaria.previa_extras?.[TEXTOS_DADOS_KEY]));
      setRedesJson(papelaria.previa_extras?.[REDES_DADOS_KEY]);
      setRedesEstilo(papelaria.previa_extras?.[REDES_ESTILO_DADOS_KEY]);
      setEditMode(true);
      if (publicPortal) setAlteracoesRequestMode(true);
      return;
    }
    if (publicPortal) {
      setAlteracoesRequestMode(true);
      return;
    }
    setModal("reject");
  };

  useEffect(() => {
    if (!editMode) return;
    previewScrollRef.current?.scrollTo({ top: 0, behavior: "auto" });
  }, [editMode]);

  const validateRejectSubmission = (): boolean => {
    if (isPapelaria && editMode) {
      const missing = (papelaria?.campos_formulario ?? []).filter(
        (f) => f.required && !String(fieldValues[f.key] ?? "").trim(),
      );
      if (missing.length > 0) {
        setErrorMsg(
          `Preencha os campos obrigatórios: ${missing.map((f) => f.label).join(", ")}.`,
        );
        return false;
      }
    }

    if (publicPortal) {
      const original = papelaria?.job_dados ?? {};
      const hasFieldChanges =
        isPapelaria &&
        Object.keys(
          collectChangedFields(original, fieldValues),
        ).length > 0;
      const hasTextos = Object.keys(textosEditados).length > 0;
      const redesOrig = papelaria?.previa_extras?.[REDES_DADOS_KEY] ?? "";
      const hasRedes = Boolean(redesJson !== undefined && (redesJson ?? "") !== redesOrig);
      const hasAdditional = Boolean(alteracoesAdicionais.trim());
      const hasFiles = uploadedExampleFiles.length > 0;
      if (!hasFieldChanges && !hasTextos && !hasRedes && !hasAdditional && !hasFiles) {
        setErrorMsg(
          "Descreva as alterações desejadas, altere os campos ou envie um arquivo de exemplo.",
        );
        return false;
      }
    }

    return true;
  };

  const handleConfirmReject = () => {
    if (!validateRejectSubmission()) return;
    setModal("reject");
  };

  const handleCancelAlteracoes = () => {
    if (respondMutation.isPending) return;
    setEditMode(false);
    setAlteracoesRequestMode(false);
    setErrorMsg(null);
  };

  const handleOpenExampleFile = () => {
    setExampleUploadError(null);
    setExampleFileModalOpen(true);
  };

  const handleExampleFiles = (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    setExampleUploadPending(true);
    setExampleUploadError(null);
    void exampleUploadMutation.mutate(list[0]!);
  };

  if (!osId || !ano || !token) {
    return (
      <p className="rounded-2xl border border-red-200 bg-red-50 px-4 py-6 text-sm text-red-800">
        Link inválido. Parâmetros os, ano e token são obrigatórios.
      </p>
    );
  }

  if (proofQuery.isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-neutral-500">
        <Loader2 className="size-8 animate-spin" aria-hidden />
        <p className="mt-3 text-sm">Carregando prova…</p>
      </div>
    );
  }

  if (proofQuery.isError) {
    const msg =
      proofQuery.error instanceof Error
        ? proofQuery.error.message
        : "Erro ao carregar prova.";
    const isExpired = msg.toLowerCase().includes("expir") || msg.includes("409");
    return (
      <div className="rounded-2xl border border-red-200 bg-red-50 px-4 py-6 text-center">
        <ClienteProofStatusBadge status={isExpired ? "unavailable" : "error"} />
        <p className="mt-3 text-sm text-red-800">{msg}</p>
        {embedded ? (
          <Link
            to="/cliente"
            className="mt-4 min-h-11 sagra-btn sagra-btn--secondary sagra-btn--md"
          >
            Voltar ao painel
          </Link>
        ) : null}
      </div>
    );
  }

  const data = proofQuery.data;
  const pdfUrl = proofPdfUrl(ano, osId, token);
  const osLabel = `${osId}/${ano}`;

  let uiStatus: ProofUiStatus = "pending";
  if (done === "approved") uiStatus = "approved";
  if (done === "rejected") uiStatus = "adjustment_requested";

  if (done) {
    const summary = submissionSummary;
    return (
      <div className="mx-auto w-full max-w-2xl rounded-2xl border border-sagra-border bg-white px-6 py-10 shadow-sm">
        <div className="text-center">
          {done === "approved" ? (
            <CheckCircle2 className="mx-auto size-14 text-primary-green" aria-hidden />
          ) : (
            <CheckCircle2 className="mx-auto size-14 text-secondary-blue" aria-hidden />
          )}
          <h2 className="mt-4 text-xl font-bold text-slate-900">
            {done === "approved" ? "Prova aprovada" : "Solicitações enviadas"}
          </h2>
          <p className="mt-2 text-sm text-neutral-600">
            OS {osLabel} — sua resposta foi registrada e a equipe técnica será notificada.
          </p>
          {publicPortal && done === "rejected" ? (
            <p className="mx-auto mt-6 max-w-lg rounded-lg border border-amber-300 bg-amber-50 px-4 py-3 text-left text-sm leading-relaxed text-amber-950">
              <span className="font-bold uppercase tracking-wide text-amber-900">Importante:</span>{" "}
              {PORTAL_ALTERACAO_CONFIRMACAO}
            </p>
          ) : null}
        </div>
        {publicPortal && summary ? (
          <dl className="mt-8 space-y-4 text-left text-sm">
            <div className="rounded-xl border border-sagra-border bg-slate-50 px-4 py-3">
              <dt className="font-semibold text-neutral-700">Registrado por</dt>
              <dd className="mt-1 text-neutral-900">
                {summary.nome} — ponto {summary.pontoDisplay}
              </dd>
            </div>
            {summary.tipo === "rejected" ? (
              <>
                {summary.camposAlterados && summary.camposAlterados.length > 0 ? (
                  <div className="rounded-xl border border-sagra-border px-4 py-3">
                    <dt className="font-semibold text-neutral-700">Campos alterados</dt>
                    <dd className="mt-2 space-y-2">
                      {summary.camposAlterados.map((campo) => (
                        <div key={campo.label} className="rounded-lg bg-slate-50 px-3 py-2">
                          <p className="font-medium text-secondary-blue">{campo.label}</p>
                          <p className="mt-1 text-neutral-600">
                            <span className="text-neutral-500">De:</span> {campo.antes}
                          </p>
                          <p className="text-neutral-800">
                            <span className="text-neutral-500">Para:</span> {campo.depois}
                          </p>
                        </div>
                      ))}
                    </dd>
                  </div>
                ) : null}
                {summary.alteracoesAdicionais ? (
                  <div className="rounded-xl border border-sagra-border px-4 py-3">
                    <dt className="font-semibold text-neutral-700">Solicitações adicionais</dt>
                    <dd className="mt-2 whitespace-pre-wrap text-neutral-800">
                      {summary.alteracoesAdicionais}
                    </dd>
                  </div>
                ) : null}
                {summary.arquivosExemplo && summary.arquivosExemplo.length > 0 ? (
                  <div className="rounded-xl border border-sagra-border px-4 py-3">
                    <dt className="font-semibold text-neutral-700">Arquivos de exemplo enviados</dt>
                    <dd className="mt-2 list-inside list-disc text-neutral-800">
                      {summary.arquivosExemplo.map((name) => (
                        <li key={name}>{name}</li>
                      ))}
                    </dd>
                  </div>
                ) : null}
              </>
            ) : null}
          </dl>
        ) : null}
        {embedded ? (
          <div className="mt-6 flex justify-center gap-3">
            {onBack ? (
              <button
                type="button"
                onClick={onBack}
                className="min-h-11 sagra-btn sagra-btn--secondary sagra-btn--md"
              >
                Voltar ao painel
              </button>
            ) : (
              <Link
                to="/cliente"
                className="min-h-11 sagra-btn sagra-btn--secondary sagra-btn--md"
              >
                Voltar ao painel
              </Link>
            )}
          </div>
        ) : null}
      </div>
    );
  }

  const proofInfoHeader = !hideStatusHeader ? (
    <div className="rounded-2xl border border-sagra-border bg-white p-4 shadow-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-xs font-semibold uppercase text-neutral-500">Prova digital</p>
          <p className="text-sm font-bold text-secondary-blue">
            OS {osLabel} — Versão {data?.versao}
          </p>
          <p className="mt-1 text-sm font-medium text-neutral-800">{data?.titulo || "—"}</p>
          <p className="mt-1 text-xs text-neutral-500">
            {[data?.produto, data?.gabinete || data?.solicitante].filter(Boolean).join(" · ")}
          </p>
        </div>
        <ClienteProofStatusBadge status={uiStatus} />
      </div>
    </div>
  ) : null;

  const resolvePreviewBase = (faceId: string) =>
    proofPreviewBaseUrl(ano, osId, token, faceId, data?.versao);

  return (
    <div
      data-tour={publicPortal ? "portal-proof-page" : undefined}
      data-tour-alteracoes={alteracoesRequestMode ? "true" : "false"}
      data-tour-editable-fields={hasEditableFields ? "true" : "false"}
      data-tour-approve-modal={modal === "approve" ? "true" : "false"}
      className={cn(
        fillHeight && "flex min-h-0 w-full flex-1 flex-col",
        // Edição PDF: mesma tela cheia do modo visualização — a prévia precisa
        // de altura definida para caber no máximo sem ficar minúscula.
        fillHeight && (!editMode || (editMode && isPapelaria)) && "h-full min-h-0 overflow-hidden",
        fillHeight && editMode && !isPapelaria && "min-h-0 overflow-y-auto",
      )}
    >
      <div
        className={cn(
          "flex flex-1 flex-col gap-4 lg:flex-row lg:gap-0",
          fillHeight &&
            (!editMode || (editMode && isPapelaria)) &&
            "min-h-0 overflow-hidden lg:items-stretch",
          fillHeight && editMode && !isPapelaria && "min-h-0 lg:items-start",
          fillHeight && "border-t border-sagra-border/80",
        )}
      >
        <div
          className={cn(
            "flex shrink-0 flex-col gap-4",
            fillHeight
              ? editMode && isPapelaria
                ? publicPortal
                  ? "w-full border-b border-sagra-border/80 p-4 lg:h-full lg:w-[23.4rem] lg:max-w-none lg:overflow-y-auto lg:border-b-0 lg:border-r lg:p-5"
                  : "w-full border-b border-sagra-border/80 p-4 lg:h-full lg:w-72 lg:max-w-xs lg:overflow-y-auto lg:border-b-0 lg:border-r lg:p-5"
                : publicPortal
                  ? "w-full border-b border-sagra-border/80 p-4 lg:w-[min(100%,28.6rem)] lg:max-w-none lg:border-b-0 lg:border-r lg:p-5"
                  : "w-full border-b border-sagra-border/80 p-4 lg:w-[min(100%,22rem)] lg:max-w-md lg:border-b-0 lg:border-r lg:p-5"
              : publicPortal
                ? "w-full lg:w-[min(100%,28.6rem)] lg:max-w-none"
                : "w-full lg:w-[min(100%,22rem)] lg:max-w-md",
            editMode && isPapelaria && "lg:self-stretch",
            !editMode && "overflow-y-auto",
          )}
        >
          {leftPanel}
          {proofInfoHeader}
          {hideStatusHeader && !leftPanel ? (
            <div className="flex justify-start">
              <ClienteProofStatusBadge status={uiStatus} />
            </div>
          ) : null}

          {editMode && isPapelaria ? (
            <section className="rounded-2xl border border-sagra-border bg-white p-4 shadow-sm sm:p-5">
              {!publicPortal ? (
                <button
                  type="button"
                  className="mb-3 inline-flex items-center gap-1 text-xs font-medium text-secondary-blue hover:underline"
                  onClick={() => {
                    setEditMode(false);
                    setAlteracoesRequestMode(false);
                  }}
                >
                  <ArrowLeft className="size-3.5" aria-hidden />
                  Voltar à prova
                </button>
              ) : null}
              <h2 className="text-base font-bold text-secondary-blue">
                Solicitação de alterações{publicPortal ? ":" : ""}
              </h2>
              {publicPortal ? (
                <>
                  <p className="mt-3 text-sm text-neutral-900">
                    Ponto: {formatProofPontoDisplay(ponto, true)}
                  </p>
                  <p className="text-sm text-neutral-900">
                    Nome: {primeirosDoisNomes(nomeCliente)}
                  </p>
                  <p className="mt-4 text-sm leading-relaxed text-neutral-700">
                    Você pode alterar os textos da prova clicando diretamente sobre eles na prévia
                    e editando os valores.
                  </p>
                  <p className="mt-3 text-sm leading-relaxed text-neutral-700">
                    Caso as alterações desejadas não possam ser feitas na prévia, descreva-as no
                    campo abaixo:
                  </p>
                </>
              ) : (
                <p className="mt-1 text-sm text-neutral-600">
                  Identifique-se e envie quando terminar de ajustar os dados na prévia.
                </p>
              )}
              {publicPortal ? null : (
              <div className="mt-4 space-y-3">
                <label className="flex flex-col gap-1 text-sm">
                  <span className="font-medium text-neutral-700">
                    Número de ponto <span className="text-red-600">*</span>
                  </span>
                  <ClienteProofPontoInput
                    value={ponto}
                    onChange={(value) => {
                      setPonto(value);
                      setNomeCliente("");
                    }}
                    withPrefix={publicPortal}
                    disabled={respondMutation.isPending}
                  />
                </label>
                <label className="flex flex-col gap-1 text-sm">
                  <span className="font-medium text-neutral-700">
                    Nome <span className="text-red-600">*</span>
                    {nomeLookupPending ? (
                      <span className="ml-2 font-normal text-neutral-500">Buscando…</span>
                    ) : null}
                  </span>
                  <input
                    className="min-h-11 rounded-xl border border-sagra-border px-3 py-2 text-sm disabled:bg-neutral-50 disabled:text-neutral-500"
                    value={nomeCliente}
                    onChange={(e) => setNomeCliente(e.target.value)}
                    disabled={respondMutation.isPending || nomeLocked}
                    aria-busy={nomeLookupPending || undefined}
                  />
                </label>
                {!publicPortal ? (
                  <label className="flex flex-col gap-1 text-sm">
                    <span className="font-medium text-neutral-700">
                      Observações adicionais
                    </span>
                    <textarea
                      className="min-h-20 rounded-xl border border-sagra-border px-3 py-2 text-sm"
                      value={observacao}
                      onChange={(e) => setObservacao(e.target.value)}
                      placeholder="Descreva outros ajustes desejados, se necessário."
                      disabled={respondMutation.isPending}
                    />
                  </label>
                ) : null}
              </div>
              )}
              {publicPortal ? (
                <ClienteProofAlteracoesDescriptionForm
                  value={alteracoesAdicionais}
                  loading={respondMutation.isPending}
                  errorMsg={errorMsg}
                  uploadedFiles={uploadedExampleFiles}
                  onChange={setAlteracoesAdicionais}
                  onSubmit={handleConfirmReject}
                  onCancel={handleCancelAlteracoes}
                  onExampleFile={handleOpenExampleFile}
                  hideFieldLabel
                  fileLead="Você pode também enviar um arquivo modelo clicando aqui:"
                />
              ) : (
                <>
                  {errorMsg ? (
                    <p className="mt-3 text-sm text-red-700" role="alert">
                      {errorMsg}
                    </p>
                  ) : null}
                  <button
                    type="button"
                    disabled={respondMutation.isPending}
                    className="mt-4 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2 text-sm font-semibold text-amber-900 hover:bg-amber-100 disabled:opacity-60"
                    onClick={handleConfirmReject}
                  >
                    Enviar solicitação de alterações
                  </button>
                </>
              )}
            </section>
          ) : alteracoesRequestMode && publicPortal && !isPapelaria ? (
            <section className="rounded-2xl border border-sagra-border bg-white p-4 shadow-sm sm:p-5">
              <h2 className="text-base font-bold text-secondary-blue">
                Solicitação de alterações:
              </h2>
              <p className="mt-3 text-sm text-neutral-900">
                Ponto: {formatProofPontoDisplay(ponto, true)}
              </p>
              <p className="text-sm text-neutral-900">Nome: {primeirosDoisNomes(nomeCliente)}</p>
              <p className="mt-4 text-sm leading-relaxed text-neutral-700">
                Você pode alterar os textos da prova clicando diretamente sobre eles na prévia e
                editando os valores.
              </p>
              <p className="mt-3 text-sm leading-relaxed text-neutral-700">
                Caso as alterações desejadas não possam ser feitas na prévia, descreva-as no campo
                abaixo:
              </p>
              <ClienteProofAlteracoesDescriptionForm
                hideFieldLabel
                fileLead="Você pode também enviar um arquivo modelo clicando aqui:"
                value={alteracoesAdicionais}
                loading={respondMutation.isPending}
                errorMsg={errorMsg}
                uploadedFiles={uploadedExampleFiles}
                onChange={setAlteracoesAdicionais}
                onSubmit={handleConfirmReject}
                onCancel={handleCancelAlteracoes}
                onExampleFile={handleOpenExampleFile}
              />
            </section>
          ) : !alteracoesRequestMode ? (
            <ClienteProofActions
              nomeCliente={nomeCliente}
              ponto={ponto}
              observacao={observacao}
              onNomeChange={setNomeCliente}
              onPontoChange={(value) => {
                setPonto(value);
                setNomeCliente("");
              }}
              onObservacaoChange={setObservacao}
              onApproveClick={() => setModal("approve")}
              onRejectClick={handleRejectClick}
              isPending={respondMutation.isPending}
              errorMsg={errorMsg}
              requireObsForReject={!isPapelaria}
              publicPortal={publicPortal}
              nomeLookupPending={nomeLookupPending}
              nomeLocked={nomeLocked}
            />
          ) : null}
        </div>

        <div
          className={cn(
            "flex min-w-0 flex-1 flex-col bg-white",
            editMode && isPapelaria
              ? "min-h-0 overflow-hidden"
              : fillHeight && !editMode
                ? "min-h-0 overflow-hidden"
                : "min-h-0",
          )}
        >
          {editMode && isPapelaria ? (
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-4 lg:p-5">
              <article
                className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-sagra-border bg-white shadow-sm"
                data-tour="proof-editable-fields"
              >
                <div
                  ref={previewScrollRef}
                  className={cn(
                    "min-h-0 flex-1",
                    temProvaPdf ? "flex flex-col overflow-hidden p-2 sm:p-3" : "overflow-y-auto p-4",
                  )}
                >
                  {hasLivePreview ? (
                    <ClienteProofPapelariaEditPanel
                      previewConfig={livePreviewParsed?.ok ? livePreviewParsed.config : null}
                      camposFormulario={papelaria!.campos_formulario ?? []}
                      fieldValues={fieldValues}
                      previaValues={previaValues}
                      modeloId={papelaria!.modelo_id}
                      disabled={respondMutation.isPending}
                      resolvePreviewBaseUrl={resolvePreviewBase}
                      onFieldChange={(key, value) =>
                        setFieldValues((prev) => ({ ...prev, [key]: value }))
                      }
                      temProvaPdf={temProvaPdf}
                      composicao={papelaria!.composicao ?? null}
                      fetchPrevia={fetchPreviaPortal}
                      onEditarTextoPrevia={handleEditarTextoPrevia}
                      onRestaurarTextoPrevia={handleRestaurarTextoPrevia}
                    />
                  ) : (
                    <p className="py-8 text-center text-sm text-neutral-500">
                      Prévia indisponível para este modelo. Ajuste os campos e envie a
                      solicitação — a equipe gerará uma nova prova.
                    </p>
                  )}
                </div>
                {!publicPortal ? (
                  <div className="border-t border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
                    {temProvaPdf ? PREVIEW_DISCLAIMER_PDF : PREVIEW_DISCLAIMER_EDIT}
                  </div>
                ) : null}
              </article>
            </div>
          ) : showFlipbook ? (
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden p-3">
              <ClienteProofFlipbookPanel
                ano={ano}
                osId={osId}
                token={token}
                fillHeight={fillHeight}
              />
            </div>
          ) : showMockup ? (
            <div className="grid min-h-0 flex-1 grid-cols-1 items-stretch gap-3 overflow-hidden p-3 xl:grid-cols-2 xl:grid-rows-1">
              <ClienteProofViewer
                pdfUrl={pdfUrl}
                osLabel={osLabel}
                hasPdf={Boolean(data?.hasPdf)}
                arquivoNome={data?.arquivoNome}
                fillHeight={fillHeight}
                pdfFit={pdfFit}
              />
              <ClienteProofMockupPanel
                previewData={previewQuery.data}
                isLoading={previewQuery.isLoading}
                isError={previewQuery.isError}
                produtoFallback={data?.produto}
                versao={data?.versao}
                showRelevoSecoNotice={showRelevoSecoNotice}
                fillHeight={fillHeight}
              />
            </div>
          ) : (
            <ClienteProofViewer
              pdfUrl={pdfUrl}
              osLabel={osLabel}
              hasPdf={Boolean(data?.hasPdf)}
              arquivoNome={data?.arquivoNome}
              fillHeight={fillHeight}
            />
          )}
        </div>
      </div>

      <ClienteProofDecisionModal
        open={modal === "approve"}
        title="Confirmar aprovação"
        description="Confirma a aprovação desta prova? Após aprovada, a produção poderá seguir para a próxima etapa."
        confirmLabel="Sim, aprovar prova"
        variant="approve"
        loading={respondMutation.isPending}
        onConfirm={() => respondMutation.mutate(true)}
        onCancel={() => setModal(null)}
      />

      <ClienteProofDecisionModal
        open={modal === "reject"}
        title="Confirmar solicitação de alterações"
        description={
          publicPortal ? (
            <p className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2.5 leading-relaxed text-amber-950">
              <span className="font-bold uppercase tracking-wide text-amber-900">Importante:</span>{" "}
              {PORTAL_ALTERACAO_CONFIRMACAO}
            </p>
          ) : isPapelaria && editMode ? (
            "Confirma o envio das alterações informadas? Você receberá uma nova prova para aprovação."
          ) : (
            "Confirma a solicitação de alterações? A equipe responsável será notificada para revisar a prova."
          )
        }
        confirmLabel="Sim, solicitar alterações"
        variant="reject"
        loading={respondMutation.isPending}
        onConfirm={() => respondMutation.mutate(false)}
        onCancel={() => setModal(null)}
      />

      {publicPortal ? (
        <ClienteProofExampleFileModal
          open={exampleFileModalOpen}
          loading={exampleUploadPending}
          errorMsg={exampleUploadError}
          uploadedFiles={uploadedExampleFiles}
          onUpload={handleExampleFiles}
          onClose={() => {
            if (!exampleUploadPending) setExampleFileModalOpen(false);
          }}
        />
      ) : null}
    </div>
  );
}
