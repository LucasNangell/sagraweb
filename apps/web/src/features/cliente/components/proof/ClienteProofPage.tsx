import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2 } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";

import { cn } from "@sagra/ui";

import {
  fetchProofPortalData,
  fetchProofPreviewPages,
  proofPdfUrl,
  respondProof,
  uploadProofExampleFile,
} from "@/api/proof-portal";
import { getPapelariaMockupConfig } from "@/features/papelaria/mockup";
import { ClienteProofActions } from "./ClienteProofActions";
import { ClienteProofDecisionModal } from "./ClienteProofDecisionModal";
import { ClienteProofFlipbookPanel } from "./ClienteProofFlipbookPanel";
import { ClienteProofMockupPanel } from "./ClienteProofMockupPanel";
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
  arquivosExemplo?: string[];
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
    enabled: Boolean(token && osId && ano && showMockup),
    staleTime: 120_000,
    retry: 1,
  });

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

      return respondProof({
        token,
        os_id: osId,
        ano,
        aprovado,
        observacao: obsPayload,
        nome_cliente: nomeCliente.trim(),
        ponto: pontoApiValue,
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
        setSubmissionSummary({
          tipo: "rejected",
          nome: nomeCliente.trim(),
          pontoDisplay,
          alteracoesAdicionais: alteracoesAdicionais.trim() || undefined,
          arquivosExemplo:
            uploadedExampleFiles.length > 0 ? [...uploadedExampleFiles] : undefined,
        });
      }
      setDone(aprovado ? "approved" : "rejected");
      setErrorMsg(null);
      setModal(null);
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
    if (publicPortal) {
      setAlteracoesRequestMode(true);
      return;
    }
    setModal("reject");
  };

  const validateRejectSubmission = (): boolean => {
    if (publicPortal && !alteracoesAdicionais.trim() && uploadedExampleFiles.length === 0) {
      setErrorMsg("Descreva as alterações desejadas ou envie um arquivo de exemplo.");
      return false;
    }
    return true;
  };

  const handleConfirmReject = () => {
    if (!validateRejectSubmission()) return;
    setModal("reject");
  };

  const handleCancelAlteracoes = () => {
    if (respondMutation.isPending) return;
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

  return (
    <div
      data-tour={publicPortal ? "portal-proof-page" : undefined}
      data-tour-alteracoes={alteracoesRequestMode ? "true" : "false"}
      data-tour-approve-modal={modal === "approve" ? "true" : "false"}
      className={cn(
        fillHeight && "flex min-h-0 w-full flex-1 flex-col",
        fillHeight && "h-full min-h-0 overflow-hidden",
      )}
    >
      <div
        className={cn(
          "flex flex-1 flex-col gap-4 lg:flex-row lg:gap-0",
          fillHeight && "min-h-0 overflow-hidden lg:items-stretch",
          fillHeight && "border-t border-sagra-border/80",
        )}
      >
        <div
          className={cn(
            "flex shrink-0 flex-col gap-4",
            fillHeight
              ? publicPortal
                ? "w-full border-b border-sagra-border/80 p-4 lg:w-[min(100%,28.6rem)] lg:max-w-none lg:border-b-0 lg:border-r lg:p-5"
                : "w-full border-b border-sagra-border/80 p-4 lg:w-[min(100%,22rem)] lg:max-w-md lg:border-b-0 lg:border-r lg:p-5"
              : publicPortal
                ? "w-full lg:w-[min(100%,28.6rem)] lg:max-w-none"
                : "w-full lg:w-[min(100%,22rem)] lg:max-w-md",
            "overflow-y-auto",
          )}
        >
          {leftPanel}
          {proofInfoHeader}
          {hideStatusHeader && !leftPanel ? (
            <div className="flex justify-start">
              <ClienteProofStatusBadge status={uiStatus} />
            </div>
          ) : null}

          {alteracoesRequestMode && publicPortal ? (
            <section className="rounded-2xl border border-sagra-border bg-white p-4 shadow-sm sm:p-5">
              <h2 className="text-base font-bold text-secondary-blue">
                Solicitação de alterações:
              </h2>
              <p className="mt-3 text-sm text-neutral-900">
                Ponto: {formatProofPontoDisplay(ponto, true)}
              </p>
              <p className="text-sm text-neutral-900">Nome: {primeirosDoisNomes(nomeCliente)}</p>
              <p className="mt-4 text-sm leading-relaxed text-neutral-700">
                Descreva abaixo as alterações desejadas. A equipe da gráfica fará os ajustes e
                enviará uma nova prova para aprovação.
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
              publicPortal={publicPortal}
              nomeLookupPending={nomeLookupPending}
              nomeLocked={nomeLocked}
              obsCliente={papelaria?.obs_cliente}
            />
          ) : null}
        </div>

        <div
          className={cn(
            "flex min-w-0 flex-1 flex-col bg-white",
            fillHeight ? "min-h-0 overflow-hidden" : "min-h-0",
          )}
        >
          {showFlipbook ? (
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
