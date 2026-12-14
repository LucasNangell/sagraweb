import {
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  BookOpen,
  CheckCircle2,
  FlaskConical,
  Loader2,
  RefreshCw,
  ScanSearch,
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
  createAnaliseLabItem,
  createAnaliseLabMark,
  deleteAnaliseLabItem,
  deleteAnaliseLabMark,
  fetchAnaliseLabInfo,
  fetchAnaliseLabManifest,
  reorderAnaliseLabItems,
  reprocessAnaliseLab,
  replicateAnaliseLabItems,
  saveAnaliseLab,
  saveAnaliseLabItemProvidencias,
  patchAnaliseLabCrop,
  updateAnaliseLabItem,
  updateAnaliseLabMark,
  type AnaliseLabCropScope,
  type AnaliseLabItem,
  type AnaliseLabItemEscopo,
  type AnaliseLabMark,
  type AnaliseLabMarkCor,
  type AnaliseLabEdge,
  type SaveAnaliseLabPayload,
  type UpdateAnaliseLabItemPayload,
  type UpdateAnaliseLabMarkPayload,
} from "@/api/analiseLab";
import { queryKeys } from "@/api/query-keys";
import type {
  CropSidesMm,
  ProvaWebCapaCrop,
  ProvaWebCropJson,
} from "@/api/provaWeb";
import { countPdfPagesInFolder } from "@/features/analise/pdfPageCount";
import type { ProblemaPadrao } from "@/features/analise/types";
import { startAnaliseLabRender } from "./analiseLabLocalRender";
import { versionNeedsCapaMioloPrompt } from "@/features/analise/versionPdfClassify";
import { ProvaWebViewerShell } from "@/features/prova-web/ProvaWebViewerShell";
import logoUrl from "@/logo.png";

import { AnaliseLabBalloonLayer } from "./AnaliseLabBalloonLayer";
import { AnaliseLabClientPortalPanel } from "./AnaliseLabClientPortalPanel";
import { AnaliseLabConcluir } from "./AnaliseLabConcluir";
import { AnaliseLabCropToolPanel } from "./AnaliseLabCropToolPanel";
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
import {
  labItemsToClientItems,
  loadLabClientPreviewState,
  saveLabClientPreviewState,
} from "./analiseLabClientPreview";
import { itemOccurrences, roleToComponente } from "./analiseLabComponente";
import {
  normalizeFolhearModo,
} from "./analiseLabFolhearModo";
import { pageSizeMm } from "./analiseLabGeometry";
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
import { itemsForCurrentLabVersion } from "./analiseLabItemsTree";
import { pageNumberToIndex } from "./analiseLabPageSync";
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
  const [actionError, setActionError] = useState<string | null>(null);
  const [tab, setTab] = useState<LabTab>("inspecao");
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
  const [capaMioloChoiceByVersion, setCapaMioloChoiceByVersion] = useState<
    Record<string, boolean>
  >({});
  const capaMioloPromptCheckedRef = useRef(false);
  const [capaMioloPending, setCapaMioloPending] = useState<
    { key: string; label: string; count: number }[]
  >([]);
  const answerCapaMiolo = (key: string, wants: boolean) => {
    setCapaMioloChoiceByVersion((prev) => ({ ...prev, [key]: wants }));
    setCapaMioloPending((prev) => prev.filter((p) => p.key !== key));
  };
  const [draftLibraryItem, setDraftLibraryItem] =
    useState<AnaliseLabItemPanelModel | null>(null);
  const draftPayloadRef = useRef<UpdateAnaliseLabItemPayload | null>(null);
  const draftProvidenciasRef = useRef<ProvidenciaDraft[] | null>(null);
  const panelDirtyRef = useRef(false);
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

  const versionsQuery = useQuery({
    queryKey: queryKeys.analise.versions(ano, osId),
    queryFn: () => fetchOsVersions(ano, osId),
    enabled: Boolean(ano && osId),
    staleTime: 60_000,
  });
  const osVersions = versionsQuery.data?.versions ?? [];

  const versionPdfPageQueries = useQueries({
    queries: osVersions.map((version) => ({
      queryKey: queryKeys.analise.pdfPages(version.path),
      queryFn: () => countPdfPagesInFolder(version.path),
      enabled: Boolean(version.path) && versionsQuery.isSuccess,
      staleTime: 60_000,
    })),
  });

  const versionPdfPerFile = useMemo(() => {
    const map: Record<string, { name: string; path: string; pages: number }[]> =
      {};
    for (let i = 0; i < osVersions.length; i++) {
      const version = osVersions[i];
      const query = versionPdfPageQueries[i];
      if (query?.isSuccess && query.data) {
        map[`v${version.version}`] = query.data.perFile;
      }
    }
    return map;
  }, [osVersions, versionPdfPageQueries]);

  const info = infoQuery.data;
  const session = info?.session ?? null;
  const hasSession = Boolean(session);
  const produto = info?.produto ?? "";
  const renderStatus = session?.renderStatus;
  const renderInFlight = optimisticGenerating || isInFlight(renderStatus);
  const renderReady = !optimisticGenerating && renderStatus === "ready";
  const renderError =
    !optimisticGenerating && renderStatus === "error"
      ? session?.renderError || "Falha ao gerar as páginas."
      : null;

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
    if (!optimisticGenerating) return;
    if (
      renderStatus === "ready" ||
      renderStatus === "error" ||
      renderStatus === "cancelled"
    ) {
      setOptimisticGenerating(false);
    }
  }, [optimisticGenerating, renderStatus]);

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

  useEffect(() => {
    capaMioloPromptCheckedRef.current = false;
    setCapaMioloChoiceByVersion({});
    setCapaMioloPending([]);
  }, [ano, osId]);

  useEffect(() => {
    if (!hasSession || showPicker) return;
    if (capaMioloPromptCheckedRef.current) return;
    if (!versionsQuery.isSuccess) return;
    if (osVersions.length === 0) return;
    const pdfQueriesReady = osVersions.every((v, i) => {
      if (!v.path) return true;
      const q = versionPdfPageQueries[i];
      return q && !q.isLoading && !q.isFetching;
    });
    if (!pdfQueriesReady) return;

    const pending = osVersions.filter((v) => {
      const key = `v${v.version}`;
      const files = versionPdfPerFile[key];
      if (!files?.length) return false;
      return versionNeedsCapaMioloPrompt(files, {
        produto,
        versionLabel: v.label,
        tratarComoCapaMiolo: capaMioloChoiceByVersion[key],
      });
    });

    capaMioloPromptCheckedRef.current = true;
    // Pergunta em faixa na página (não bloqueia); sem resposta, vale o padrão de arquivo único.
    setCapaMioloPending(
      pending.map((v) => {
        const key = `v${v.version}`;
        return {
          key,
          label: v.label,
          count: versionPdfPerFile[key]?.length ?? 0,
        };
      }),
    );
  }, [
    capaMioloChoiceByVersion,
    hasSession,
    osVersions,
    produto,
    showPicker,
    versionPdfPageQueries,
    versionPdfPerFile,
    versionsQuery.isSuccess,
  ]);

  const marks = localMarks ?? info?.marks ?? [];
  const itens = localItens ?? info?.itens ?? [];
  const sessionCropVersao = session?.cropVersao ?? 1;
  const staleMarksCount = marks.filter(
    (m) => (m.cropVersao ?? 1) !== sessionCropVersao,
  ).length;

  const selectedMark =
    selectedMarkId == null
      ? null
      : (marks.find((m) => m.id === selectedMarkId) ?? null);

  const selectedItem =
    selectedItemId == null
      ? null
      : (itens.find((i) => i.id === selectedItemId) ?? null);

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

  const pages = manifestQuery.data?.pages ?? [];
  const labWarnings = manifestQuery.data?.labWarnings ?? [];
  const resolveLabPageUrl = useCallback(
    (page: number) => {
      const meta = pages.find((p) => p.page === page);
      return analiseLabPageUrl(
        ano,
        osId,
        page,
        manifestQuery.data?.cacheKey,
        {
          rev: meta?.rev ?? null,
          view: viewPrefs.pageImageMode,
        },
      );
    },
    [ano, manifestQuery.data?.cacheKey, osId, pages, viewPrefs.pageImageMode],
  );
  const browsePrefs = useMemo(
    () => ({
      ...BROWSE_VIEW_PREFS,
      pageImageMode: viewPrefs.pageImageMode,
    }),
    [viewPrefs.pageImageMode],
  );
  const pageIndex = pageNumberToIndex(pages, currentPage);
  const activeInspectPage = pages.find((p) => p.page === currentPage) ?? pages[0];
  const cropJson = (session?.cropJson as ProvaWebCropJson | null | undefined) ?? null;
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
      const res = await saveAnaliseLab(ano, osId, payload);
      queryClient.setQueryData(["analise-lab-info", ano, osId], (prev: typeof info) => {
        if (!prev) return prev;
        return {
          ...prev,
          session: res.session,
          marks: prev.marks ?? [],
          itens: prev.itens ?? [],
        };
      });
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
      setActionBusy(false);
    }
  };

  const handleApplyCrop = async (payload: {
    crop: CropSidesMm;
    scope: AnaliseLabCropScope;
    path: string;
    sourcePage: number;
    sequencePage?: number | null;
    componente: string;
    capa?: ProvaWebCapaCrop | null;
  }) => {
    setActionBusy(true);
    setActionError(null);
    try {
      await patchAnaliseLabCrop(ano, osId, {
        crop: payload.crop,
        scope: payload.scope,
        path: payload.path,
        source_page: payload.sourcePage,
        source_sequence: payload.sequencePage ?? undefined,
        componente: payload.componente,
        capa: payload.capa ?? undefined,
      });
      setCropOpen(false);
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
        err instanceof Error ? err.message : "Erro ao aplicar o crop.",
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

  const openLibraryDraft = (problema: ProblemaPadrao) => {
    if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
      return;
    }
    panelDirtyRef.current = false;
    const pageMeta = pages.find((p) => p.page === pageNumero) ?? pages[0];
    const componente = roleToComponente(
      pageMeta?.role || "page",
      session?.modo || "unico",
    );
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
    if (!draftLibraryItem?.idProblemaPadrao) return null;
    const closePanel = opts?.closePanel ?? true;
    const pendingProvidencias = draftProvidenciasRef.current;
    setActionBusy(true);
    setActionError(null);
    try {
      const escopo = (payload.escopo ||
        draftLibraryItem.escopo) as AnaliseLabItemEscopo;
      const applyProvidencias = async (item: AnaliseLabItem) => {
        if (!pendingProvidencias?.length) return item;
        const res = await saveAnaliseLabItemProvidencias(
          ano,
          osId,
          item.id,
          draftsToProvidenciasPayload(pendingProvidencias),
        );
        return res.item;
      };
      // Escopo arquivo: usa o fluxo da biblioteca (split Capa/Miolo) e depois aplica o HTML limpo.
      if (escopo === "arquivo") {
        const res = await createAnaliseLabItem(ano, osId, {
          id_problema: draftLibraryItem.idProblemaPadrao,
          escopo,
          pagina: 0,
          paginas: null,
          versao_label: session?.versaoLabel,
          confirm_split: confirmSplit,
        });
        if (res.needsConfirm && res.splitPreview) {
          const lines = Object.entries(res.splitPreview)
            .map(([c, p]) => `${c}: ${p}`)
            .join("\n");
          const ok = window.confirm(
            `Este escopo atinge Capa e Miolo. Registrar dois problemas?\n\n${lines}`,
          );
          if (ok) {
            return await registerDraftItem(payload, true, opts);
          }
          return null;
        }
        const updated: AnaliseLabItem[] = [];
        for (const created of res.items || []) {
          const patch = await updateAnaliseLabItem(ano, osId, created.id, {
            titulo: payload.titulo,
            html_snapshot: payload.html_snapshot,
            obs: payload.obs,
            resolucao_obrigatoria: payload.resolucao_obrigatoria,
          });
          updated.push(await applyProvidencias(patch.item));
        }
        setLocalItens((prev) => [...(prev ?? []), ...updated]);
        setDraftLibraryItem(null);
        draftPayloadRef.current = null;
        draftProvidenciasRef.current = null;
        if (closePanel) {
          setSelectedItemId(null);
          setTool("select");
          setSelectedMarkId(null);
          setPagePickTarget((prev) => (prev === "item" ? null : prev));
        } else if (updated[0]) {
          setSelectedItemId(updated[0].id);
        }
        invalidate();
        return updated[0] ?? null;
      }

      const res = await createAnaliseLabItem(ano, osId, {
        id_problema: draftLibraryItem.idProblemaPadrao,
        titulo: payload.titulo,
        html_snapshot: payload.html_snapshot,
        escopo,
        pagina: payload.pagina,
        paginas: payload.paginas || null,
        componente: payload.componente,
        obs: payload.obs,
        versao_label: session?.versaoLabel,
      });
      let items = res.items || [];
      if (items[0] && payload.resolucao_obrigatoria) {
        const patch = await updateAnaliseLabItem(ano, osId, items[0].id, {
          resolucao_obrigatoria: true,
        });
        items = [patch.item];
      }
      if (items[0]) {
        items = [await applyProvidencias(items[0])];
      }
      setLocalItens((prev) => [...(prev ?? []), ...items]);
      setDraftLibraryItem(null);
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
    if (!draftLibraryItem?.idProblemaPadrao) return null;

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
      const res = await createAnaliseLabMark(ano, osId, {
        pagina: markPagina,
        paginas: markPaginas,
        tipo: payload.tipo as "offset_corte",
        geometria: payload.geometria,
        rotulo: rotulo || null,
        cor,
        espelhar: canEspelharTipo(payload.tipo) && espelhar && multi,
        pagina_origem: drawnPage,
        item_id: itemId,
      });
      setLocalMarks((prev) => [...(prev ?? []), res.mark]);
      setSelectedMarkId(res.mark.id);
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao gravar marca.",
      );
    } finally {
      setActionBusy(false);
    }
  };

  const handleUpdateMark = async (payload: UpdateAnaliseLabMarkPayload) => {
    if (selectedMarkId == null) return;
    setActionBusy(true);
    setActionError(null);
    try {
      const res = await updateAnaliseLabMark(ano, osId, selectedMarkId, payload);
      const nextMarks = (localMarks ?? marks).map((m) =>
        m.id === selectedMarkId ? res.mark : m,
      );
      setLocalMarks(nextMarks);
      if (res.mark.itemId) {
        await syncItemPagesFromMarks(
          res.mark.itemId,
          nextMarks.filter((m) => m.itemId === res.mark.itemId),
        );
      }
      invalidate();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Erro ao atualizar marca.",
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
      const nextMarks = (localMarks ?? marks).filter((m) => m.id !== id);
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
    capaMioloChoiceByVersion,
    pages,
    modo: session?.modo || "capa_miolo",
    sessionFontes: session?.fontes ?? null,
    selectedId: selectedItemId,
    onSelect: selectItem,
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
    setSelectedMarkId(id);
    setPagePickTarget(null);
    setTool("select");
    const mark = marks.find((m) => m.id === id);
    if (mark?.itemId != null && mark.itemId !== selectedItemId) {
      if (panelDirtyRef.current && !confirmDiscardUnsavedChanges()) {
        return;
      }
      panelDirtyRef.current = false;
      setSelectedItemId(mark.itemId);
      setDraftLibraryItem(null);
    }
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
    return (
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
      />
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

  const markCreateSlot =
    tool !== "select" ? (
      <AnaliseLabMarkCreateOptions
        {...markToolsProps}
        className="flex flex-wrap items-center gap-1.5 rounded border border-sagra-border bg-white p-1.5"
      />
    ) : null;

  return (
    <div className="flex h-dvh max-h-dvh flex-col overflow-hidden bg-sagra-bg text-sagra-text">
      <header className="flex h-14 shrink-0 items-center gap-3 bg-secondary-blue px-3 text-white shadow-md sm:h-16 sm:px-4">
        <img
          src={logoUrl}
          alt="DEAPA"
          className="h-8 w-auto shrink-0 object-contain sm:h-10"
        />
        <FlaskConical className="hidden size-5 shrink-0 text-primary-green sm:block" aria-hidden />
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold tracking-wide sm:text-base">
            Análise Lab — OS {osId}/{ano}
            {session?.versaoLabel ? ` · ${session.versaoLabel}` : ""}
            {renderInFlight ? (
              <span className="ml-2 inline-block rounded bg-sky-300/90 px-1.5 py-0.5 text-[10px] font-bold uppercase tracking-wide text-secondary-blue">
                Gerando
              </span>
            ) : null}
          </h1>
          {info && (info.titulo || info.produto) ? (
            <p className="truncate text-xs text-white/70">
              {[info.titulo, info.produto].filter(Boolean).join(" · ")}
            </p>
          ) : null}
        </div>
        {hasSession && !showPicker ? (
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => {
                setPageNonce((n) => n + 1);
                setTab("inspecao");
              }}
              className={
                tab === "inspecao"
                  ? "rounded-md bg-primary-green/30 px-2 py-1.5 text-sm"
                  : "rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10"
              }
            >
              <ScanSearch className="mr-1 inline size-4" aria-hidden />
              Inspeção
            </button>
            <button
              type="button"
              onClick={() => {
                setPageNonce((n) => n + 1);
                setCropOpen(false);
                setTab("folhear");
              }}
              className={
                tab === "folhear"
                  ? "rounded-md bg-primary-green/30 px-2 py-1.5 text-sm"
                  : "rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10"
              }
            >
              <BookOpen className="mr-1 inline size-4" aria-hidden />
              Folhear
            </button>
            <button
              type="button"
              disabled={actionBusy || renderInFlight || !itens.length}
              onClick={() => setConcluirOpen(true)}
              className="rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10 disabled:opacity-50"
            >
              <CheckCircle2 className="mr-1 inline size-4" aria-hidden />
              Concluir
            </button>
            <button
              type="button"
              disabled={actionBusy || renderInFlight}
              onClick={() => setPickerOpen(true)}
              className="rounded-md border border-white/30 px-2 py-1.5 text-sm hover:bg-white/10 disabled:opacity-50"
            >
              Trocar arquivo
            </button>
          </div>
        ) : null}
      </header>

      {actionError ? (
        <p className="shrink-0 bg-red-50 px-4 py-2 text-center text-sm text-sagra-danger">
          {actionError}
        </p>
      ) : null}

      {staleMarksCount > 0 && !showPicker && renderReady ? (
        <p className="shrink-0 bg-amber-50 px-4 py-2 text-center text-sm text-amber-900">
          {staleMarksCount} marca{staleMarksCount === 1 ? "" : "s"} com outra
          configuração de corte.
        </p>
      ) : null}

      {labWarnings.length > 0 && !showPicker && renderReady ? (
        <p className="shrink-0 bg-amber-50 px-4 py-2 text-center text-sm text-amber-900">
          {labWarnings.join(" ")}
        </p>
      ) : null}

      {!showPicker && capaMioloPending[0] ? (
        <div
          role="status"
          className="flex shrink-0 flex-wrap items-center justify-center gap-x-3 gap-y-1.5 border-b border-sky-200 bg-sky-50 px-4 py-2 text-sm text-sky-950"
        >
          <span>
            {capaMioloPending.length > 1
              ? `(1 de ${capaMioloPending.length}) `
              : ""}
            A pasta «{capaMioloPending[0].label}» tem{" "}
            {capaMioloPending[0].count} arquivos PDF, mas o produto «
            {produto || "desta OS"}» é tratado como arquivo único. Considerar
            capa e miolo separados?
          </span>
          <span className="flex gap-1.5">
            <button
              type="button"
              className="sagra-btn sagra-btn--primary sagra-btn--sm"
              onClick={() => answerCapaMiolo(capaMioloPending[0].key, true)}
            >
              Sim, capa e miolo
            </button>
            <button
              type="button"
              className="sagra-btn sagra-btn--outline sagra-btn--sm"
              onClick={() => answerCapaMiolo(capaMioloPending[0].key, false)}
            >
              Não, arquivo único
            </button>
          </span>
        </div>
      ) : null}

      <main className="flex min-h-0 flex-1 flex-col overflow-hidden">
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

        {info && showPicker ? (
          <AnaliseLabSourcePicker
            ano={ano}
            osId={osId}
            saving={actionBusy}
            initialVersaoLabel={session?.versaoLabel}
            initialModo={
              session?.modo === "capa_miolo" ? "capa_miolo" : "unico"
            }
            initialFontes={session?.fontes ?? null}
            initialArquivoUnico={session?.arquivoUnico}
            initialArquivoCapa={session?.arquivoCapa}
            initialArquivoMiolo={session?.arquivoMiolo}
            initialFolhearModo={
              session?.folhearModo === "flipbook" ||
              session?.folhearModo === "folhas"
                ? session.folhearModo
                : null
            }
            onGenerateStarted={handleGenerateStarted}
            onGenerate={(p) => void handleGenerate(p)}
          />
        ) : null}

        {info && !showPicker && (hasSession || optimisticGenerating) ? (
          <>
            {renderInFlight && pages.length === 0 ? (
              <Centered>
                <Loader2 className="size-8 animate-spin text-primary-green" aria-hidden />
                <p className="text-sm text-neutral-600">
                  {optimisticGenerating && !isInFlight(renderStatus)
                    ? "Iniciando a geração do laboratório…"
                    : "Gerando páginas em segundo plano…"}
                </p>
                {progressLabel ? (
                  <p className="text-xs font-medium text-neutral-700">
                    {progressLabel}
                  </p>
                ) : null}
              </Centered>
            ) : null}

            {renderInFlight && pages.length > 0 ? (
              <p className="shrink-0 border-b border-sky-200 bg-sky-50 px-4 py-2 text-center text-sm text-sky-950">
                Gerando páginas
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

            {!renderError && manifestQuery.data && pages.length > 0 ? (
              <div className="flex min-h-0 flex-1 overflow-hidden">
                {tab === "inspecao" ? (
                  <>
                    <aside className="flex w-[332px] shrink-0 flex-col border-r border-sagra-border bg-white">
                      <div className="flex min-h-0 flex-1 flex-col border-b border-sagra-border p-2">
                        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
                          <AnaliseLabLibrary
                            busy={actionBusy}
                            onRegister={openLibraryDraft}
                          />
                        </div>
                      </div>
                      <div className="flex min-h-0 flex-1 flex-col">
                        <div className="shrink-0 border-b border-sagra-border px-2 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-neutral-600">
                          Problemas registrados
                        </div>
                        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto p-2">
                          <AnaliseLabItemList {...itemListProps} />
                        </div>
                      </div>
                    </aside>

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
                        onUpdateMark={(p) => void handleUpdateMark(p)}
                        onDeleteSelectedMark={() => {
                          if (selectedMark)
                            void handleDeleteMark(selectedMark.id);
                        }}
                        {...itemPagePickProps}
                      />
                    ) : selectedItem ? (
                      <AnaliseLabItemPanel
                        item={toPanelModel(selectedItem)}
                        mode="edit"
                        marks={marks}
                        busy={actionBusy}
                        {...itemPagePickProps}
                        tool={tool}
                        onToolChange={setTool}
                        markToolsSlot={markCreateSlot}
                        selectedMark={selectedMark}
                        markAllPagesSpec={markAllPagesSpec}
                        onUpdateMark={(p) => void handleUpdateMark(p)}
                        onDeleteSelectedMark={() => {
                          if (selectedMark)
                            void handleDeleteMark(selectedMark.id);
                        }}
                        onClose={closeProblemPanel}
                        onDirtyChange={(dirty) => {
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
                          void (async () => {
                            setActionBusy(true);
                            try {
                              const res = await updateAnaliseLabItem(
                                ano,
                                osId,
                                selectedItem.id,
                                p,
                              );
                              let nextItem = res.item;
                              const pending = draftProvidenciasRef.current;
                              if (pending) {
                                const prov =
                                  await saveAnaliseLabItemProvidencias(
                                    ano,
                                    osId,
                                    selectedItem.id,
                                    draftsToProvidenciasPayload(pending),
                                  );
                                nextItem = prov.item;
                              }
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
                      <AnaliseLabInspector
                        pages={pages}
                        pageTarget={{ page: currentPage, nonce: pageNonce }}
                        onPageChange={(page) => setCurrentPage(page)}
                        resolveUrl={resolveLabPageUrl}
                        marks={marks}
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
                        cropDisabled={cropDisabled}
                        onToggleCrop={() => {
                          setCropOpen((open) => !open);
                          setTool("select");
                        }}
                        cropPanel={
                          cropOpen && cropSourcePath ? (
                            <AnaliseLabCropToolPanel
                              ano={ano}
                              osId={osId}
                              sourcePath={cropSourcePath}
                              sourcePage={cropSourcePage}
                              sequencePage={cropSequencePage}
                              componente={cropComponente}
                              isSpreadHalf={cropIsSpreadHalf}
                              cropJson={cropJson}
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
                          prefs={browsePrefs}
                          onPrefsChange={(next) =>
                            setViewPrefs((prev) => ({
                              ...prev,
                              pageImageMode: next.pageImageMode,
                            }))
                          }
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
                        manifest={manifestQuery.data}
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
        hasClassicAnalise={false}
      />
    </div>
  );
}

function Centered({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8">
      {children}
    </div>
  );
}
