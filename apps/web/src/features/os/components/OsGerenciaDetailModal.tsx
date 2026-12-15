import { useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import {
  Copy,
  FilePlus,
  FileText,
  FolderOpen,
  FolderInput,
  Link2,
  Loader2,
  Pencil,
  Printer,
  Save,
  Trash2,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./osGerenciaMachineHighlight.css";

import { fetchOsVinculos, type SaveOsResponse } from "@/api/os";
import { useOsPathMutation } from "@/api/hooks/useOsPath";
import { queryKeys } from "@/api/query-keys";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { useAuthStore } from "@/features/auth/authStore";
import { useDevFeature } from "@/features/configuracoes/hooks/useDevFeature";
import {
  GERENCIA_MODAL_SECTIONS,
  renderGerenciaSection,
  type GerenciaSectionId,
} from "@/features/gerencia/components/GerenciaFormSections";
import { NovaOsArquivosModal } from "@/features/gerencia/components/NovaOsArquivosModal";
import { NovaOsSetorModal } from "@/features/gerencia/components/NovaOsSetorModal";
import { useGerenciaOsEditor } from "@/features/gerencia/hooks/useGerenciaOsEditor";
import { OrcamentoEditorProvider } from "@/features/orcamento/hooks/useOrcamentoEditor";
import { useOsEditLock } from "@/features/os/hooks/useOsEditLock";
import { homeTestIds } from "@/lib/testId";

import {
  confirmNovaOsType,
  gerenciaModalTitle,
  gerenciaSearchForModal,
  isGerenciaModalExistingOnly,
  type OsGerenciaModalMode,
} from "../contextMenuActions";
import { OsExcluirModal } from "./OsExcluirModal";
import { OsPrintModeModal } from "./OsPrintModeModal";
import { OsPrintFichaModal } from "./OsPrintFichaModal";
import { openNetworkFolder } from "../osFolderActions";
import {
  abrirImpresso,
  impressoInfo,
  type ImpressoTipo,
} from "../utils/impressoReportUrl";
import type {
  ProvaFichaCorOptions,
  RequisicaoPrintMode,
} from "../utils/requisicaoReportUrl";
import { OsGerenciaAuditHistoryPanel } from "./OsGerenciaAuditHistoryPanel";
import { OsSequenciaProducaoTab } from "./OsSequenciaProducaoTab";
import { OsVinculosEditor } from "./OsVinculosEditor";
import { ProducaoGanttPanel } from "./ProducaoGanttPanel";
import type { OsSearchRow } from "../types";
import { toast } from "@/components/ui/toastStore";

export type GerenciaModalNavId =
  | GerenciaSectionId
  | "sequencia-producao"
  | "fluxo-producao"
  | "historico"
  | "vinculos";

export function buildGerenciaModalNavSections(options: {
  showHistorico: boolean;
  showVinculos: boolean;
  showSequenciaProducao?: boolean;
  showFluxoProducao?: boolean;
}): { id: GerenciaModalNavId; label: string }[] {
  return [
    ...GERENCIA_MODAL_SECTIONS,
    ...(options.showSequenciaProducao
      ? [{ id: "sequencia-producao" as const, label: "Sequência de produção" }]
      : []),
    ...(options.showFluxoProducao
      ? [{ id: "fluxo-producao" as const, label: "Fluxo de Produção" }]
      : []),
    ...(options.showVinculos
      ? [{ id: "vinculos" as const, label: "Vínculos da OS" }]
      : []),
    ...(options.showHistorico
      ? [{ id: "historico" as const, label: "Histórico" }]
      : []),
  ];
}

type ModalSectionId = GerenciaModalNavId;

interface OsGerenciaDetailModalProps {
  row: (Pick<OsSearchRow, "ano" | "nr_os"> & Partial<OsSearchRow>) | null;
  open: boolean;
  onClose: () => void;
  onNovaOsCriada?: (row: OsSearchRow) => void;
  initialSection?: GerenciaSectionId;
  highlightMaquinas?: boolean;
  startEditing?: boolean;
  /** Só consulta: sem o menu lateral de ações (Nova OS, Editar, Imprimir…). */
  hideActions?: boolean;
}

const EXISTING_MODE: OsGerenciaModalMode = { kind: "existing" };

export function OsGerenciaDetailModal({
  row,
  open,
  onClose,
  onNovaOsCriada,
  initialSection = "solicitante",
  highlightMaquinas = false,
  startEditing = false,
  hideActions = false,
}: OsGerenciaDetailModalProps) {
  const { can } = useAccessControl();
  const userSetor = useAuthStore((s) => s.user?.setor);
  const canEdit = can("ctx_editar_os");
  const canNovaOs = can("ctx_nova_os");
  const canDuplicarOs = can("ctx_duplicar_os");
  const canVincularOs = can("ctx_vincular_os");
  const canPrint = can("ctx_imprimir_ficha");
  const canHistorico = can("ctx_detalhes_os");
  const qc = useQueryClient();
  const pathMutation = useOsPathMutation();

  const [editing, setEditing] = useState(false);
  const [mode, setMode] = useState<OsGerenciaModalMode>(EXISTING_MODE);
  const [section, setSection] = useState<ModalSectionId>(initialSection);
  const autoEditStarted = useRef(false);
  const sectionRef = useRef<HTMLDivElement>(null);
  const [arquivosModal, setArquivosModal] = useState<{
    ano: number;
    osId: number;
    origemId?: number;
    origemAno?: number;
  } | null>(null);
  const [setorModalOpen, setSetorModalOpen] = useState(false);
  const [excluirOpen, setExcluirOpen] = useState(false);
  const [provaPickerOpen, setProvaPickerOpen] = useState(false);
  const [printRequest, setPrintRequest] = useState<{
    mode: RequisicaoPrintMode;
    provaCor?: ProvaFichaCorOptions;
  } | null>(null);

  const composing = mode.kind !== "existing";
  const formEditable = composing || editing;
  const showHistoricoTab = canHistorico && !composing;
  const sequenciaProducaoEnabled = useDevFeature("sequencia_producao");
  const showSequenciaProducaoTab = sequenciaProducaoEnabled && !composing;
  const fluxoProducaoEnabled = useDevFeature("fluxo_producao");
  const showFluxoProducaoTab = fluxoProducaoEnabled && !composing;
  const vinculosQuery = useQuery({
    queryKey:
      open && row != null && !composing
        ? queryKeys.os.vinculos(row.ano, row.nr_os)
        : ["os", "vinculos", "gerencia-idle"],
    queryFn: () => fetchOsVinculos(row!.ano, row!.nr_os),
    enabled: open && row != null && !composing,
  });
  const showVinculosTab = !composing && (vinculosQuery.data?.length ?? 0) > 0;
  const lock = useOsEditLock({
    ano: row?.ano ?? null,
    id: row?.nr_os ?? null,
    origem: "os_edit",
  });

  const search = useMemo(() => gerenciaSearchForModal(row, mode), [row, mode]);

  const {
    form,
    update,
    techSpec,
    handleTechSpecChange,
    loading,
    saving,
    save,
    validateForSave,
    dirty,
    resetToSnapshot,
    rebaseline,
    deputyPhoto,
    photoUploading,
    fetchDeputadoIfNeeded,
    uploadSolicitantePhoto,
    loadError,
    ponto,
    aux,
    midiaTiposDisponiveis,
    midiaCarregada,
    especificacaoAviso,
    dismissEspecificacaoAviso,
  } = useGerenciaOsEditor({
    search,
    enabled: open && row != null,
    readOnly: !formEditable,
    existingOnly: isGerenciaModalExistingOnly(mode),
  });

  useEffect(() => {
    if (!open) {
      autoEditStarted.current = false;
      void lock.release();
      setEditing(false);
      setMode(EXISTING_MODE);
      setSection("solicitante");
      setArquivosModal(null);
      setSetorModalOpen(false);
      setProvaPickerOpen(false);
      setPrintRequest(null);
    }
  }, [open, lock.release]);

  useEffect(() => {
    if (!open) return;
    void lock.release();
    autoEditStarted.current = false;
    setEditing(false);
    setMode(EXISTING_MODE);
    setSection(initialSection);
    setSetorModalOpen(false);
  }, [open, row?.ano, row?.nr_os, lock.release, initialSection]);

  useEffect(() => {
    if (!open || !row || !startEditing || !canEdit || loading || loadError || autoEditStarted.current) return;
    autoEditStarted.current = true;
    let cancelled = false;
    void lock.acquire().then((ok) => {
      if (cancelled || !ok) return;
      rebaseline();
      setEditing(true);
    });
    return () => { cancelled = true; autoEditStarted.current = false; };
  }, [open, row?.ano, row?.nr_os, startEditing, canEdit, loading, loadError, lock.acquire, rebaseline]);

  useEffect(() => {
    if (!open || !highlightMaquinas || loading || !editing || section !== "tecnicos") return;
    const field = sectionRef.current?.querySelector<HTMLButtonElement>("[data-os-machine-field] button");
    field?.scrollIntoView?.({ block: "center", inline: "nearest" });
    field?.focus({ preventScroll: true });
  }, [open, highlightMaquinas, loading, editing, section]);

  useEffect(() => {
    if (section === "historico" && !showHistoricoTab) {
      setSection("solicitante");
    }
    if (section === "vinculos" && !showVinculosTab) {
      setSection("solicitante");
    }
    if (section === "sequencia-producao" && !showSequenciaProducaoTab) {
      setSection("solicitante");
    }
    if (section === "fluxo-producao" && !showFluxoProducaoTab) {
      setSection("solicitante");
    }
  }, [
    section,
    showHistoricoTab,
    showSequenciaProducaoTab,
    showFluxoProducaoTab,
    showVinculosTab,
  ]);

  const requestClose = useCallback(() => {
    if (arquivosModal) return;
    if (formEditable && dirty) {
      if (
        !window.confirm(
          "Há alterações não salvas. Deseja descartá-las e fechar?",
        )
      ) {
        return;
      }
      resetToSnapshot();
    }
    setEditing(false);
    setMode(EXISTING_MODE);
    void lock.release();
    onClose();
  }, [
    arquivosModal,
    dirty,
    formEditable,
    onClose,
    resetToSnapshot,
    lock.release,
  ]);

  const finishCompose = useCallback(() => {
    setEditing(false);
    setMode(EXISTING_MODE);
    setArquivosModal(null);
    onClose();
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (provaPickerOpen) {
          setProvaPickerOpen(false);
          return;
        }
        if (printRequest) {
          setPrintRequest(null);
          return;
        }
        if (excluirOpen) return;
        e.preventDefault();
        requestClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, requestClose, provaPickerOpen, printRequest, excluirOpen]);

  const handleStartEdit = async () => {
    if (!canEdit) return;
    const ok = await lock.acquire();
    if (!ok) return;
    rebaseline();
    setEditing(true);
  };

  const handleCancelEdit = () => {
    if (dirty) {
      if (!window.confirm("Descartar alterações?")) return;
    }
    void lock.release();
    if (composing) {
      setMode(EXISTING_MODE);
      setSection("solicitante");
      setEditing(false);
      return;
    }
    resetToSnapshot();
    setEditing(false);
  };

  const handleStartNovaOs = () => {
    if (!canNovaOs) return;
    const type = confirmNovaOsType();
    setSection("solicitante");
    setEditing(false);
    setMode({ kind: "new", type });
  };

  const handleStartDuplicarOs = () => {
    if (!canDuplicarOs) return;
    setSection("solicitante");
    setEditing(false);
    setMode({ kind: "duplicate" });
  };

  const applySaveResult = (result: SaveOsResponse) => {
    if (result.status !== "ok") {
      toast.error(result.message || "Erro ao salvar OS.");
      return;
    }

    void qc.invalidateQueries({ queryKey: queryKeys.os.searchPrefix });
    if (row) {
      void qc.invalidateQueries({
        queryKey: queryKeys.os.details(row.ano, row.nr_os),
      });
      void qc.invalidateQueries({
        queryKey: queryKeys.os.auditLog(row.ano, row.nr_os),
      });
    }

    if (composing) {
      const persistAno =
        result.ano ?? (search.ano ? parseInt(search.ano, 10) : null);
      const persistId =
        result.id ?? (search.id ? parseInt(search.id, 10) : null);
      const osNum = persistId ?? 0;
      const showArquivosModal = osNum > 0 && osNum < 5000 && persistAno != null;
      if (showArquivosModal) {
        setArquivosModal({
          ano: persistAno,
          osId: osNum,
          origemId: mode.kind === "duplicate" && row ? row.nr_os : undefined,
          origemAno: mode.kind === "duplicate" && row ? row.ano : undefined,
        });
        return;
      }
      toast.success(
        result.message ||
          `OS salva com sucesso! (OS: ${result.id}/${result.ano})`,
      );
      finishCompose();
      return;
    }

    setEditing(false);
    toast.success(
      result.message ||
        `OS salva com sucesso! (OS: ${result.id}/${result.ano})`,
    );
    void lock.release();
  };

  const handleSave = async () => {
    if (composing) {
      if (!validateForSave()) return;
      setSetorModalOpen(true);
      return;
    }
    const result = await save();
    if (!result) return;
    applySaveResult(result);
  };

  const handleConfirmSetor = async (setor: string) => {
    const result = await save(setor);
    if (!result) return;
    setSetorModalOpen(false);
    applySaveResult(result);
  };

  if (!open || !row) {
    return null;
  }

  const sectionProps = {
    form,
    update,
    readOnly: !formEditable,
    layout: "modal" as const,
    osPersistida: !composing,
    categorias: aux.categorias,
    produtos: aux.produtos,
    maquinas: aux.maquinas,
    papeis: aux.papeis,
    cores: aux.cores,
    formatos: aux.formatos,
    formasEntrega: aux.formasEntrega,
    responsaveisGrafica: aux.responsaveisGrafica,
    acabamentos: aux.acabamentos,
    techSpec,
    onTechSpecChange: handleTechSpecChange,
    deputyPhoto,
    onSolicitanteBlur: () => void fetchDeputadoIfNeeded(),
    onChangePhoto: (file: File) => void uploadSolicitantePhoto(file),
    photoUploading,
    midiaTiposDisponiveis,
    midiaCarregada,
    especificacaoAviso,
    onDismissEspecificacaoAviso: dismissEspecificacaoAviso,
  };

  const navSections = buildGerenciaModalNavSections({
    showHistorico: showHistoricoTab,
    showSequenciaProducao: showSequenciaProducaoTab,
    showFluxoProducao: showFluxoProducaoTab,
    showVinculos: showVinculosTab,
  });
  const title = gerenciaModalTitle(row, mode);
  const showExcluir = can("ctx_excluir_os");
  const solicitante =
    form.req_solicitante ||
    (mode.kind === "existing" ? row.solicitante : "") ||
    "";

  return (
    <div
      className="fixed inset-0 z-[10002] flex items-center justify-center bg-black/60 p-3 sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="os-gerencia-detail-title"
      data-testid={homeTestIds.osGerenciaRoot}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) requestClose();
      }}
    >
      <div className="relative flex h-[min(84vh,720px)] w-full max-w-[88rem] min-w-0 flex-col overflow-hidden rounded-lg border-t-4 border-[#24344D] bg-white shadow-xl">
        <header className="flex shrink-0 items-center border-b border-sagra-border">
          <div className="w-40 shrink-0 px-4 py-2 sm:w-48">
            <h3
              id="os-gerencia-detail-title"
              className="truncate text-lg font-semibold text-secondary-blue"
              title={title}
            >
              {title}
            </h3>
            <p
              className="truncate text-xs text-neutral-600"
              title={solicitante}
            >
              {solicitante || "—"}
            </p>
          </div>
          <nav
            className="flex min-w-0 flex-1 self-stretch gap-1 overflow-x-auto bg-slate-50 p-2"
            aria-label="Seções da OS"
          >
            {navSections.map((item) => {
              const active = item.id === section;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setSection(item.id)}
                  data-testid={homeTestIds.osGerenciaSection(item.id)}
                  className={cn(
                    "shrink-0 rounded-lg px-3 py-2 text-xs font-semibold transition sm:text-sm",
                    active
                      ? "bg-secondary-blue text-white shadow-sm"
                      : "text-slate-700 hover:bg-white hover:text-secondary-blue",
                  )}
                  aria-current={active ? "page" : undefined}
                >
                  {item.label}
                </button>
              );
            })}
          </nav>
          <button
            type="button"
            onClick={requestClose}
            className="mx-2 shrink-0 text-neutral-500 hover:text-neutral-800"
            aria-label="Fechar"
            data-testid={homeTestIds.osGerenciaClose}
          >
            <X className="size-5" />
          </button>
        </header>

        <div className="flex min-h-0 min-w-0 flex-1">
          {!hideActions && (
          <aside
            className="flex w-40 shrink-0 flex-col gap-3 overflow-y-auto border-r border-sagra-border bg-slate-50/90 p-2 sm:w-48"
            aria-label="Ações da OS"
          >
            {canNovaOs && (
              <button
                type="button"
                onClick={handleStartNovaOs}
                disabled={formEditable || loading || !!loadError}
                className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                data-testid={homeTestIds.osGerenciaNew}
              >
                <FilePlus className="size-4 shrink-0" aria-hidden />
                Nova OS
              </button>
            )}
            {canDuplicarOs && (
              <button
                type="button"
                onClick={handleStartDuplicarOs}
                disabled={formEditable || loading || !!loadError}
                className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                data-testid={homeTestIds.osGerenciaDuplicate}
              >
                <Copy className="size-4 shrink-0" aria-hidden />
                Duplicar OS
              </button>
            )}
            {canVincularOs && (
              <button
                type="button"
                onClick={() =>
                  window.dispatchEvent(new CustomEvent("sagra:os-vincular", { detail: row }))
                }
                disabled={formEditable || loading || !!loadError}
                className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                data-testid={homeTestIds.osGerenciaVincular}
              >
                <Link2 className="size-4 shrink-0" aria-hidden />
                Vincular OS
              </button>
            )}
            {canEdit && (
              <button
                type="button"
                onClick={() => void handleStartEdit()}
                disabled={
                  formEditable || loading || !!loadError || lock.acquiring
                }
                className="sagra-btn sagra-btn--secondary sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                data-testid={homeTestIds.osGerenciaEdit}
              >
                <Pencil className="size-4 shrink-0" aria-hidden />
                Editar OS
              </button>
            )}
            {showExcluir && (
              <button
                type="button"
                onClick={() => setExcluirOpen(true)}
                disabled={formEditable || loading || !!loadError}
                className="sagra-btn sagra-btn--danger sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                data-testid={homeTestIds.osExcluirOpen}
              >
                <Trash2 className="size-4 shrink-0" aria-hidden />
                Excluir OS
              </button>
            )}
            {(can("ctx_abrir_pasta") || can("ctx_mover_pastas")) && (
              <hr className="my-1 border-sagra-border" />
            )}
            {can("ctx_abrir_pasta") && (
              <button
                type="button"
                onClick={() =>
                  void openNetworkFolder(row, (input) =>
                    pathMutation.mutateAsync(input),
                  )
                }
                disabled={
                  formEditable ||
                  loading ||
                  !!loadError ||
                  pathMutation.isPending
                }
                className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
              >
                <FolderOpen className="size-4 shrink-0" aria-hidden />
                Abrir Pasta
              </button>
            )}
            {can("ctx_mover_pastas") && (
              <button
                type="button"
                onClick={() =>
                  window.dispatchEvent(new CustomEvent("sagra:os-mover-pastas"))
                }
                disabled={formEditable || loading || !!loadError}
                className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
              >
                <FolderInput className="size-4 shrink-0" aria-hidden />
                Mover Pasta
              </button>
            )}
            {(canPrint ||
              (["boneca_ficha", "boneca_rs", "guia"] as ImpressoTipo[]).some(
                (tipo) => can(impressoInfo(tipo).permission),
              )) && <hr className="my-1 border-sagra-border" />}
            {canPrint && (
              <>
                <button
                  type="button"
                  onClick={() => setPrintRequest({ mode: "normal" })}
                  disabled={formEditable || loading || !!loadError}
                  className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                  data-testid={homeTestIds.osGerenciaPrint}
                >
                  <FileText className="size-4 shrink-0" aria-hidden />
                  Ficha OS
                </button>
                <button
                  type="button"
                  onClick={() => setPrintRequest({ mode: "prova" })}
                  disabled={formEditable || loading || !!loadError}
                  className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                >
                  <Printer className="size-4 shrink-0" aria-hidden />
                  Ficha de Prévia
                </button>
                <button
                  type="button"
                  onClick={() => setProvaPickerOpen(true)}
                  disabled={formEditable || loading || !!loadError}
                  className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                >
                  <Printer className="size-4 shrink-0" aria-hidden />
                  Ficha de Prova
                </button>
              </>
            )}
            {(
              [
                ["boneca_ficha", "Ficha Boneca"],
                ["boneca_rs", "RS Boneca"],
                ["guia", "Guia SECOG/SEDIR"],
              ] as [ImpressoTipo, string][]
            ).map(
              ([tipo, label]) =>
                can(impressoInfo(tipo).permission) && (
                  <button
                    key={tipo}
                    type="button"
                    onClick={() =>
                      abrirImpresso(tipo, [{ ano: row.ano, nro: row.nr_os }])
                    }
                    disabled={formEditable || loading || !!loadError}
                    className="sagra-btn sagra-btn--outline sagra-btn--sm w-[calc(100%-1rem)] self-center !justify-start !whitespace-normal !text-left"
                    data-testid={homeTestIds.osGerenciaImpresso(tipo)}
                  >
                    <FileText className="size-4 shrink-0" aria-hidden />
                    {label}
                  </button>
                ),
            )}
          </aside>
          )}

          <div className="flex min-h-0 min-w-0 flex-1 flex-col">
            <OrcamentoEditorProvider
              ano={form.op_ano || row.ano}
              id={form.op_os || row.nr_os}
              rascunho={{
                techspec: techSpec,
                dados: {
                  Titulo: form.val_titulo,
                  TipoPublicacaoLink: form.val_produto,
                  FormatoLink: form.val_formato,
                  MaquinaLink: form.val_maquina,
                  Tiragem: Math.max(1, Number(form.val_tiragem) || Number(form.op_tiragem_final) || 1),
                  Pags: Math.max(0, Number(form.val_pgs) || 0),
                  PapelLink: form.val_papel,
                  Cores: form.val_cores,
                  FrenteVerso: form.chk_fv,
                  DescAcabamento: form.txt_acabamento,
                },
              }}
              enabled={
                section === "custos" &&
                can("ctx_orcamento") &&
                !loading &&
                mode.kind === "existing"
              }
            >
              <div
                ref={sectionRef}
                data-highlight-maquinas={highlightMaquinas && section === "tecnicos" ? "true" : undefined}
                className={cn(
                  "min-h-0 flex-1 overscroll-contain p-3.5 sm:p-4",
                  formEditable && "pb-24 sm:pb-24",
                  section === "material" ||
                    section === "historico" ||
                    section === "sequencia-producao" ||
                    section === "fluxo-producao"
                    ? "flex flex-col overflow-hidden"
                    : "overflow-y-auto",
                )}
              >
                {section === "historico" ? (
                  showHistoricoTab ? (
                    <OsGerenciaAuditHistoryPanel
                      ano={row.ano}
                      osId={row.nr_os}
                    />
                  ) : null
                ) : section === "vinculos" ? (
                  showVinculosTab ? (
                    <OsVinculosEditor
                      key={`${row.ano}-${row.nr_os}`}
                      row={row}
                      onNovaOsCriada={onNovaOsCriada}
                      readOnly={!canVincularOs}
                    />
                  ) : null
                ) : section === "sequencia-producao" ? (
                  showSequenciaProducaoTab ? (
                    <OsSequenciaProducaoTab
                      ano={row.ano}
                      osId={row.nr_os}
                      readOnly={!formEditable}
                      canEdit={canEdit}
                      osDirty={formEditable && dirty}
                    />
                  ) : null
                ) : section === "fluxo-producao" ? (
                  showFluxoProducaoTab ? (
                    <ProducaoGanttPanel
                      ano={row.ano}
                      osId={row.nr_os}
                      enabled={section === "fluxo-producao"}
                    />
                  ) : null
                ) : loading ? (
                  <div className="flex items-center justify-center gap-2 py-16 text-neutral-500">
                    <Loader2 className="size-5 animate-spin" aria-hidden />
                    Carregando dados da OS…
                  </div>
                ) : loadError ? (
                  <p className="py-8 text-center text-sm text-red-600">
                    {loadError}
                  </p>
                ) : (
                  <>
                    {highlightMaquinas && section === "tecnicos" ? (
                      <p role="status" className="mb-4 rounded-lg border-2 border-amber-400 bg-amber-50 p-3 text-sm font-semibold text-amber-900">
                        Selecione a máquina de impressão nos campos destacados e clique em Salvar. Depois, lance novamente a saída para o SEFOC.
                      </p>
                    ) : null}
                    {renderGerenciaSection(section as GerenciaSectionId, sectionProps)}
                  </>
                )}
              </div>
            </OrcamentoEditorProvider>
          </div>
        </div>

        {formEditable ? (
          <div
            role="group"
            aria-label="Ações de edição da OS"
            className="absolute bottom-4 right-4 z-10 flex gap-2"
          >
            <button
              type="button"
              onClick={handleCancelEdit}
              disabled={saving}
              className="sagra-btn sagra-btn--danger sagra-btn--md"
              data-testid={homeTestIds.osGerenciaCancel}
            >
              Cancelar
            </button>
            <button
              type="button"
              onClick={() => void handleSave()}
              disabled={saving || setorModalOpen}
              className="sagra-btn sagra-btn--primary sagra-btn--md"
              data-testid={homeTestIds.osGerenciaSave}
            >
              {saving ? (
                <Loader2 className="size-4 animate-spin" aria-hidden />
              ) : (
                <Save className="size-4" aria-hidden />
              )}
              Salvar
            </button>
          </div>
        ) : null}
      </div>

      <OsPrintModeModal
        open={provaPickerOpen}
        provaOnly
        osLabel={`${row.nr_os}/${row.ano}`}
        onClose={() => setProvaPickerOpen(false)}
        onSelect={(printMode, provaCor) => {
          setProvaPickerOpen(false);
          setPrintRequest({ mode: printMode, provaCor });
        }}
      />
      <OsPrintFichaModal
        row={row}
        open={printRequest != null}
        mode={printRequest?.mode}
        provaCor={printRequest?.provaCor}
        onClose={() => setPrintRequest(null)}
      />

      {excluirOpen ? (
        <OsExcluirModal
          ano={row.ano}
          id={row.nr_os}
          onClose={() => setExcluirOpen(false)}
          onDeleted={() => {
            setExcluirOpen(false);
            void lock.release();
            onClose();
          }}
        />
      ) : null}

      <NovaOsSetorModal
        open={setorModalOpen}
        defaultSetor={userSetor}
        confirming={saving}
        onClose={() => setSetorModalOpen(false)}
        onConfirm={(setor) => void handleConfirmSetor(setor)}
      />

      <NovaOsArquivosModal
        open={arquivosModal != null}
        ano={arquivosModal?.ano ?? 0}
        osId={arquivosModal?.osId ?? 0}
        ponto={ponto}
        origemId={arquivosModal?.origemId}
        origemAno={arquivosModal?.origemAno}
        onDone={finishCompose}
        onClose={finishCompose}
      />
    </div>
  );
}
