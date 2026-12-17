import {
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  BookOpen,
  CheckCircle2,
  FileSymlink,
  PanelLeftClose,
  PanelLeftOpen,
  FlaskConical,
  Loader2,
  RefreshCw,
  ScanSearch,
  X,
} from "lucide-react";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { fetchOsVersions } from "@/api/analise";
import {
  analiseLabPageUrl,
  registerAnaliseLabItem,
  createAnaliseLabMark,
  deleteAnaliseLabItem,
  deleteAnaliseLabMark,
  fetchLabInspectionMeta,
  fetchAnaliseLabFiles,
  fetchAnaliseLabInfo,
  fetchAnaliseLabManifest,
  fetchAnaliseLabPreparation,
  fetchLabQueue,
  reorderAnaliseLabItems,
  reprocessAnaliseLab,
  replicateAnaliseLabItems,
  saveAnaliseLab,
  saveAnaliseLabItemComProvidencias,
  patchAnaliseLabCrop,
  preparedAnaliseLabImage,
  updateAnaliseLabItem,
  updateAnaliseLabMark,
  type AnaliseLabCropScope,
  type AnaliseLabItem,
  type AnaliseLabItemEscopo,
  type AnaliseLabMark,
  type AnaliseLabMarkCor,
  type AnaliseLabEdge,
  type AnaliseLabProblema,
  type SaveAnaliseLabPayload,
  type UpdateAnaliseLabItemPayload,
  type UpdateAnaliseLabMarkPayload,
} from "@/api/analiseLab";
import { queryKeys } from "@/api/query-keys";
import { toast } from "@/components/ui/toastStore";
import type {
  CropSidesMm,
  ProvaWebCapaCrop,
  ProvaWebCropJson,
} from "@/api/provaWeb";
import { startAnaliseLabRender } from "./analiseLabLocalRender";
import { FileReviewAlert } from "../analise/components/FileReviewAlert";
import { labVersions, labReviewStatus, selectLabSources, type Pdf } from "./analiseLabSelection";
import { LabWatermark } from "./LabWatermark";
import { ProvaWebViewerShell } from "@/features/prova-web/ProvaWebViewerShell";
import logoUrl from "@/logo.png";

import { AnaliseLabBalloonLayer } from "./AnaliseLabBalloonLayer";
import { AnaliseLabClientPortalPanel } from "./AnaliseLabClientPortalPanel";
import { AnaliseLabConcluir } from "./AnaliseLabConcluir";
import { LabCoverCut } from "./LabCoverCut";
import { looksLikeSpread, projectLabPages } from "./analiseLabCut";
import { AnaliseLabCropToolPanel } from "./AnaliseLabCropToolPanel";
import { AnaliseLabPreparedPreview } from "./AnaliseLabPreparedPreview";
import { blankPageDataUrl } from "./analiseLabBlankPage";
import { useAnaliseLabVisualCrop } from "./useAnaliseLabVisualCrop";
import { AnaliseLabVisualCropPanel } from "./AnaliseLabVisualCropPanel";
import { AnaliseLabInspector } from "./AnaliseLabInspector";
import { AnaliseLabItemList } from "./AnaliseLabItemList";
import {
  AnaliseLabItemPanel,
  toPanelModel,
  type AnaliseLabItemPanelModel,
} from "./AnaliseLabItemPanel";
import { confirmDiscardUnsavedChanges } from "./analiseLabItemPanelDirty";
import { AnaliseLabLibrary } from "./AnaliseLabLibrary";
import { AnaliseLabMarkCreateOptions } from "./AnaliseLabMarkCreateOptions";
import { AnaliseLabMarksLayer } from "./AnaliseLabMarksLayer";
import type { AnaliseLabTool } from "./AnaliseLabMarkTools";
import { labelTipo } from "./analiseLabLabels";
import type { MarkSaveState } from "./AnaliseLabMarkCompactEditor";
import { isTypingTarget, nudgeMarkGeometry } from "./analiseLabMarkNudge";
import {
  labItemsToClientItems,
  loadLabClientPreviewState,
  saveLabClientPreviewState,
} from "./analiseLabClientPreview";
import { componentPageTitles, itemOccurrences, roleToComponente } from "./analiseLabComponente";
import {
  normalizeFolhearModo,
} from "./analiseLabFolhearModo";
import {
  markCropFrame,
  pageSizeMm,
} from "./analiseLabGeometry";
import { buildLibraryDraft } from "./analiseLabLibraryDraft";
import {
  draftsToProvidenciasPayload,
  type ProvidenciaDraft,
} from "./analiseLabProvidencias";
import {
  formatPageSpec,
  itemPagesSpecFromMarks,
  pagesSpecToItemScope,
  parsePageSpec,
  togglePagePickSpec,
} from "./analiseLabPageSpec";
import { isLabVersionReadOnly, itemsForCurrentLabVersion } from "./analiseLabItemsTree";
import { AnaliseHtmlViewer } from "@/features/analise/components/AnaliseHtmlViewer";
import { pageNumberToIndex } from "./analiseLabPageSync";
import { useMatchMedia } from "@/hooks/useMatchMedia";

import { AnaliseLabReplicateDialog } from "./AnaliseLabReplicateDialog";
import { AnaliseLabSourcePicker } from "./AnaliseLabSourcePicker";
import {
  BROWSE_VIEW_PREFS,
  loadViewPrefs,
  normalizeViewPrefs,
  saveViewPrefs,
  type InspectorViewPrefs,
} from "./analiseLabViewPrefs";

interface AnaliseLabPageProps {
  ano: number;
  osId: number;
}

type LabTab = "inspecao" | "folhear";

function isInFlight(status?: string): boolean {
  return status === "pending" || status === "running";
}

export function AnaliseLabPage({ ano, osId }: AnaliseLabPageProps) {
  const queryClient = useQueryClient();
  const [pickerOpen, setPickerOpen] = useState(false);
  const [optimisticGenerating, setOptimisticGenerating] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [markSaveState, setMarkSaveState] = useState<MarkSaveState>("idle");
  const [actionError, setActionError] = useState<string | null>(null);
  const [queueLabel, setQueueLabel] = useState("");
  const requestId = useRef(0);
  useEffect(() => {
    setQueueLabel("");
    return () => { requestId.current++; };
  }, [ano, osId]);
  const [tab, setTab] = useState<LabTab>("inspecao");
  const [coverOpen, setCoverOpen] = useState(false);
  const [dismissedCover, setDismissedCover] = useState("");
  const [cropOpen, setCropOpen] = useState(false);
  const [concluirOpen, setConcluirOpen] = useState(false);

  const [currentPage, setCurrentPage] = useState(1);
  const [pageNonce, setPageNonce] = useState(0);
  const goToPage = (page: number) => {
    setCurrentPage(page);
    setPageNonce((n) => n + 1);
  };

  const [tool, setTool] = useState<AnaliseLabTool>("select");
  const [edge, setEdge] = useState<AnaliseLabEdge>("top");
  const [offsetMm, setOffsetMm] = useState(7);
  const [fromMm, setFromMm] = useState(0);
  const [applyAllPages, setApplyAllPages] = useState(false);
  const [pageSpec, setPageSpec] = useState("");
  const [espelhar, setEspelhar] = useState(true);
  const [cor, setCor] = useState<AnaliseLabMarkCor>("red");
  const [rotulo, setRotulo] = useState("");
  const [sangriaMm, setSangriaMm] = useState(5);
  const [espessura, setEspessura] = useState(2);
  const [pagePickTarget, setPagePickTarget] = useState<"item" | "mark" | null>(
    null,
  );
  const [itemPageSpec, setItemPageSpec] = useState("");
  const [viewPrefs, setViewPrefs] = useState<InspectorViewPrefs>(() =>
    loadViewPrefs(ano, osId),
  );
  const [localMarks, setLocalMarks] = useState<AnaliseLabMark[] | null>(null);
  const [localItens, setLocalItens] = useState<AnaliseLabItem[] | null>(null);
  const [selectedMarkId, setSelectedMarkId] = useState<number | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<number | null>(null);
  const [dismissedBalloonIds, setDismissedBalloonIds] = useState<number[]>([]);
  const [occurrenceIndex, setOccurrenceIndex] = useState(0);
  const [replicateVersao, setReplicateVersao] = useState<string | null>(null);
  const autoChecked = useRef("");
  const [pickerVersion, setPickerVersion] = useState<string>();
  const [dismissedNotice, setDismissedNotice] = useState<string | null>(null);
  // Barra lateral: fixa a partir de 1280 px (recolhível); abaixo disso, faixa de ícones + sobreposição.
  const isXl = useMatchMedia("(min-width: 1280px)");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(
    () => localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "1",
  );
  const [sidebarOverlayOpen, setSidebarOverlayOpen] = useState(false);
  const [libraryCollapsed, setLibraryCollapsed] = useState(
    () => localStorage.getItem(LIBRARY_COLLAPSED_KEY) === "1",
  );
  useEffect(() => {
    localStorage.setItem(SIDEBAR_COLLAPSED_KEY, sidebarCollapsed ? "1" : "0");
  }, [sidebarCollapsed]);
  useEffect(() => {
    localStorage.setItem(LIBRARY_COLLAPSED_KEY, libraryCollapsed ? "1" : "0");
  }, [libraryCollapsed]);
  useEffect(() => {
    if (isXl) setSidebarOverlayOpen(false);
  }, [isXl]);
  useEffect(() => {
    if (!sidebarOverlayOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSidebarOverlayOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sidebarOverlayOpen]);
  const [draftLibraryItem, setDraftLibraryItem] =
    useState<AnaliseLabItemPanelModel | null>(null);
  const draftPayloadRef = useRef<UpdateAnaliseLabItemPayload | null>(null);
  const draftOperationRef = useRef<string | null>(null);
  const pendingRegisterKey = `analise-lab:registro-pendente:${ano}:${osId}`;
  const [pendingRegister, setPendingRegister] = useState<Parameters<typeof registerAnaliseLabItem>[2] | null>(() => {
    try {
      const saved = sessionStorage.getItem(pendingRegisterKey);
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const draftProvidenciasRef = useRef<ProvidenciaDraft[] | null>(null);
  const panelDirtyRef = useRef(false);
  const itemEditRevisionRef = useRef<{ id: number; revision?: number } | null>(null);
  const markScopeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [clientPreviewNome, setClientPreviewNome] = useState("");
  const [clientPreviewPonto, setClientPreviewPonto] = useState("");
  const [clientDisregardedIds, setClientDisregardedIds] = useState<number[]>(
    [],
  );
  const [clientUploadedComponents, setClientUploadedComponents] = useState<
    string[]
  >([]);
  const [clientPreviewReady, setClientPreviewReady] = useState(false);

  useEffect(() => {
    const saved = loadLabClientPreviewState(ano, osId);
    setClientPreviewNome(saved.nome);
    setClientPreviewPonto(saved.ponto);
    setClientDisregardedIds(saved.disregardedIds);
    setClientUploadedComponents(saved.uploadedComponents);
    setClientPreviewReady(true);
  }, [ano, osId]);

  useEffect(() => {
    if (!clientPreviewReady) return;
    saveLabClientPreviewState(ano, osId, {
      nome: clientPreviewNome,
      ponto: clientPreviewPonto,
      disregardedIds: clientDisregardedIds,
      uploadedComponents: clientUploadedComponents,
    });
  }, [
    ano,
    osId,
    clientPreviewReady,
    clientPreviewNome,
    clientPreviewPonto,
    clientDisregardedIds,
    clientUploadedComponents,
  ]);

  const infoQuery = useQuery({
    queryKey: ["analise-lab-info", ano, osId],
    queryFn: () => fetchAnaliseLabInfo(ano, osId),
    retry: 1,
    refetchInterval: (q) => {
      const status = q.state.data?.session?.renderStatus;
      if (optimisticGenerating || isInFlight(status)) return 1500;
      return false;
    },
  });
  const info = infoQuery.data;
  const session = info?.session ?? null;
  const preparedSession = Boolean((session?.cropJson as Record<string, unknown> | null)?.["preparedEvent"]);
  const preparedQuery = useQuery({
    queryKey: ["analise-lab-preparacao", ano, osId],
    queryFn: () => fetchAnaliseLabPreparation(ano, osId),
    enabled: Boolean(info),
    refetchInterval: 15_000,
    retry: false,
  });

  const versionsQuery = useQuery({
    queryKey: queryKeys.analise.versions(ano, osId),
    queryFn: () => fetchOsVersions(ano, osId),
    enabled: Boolean(ano && osId && info),
    refetchOnMount: "always",
    retry: 1,
  });
  const osVersions = useMemo(() => labVersions(
    versionsQuery.data?.versions ?? [], preparedQuery.data?.revisoes ?? [],
  ), [versionsQuery.data, preparedQuery.data]);
  const fileQueries = useQueries({
    queries: osVersions.map((version) => ({
      queryKey: ["lab-version-files", ano, osId, version.label],
      queryFn: async () => {
        const listing = await fetchAnaliseLabFiles(ano, osId, version.label, true);
        if (listing.truncated) throw new Error("A lista de arquivos está incompleta.");
        return listing.files.map(({ name, path, pages }) => ({ name, path, pages: pages ?? 0 }));
      },
      enabled: Boolean(version.path && !version.prepared && preparedQuery.isFetched),
      retry: 1,
      staleTime: 60_000,
    })),
    combine: (results) => ({
      files: results.map((q) => q.data),
      loading: results.some((q, i) => !osVersions[i]?.prepared && (q.isFetching || q.isPending)),
    }),
  });
  const versionPdfPerFile = useMemo(() => {
    const result: Record<string, Pdf[]> = {};
    osVersions.forEach((version, i) => {
      const files = version.prepared ?? fileQueries.files[i];
      if (files?.every((file) => file.pages > 0)) result[`v${version.version}`] = files;
    });
    return result;
  }, [osVersions, fileQueries.files]);
  const latest = [...osVersions].reverse().find((v) => versionPdfPerFile[`v${v.version}`]?.length);
  const currentNumber = Number(session?.versaoLabel.match(/^v?(\d+)\b/i)?.[1]);
  const newer = latest && latest.version > currentNumber ? latest : undefined;
  const entryKey = `${ano}/${osId}`;
  const checkingFiles = !pickerOpen && autoChecked.current !== entryKey && (
    !preparedQuery.isFetched || !versionsQuery.isFetched || versionsQuery.isFetching ||
    preparedQuery.isFetching || infoQuery.isFetching ||
    fileQueries.loading
  );

  const hasSession = Boolean(session);
  const produto = info?.produto ?? "";
  const renderStatus = session?.renderStatus;
  const renderInFlight = optimisticGenerating || isInFlight(renderStatus);
  const renderReady = !optimisticGenerating && renderStatus === "ready";
  const renderError =
    !optimisticGenerating && renderStatus === "error"
      ? session?.renderError || "Falha ao gerar as páginas."
      : null;

  const selection = !checkingFiles && info && !pickerOpen && !actionBusy && !renderInFlight
    && autoChecked.current !== entryKey && !pendingRegister && !panelDirtyRef.current
    ? selectLabSources(osVersions, versionPdfPerFile, produto, info.revisoesArquivos ?? [], session) : null;
  const pickerSession = pickerVersion && pickerVersion !== session?.versaoLabel ? null : session;
  const showPicker =
    !optimisticGenerating && (pickerOpen || (Boolean(info) && !hasSession));

  useEffect(() => {
    document.title = `Análise Lab — OS ${osId}/${ano}`;
  }, [ano, osId]);

  useEffect(() => {
    setViewPrefs(loadViewPrefs(ano, osId));
  }, [ano, osId]);

  useEffect(() => {
    saveViewPrefs(ano, osId, viewPrefs);
  }, [ano, osId, viewPrefs]);

  useEffect(() => {
    if (!optimisticGenerating || queueLabel) return;
    if (
      renderStatus === "ready" ||
      renderStatus === "error" ||
      renderStatus === "cancelled"
    ) {
      setOptimisticGenerating(false);
    }
  }, [optimisticGenerating, renderStatus, queueLabel]);

  useEffect(() => {
    if (renderStatus === "ready") {
      void queryClient.invalidateQueries({
        queryKey: ["analise-lab-manifest", ano, osId],
      });
    }
  }, [ano, osId, queryClient, renderStatus]);

  useEffect(() => {
    if (info?.marks) setLocalMarks(info.marks);
  }, [info?.marks]);

  useEffect(() => {
    if (info?.itens) setLocalItens(info.itens);
  }, [info?.itens]);

  const marks = localMarks ?? info?.marks ?? [];
  const marksRef = useRef(marks);
  marksRef.current = marks;
  const itens = localItens ?? info?.itens ?? [];
  const { watermarks, alerts } = useMemo(
    () => labReviewStatus(osVersions, session, info?.revisoesArquivos ?? [], itens),
    [osVersions, session, info?.revisoesArquivos, itens],
  );
  const sessionCropVersao = session?.cropVersao ?? 1;
  const staleMarksCount = marks.filter(
    (m) => typeof m.geometria["originLeftMm"] !== "number" && (m.cropVersao ?? 1) !== sessionCropVersao,
  ).length;

  const selectedMark =
    selectedMarkId == null
      ? null
      : (marks.find((m) => m.id === selectedMarkId) ?? null);

  const selectedItem =
    selectedItemId == null
      ? null
      : (itens.find((i) => i.id === selectedItemId) ?? null);
  const selectedItemReadOnly = Boolean(selectedItem && isLabVersionReadOnly(selectedItem.versaoLabel || "", session?.versaoLabel || "", osVersions));
  const inspectMarks = marks.filter((mark) => {
    const owner = itens.find((item) => item.id === mark.itemId);
    return !owner || !isLabVersionReadOnly(owner.versaoLabel || "", session?.versaoLabel || "", osVersions);
  });

  const manifestQuery = useQuery({
    queryKey: ["analise-lab-manifest", ano, osId],
    queryFn: () => fetchAnaliseLabManifest(ano, osId),
    enabled: hasSession && !showPicker && !renderError,
    retry: (failureCount, error) => {
      // 409 sem páginas ainda: continuar tentando enquanto gera.
      if (error instanceof Error && /ainda está gerando|ainda não/i.test(error.message)) {
        return failureCount < 40;
      }
      return failureCount < 1;
    },
    refetchInterval: (q) => {
      if (optimisticGenerating || isInFlight(renderStatus)) return 1500;
      if (q.state.data?.partial) return 1500;
      return false;
    },
    staleTime: renderInFlight ? 0 : 60_000,
  });

  const cropJson = (session?.cropJson as ProvaWebCropJson | null | undefined) ?? null;
  const inspection = useMemo(() => ({ settings: cropJson }), [cropJson]);
  const rawPages = manifestQuery.data?.pages;
  const paths = useMemo(() => [...new Set((rawPages ?? []).flatMap((page) =>
    page.sourcePath && !page.preparedKey && !page.blank ? [page.sourcePath] : [],
  ))], [rawPages]);
  const pdfMeta = useQueries({
    queries: paths.map((path) => ({
      queryKey: ["analise-lab-inspection-meta", ano, osId, path, manifestQuery.data?.cacheKey],
      queryFn: () => fetchLabInspectionMeta(ano, osId, path),
      staleTime: 60_000,
      retry: false,
    })),
    combine: (results) => results.map((r) => r.data),
  });
  const format = useMemo(() => ({
    width: info?.formatoLarguraMm ?? 0, height: info?.formatoAlturaMm ?? 0,
  }), [info?.formatoLarguraMm, info?.formatoAlturaMm]);
  const pages = useMemo(() => {
    const files = new Map(paths.map((path, i) => [path, pdfMeta[i]]));
    const sources = (rawPages ?? []).map((page) => {
      const meta = files.get(page.sourcePath ?? "")?.pages[(page.sourcePage ?? 1) - 1];
      return meta ? { ...page, trim: meta.trim, masterWidthPt: page.masterWidthPt || meta.widthPt,
        masterHeightPt: page.masterHeightPt || meta.heightPt } : page;
    });
    return projectLabPages(sources, cropJson, session?.modo ?? "unico", format);
  }, [rawPages, paths, pdfMeta, cropJson, session?.modo, format]);
  const bookManifest = useMemo(() => manifestQuery.data && ({ ...manifestQuery.data, pages }), [manifestQuery.data, pages]);
  const coverPage = session?.modo === "capa_miolo"
    ? pages.find((p) => !p.blank && p.role === "cover-front" && p.sourcePath) : undefined;
  const coverKey = JSON.stringify([ano, osId, session?.versaoLabel, coverPage?.sourcePath, coverPage?.preparedKey]);
  const askCover = coverPage && cropJson?.capa?.layout !== "spread" && dismissedCover !== coverKey
    && looksLikeSpread(coverPage, format) && !manifestQuery.data?.partial;
  const showCover = Boolean(coverPage && (coverOpen || askCover));
  const componentTitles = useMemo(
    () => componentPageTitles(pages, session?.modo ?? "", session?.versaoLabel ?? "", osVersions),
    [pages, session?.modo, session?.versaoLabel, osVersions],
  );
  const labWarnings = manifestQuery.data?.labWarnings ?? [];
  const { visualUrl, revision: visualRevision, cropError } = useAnaliseLabVisualCrop();
  const original = tab === "inspecao";
  const resolveLabPageUrl = useCallback(
    (page: number) => {
      const meta = pages.find((p) => p.page === page);
      if (meta?.blank) return blankPageDataUrl(meta.widthPt, meta.heightPt);
      if (meta?.preparedKey && meta.sourcePage) {
        const rect = meta.visualCrop;
        const cropped = rect && (rect[0] !== 0 || rect[1] !== 0 || rect[2] !== 1 || rect[3] !== 1);
        const url = preparedAnaliseLabImage(ano, osId, meta.preparedKey, meta.sourcePage, original || cropped ? "masters" : "previews");
        return !original && cropped ? visualUrl(url, rect) : url;
      }
      if (meta?.visualCrop && !original) {
        return visualUrl(analiseLabPageUrl(ano, osId, page, manifestQuery.data?.cacheKey, {
          rev: meta.rev ?? null, view: "original",
        }), meta.visualCrop);
      }
      return analiseLabPageUrl(
        ano,
        osId,
        page,
        manifestQuery.data?.cacheKey,
        {
          rev: meta?.rev ?? null,
          view: original ? "original" : "cropped",
        },
      );
    },
    [ano, manifestQuery.data?.cacheKey, osId, pages, original, visualUrl, visualRevision],
  );
  const pageIndex = pageNumberToIndex(pages, currentPage);
  const activeInspectPage = pages.find((p) => p.page === currentPage) ?? pages[0];
  const cropSourcePath =
    activeInspectPage?.sourcePath ||
    (session?.modo === "unico"
      ? session.arquivoUnico
      : activeInspectPage?.role?.startsWith("cover")
        ? session?.arquivoCapa
        : session?.arquivoMiolo) ||
    null;
  const cropSourcePage = activeInspectPage?.sourcePage ?? 1;
  const cropSequencePage =
    activeInspectPage?.sourceSequence ?? cropSourcePage;
  const cropComponente =
    activeInspectPage?.componente ||
    roleToComponente(activeInspectPage?.role || "page", session?.modo || "unico");
  const cropDisabled =
    Boolean(activeInspectPage?.blank) || !cropSourcePath;
  const cropIsSpreadHalf =
    (cropJson?.capa?.layout === "spread" &&
      Boolean(activeInspectPage?.role?.startsWith("cover"))) ||
    false;

  const progress = session?.renderProgress;
  const progressLabel =
    progress &&
    typeof progress.done === "number" &&
    typeof progress.total === "number" &&
    progress.total > 0
      ? `${progress.done} / ${progress.total} páginas`
      : null;

  const invalidate = () => {
    void queryClient.invalidateQueries({
      queryKey: ["analise-lab-info", ano, osId],
    });
    void queryClient.invalidateQueries({
      queryKey: ["analise-lab-manifest", ano, osId],
    });
  };

  const handleGenerateStarted = () => {
    setPickerOpen(false);
    setOptimisticGenerating(true);
    setActionError(null);
    queryClient.removeQueries({ queryKey: ["analise-lab-manifest", ano, osId] });
  };

  const kickoffClientRender = async () => {
    setOptimisticGenerating(true);
    try {
      await startAnaliseLabRender(ano, osId);
    } finally {
      invalidate();
    }
  };

  const handleGenerate = async (payload: SaveAnaliseLabPayload) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const id = ++requestId.current;
      let res = await saveAnaliseLab(ano, osId, payload);
      while (res.queued && requestId.current === id) {
        const { done, total, online, ready, failed } = await fetchLabQueue(ano, osId, res.queued);
        if (requestId.current !== id) return;
        if (failed) throw new Error("Preparação interrompida. Consulte a fila de análise.");
        if (ready) {
          res = await saveAnaliseLab(ano, osId, payload);
          if (res.queued) throw new Error("A revisão mudou. Confira os arquivos da montagem.");
          break;
        }
        setPickerOpen(false);
        setOptimisticGenerating(true);
        setQueueLabel(!online ? "Aguardando uma máquina disponível…" :
          total ? `Preparando páginas · ${done} de ${total} publicadas` : "Verificando arquivos na fila de análise…");
        await new Promise((resolve) => window.setTimeout(resolve, 5000));
        if (requestId.current !== id) return;
      }
      if (id !== requestId.current) return;
      queryClient.setQueryData(["analise-lab-info", ano, osId], (prev: typeof info) => {
        if (!prev) return prev;
        return {
          ...prev,
          session: res.session,
          marks: prev.marks ?? [],
          itens: prev.itens ?? [],
        };
      });
      if (res.needsClientRender === false) {
        setOptimisticGenerating(false);
        setPickerOpen(false);
        invalidate();
        return;
      }
      setOptimisticGenerating(true);
      invalidate();
      await kickoffClientRender();
    } catch (err) {
      setOptimisticGenerating(false);
      setPickerOpen(true);
      setActionError(
        err instanceof Error ? err.message : "Erro ao iniciar o laboratório.",
      );
    } finally {
      setQueueLabel("");
      setActionBusy(false);
    }
  };

  useEffect(() => {
    if (!info || checkingFiles || autoChecked.current === entryKey) return;
    // Abertura apenas. Atualizações periódicas não podem trocar um trabalho em edição.
    autoChecked.current = entryKey;
    if (pickerOpen || actionBusy || renderInFlight || panelDirtyRef.current || pendingRegister) return;
    if (!selection) {
      if (newer) {
        setPickerVersion(newer.label);
        setPickerOpen(true);
      }
      return;
    }
    setPickerVersion(selection.versao_label);
    handleGenerateStarted();
    void handleGenerate(selection);
  }, [info, checkingFiles, entryKey, pickerOpen, actionBusy, renderInFlight, selection, pendingRegister, newer]);

  const handleApplyCrop = async (payload: {
    crop?: CropSidesMm;
    scope?: AnaliseLabCropScope;
    path: string;
    sourcePage: number;
    sequencePage?: number | null;
    componente: string;
    capa?: ProvaWebCapaCrop | null;
    remover?: boolean;
  }) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const updated = await patchAnaliseLabCrop(ano, osId, {
        crop: payload.remover || !payload.crop ? undefined : { ...payload.crop, source: "lab-manual" },
        scope: payload.scope,
        path: payload.path,
        source_page: payload.sourcePage,
        source_sequence: payload.sequencePage ?? undefined,
        componente: payload.componente,
        capa: payload.capa ?? undefined,
        revisao_esperada: session?.cropVersao,
        remover: payload.remover,
      });
      setCropOpen(false);
      if (payload.capa) {
        setCoverOpen(false);
        setDismissedCover(coverKey);
      }
      if (updated.needsClientRender === false) {
        invalidate();
        return;
      }
      setOptimisticGenerating(true);
      // Mantém o manifesto: páginas intocadas continuam visíveis; dirty
      // atualizam via rev por página após o job.
      void queryClient.invalidateQueries({
        queryKey: ["analise-lab-manifest", ano, osId],
      });
      invalidate();
      await kickoffClientRender();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao aplicar o corte.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const pageNumero = pages[pageIndex]?.page ?? currentPage;

  useEffect(() => {
    if (pagePickTarget) return;
    if (!applyAllPages) {
      setPageSpec((prev) => {
        if (!prev.trim() || /^\d+$/.test(prev.trim())) {
          return String(pageNumero);
        }
        return prev;
      });
    }
  }, [applyAllPages, pageNumero, pagePickTarget]);

  const canEspelharTipo = (tipo: string) =>
    tipo === "faixa" ||
    tipo === "sangria" ||
    tipo === "retangulo" ||
    tipo === "seta" ||
    tipo === "circulo" ||
    tipo === "texto" ||
    tipo === "ponto" ||
    tipo === "livre";

  const resolveScope = () => {
    if (applyAllPages) {
      return { pagina: 0, paginas: null as string | null };
    }
    return { pagina: pageNumero, paginas: pageSpec || String(pageNumero) };
  };

  const openLibraryDraft = (problema: AnaliseLabProblema) => {
    if (actionBusy) return;
    if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
      return;
    }
    panelDirtyRef.current = false;
    const pageMeta = pages.find((p) => p.page === pageNumero) ?? pages[0];
    const componente = roleToComponente(
      pageMeta?.role || "page",
      session?.modo || "unico",
    );
    draftOperationRef.current = null;
    setDraftLibraryItem(
      buildLibraryDraft({
        problema,
        escopo: "pagina",
        pagina: pageNumero,
        pageSpec: String(pageNumero),
        componente,
      }),
    );
    setItemPageSpec(String(pageNumero));
    setSelectedItemId(null);
    setSelectedMarkId(null);
    setTool("select");
    setPagePickTarget(null);
  };

  const registerDraftItem = async (
    payload: UpdateAnaliseLabItemPayload,
    confirmSplit = false,
    opts?: { closePanel?: boolean },
  ): Promise<AnaliseLabItem | null> => {
    if (!draftLibraryItem?.idProblemaLab) return null;
    const closePanel = opts?.closePanel ?? true;
    const pendingProvidencias = draftProvidenciasRef.current;
    if (pendingRegister && pendingRegister.chave_operacao !== draftOperationRef.current) {
      setActionError("Verifique o registro pendente antes de registrar outro problema.");
      return null;
    }
    setActionBusy(true);
    setActionError(null);
    try {
      const escopo = (payload.escopo ||
        draftLibraryItem.escopo) as AnaliseLabItemEscopo;
      if (!draftOperationRef.current) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6]! & 0x0f) | 0x40;
        bytes[8] = (bytes[8]! & 0x3f) | 0x80;
        const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, "0")).join("");
        draftOperationRef.current = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
      }
      const registration: Parameters<typeof registerAnaliseLabItem>[2] = {
        chave_operacao: draftOperationRef.current,
        id_problema: draftLibraryItem.idProblemaLab,
        titulo: payload.titulo,
        html_snapshot: payload.html_snapshot,
        escopo,
        pagina: payload.pagina,
        paginas: payload.paginas || null,
        componente: payload.componente,
        obs: payload.obs,
        versao_label: session?.versaoLabel,
        confirm_split: confirmSplit,
        resolucao_obrigatoria: payload.resolucao_obrigatoria,
        providencias: draftsToProvidenciasPayload(pendingProvidencias ?? []),
      };
      try {
        sessionStorage.setItem(pendingRegisterKey, JSON.stringify(registration));
      } catch {
        throw new Error("Não foi possível guardar a operação para recuperação. Verifique o armazenamento do navegador.");
      }
      setPendingRegister(registration);
      const res = await registerAnaliseLabItem(ano, osId, registration);
      if (res.needsConfirm && res.splitPreview) {
        sessionStorage.removeItem(pendingRegisterKey);
        setPendingRegister(null);
        const lines = Object.entries(res.splitPreview)
          .map(([component, pages]) => `${component}: ${pages}`).join("\n");
        if (window.confirm(`Este escopo atinge Capa e Miolo. Registrar dois problemas?\n\n${lines}`)) {
          return await registerDraftItem(payload, true, opts);
        }
        return null;
      }
      const items = res.items || [];
      sessionStorage.removeItem(pendingRegisterKey);
      setPendingRegister(null);
      setLocalItens((prev) => [...(prev ?? []), ...items]);
      setDraftLibraryItem(null);
      draftOperationRef.current = null;
      draftPayloadRef.current = null;
      draftProvidenciasRef.current = null;
      if (closePanel) {
        setSelectedItemId(null);
        setTool("select");
        setSelectedMarkId(null);
        setPagePickTarget((prev) => (prev === "item" ? null : prev));
      } else if (items[0]) {
        setSelectedItemId(items[0].id);
      }
      invalidate();
      return items[0] ?? null;
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao registrar problema.",
      );
      return null;
    } finally {
      setActionBusy(false);
    }
  };

  const ensureItemId = async (
    pageScope?: ReturnType<typeof pagesSpecToItemScope>,
  ): Promise<number | null> => {
    if (selectedItemId) return selectedItemId;
    if (!draftLibraryItem?.idProblemaLab) return null;

    const base: UpdateAnaliseLabItemPayload = draftPayloadRef.current ?? {
      titulo: draftLibraryItem.titulo,
      html_snapshot: draftLibraryItem.htmlSnapshot,
      obs: draftLibraryItem.obs ?? null,
      componente: draftLibraryItem.componente,
      escopo: (draftLibraryItem.escopo as AnaliseLabItemEscopo) || "pagina",
      pagina: draftLibraryItem.pagina || 1,
      paginas: draftLibraryItem.paginas || "",
      resolucao_obrigatoria: Boolean(draftLibraryItem.resolucaoObrigatoria),
    };
    const merged: UpdateAnaliseLabItemPayload = pageScope
      ? {
          ...base,
          escopo: pageScope.escopo,
          pagina: pageScope.pagina,
          paginas: pageScope.paginas,
        }
      : base;
    draftPayloadRef.current = merged;
    const item = await registerDraftItem(merged, false, {
      closePanel: false,
    });
    return item?.id ?? null;
  };

  const syncItemPagesFromMarks = async (
    itemId: number,
    marksForItem: AnaliseLabMark[],
    extraPages: number[] = [],
  ) => {
    const nextItemSpec = itemPagesSpecFromMarks(
      marksForItem,
      itemId,
      extraPages,
    );
    if (!nextItemSpec) return;
    setItemPageSpec(nextItemSpec);
    const itemScope = pagesSpecToItemScope(nextItemSpec, extraPages[0] ?? 1);
    const current = itens.find((i) => i.id === itemId);
    const needsPatch =
      !current ||
      current.escopo !== itemScope.escopo ||
      current.pagina !== itemScope.pagina ||
      (current.paginas || "") !== (itemScope.paginas || "");
    if (!needsPatch) return;
    const res = await updateAnaliseLabItem(ano, osId, itemId, {
      escopo: itemScope.escopo,
      pagina: itemScope.pagina,
      paginas: itemScope.paginas,
    });
    setLocalItens((prev) =>
      (prev ?? itens).map((i) => (i.id === itemId ? res.item : i)),
    );
  };

  const addMark = async (payload: {
    tipo: AnaliseLabMark["tipo"];
    geometria: Record<string, number | string | number[][]>;
    pagina?: number;
  }) => {
    if (selectedItemReadOnly) {
      setActionError("Esta versão é somente leitura. Replique o problema para editá-lo.");
      return;
    }
    setActionBusy(true);
    setActionError(null);
    try {
      const drawnPage = Math.max(1, payload.pagina ?? pageNumero);
      // Com marcas: páginas do problema = só páginas onde há marcas (não mantém
      // a página atual pré-selecionada se não houver marca nela).
      const nextItemSpec = itemPagesSpecFromMarks(
        selectedItemId != null
          ? marks.filter((m) => m.itemId === selectedItemId)
          : [],
        selectedItemId ?? 0,
        [drawnPage],
      );
      setItemPageSpec(nextItemSpec);
      const itemScope = pagesSpecToItemScope(nextItemSpec, drawnPage);

      let itemId: number | null = selectedItemId;
      if (itemId == null) {
        itemId = await ensureItemId(itemScope);
      } else {
        const current = itens.find((i) => i.id === itemId);
        const needsPatch =
          !current ||
          current.escopo !== itemScope.escopo ||
          current.pagina !== itemScope.pagina ||
          (current.paginas || "") !== (itemScope.paginas || "");
        if (needsPatch) {
          const res = await updateAnaliseLabItem(ano, osId, itemId, {
            escopo: itemScope.escopo,
            pagina: itemScope.pagina,
            paginas: itemScope.paginas,
          });
          setLocalItens((prev) =>
            (prev ?? itens).map((i) => (i.id === itemId ? res.item : i)),
          );
        }
      }

      if (itemId == null) {
        setActionError(
          "Selecione ou registre um problema técnico antes de inserir a marca.",
        );
        return;
      }

      const scope = resolveScope();
      let multi = applyAllPages;
      if (!multi && scope.paginas) {
        try {
          multi = parsePageSpec(scope.paginas).length > 1;
        } catch {
          multi = false;
        }
      }
      let markPaginas = applyAllPages ? null : scope.paginas;
      let markPagina = applyAllPages ? 0 : (payload.pagina ?? scope.pagina);
      if (pagePickTarget === "mark") {
        const seed = togglePagePickSpec(pageSpec, drawnPage);
        setPageSpec(seed);
        markPaginas = seed || String(drawnPage);
        markPagina = 1;
        multi = (seed ? parsePageSpec(seed) : [drawnPage]).length > 1;
      }
      const originalFrame = { originLeftMm: 0, originTopMm: 0, originRightMm: 0, originBottomMm: 0 };
      const res = await createAnaliseLabMark(ano, osId, {
        pagina: markPagina,
        paginas: markPaginas,
        tipo: payload.tipo as "offset_corte",
        geometria: { ...payload.geometria, ...originalFrame },
        rotulo: rotulo || null,
        cor,
        espelhar: canEspelharTipo(payload.tipo) && espelhar && multi,
        pagina_origem: drawnPage,
        item_id: itemId,
      });
      setLocalMarks((prev) => [...(prev ?? []), res.mark]);
      setSelectedMarkId(res.mark.id);
      // Como no Figma/Acrobat: após desenhar, a marca nova já fica editável.
      setTool("select");
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao gravar marca.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  // Autosave em segundo plano: sem actionBusy, para não desativar campos durante a digitação.
  // O id vem de quem agendou o salvamento, então trocar de marca no meio não grava na marca errada.
  const handleUpdateMark = async (
    markId: number,
    payload: UpdateAnaliseLabMarkPayload,
  ) => {
    setMarkSaveState("saving");
    setActionError(null);
    try {
      const res = await updateAnaliseLabMark(ano, osId, markId, payload);
      const nextMarks = marksRef.current.map((m) =>
        m.id === markId ? res.mark : m,
      );
      setLocalMarks(nextMarks);
      if (res.mark.itemId) {
        await syncItemPagesFromMarks(
          res.mark.itemId,
          nextMarks.filter((m) => m.itemId === res.mark.itemId),
        );
      }
      setMarkSaveState("saved");
      invalidate();
    } catch (err) {
      setMarkSaveState("error");
      setActionError(
        err instanceof Error ? err.message : "Erro ao atualizar marca.",
      );
    }
  };

  /** Desfazer exclusão: recria a marca com os mesmos dados (ganha id novo). */
  const restoreMark = async (mark: AnaliseLabMark) => {
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await createAnaliseLabMark(ano, osId, {
        pagina: mark.pagina,
        paginas: mark.paginas ?? null,
        tipo: mark.tipo as "offset_corte",
        geometria: mark.geometria,
        rotulo: mark.rotulo ?? null,
        cor: mark.cor as AnaliseLabMarkCor,
        espelhar: Boolean(mark.espelhar),
        pagina_origem: mark.paginaOrigem ?? Math.max(1, mark.pagina),
        item_id: mark.itemId ?? null,
      });
      const nextMarks = [...marksRef.current, res.mark];
      setLocalMarks(nextMarks);
      setSelectedMarkId(res.mark.id);
      setTool("select");
      if (res.mark.itemId) {
        await syncItemPagesFromMarks(
          res.mark.itemId,
          nextMarks.filter((m) => m.itemId === res.mark.itemId),
        );
      }
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao restaurar a marca.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleDeleteMark = async (id: number) => {
    setActionBusy(true);
    try {
      const removed = marks.find((m) => m.id === id);
      await deleteAnaliseLabMark(ano, osId, id);
      if (removed) {
        toast.success(`Marca excluída · ${labelTipo(removed.tipo)}`, {
          label: "Desfazer",
          onClick: () => void restoreMark(removed),
        });
      }
      const nextMarks = marksRef.current.filter((m) => m.id !== id);
      setLocalMarks(nextMarks);
      if (selectedMarkId === id) setSelectedMarkId(null);
      if (removed?.itemId) {
        const remaining = nextMarks.filter((m) => m.itemId === removed.itemId);
        if (remaining.length > 0) {
          await syncItemPagesFromMarks(removed.itemId, remaining);
        }
      }
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao excluir marca.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const nudgeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Atalhos das marcas: Delete/Backspace exclui (com Desfazer), Esc solta a seleção
  // ou cancela a ferramenta, setas movem 0,5 mm (Shift: 5 mm).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      if (isTypingTarget(e.target)) return;
      if (e.key === "Escape") {
        if (tool !== "select") {
          setTool("select");
          e.preventDefault();
        } else if (selectedMarkId != null) {
          setSelectedMarkId(null);
          e.preventDefault();
        }
        return;
      }
      if (!selectedMark || selectedItemReadOnly || actionBusy) return;
      if (!inspectMarks.some((m) => m.id === selectedMark.id)) return;
      if (e.key === "Delete" || e.key === "Backspace") {
        e.preventDefault();
        e.stopImmediatePropagation();
        void handleDeleteMark(selectedMark.id);
        return;
      }
      const step = e.shiftKey ? 5 : 0.5;
      const delta =
        e.key === "ArrowLeft" ? [-step, 0]
        : e.key === "ArrowRight" ? [step, 0]
        : e.key === "ArrowUp" ? [0, -step]
        : e.key === "ArrowDown" ? [0, step]
        : null;
      if (!delta) return;
      const geometria = nudgeMarkGeometry(selectedMark, delta[0]!, delta[1]!);
      if (!geometria) return;
      // Com marca selecionada, setas movem a marca em vez de trocar de página.
      e.preventDefault();
      e.stopImmediatePropagation();
      const id = selectedMark.id;
      // Move na tela na hora; grava uma vez quando as setas param.
      setLocalMarks(marksRef.current.map((m) => (m.id === id ? { ...m, geometria } : m)));
      if (nudgeTimerRef.current) clearTimeout(nudgeTimerRef.current);
      nudgeTimerRef.current = setTimeout(() => {
        const latest = marksRef.current.find((m) => m.id === id);
        if (latest) void handleUpdateMark(id, { geometria: latest.geometria });
      }, 400);
    };
    // Captura: roda antes dos atalhos do inspetor (setas = trocar de página).
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  });

  const handleDeleteItem = async (id: number) => {
    setActionBusy(true);
    try {
      await deleteAnaliseLabItem(ano, osId, id);
      setLocalItens((prev) => (prev ?? []).filter((i) => i.id !== id));
      setLocalMarks((prev) =>
        (prev ?? []).filter((m) => m.itemId !== id),
      );
      if (selectedItemId === id) setSelectedItemId(null);
      if (
        selectedMarkId != null &&
        marks.find((m) => m.id === selectedMarkId)?.itemId === id
      ) {
        setSelectedMarkId(null);
      }
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao excluir item.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleMoveItemComponent = async (
    itemId: number,
    componente: string,
  ) => {
    const before = itens;
    setLocalItens((prev) =>
      (prev ?? itens).map((i) =>
        i.id === itemId ? { ...i, componente } : i,
      ),
    );
    setActionBusy(true);
    try {
      const res = await updateAnaliseLabItem(ano, osId, itemId, { componente });
      setLocalItens((prev) =>
        (prev ?? []).map((i) => (i.id === itemId ? res.item : i)),
      );
      invalidate();
    } catch (err) {
      setLocalItens(before);
      setActionError(
        err instanceof Error ? err.message : "Erro ao mover item.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleReorderItems = async (orderedIds: number[]) => {
    const before = itens;
    const orderMap = new Map(orderedIds.map((id, idx) => [id, idx + 1]));
    setLocalItens((prev) =>
      (prev ?? itens)
        .map((i) =>
          orderMap.has(i.id) ? { ...i, ordem: orderMap.get(i.id)! } : i,
        )
        .sort((a, b) => (a.ordem || 0) - (b.ordem || 0) || a.id - b.id),
    );
    setActionBusy(true);
    try {
      const res = await reorderAnaliseLabItems(ano, osId, orderedIds);
      setLocalItens(res.itens);
      invalidate();
    } catch (err) {
      setLocalItens(before);
      setActionError(
        err instanceof Error ? err.message : "Erro ao reordenar itens.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleToggleResolucao = async (itemId: number, next: boolean) => {
    const before = itens;
    setLocalItens((prev) =>
      (prev ?? itens).map((i) =>
        i.id === itemId ? { ...i, resolucaoObrigatoria: next } : i,
      ),
    );
    setActionBusy(true);
    try {
      const res = await updateAnaliseLabItem(ano, osId, itemId, {
        resolucao_obrigatoria: next,
      });
      setLocalItens((prev) =>
        (prev ?? []).map((i) => (i.id === itemId ? res.item : i)),
      );
      invalidate();
    } catch (err) {
      setLocalItens(before);
      setActionError(
        err instanceof Error
          ? err.message
          : "Erro ao atualizar resolução obrigatória.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleToggleCorrigido = async (itemId: number, next: boolean) => {
    const before = itens;
    setLocalItens((prev) =>
      (prev ?? itens).map((i) =>
        i.id === itemId
          ? {
              ...i,
              corrigidoSefoc: next,
              obsCorrecaoSefoc: next ? i.obsCorrecaoSefoc : null,
            }
          : i,
      ),
    );
    setActionBusy(true);
    try {
      const res = await updateAnaliseLabItem(ano, osId, itemId, {
        corrigido_sefoc: next,
        ...(next ? {} : { obs_correcao_sefoc: null }),
      });
      setLocalItens((prev) =>
        (prev ?? []).map((i) => (i.id === itemId ? res.item : i)),
      );
      invalidate();
    } catch (err) {
      setLocalItens(before);
      setActionError(
        err instanceof Error ? err.message : "Erro ao marcar corrigido.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleReplicateItems = async (args: {
    itemIds: number[];
    copiarMarcas: boolean;
  }) => {
    setActionBusy(true);
    try {
      const res = await replicateAnaliseLabItems(ano, osId, {
        item_ids: args.itemIds,
        copiar_marcas: args.copiarMarcas,
      });
      setLocalItens((prev) => [...(prev ?? itens), ...res.items]);
      setReplicateVersao(null);
      if (args.copiarMarcas) {
        setLocalMarks(null);
      }
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao replicar itens.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const balloonGutter = useMemo(() => {
    if (typeof window === "undefined") return 320;
    return Math.min(360, Math.max(260, Math.round(window.innerWidth * 0.28)));
  }, []);

  const occurrences = useMemo(() => {
    if (!selectedItem) return [];
    return itemOccurrences(selectedItem, pages, parsePageSpec);
  }, [selectedItem, pages]);

  useEffect(() => {
    setOccurrenceIndex(0);
  }, [selectedItemId]);

  useEffect(() => {
    setDismissedBalloonIds([]);
  }, [currentPage, tab]);

  useEffect(() => {
    if (!selectedItem || !occurrences.length || tab !== "inspecao") return;
    const page = occurrences[occurrenceIndex];
    if (page) goToPage(page);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [occurrenceIndex, selectedItemId]);

  const selectItem = (id: number) => {
    if (actionBusy) return;
    if (id !== selectedItemId || draftLibraryItem) {
      if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
        return;
      }
    }
    panelDirtyRef.current = false;
    setDraftLibraryItem(null);
    draftPayloadRef.current = null;
    draftProvidenciasRef.current = null;
    setSelectedItemId(id);
    setSelectedMarkId(null);
    setTool("select");
    setPagePickTarget(null);
    const item = itens.find((i) => i.id === id);
    if (item) {
      setItemPageSpec(
        item.paginas || (item.pagina > 0 ? String(item.pagina) : ""),
      );
      const occ = itemOccurrences(item, pages, parsePageSpec);
      if (occ[0]) goToPage(occ[0]);
      setOccurrenceIndex(0);
    }
  };

  const itemListProps = {
    items: itens,
    currentVersaoLabel: session?.versaoLabel,
    versions: osVersions,
    versionPdfPerFile,
    produto,
    pages,
    modo: session?.modo || "capa_miolo",
    sessionFontes: session?.fontes ?? null,
    selectedId: selectedItemId,
    onSelect: (id: number) => {
      setSidebarOverlayOpen(false);
      selectItem(id);
    },
    onDelete: (id: number) => void handleDeleteItem(id),
    onMoveComponent: (itemId: number, componente: string) =>
      void handleMoveItemComponent(itemId, componente),
    onReorder: (ids: number[]) => void handleReorderItems(ids),
    onToggleResolucao: (itemId: number, next: boolean) =>
      void handleToggleResolucao(itemId, next),
    onToggleCorrigido: (itemId: number, next: boolean) =>
      void handleToggleCorrigido(itemId, next),
    onReplicateItem: (itemId: number) =>
      void handleReplicateItems({ itemIds: [itemId], copiarMarcas: false }),
    onReplicateVersion: (versaoLabel: string) => setReplicateVersao(versaoLabel),
    busy: actionBusy,
  };

  const allPagesSpec = useMemo(() => {
    const nums = pages.map((p) => p.page).filter((n) => n >= 1);
    return formatPageSpec(nums);
  }, [pages]);

  /** Escopo de páginas do problema aberto — usado por "Todas as páginas" da marca. */
  const markAllPagesSpec = useMemo(() => {
    const panelItem =
      selectedItem ??
      (draftLibraryItem
        ? {
            escopo: draftLibraryItem.escopo,
            pagina: draftLibraryItem.pagina,
            paginas: draftLibraryItem.paginas,
            componente: draftLibraryItem.componente,
          }
        : null);
    if (!panelItem) return "";
    return formatPageSpec(itemOccurrences(panelItem, pages, parsePageSpec));
  }, [selectedItem, draftLibraryItem, pages]);

  const selectMarkFromCanvas = (id: number) => {
    if (actionBusy) return;
    const mark = marks.find((m) => m.id === id);
    if (mark?.itemId != null && mark.itemId !== selectedItemId) {
      if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
        return;
      }
      panelDirtyRef.current = false;
      setSelectedItemId(mark.itemId);
      setDraftLibraryItem(null);
      const item = itens.find((i) => i.id === mark.itemId);
      setItemPageSpec(item?.paginas || (item && item.pagina > 0 ? String(item.pagina) : ""));
    }
    setSelectedMarkId(id);
    setPagePickTarget(null);
    setTool("select");
  };

  const folhearVersionItems = useMemo(
    () =>
      itemsForCurrentLabVersion(
        itens,
        session?.versaoLabel || "",
        osVersions,
      ),
    [itens, osVersions, session?.versaoLabel],
  );
  const folhearBalloonItems = useMemo(
    () =>
      folhearVersionItems.filter((i) => !clientDisregardedIds.includes(i.id)),
    [clientDisregardedIds, folhearVersionItems],
  );
  const folhearItemIds = useMemo(
    () => new Set(folhearVersionItems.map((i) => i.id)),
    [folhearVersionItems],
  );
  const folhearMarks = useMemo(
    () =>
      marks.filter((m) => m.itemId != null && folhearItemIds.has(m.itemId)),
    [folhearItemIds, marks],
  );

  /** Maior profundidade de sangria gravada — define a folga do Folhear. */
  const maxSangriaMm = folhearMarks.reduce((max, m) => {
    if (m.tipo !== "sangria") return max;
    const from = Number(
      (m.geometria as { fromMm?: number } | null)?.fromMm ?? 0,
    );
    return Math.max(max, Math.abs(Number.isFinite(from) ? from : 0));
  }, 0);

  const firstPageMeta = pages[0];
  const bleedFraction =
    maxSangriaMm > 0 && firstPageMeta
      ? Math.min(
          0.2,
          maxSangriaMm /
            Math.max(1, pageSizeMm(firstPageMeta.widthPt, 0).widthMm),
        )
      : 0;

  const renderPageOverlay = (
    page: {
      page: number;
      width: number;
      height: number;
      widthPt: number;
      heightPt: number;
    },
    size: { width: number; height: number },
  ) => {
    const { widthMm, heightMm } = pageSizeMm(page.widthPt, page.heightPt);
    const meta = pages.find((entry) => entry.page === page.page);
    const cropFrame = markCropFrame(meta);
    return (
      <div
        className="pointer-events-none absolute"
        style={{ inset: 0 }}
      >
        <LabWatermark text={watermarks.get(meta?.sourcePath ?? "")} />
        <AnaliseLabMarksLayer
          marks={folhearMarks}
          pageNumber={page.page}
          pageWidthMm={widthMm}
          pageHeightMm={heightMm}
          displayWidth={size.width}
          displayHeight={size.height}
          includeMedidas={false}
          selectedMarkId={selectedMarkId}
          bleedMm={maxSangriaMm}
          cropFrame={cropFrame}
        />
      </div>
    );
  };

  const pickedPages = (() => {
    if (!pagePickTarget) return [];
    const spec = pagePickTarget === "item" ? itemPageSpec : pageSpec;
    try {
      return spec.trim() ? parsePageSpec(spec) : [];
    } catch {
      return [];
    }
  })();

  const flushMarkScope = (markId: number, spec: string, markTipo: string) => {
    if (markScopeTimerRef.current) clearTimeout(markScopeTimerRef.current);
    markScopeTimerRef.current = setTimeout(() => {
      void (async () => {
        try {
          let pageCount = 0;
          try {
            pageCount = spec.trim() ? parsePageSpec(spec).length : 0;
          } catch {
            pageCount = 0;
          }
          const res = await updateAnaliseLabMark(ano, osId, markId, {
            pagina: 1,
            paginas: spec || null,
            espelhar:
              canEspelharTipo(markTipo) && espelhar && pageCount > 1,
          });
          setLocalMarks((prev) =>
            (prev ?? []).map((m) => (m.id === markId ? res.mark : m)),
          );
          invalidate();
        } catch (err) {
          setActionError(
            err instanceof Error
              ? err.message
              : "Erro ao atualizar páginas da marca.",
          );
          invalidate();
        }
      })();
    }, 300);
  };

  const togglePickPage = (page: number) => {
    if (!pagePickTarget) return;
    if (pagePickTarget === "item") {
      setItemPageSpec((prev) => togglePagePickSpec(prev, page));
      return;
    }
    const next = togglePagePickSpec(pageSpec, page);
    setPageSpec(next);
    if (selectedMarkId != null) {
      const mark = marks.find((m) => m.id === selectedMarkId);
      if (mark) {
        setLocalMarks((prev) =>
          (prev ?? []).map((m) =>
            m.id === selectedMarkId
              ? { ...m, pagina: 1, paginas: next || null }
              : m,
          ),
        );
        flushMarkScope(selectedMarkId, next, mark.tipo);
      }
    }
  };

  const itemPagePickProps = {
    pageSpecOverride: itemPageSpec,
    onPageSpecChange: (spec: string) => {
      setItemPageSpec(spec);
    },
    pagePickActive: pagePickTarget === "item",
    onTogglePagePick: () => {
      setPagePickTarget((prev) => (prev === "item" ? null : "item"));
    },
    allPagesSpec,
  };

  const toggleMarkPagePick = () => {
    setPagePickTarget((prev) => {
      if (prev === "mark") return null;
      setApplyAllPages(false);
      return "mark";
    });
  };

  const markToolsProps = {
    tool,
    onToolChange: setTool,
    edge,
    onEdgeChange: setEdge,
    offsetMm,
    onOffsetMmChange: setOffsetMm,
    fromMm,
    onFromMmChange: setFromMm,
    sangriaMm,
    onSangriaMmChange: setSangriaMm,
    applyAllPages,
    onApplyAllPagesChange: (v: boolean) => {
      setApplyAllPages(v);
      if (v && pagePickTarget === "mark") setPagePickTarget(null);
    },
    pageSpec,
    onPageSpecChange: setPageSpec,
    pagePickActive: pagePickTarget === "mark",
    onTogglePagePick: toggleMarkPagePick,
    espelhar,
    onEspelharChange: setEspelhar,
    cor,
    onCorChange: setCor,
    rotulo,
    onRotuloChange: setRotulo,
    espessura,
    onEspessuraChange: setEspessura,
    busy: actionBusy,
    onAddFaixa: () =>
      void addMark({
        tipo: "faixa",
        geometria: { edge, fromMm, toMm: offsetMm },
        pagina: pageNumero,
      }),
    onAddSangriaAll: () =>
      void addMark({
        tipo: "sangria",
        geometria: {
          edge: "all",
          fromMm: -Math.abs(sangriaMm || 5),
          toMm: 0,
          alongFromMm: 0,
          alongToMm: 0,
        },
        pagina: pageNumero,
      }),
  };

  const problemPanelOpen = Boolean(selectedItem || draftLibraryItem);

  const folhearModo = normalizeFolhearModo(
    session?.folhearModo,
    session?.modo,
  );

  const clientPreviewItems = useMemo(
    () =>
      labItemsToClientItems(folhearVersionItems, {
        disregardedIds: new Set(clientDisregardedIds),
        uploadedComponents: new Set(clientUploadedComponents),
        pages,
        modo: session?.modo || "capa_miolo",
      }),
    [
      folhearVersionItems,
      clientDisregardedIds,
      clientUploadedComponents,
      pages,
      session?.modo,
    ],
  );

  const closeProblemPanel = () => {
    if (actionBusy) return;
    if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
      return;
    }
    panelDirtyRef.current = false;
    setSelectedItemId(null);
    setDraftLibraryItem(null);
    draftPayloadRef.current = null;
    draftProvidenciasRef.current = null;
    setTool("select");
    setSelectedMarkId(null);
    setPagePickTarget((prev) => (prev === "item" ? null : prev));
  };

  const statusNotice =
    !showPicker && renderReady
      ? [
          staleMarksCount > 0
            ? `${staleMarksCount} marca${staleMarksCount === 1 ? "" : "s"} com outra configuração de corte.`
            : "",
          ...labWarnings,
        ]
          .filter(Boolean)
          .join(" ")
      : "";

  const sidebarDocked = isXl && !sidebarCollapsed;
  // Sobreposição nunca cobre o documento durante a seleção de páginas.
  const sidebarFloating = !isXl && sidebarOverlayOpen && !pagePickTarget;
  const closeSidebar = () => {
    if (isXl) setSidebarCollapsed(true);
    else setSidebarOverlayOpen(false);
  };
  const sidebarAside = (
    <aside className="flex w-[320px] shrink-0 flex-col border-r border-sagra-border bg-white xl:w-[280px] 2xl:w-[320px]">
      <div
        className={
          libraryCollapsed
            ? "shrink-0 border-b border-sagra-border p-2"
            : "flex min-h-0 flex-1 flex-col overflow-hidden border-b border-sagra-border p-2"
        }
      >
        <AnaliseLabLibrary
          busy={actionBusy}
          onRegister={(p) => {
            setSidebarOverlayOpen(false);
            openLibraryDraft(p);
          }}
          collapsed={libraryCollapsed}
          onToggleCollapsed={() => setLibraryCollapsed((v) => !v)}
          headerAction={
            <button
              type="button"
              title="Recolher painel"
              aria-label="Recolher painel da biblioteca e dos problemas"
              onClick={closeSidebar}
              className="inline-flex size-7 items-center justify-center rounded text-neutral-500 hover:bg-neutral-100 hover:text-neutral-800"
            >
              <PanelLeftClose className="size-4" aria-hidden />
            </button>
          }
        />
      </div>
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="shrink-0 border-b border-sagra-border px-2 py-1.5 text-xs font-semibold uppercase tracking-wide text-neutral-600">
          Problemas registrados
        </div>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-2">
          {alerts.map((file) => <FileReviewAlert key={file} fileName={file} />)}
          <AnaliseLabItemList {...itemListProps} />
        </div>
      </div>
    </aside>
  );
  const sidebarRail = (
    <div className="flex w-12 shrink-0 flex-col items-center gap-2 border-r border-sagra-border bg-white py-2">
      <button
        type="button"
        title="Mostrar biblioteca e problemas"
        aria-label="Mostrar biblioteca e problemas"
        aria-expanded={sidebarFloating}
        onClick={() =>
          isXl ? setSidebarCollapsed(false) : setSidebarOverlayOpen(true)
        }
        className="inline-flex size-8 items-center justify-center rounded text-neutral-600 hover:bg-neutral-100"
      >
        <PanelLeftOpen className="size-4" aria-hidden />
      </button>
      <span className="rotate-180 text-xs font-semibold uppercase tracking-wide text-neutral-500 [writing-mode:vertical-rl]">
        Problemas ({itens.length})
      </span>
    </div>
  );

  const markCreateSlot =
    tool !== "select" ? (
      <AnaliseLabMarkCreateOptions
        {...markToolsProps}
        className="flex flex-wrap items-center gap-1.5 rounded border border-sagra-border bg-white p-1.5"
      />
    ) : null;

  return (
    // A raiz do app tem overflow:hidden; a rolagem horizontal abaixo de 1024 px fica aqui.
    <div className="h-dvh overflow-x-auto overflow-y-hidden">
    <div className="flex h-full min-w-[1024px] flex-col overflow-hidden bg-sagra-bg text-sagra-text">
      {pendingRegister && !draftLibraryItem ? (
        <div role="status" className="flex flex-wrap items-center gap-2 bg-amber-100 p-2 text-sm text-amber-950">
          <span>Há um registro cuja resposta não foi confirmada.</span>
          <button type="button" disabled={actionBusy} className="rounded bg-white px-2 py-1" onClick={async () => {
            setActionBusy(true);
            setActionError(null);
            try {
              let result = await registerAnaliseLabItem(ano, osId, pendingRegister);
              if (result.needsConfirm && result.splitPreview) {
                const lines = Object.entries(result.splitPreview).map(([component, pages]) => `${component}: ${pages}`).join("\n");
                if (!window.confirm(`Este escopo atinge Capa e Miolo. Registrar dois problemas?\n\n${lines}`)) return;
                const confirmed = { ...pendingRegister, confirm_split: true };
                sessionStorage.setItem(pendingRegisterKey, JSON.stringify(confirmed));
                setPendingRegister(confirmed);
                result = await registerAnaliseLabItem(ano, osId, confirmed);
              }
              if (!result.needsConfirm) {
                sessionStorage.removeItem(pendingRegisterKey);
                setPendingRegister(null);
                invalidate();
              }
            } catch (err) {
              setActionError(err instanceof Error ? err.message : "Erro ao verificar o registro.");
            } finally {
              setActionBusy(false);
            }
          }}>Verificar registro</button>
        </div>
      ) : null}
      <header className="flex h-14 shrink-0 items-center gap-3 bg-secondary-blue px-3 text-white shadow-md sm:h-16 sm:px-4">
        <img
          src={logoUrl}
          alt="DEAPA"
          className="h-8 w-auto shrink-0 object-contain sm:h-10"
        />
        <FlaskConical className="hidden size-5 shrink-0 text-primary-green sm:block" aria-hidden />
        <div className="min-w-0 flex-1">
          <h1
            className="truncate text-sm font-semibold tracking-wide sm:text-base"
            title={`Análise Lab — OS ${osId}/${ano}${session?.versaoLabel ? ` · ${session.versaoLabel}` : ""}`}
          >
            Análise Lab — OS {osId}/{ano}
            {session?.versaoLabel ? ` · ${session.versaoLabel}` : ""}
            {renderInFlight ? (
              <span className="ml-2 inline-block rounded bg-sky-300/90 px-1.5 py-0.5 text-xs font-bold uppercase tracking-wide text-secondary-blue">
                Gerando
              </span>
            ) : null}
          </h1>
          {info && (info.titulo || info.produto) ? (
            <p
              className="truncate text-xs text-white/70"
              title={[info.titulo, info.produto].filter(Boolean).join(" · ")}
            >
              {[info.titulo, info.produto].filter(Boolean).join(" · ")}
            </p>
          ) : null}
        </div>
        {hasSession && !showPicker ? (
          <div className="flex shrink-0 items-center gap-1.5">
            {/* Abas de visualização em controle segmentado, separadas das ações. */}
            <div
              role="tablist"
              aria-label="Modo de visualização"
              className="flex rounded-md bg-white/10 p-0.5"
            >
            <button
              type="button"
              role="tab"
              aria-selected={tab === "inspecao"}
              onClick={() => {
                if (tab !== "inspecao" && panelDirtyRef.current && !confirmDiscardUnsavedChanges()) return;
                setPageNonce((n) => n + 1);
                setTab("inspecao");
              }}
              className={tab === "inspecao" ? headerTabActive : headerTabIdle}
            >
              <ScanSearch className="mr-1 inline size-4" aria-hidden />
              Inspeção
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === "folhear"}
              onClick={() => {
                if (tab !== "folhear" && panelDirtyRef.current && !confirmDiscardUnsavedChanges()) return;
                if (tab !== "folhear") panelDirtyRef.current = false;
                setPageNonce((n) => n + 1);
                setCropOpen(false);
                setCoverOpen(false);
                setTab("folhear");
              }}
              className={tab === "folhear" ? headerTabActive : headerTabIdle}
            >
              <BookOpen className="mr-1 inline size-4" aria-hidden />
              Folhear
            </button>
            </div>
            <span className="mx-1 h-6 w-px bg-white/25" aria-hidden />
            <button
              type="button"
              disabled={actionBusy || renderInFlight || !itens.length}
              onClick={() => {
                if (panelDirtyRef.current) {
                  setActionError("Salve ou descarte as alterações do problema antes de concluir.");
                  return;
                }
                setConcluirOpen(true);
              }}
              className="rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10 disabled:opacity-50"
            >
              <CheckCircle2 className="mr-1 inline size-4" aria-hidden />
              Concluir
            </button>
            <button
              type="button"
              disabled={actionBusy || renderInFlight}
              onClick={() => {
                if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) return;
                panelDirtyRef.current = false;
                setPickerVersion(session?.versaoLabel);
                setPickerOpen(true);
              }}
              title="Trocar arquivo"
              aria-label="Trocar arquivo"
              className="inline-flex items-center rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10 disabled:opacity-50"
            >
              <FileSymlink className="size-4 xl:mr-1" aria-hidden />
              {/* Abaixo de 1280 px fica só o ícone, para o título ter espaço. */}
              <span className="hidden xl:inline">Trocar arquivo</span>
            </button>
          </div>
        ) : null}
      </header>

      {cropError ? <p role="status" className="bg-amber-100 p-2 text-sm text-amber-950">{cropError}</p> : null}
      {/* Erro de ação tem prioridade sobre os avisos dispensáveis. */}
      {actionError ? (
        <div
          role="alert"
          className="flex shrink-0 items-center justify-center gap-2 border-b border-red-200 bg-red-50 px-4 py-2 text-sm text-sagra-danger"
        >
          <span>{actionError}</span>
          <button
            type="button"
            title="Fechar aviso"
            aria-label="Fechar aviso"
            onClick={() => setActionError(null)}
            className="inline-flex size-7 shrink-0 items-center justify-center rounded hover:bg-red-100"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
      ) : statusNotice && statusNotice !== dismissedNotice ? (
        <div
          role="status"
          className="flex shrink-0 items-center justify-center gap-2 border-b border-amber-200 bg-amber-50 px-4 py-2 text-sm text-amber-900"
        >
          <span>{statusNotice}</span>
          <button
            type="button"
            title="Dispensar aviso"
            aria-label="Dispensar aviso"
            onClick={() => setDismissedNotice(statusNotice)}
            className="inline-flex size-7 shrink-0 items-center justify-center rounded hover:bg-amber-100"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
      ) : null}

      <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
        {session && newer && !showPicker && !checkingFiles ? (
          <div role="status" className="flex items-center gap-2 border-b bg-white p-2 text-sm">
            <span>Os arquivos da versão v{newer.version} estão prontos.</span>
            <button type="button" className="sagra-btn sagra-btn--outline sagra-btn--sm" onClick={() => {
              if (!panelDirtyRef.current || confirmDiscardUnsavedChanges()) {
                setPickerVersion(newer.label);
                setPickerOpen(true);
              }
            }}>Ver nova versão</button>
          </div>
        ) : null}
        {infoQuery.isLoading ? (
          <Centered>
            <Loader2 className="size-8 animate-spin text-primary-green" aria-hidden />
            <p className="text-sm text-neutral-600">Carregando…</p>
          </Centered>
        ) : null}

        {infoQuery.isError ? (
          <Centered>
            <p className="text-sm text-sagra-danger">
              {infoQuery.error instanceof Error
                ? infoQuery.error.message
                : "Erro ao carregar."}
            </p>
            <button
              type="button"
              onClick={() => void infoQuery.refetch()}
              className="inline-flex items-center gap-1 rounded border border-sagra-border bg-white px-3 py-1.5 text-xs"
            >
              <RefreshCw className="size-3.5" aria-hidden />
              Tentar novamente
            </button>
          </Centered>
        ) : null}

        {info && showPicker && (checkingFiles || selection) ? (
          <Centered>Identificando os arquivos da análise…</Centered>
        ) : info && showPicker ? (
          <div className="min-h-0 flex-1 overflow-auto">
          <AnaliseLabPreparedPreview key={`${ano}:${osId}`} ano={ano} osId={osId} onActivate={!hasSession ? () => {
            setPickerOpen(false);
            invalidate();
          } : undefined} />
          {preparedQuery.isFetched ? <AnaliseLabSourcePicker
            ano={ano}
            osId={osId}
            saving={actionBusy}
            availableVersions={osVersions}
            versionFiles={versionPdfPerFile}
            initialVersaoLabel={pickerVersion ?? session?.versaoLabel ?? latest?.label}
            initialModo={
              session?.modo === "capa_miolo" ? "capa_miolo" : "unico"
            }
            initialFontes={pickerSession?.fontes ?? null}
            initialArquivoUnico={pickerSession?.arquivoUnico}
            initialArquivoCapa={pickerSession?.arquivoCapa}
            initialArquivoMiolo={pickerSession?.arquivoMiolo}
            initialFolhearModo={
              session?.folhearModo === "flipbook" ||
              session?.folhearModo === "folhas"
                ? session.folhearModo
                : null
            }
            onGenerateStarted={handleGenerateStarted}
            onGenerate={(p) => void handleGenerate(p)}
          /> : null}
          </div>
        ) : null}

        {info && !showPicker && (hasSession || optimisticGenerating) ? (
          <>
            {renderInFlight && pages.length === 0 ? (
              <Centered>
                <Loader2 className="size-8 animate-spin text-primary-green" aria-hidden />
                <p className="text-sm text-neutral-600">
                  {optimisticGenerating && !isInFlight(renderStatus)
                    ? queueLabel || "Iniciando a geração do laboratório…"
                    : "Gerando páginas em segundo plano…"}
                </p>
                {queueLabel && preparedQuery.data?.revisoes[0]?.Catalogo && (
                  <AnaliseLabPreparedPreview ano={ano} osId={osId} />
                )}
                {progressLabel ? (
                  <p className="text-xs font-medium text-neutral-700">
                    {progressLabel}
                  </p>
                ) : null}
              </Centered>
            ) : null}

            {renderInFlight && pages.length > 0 ? (
              <p className="shrink-0 border-b border-sky-200 bg-sky-50 px-4 py-2 text-center text-sm text-sky-950">
                {queueLabel || "Gerando páginas"}
                {progressLabel ? ` — ${progressLabel}` : "…"}
                {" · "}
                {pages.length} já disponível
                {pages.length === 1 ? "" : "eis"}
              </p>
            ) : null}

            {renderError ? (
              <Centered>
                <p className="text-sm text-sagra-danger">{renderError}</p>
                <button
                  type="button"
                  disabled={actionBusy}
                      onClick={() => {
                    void (async () => {
                      setActionBusy(true);
                      try {
                        await reprocessAnaliseLab(ano, osId);
                        setOptimisticGenerating(true);
                        invalidate();
                        await kickoffClientRender();
                      } catch (err) {
                        setActionError(
                          err instanceof Error
                            ? err.message
                            : "Erro ao reprocessar.",
                        );
                      } finally {
                        setActionBusy(false);
                      }
                    })();
                  }}
                  className="rounded border border-sagra-border bg-white px-3 py-1.5 text-xs"
                >
                  Tentar novamente
                </button>
              </Centered>
            ) : null}

            {!renderError && !manifestQuery.data && manifestQuery.isLoading && !renderInFlight ? (
              <Centered>
                <Loader2 className="size-8 animate-spin text-primary-green" aria-hidden />
                <p className="text-sm text-neutral-600">Carregando visualização…</p>
              </Centered>
            ) : null}

            {!renderError && bookManifest && pages.length > 0 ? (
              <div className="relative flex min-h-0 flex-1 overflow-hidden">
                {tab === "inspecao" ? (
                  <>
                    {sidebarDocked ? sidebarAside : sidebarRail}
                    {sidebarFloating ? (
                      <>
                        <div
                          className="absolute inset-0 z-40 bg-black/20"
                          aria-hidden
                          onClick={() => setSidebarOverlayOpen(false)}
                        />
                        <div className="absolute inset-y-0 left-0 z-50 flex shadow-xl">
                          {sidebarAside}
                        </div>
                      </>
                    ) : null}

                    {draftLibraryItem ? (
                      <AnaliseLabItemPanel
                        item={draftLibraryItem}
                        mode="register"
                        marks={marks}
                        busy={actionBusy}
                        onClose={() => {
                          if (
                            panelDirtyRef.current &&
                            !confirmDiscardUnsavedChanges()
                          ) {
                            return;
                          }
                          panelDirtyRef.current = false;
                          setDraftLibraryItem(null);
                          draftPayloadRef.current = null;
                          draftProvidenciasRef.current = null;
                          if (pagePickTarget === "item") setPagePickTarget(null);
                        }}
                        onDirtyChange={(dirty) => {
                          panelDirtyRef.current = dirty;
                        }}
                        onSave={(p) => void registerDraftItem(p)}
                        onSaveProvidencias={(rows) => {
                          draftProvidenciasRef.current = rows;
                        }}
                        onProvidenciasChange={(rows) => {
                          draftProvidenciasRef.current = rows;
                        }}
                        onPayloadChange={(p) => {
                          draftPayloadRef.current = p;
                        }}
                        tool={tool}
                        onToolChange={setTool}
                        markToolsSlot={markCreateSlot}
                        selectedMark={selectedMark}
                        markAllPagesSpec={markAllPagesSpec}
                        onUpdateMark={(id, p) => void handleUpdateMark(id, p)}
                        markSaveState={markSaveState}
                        onDeleteSelectedMark={() => {
                          if (selectedMark)
                            void handleDeleteMark(selectedMark.id);
                        }}
                        {...itemPagePickProps}
                      />
                    ) : selectedItem && selectedItemReadOnly ? (
                      <aside className="flex w-[420px] max-w-[38vw] shrink-0 flex-col gap-3 overflow-y-auto border-r border-sagra-border bg-white p-3">
                        <div className="flex justify-between gap-2"><strong>{selectedItem.titulo}</strong><button type="button" onClick={closeProblemPanel}>Fechar</button></div>
                        <p className="text-xs text-neutral-600">Versão anterior · somente leitura. Replique o problema para editá-lo.</p>
                        <AnaliseHtmlViewer html={selectedItem.htmlSnapshot || ""} />
                        {selectedItem.obs ? <p className="text-sm">{selectedItem.obs}</p> : null}
                      </aside>
                    ) : selectedItem ? (
                      <AnaliseLabItemPanel
                        item={toPanelModel(selectedItem)}
                        mode="edit"
                        marks={inspectMarks}
                        busy={actionBusy}
                        {...itemPagePickProps}
                        tool={tool}
                        onToolChange={setTool}
                        markToolsSlot={markCreateSlot}
                        selectedMark={selectedMark}
                        markAllPagesSpec={markAllPagesSpec}
                        onUpdateMark={(id, p) => void handleUpdateMark(id, p)}
                        markSaveState={markSaveState}
                        onDeleteSelectedMark={() => {
                          if (selectedMark)
                            void handleDeleteMark(selectedMark.id);
                        }}
                        onClose={closeProblemPanel}
                        onDirtyChange={(dirty) => {
                          if (dirty && !panelDirtyRef.current) {
                            itemEditRevisionRef.current = { id: selectedItem.id, revision: selectedItem.edicaoVersao };
                          }
                          if (!dirty) itemEditRevisionRef.current = null;
                          panelDirtyRef.current = dirty;
                        }}
                        onDelete={() => void handleDeleteItem(selectedItem.id)}
                        onUnlinkMark={(markId) => {
                          void (async () => {
                            setActionBusy(true);
                            try {
                              const res = await updateAnaliseLabMark(
                                ano,
                                osId,
                                markId,
                                { item_id: null },
                              );
                              const prevItemId = marks.find(
                                (m) => m.id === markId,
                              )?.itemId;
                              const nextMarks = (localMarks ?? marks).map((m) =>
                                m.id === markId ? res.mark : m,
                              );
                              setLocalMarks(nextMarks);
                              if (prevItemId) {
                                const remaining = nextMarks.filter(
                                  (m) => m.itemId === prevItemId,
                                );
                                if (remaining.length > 0) {
                                  await syncItemPagesFromMarks(
                                    prevItemId,
                                    remaining,
                                  );
                                }
                              }
                              invalidate();
                            } catch (err) {
                              setActionError(
                                err instanceof Error
                                  ? err.message
                                  : "Erro ao desvincular marca.",
                              );
                            } finally {
                              setActionBusy(false);
                            }
                          })();
                        }}
                        onDeleteMark={(id) => void handleDeleteMark(id)}
                        onSave={(p) => {
                          const pending = draftProvidenciasRef.current;
                          void (async () => {
                            setActionBusy(true);
                            try {
                              const res = await saveAnaliseLabItemComProvidencias(
                                ano,
                                osId,
                                selectedItem.id,
                                p,
                                draftsToProvidenciasPayload(pending ?? []),
                                itemEditRevisionRef.current?.id === selectedItem.id
                                  ? itemEditRevisionRef.current.revision : selectedItem.edicaoVersao,
                              );
                              const nextItem = res.item;
                              setLocalItens((prev) =>
                                (prev ?? []).map((i) =>
                                  i.id === selectedItem.id ? nextItem : i,
                                ),
                              );
                              draftProvidenciasRef.current = null;
                              panelDirtyRef.current = false;
                              invalidate();
                              closeProblemPanel();
                            } catch (err) {
                              setActionError(
                                err instanceof Error
                                  ? err.message
                                  : "Erro ao salvar item.",
                              );
                            } finally {
                              setActionBusy(false);
                            }
                          })();
                        }}
                        onSaveProvidencias={(rows) => {
                          draftProvidenciasRef.current = rows;
                        }}
                        onProvidenciasChange={(rows) => {
                          draftProvidenciasRef.current = rows;
                        }}
                      />
                    ) : null}

                    <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                      {showCover && coverPage && (
                        <LabCoverCut key={coverKey} page={coverPage} format={format}
                          current={cropJson?.capa} saving={actionBusy} source={resolveLabPageUrl(coverPage.page)}
                          onCancel={() => { setCoverOpen(false); setDismissedCover(coverKey); }}
                          onConfirm={(capa) => void handleApplyCrop({
                            capa, path: coverPage.sourcePath!, sourcePage: coverPage.sourcePage ?? 1, componente: "Capa",
                          })}
                        />
                      )}
                      {cropOpen && coverPage && !showCover && (
                        <button type="button" className="bg-white p-2 text-sm font-semibold text-primary-green"
                          onClick={() => { setCropOpen(false); setCoverOpen(true); }}>
                          Configurar capa aberta, lombada e orelhas
                        </button>
                      )}
                      <AnaliseLabInspector
                        inspection={inspection}
                        pages={pages}
                        componentTitles={componentTitles}
                        modo={session?.modo}
                        watermarks={watermarks}
                        pageTarget={{ page: currentPage, nonce: pageNonce }}
                        onPageChange={(page) => setCurrentPage(page)}
                        resolveUrl={resolveLabPageUrl}
                        marks={inspectMarks}
                        tool={tool}
                        edge={edge}
                        applyAllPages={applyAllPages}
                        cor={cor}
                        rotulo={rotulo}
                        espessura={espessura}
                        sangriaMm={sangriaMm}
                        selectedMarkId={selectedMarkId}
                        markTools={markToolsProps}
                        hideMarkOptions={problemPanelOpen}
                        cropActive={cropOpen}
                        cropDisabled={cropDisabled || showCover}
                        onToggleCrop={() => {
                          setCropOpen((open) => !open);
                          setTool("select");
                        }}
                        cropPanel={
                          cropOpen && !showCover && cropSourcePath && preparedSession && activeInspectPage ? (
                            <AnaliseLabVisualCropPanel
                              key={`${cropSourcePath}:${cropSourcePage}`}
                              source={resolveLabPageUrl(activeInspectPage.page)}
                              cover={cropIsSpreadHalf ? cropJson?.capa : undefined}
                              page={cropSourcePage}
                              widthMm={(activeInspectPage.masterWidthPt ?? activeInspectPage.widthPt) * 25.4 / 72}
                              heightMm={(activeInspectPage.masterHeightPt ?? activeInspectPage.heightPt) * 25.4 / 72}
                              initialCrop={activeInspectPage.crop ? {
                                top: activeInspectPage.crop.top ?? 0,
                                right: activeInspectPage.crop.right ?? 0,
                                bottom: activeInspectPage.crop.bottom ?? 0,
                                left: activeInspectPage.crop.left ?? 0,
                              } : null}
                              saving={actionBusy}
                              onCancel={() => setCropOpen(false)}
                              onApply={(crop, scope, remover) => void handleApplyCrop({
                                crop, scope, remover, path: cropSourcePath, sourcePage: cropSourcePage,
                                sequencePage: cropSequencePage, componente: cropComponente,
                              })}
                            />
                          ) : cropOpen && !showCover && cropSourcePath ? (
                            <AnaliseLabCropToolPanel
                              ano={ano}
                              osId={osId}
                              sourcePath={cropSourcePath}
                              sourcePage={cropSourcePage}
                              sequencePage={cropSequencePage}
                              componente={cropComponente}
                              isSpreadHalf={cropIsSpreadHalf}
                              cropJson={cropJson}
                              initialCrop={activeInspectPage?.crop as CropSidesMm | undefined}
                              modo={session?.modo || "unico"}
                              capaPath={
                                session?.fontes?.find((f) => f.componente === "Capa")
                                  ?.path || session?.arquivoCapa || null
                              }
                              mioloPath={
                                session?.fontes?.find((f) => f.componente === "Miolo")
                                  ?.path || session?.arquivoMiolo || null
                              }
                              formato={info.formato}
                              formatoAlturaMm={info.formatoAlturaMm}
                              formatoLarguraMm={info.formatoLarguraMm}
                              saving={actionBusy}
                              onApply={(p) => void handleApplyCrop(p)}
                            />
                          ) : null
                        }
                        prefs={viewPrefs}
                        onPrefsChange={(next) =>
                          setViewPrefs(normalizeViewPrefs(next))
                        }
                        pagePick={
                          pagePickTarget
                            ? {
                                label:
                                  pagePickTarget === "item"
                                    ? "Selecionando páginas do problema"
                                    : "Selecionando páginas da marca",
                                pages: pickedPages,
                                onTogglePage: togglePickPage,
                                onFinish: () => setPagePickTarget(null),
                              }
                            : null
                        }
                        onSelectMark={selectMarkFromCanvas}
                        onCreateGeometryMark={(args) =>
                          void addMark({
                            tipo: args.tipo,
                            geometria: args.geometria,
                            pagina: args.pagina,
                          })
                        }
                        onCreateFaixaDrag={(args) =>
                          void addMark({
                            tipo: "faixa",
                            pagina: args.pagina,
                            geometria: {
                              edge,
                              fromMm: args.fromMm,
                              toMm: args.toMm,
                            },
                          })
                        }
                        onCreateSangriaDrag={(args) =>
                          void addMark({
                            tipo: "sangria",
                            pagina: args.pagina,
                            geometria: {
                              edge: edge === "all" ? "left" : edge,
                              fromMm: args.fromMm,
                              toMm: args.toMm,
                              alongFromMm: args.alongFromMm,
                              alongToMm: args.alongToMm,
                            },
                          })
                        }
                      />
                    </div>
                  </>
                ) : (
                  <>
                    <div className="relative flex min-h-0 shrink-0">
                      <AnaliseLabClientPortalPanel
                        osId={osId}
                        ano={ano}
                        titulo={info?.titulo}
                        produto={info?.produto}
                        versaoLabel={session?.versaoLabel}
                        items={clientPreviewItems}
                        uploadedComponents={clientUploadedComponents}
                        selectedItemId={selectedItemId}
                        onSelectItem={selectItem}
                        clientNome={clientPreviewNome}
                        clientPonto={clientPreviewPonto}
                        onClientNomeChange={setClientPreviewNome}
                        onClientPontoChange={setClientPreviewPonto}
                        onDisregard={(item) => {
                          setClientDisregardedIds((prev) =>
                            prev.includes(item.uniqueId)
                              ? prev
                              : [...prev, item.uniqueId],
                          );
                        }}
                        onUploadFiles={(componente) => {
                          setClientUploadedComponents((prev) =>
                            prev.includes(componente)
                              ? prev
                              : [...prev, componente],
                          );
                        }}
                        busy={actionBusy}
                      />
                    </div>
                    {folhearModo === "folhas" ? (
                      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
                        <AnaliseLabInspector
                          pages={pages}
                          componentTitles={componentTitles}
                          modo={session?.modo}
                          watermarks={watermarks}
                          pageTarget={{ page: currentPage, nonce: pageNonce }}
                          onPageChange={(page) => setCurrentPage(page)}
                          resolveUrl={resolveLabPageUrl}
                          marks={folhearMarks}
                          tool="select"
                          edge={edge}
                          applyAllPages={applyAllPages}
                          cor={cor}
                          rotulo={rotulo}
                          espessura={espessura}
                          sangriaMm={sangriaMm}
                          selectedMarkId={selectedMarkId}
                          markTools={markToolsProps}
                          hideMarkOptions
                          hideViewAids
                          prefs={BROWSE_VIEW_PREFS}
                          onPrefsChange={() => undefined}
                          stageGutterRight={balloonGutter}
                          renderStageOverlay={(ctx) => (
                            <AnaliseLabBalloonLayer
                              items={folhearBalloonItems}
                              marks={folhearMarks}
                              pages={pages}
                              visiblePages={ctx.visiblePages}
                              pageSize={ctx.pageSize}
                              slotWidth={ctx.slotWidth}
                              gutterRight={ctx.gutterRight || balloonGutter}
                              isSpread={ctx.isSpread}
                              flipping={ctx.flipping}
                              selectedItemId={selectedItemId}
                              activePage={currentPage}
                              dismissedIds={dismissedBalloonIds}
                              pageRectsOverride={ctx.pageRectsOverride}
                              onDismiss={(id) =>
                                setDismissedBalloonIds((prev) =>
                                  prev.includes(id) ? prev : [...prev, id],
                                )
                              }
                              onGoToOccurrence={(itemId, page) => {
                                setSelectedItemId(itemId);
                                goToPage(page);
                              }}
                            />
                          )}
                          onSelectMark={selectMarkFromCanvas}
                          onCreateGeometryMark={() => undefined}
                          onCreateFaixaDrag={() => undefined}
                          onCreateSangriaDrag={() => undefined}
                        />
                      </div>
                    ) : (
                      <ProvaWebViewerShell
                        ano={ano}
                        osId={osId}
                        manifest={bookManifest}
                        buildPageUrl={resolveLabPageUrl}
                        stageGutterRight={balloonGutter}
                        pageBleedFraction={bleedFraction}
                        renderPageOverlay={renderPageOverlay}
                        renderStageOverlay={(ctx) => (
                          <AnaliseLabBalloonLayer
                            items={folhearBalloonItems}
                            marks={folhearMarks}
                            pages={pages}
                            visiblePages={ctx.visiblePages}
                            pageSize={ctx.pageSize}
                            slotWidth={ctx.slotWidth}
                            gutterRight={ctx.gutterRight || balloonGutter}
                            isSpread={ctx.isSpread}
                            flipping={ctx.flipping}
                            selectedItemId={selectedItemId}
                            activePage={currentPage}
                            dismissedIds={dismissedBalloonIds}
                            onDismiss={(id) =>
                              setDismissedBalloonIds((prev) =>
                                prev.includes(id) ? prev : [...prev, id],
                              )
                            }
                            onGoToOccurrence={(itemId, page) => {
                              setSelectedItemId(itemId);
                              goToPage(page);
                            }}
                          />
                        )}
                        pageTarget={{ page: currentPage, nonce: pageNonce }}
                        onPageChange={(page) => setCurrentPage(page)}
                      />
                    )}
                  </>
                )}
              </div>
            ) : null}
          </>
        ) : null}
      </main>

      <AnaliseLabReplicateDialog
        open={Boolean(replicateVersao)}
        versaoLabel={replicateVersao || ""}
        items={itens}
        versions={osVersions}
        busy={actionBusy}
        onClose={() => setReplicateVersao(null)}
        onConfirm={(payload) => void handleReplicateItems(payload)}
      />

      <AnaliseLabConcluir
        ano={ano}
        osId={osId}
        versaoLabel={session?.versaoLabel}
        open={concluirOpen}
        onClose={() => setConcluirOpen(false)}
        onConcluded={invalidate}
        hasClassicAnalise={false}
      />
    </div>
    </div>
  );
}

const headerTabActive =
  "rounded px-2.5 py-1 text-sm font-semibold bg-white text-secondary-blue shadow-sm";
const headerTabIdle =
  "rounded px-2.5 py-1 text-sm text-white/85 hover:bg-white/10 hover:text-white";

const SIDEBAR_COLLAPSED_KEY = "analiseLab.sidebarCollapsed";
const LIBRARY_COLLAPSED_KEY = "analiseLab.libraryCollapsed";

function Centered({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8">
      {children}
    </div>
  );
}
