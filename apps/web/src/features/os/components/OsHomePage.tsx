import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { cn } from "@sagra/ui";

import { useOsFilterYears } from "@/api/hooks/useOsFilterOptions";
import { useOsSearch } from "@/api/hooks/useOsSearch";
import { downloadOsListXlsx, exportOsListXlsx } from "@/api/os";
import {
  useSavedFilters,
  useUserFiltersDefault,
} from "@/api/hooks/useSavedFilters";
import { useEstadoTransferivel } from "@/features/atualizacao/passagem";
import { useAuthStore } from "@/features/auth/authStore";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { useGuidedTourStore } from "@/features/guided-tour/tourStore";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { homeTestIds } from "@/lib/testId";
import {
  getActiveFilterValueSummary,
  getImplicitFilterHints,
  getTextFilterMinLengthHint,
  hasTextFilterBelowMinLength,
} from "../filterStatus";
import { useOsActiveSearchStore } from "../osActiveSearchStore";
import { useOsRealtimeSync } from "../hooks/useOsRealtimeSync";
import { isParentOsInSearchResults } from "../osTableRows";
import {
  lastOsSearchRow,
  resolveOsHomeListQuery,
  shouldAutoSelectLastOsRow,
} from "../osHomeListSelection";
import {
  osHomeDetailsPaneClassName,
  osHomeListPaneClassName,
} from "../osHomeListLayout";
import {
  getDefaultYearValue,
  resolveDefaultYear,
} from "../osFilterDefaults";
import {
  applyOsHomeLocalView,
  osHomePatchTriggersFetch,
  toOsHomeDatasetFilters,
} from "../osHomeViewFilters";
import { buildOsHomeSearchFilters } from "../osSearchUtils";
import { sortsToFilterPatch, type OsSortKey } from "../osSortKeys";
import {
  savedFilterToOsPatch,
  userDefaultToOsPatch,
} from "../savedFilterApply";
import { useOsFiltersStore } from "../osFiltersStore";
import { useOsSelectionStore } from "../osSelectionStore";
import { useOsHomeDebouncedChoices } from "../useOsHomeDebouncedChoices";
import type { ProvaFichaCorOptions } from "../utils/requisicaoReportUrl";
import type { OsSearchRow, SavedFilter } from "../types";
import { OS_HOME_FAST_PAGE_SIZE } from "../types";
import { OsAuditLogModal } from "./OsAuditLogModal";
import { OsDetailsPanel } from "./OsDetailsPanel";
import { OsFiltersPanel } from "./OsFiltersPanel";
import { OsFolderBrowserModal } from "./OsFolderBrowserModal";
import { OsGerenciaDetailModal } from "./OsGerenciaDetailModal";
import { OsHistoryPanel } from "./OsHistoryPanel";
import { OsMoverPastasModal } from "./OsMoverPastasModal";
import { OsOrdersTable } from "./OsOrdersTable";
import { OsPrintFichaModal } from "./OsPrintFichaModal";
import { OsPrintModeModal } from "./OsPrintModeModal";
import { OsSeparadorModal } from "./OsSeparadorModal";
import { SettingsModal } from "@/features/settings/components/SettingsModal";
import { OsVincularModal } from "./OsVincularModal";
import { OsNotificarModal } from "./OsNotificarModal";
import { OsSaveCurrentFiltersModal } from "./OsSaveCurrentFiltersModal";
import { toast } from "@/components/ui/toastStore";

/** Sobrevive à navegação SPA; zera no refresh (novo carregamento do módulo). */
let homeDefaultPrefsApplied = false;
let homeSavedFilterId = "";
let homeSavedFilterName: string | null = null;

export function OsHomePage() {
  const user = useAuthStore((s) => s.user);
  const { can } = useAccessControl();
  const ponto = user?.ponto != null ? String(user.ponto) : null;

  const filters = useOsFiltersStore((s) => s.filters);
  const patchFilters = useOsFiltersStore((s) => s.patchFilters);

  const selected = useOsSelectionStore((s) => s.selected);
  const setSelected = useOsSelectionStore((s) => s.setSelected);

  const [savedFilterId, setSavedFilterId] = useEstadoTransferivel(
    "home.filtroSalvoId",
    homeSavedFilterId,
  );
  const [savedFilterName, setSavedFilterName] = useEstadoTransferivel<string | null>(
    "home.filtroSalvoNome",
    homeSavedFilterName,
  );
  const [historyEditing, setHistoryEditing] = useState(false);
  const [manualRefresh, setManualRefresh] = useState(false);
  const [userListFetchPending, setUserListFetchPending] = useState(false);
  const [vincularOpen, setVincularOpen] = useState(false);
  const [vincularRow, setVincularRow] = useState<OsSearchRow | null>(null);
  const [auditLogOpen, setAuditLogOpen] = useState(false);
  const [gerenciaDetailOpen, setGerenciaDetailOpen] = useState(false);
  const [gerenciaRowOverride, setGerenciaRowOverride] = useState<OsSearchRow | null>(null);
  const [printModePickerOpen, setPrintModePickerOpen] = useState(false);
  const [printOpen, setPrintOpen] = useState(false);
  const [printMode, setPrintMode] = useState<
    "normal" | "prova" | "prova_ficha"
  >("normal");
  const [provaCorOptions, setProvaCorOptions] = useState<
    ProvaFichaCorOptions | undefined
  >(undefined);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [saveFiltersOpen, setSaveFiltersOpen] = useState(false);
  const [folderBrowserOpen, setFolderBrowserOpen] = useState(false);
  const [moverPastasOpen, setMoverPastasOpen] = useState(false);
  const [notificarOpen, setNotificarOpen] = useState(false);
  const [separadorOpen, setSeparadorOpen] = useState(false);
  const [mobileView, setMobileView] = useEstadoTransferivel<
    "list" | "details" | "history"
  >("home.visaoMobile", "list");
  const [listExpanded, setListExpanded] = useEstadoTransferivel(
    "home.listaExpandida",
    false,
  );
  const requestedMobileView = useGuidedTourStore((s) => s.requestedMobileView);
  const [prefsBootstrapped, setPrefsBootstrapped] = useEstadoTransferivel(
    "home.preferenciasAplicadas",
    homeDefaultPrefsApplied,
  );
  const [isExportingReport, setIsExportingReport] = useState(false);
  const lastAutoKeyRef = useRef<string | null>(null);

  useEffect(() => {
    homeSavedFilterId = savedFilterId;
    homeSavedFilterName = savedFilterName;
  }, [savedFilterId, savedFilterName]);

  useEffect(() => {
    if (!requestedMobileView) {
      return;
    }
    setMobileView(requestedMobileView);
  }, [requestedMobileView]);

  const debouncedNrOs = useDebouncedValue(filters.nrOs, 200);
  const debouncedNrOsList = useDebouncedValue(filters.nrOsList, 200);
  const debouncedTitulo = useDebouncedValue(filters.titulo, 450);
  const debouncedProcesso = useDebouncedValue(filters.processo, 450);
  const debouncedPapel = useDebouncedValue(filters.papel, 450);
  const debouncedCores = useDebouncedValue(filters.cores, 450);
  const debouncedAcabamento = useDebouncedValue(filters.acabamento, 450);
  const debouncedObservacao = useDebouncedValue(filters.observacao, 450);

  const {
    choices: debouncedDatasetChoices,
    localViewPending,
    isChoiceFilterPending,
  } = useOsHomeDebouncedChoices(filters);

  const debouncedTextFilters = useMemo(
    () =>
      localViewPending
        ? {
            nrOs: filters.nrOs,
            nrOsList: filters.nrOsList,
            titulo: filters.titulo,
            processo: debouncedProcesso,
            papel: debouncedPapel,
            cores: debouncedCores,
            acabamento: debouncedAcabamento,
            observacao: debouncedObservacao,
          }
        : {
            nrOs: debouncedNrOs,
            nrOsList: debouncedNrOsList,
            titulo: debouncedTitulo,
            processo: debouncedProcesso,
            papel: debouncedPapel,
            cores: debouncedCores,
            acabamento: debouncedAcabamento,
            observacao: debouncedObservacao,
          },
    [
      debouncedAcabamento,
      debouncedCores,
      debouncedNrOs,
      debouncedNrOsList,
      debouncedObservacao,
      debouncedPapel,
      debouncedProcesso,
      debouncedTitulo,
      filters.nrOs,
      filters.nrOsList,
      filters.titulo,
      localViewPending,
    ],
  );

  const searchFilters = useMemo(
    () => ({
      ...buildOsHomeSearchFilters(
        {
          ...filters,
          situacao: localViewPending
            ? filters.situacao
            : debouncedDatasetChoices.situacao,
          setor: localViewPending
            ? filters.setor
            : debouncedDatasetChoices.setor,
          prioridade: localViewPending
            ? filters.prioridade
            : debouncedDatasetChoices.prioridade,
          categorias: debouncedDatasetChoices.categorias,
          maquinas: debouncedDatasetChoices.maquinas,
          anos: debouncedDatasetChoices.anos,
        },
        debouncedTextFilters,
      ),
      fetchAll: true as const,
    }),
    [debouncedDatasetChoices, debouncedTextFilters, filters, localViewPending],
  );

  const datasetFilters = useMemo(
    () => ({ ...toOsHomeDatasetFilters(searchFilters), fetchAll: true as const }),
    [searchFilters],
  );

  /** Primeira página rápida — pinta a tabela antes do fetch_all do ano. */
  const fastFilters = useMemo(
    () => ({
      ...toOsHomeDatasetFilters(searchFilters),
      fetchAll: false as const,
      page: 1,
      limit: OS_HOME_FAST_PAGE_SIZE,
      includeTotal: false as const,
    }),
    [searchFilters],
  );

  const textBelowMinLength = useMemo(
    () => hasTextFilterBelowMinLength(filters),
    [filters],
  );

  const isTextFilterPending = useMemo(() => {
    const processoPending = filters.processo !== debouncedProcesso;
    const extraTextPending =
      filters.papel !== debouncedPapel ||
      filters.cores !== debouncedCores ||
      filters.acabamento !== debouncedAcabamento ||
      filters.observacao !== debouncedObservacao;
    if (localViewPending) {
      return (
        processoPending || (!textBelowMinLength && extraTextPending)
      );
    }
    return (
      !textBelowMinLength &&
      (filters.nrOs !== debouncedNrOs ||
        filters.nrOsList !== debouncedNrOsList ||
        filters.titulo !== debouncedTitulo ||
        processoPending ||
        extraTextPending)
    );
  }, [
    debouncedAcabamento,
    debouncedCores,
    debouncedNrOs,
    debouncedNrOsList,
    debouncedObservacao,
    debouncedPapel,
    debouncedProcesso,
    debouncedTitulo,
    filters,
    localViewPending,
    textBelowMinLength,
  ]);

  const fullQuery = useOsSearch(datasetFilters, true);
  const fastQuery = useOsSearch(fastFilters, true);
  const listQuery = resolveOsHomeListQuery(fullQuery, fastQuery);
  const listSource = listQuery.source;
  const showingFastOnly = listQuery.showingFastOnly;

  const registerActiveSearch = useOsActiveSearchStore((s) => s.register);
  const clearActiveSearch = useOsActiveSearchStore((s) => s.clear);

  useLayoutEffect(() => {
    registerActiveSearch(datasetFilters, () => {
      void fastQuery.refetch();
      return fullQuery.refetch();
    });
    return () => clearActiveSearch();
  }, [
    clearActiveSearch,
    datasetFilters,
    fastQuery.refetch,
    fullQuery.refetch,
    registerActiveSearch,
  ]);

  useEffect(() => {
    console.info("[OS LIST] os-active-search-refetch-v20250610");
  }, []);

  const savedFiltersQuery = useSavedFilters(ponto);
  const defaultFiltersQuery = useUserFiltersDefault(ponto);
  const yearsQuery = useOsFilterYears(true);
  const defaultYearAdjusted = useRef(false);

  useEffect(() => {
    if (defaultYearAdjusted.current) {
      return;
    }
    const years = yearsQuery.data?.data;
    if (!years?.length) {
      return;
    }
    const preferred = getDefaultYearValue();
    const currentAnos = filters.anos ?? [];
    // Usuário já mudou o ano (ou prefs aplicaram outro) — não forçar novo fetch_all.
    if (currentAnos.length !== 1 || currentAnos[0] !== preferred) {
      defaultYearAdjusted.current = true;
      return;
    }
    const resolved = resolveDefaultYear(preferred, years);
    // Só patcha se o ano corrente não existir na lista do servidor.
    if (resolved != null && resolved !== preferred) {
      patchFilters({ anos: [resolved], page: 1 });
    }
    defaultYearAdjusted.current = true;
  }, [filters.anos, patchFilters, yearsQuery.data]);

  const localView = useMemo(() => {
    const raw = listQuery.hideStalePlaceholder ? [] : (listSource.data?.data ?? []);
    return applyOsHomeLocalView(raw, searchFilters);
  }, [listQuery.hideStalePlaceholder, listSource.data, searchFilters]);

  const rows = localView.rows;
  const meta = useMemo(() => {
    if (listQuery.hideStalePlaceholder) {
      return undefined;
    }
    const base = listSource.data?.meta;
    if (!base) {
      return undefined;
    }
    if (localView.totalRecords == null) {
      return base;
    }
    return {
      ...base,
      total_records: localView.totalRecords,
      total_pages: localView.totalRecords ? 1 : 0,
    };
  }, [listQuery.hideStalePlaceholder, listSource.data?.meta, localView.totalRecords]);

  const markUserListFetch = useCallback(() => {
    setUserListFetchPending(true);
  }, []);

  useEffect(() => {
    if (!fullQuery.isFetching && !fastQuery.isFetching && !isTextFilterPending) {
      setUserListFetchPending(false);
    }
  }, [fastQuery.isFetching, fullQuery.isFetching, isTextFilterPending]);

  const isListFetching =
    manualRefresh ||
    isTextFilterPending ||
    isChoiceFilterPending ||
    listQuery.hideStalePlaceholder ||
    (showingFastOnly && fullQuery.isFetching) ||
    (userListFetchPending && (fullQuery.isFetching || fastQuery.isFetching));

  const handleRefresh = useCallback(async () => {
    setManualRefresh(true);
    const REFRESH_TIMEOUT_MS = 30_000;
    let timedOut = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    try {
      await Promise.race([
        Promise.all([fullQuery.refetch(), fastQuery.refetch()]).then(() => undefined),
        new Promise<void>((resolve) => {
          timer = setTimeout(() => {
            timedOut = true;
            resolve();
          }, REFRESH_TIMEOUT_MS);
        }),
      ]);
      if (timedOut) {
        toast.warning("A atualização da lista está demorando. Tente novamente em alguns segundos.",);
      }
    } catch (err) {
      toast.error(err instanceof Error
          ? err.message
          : "Não foi possível atualizar a lista de OSs.",);
    } finally {
      if (timer != null) {
        clearTimeout(timer);
      }
      setManualRefresh(false);
    }
  }, [fastQuery, fullQuery]);

  const applySavedFilter = useCallback(
    (filter: SavedFilter) => {
      const patch = savedFilterToOsPatch(filter);
      if (osHomePatchTriggersFetch(patch, filters)) {
        markUserListFetch();
      }
      patchFilters(patch);
      setSavedFilterId(String(filter.id));
      setSavedFilterName(filter.nome);
    },
    [filters, markUserListFetch, patchFilters],
  );

  useEffect(() => {
    if (homeDefaultPrefsApplied || prefsBootstrapped) {
      homeDefaultPrefsApplied = true;
      return;
    }
    if (!ponto) {
      homeDefaultPrefsApplied = true;
      setPrefsBootstrapped(true);
      return;
    }
    if (!defaultFiltersQuery.isFetched) {
      return;
    }

    const data = defaultFiltersQuery.data;
    if (data) {
      const patch = userDefaultToOsPatch(data);
      if (patch) {
        patchFilters(patch);
      }
    }
    if (data?.nome_filtro) {
      setSavedFilterName(data.nome_filtro);
      const list = savedFiltersQuery.data;
      if (list) {
        const found = list.find((f) => f.nome === data.nome_filtro);
        if (found) {
          setSavedFilterId(String(found.id));
        }
      }
    }
    homeDefaultPrefsApplied = true;
    setPrefsBootstrapped(true);
  }, [
    defaultFiltersQuery.data,
    defaultFiltersQuery.isFetched,
    patchFilters,
    ponto,
    prefsBootstrapped,
    savedFiltersQuery.data,
  ]);

  useEffect(() => {
    if (!savedFilterName || !savedFiltersQuery.data) {
      return;
    }
    const found = savedFiltersQuery.data.find((f) => f.nome === savedFilterName);
    if (found) {
      setSavedFilterId(String(found.id));
    }
  }, [savedFilterName, savedFiltersQuery.data]);

  const handleSavedFilterChange = (id: string) => {
    setSavedFilterId(id);
    if (!id) {
      return;
    }
    const filter = savedFiltersQuery.data?.find((f) => String(f.id) === id);
    if (filter) {
      applySavedFilter(filter);
    }
  };

  const clearSavedFilterSelection = () => {
    setSavedFilterId("");
    setSavedFilterName(null);
  };

  const titleStatus = useMemo(() => {
    if (savedFilterName) {
      return (
        <span className="font-semibold text-secondary-blue">
          Filtros de Pesquisa: {savedFilterName}
        </span>
      );
    }
    const values = getActiveFilterValueSummary(filters);
    const implicit = getImplicitFilterHints(filters);
    const textHint = getTextFilterMinLengthHint(filters);
    if (values.length === 0) {
      return (
        <span className="text-secondary-blue">
          Filtros de Pesquisa
          {textHint ? (
            <span className="font-normal text-amber-700"> — {textHint}</span>
          ) : null}
          {implicit.length > 0 ? (
            <span className="font-normal text-neutral-500">
              {" "}
              ({implicit.join("; ")})
            </span>
          ) : null}
        </span>
      );
    }
    return (
      <span className="font-semibold text-secondary-blue">
        Filtros de Pesquisa:{" "}
        <span className="font-semibold text-amber-700">
          {values.join(", ")}
        </span>
        {textHint ? (
          <span className="font-normal text-amber-800"> — {textHint}</span>
        ) : null}
        {implicit.length > 0 ? (
          <span className="font-normal text-neutral-500">
            {" "}
            — {implicit.join("; ")}
          </span>
        ) : null}
      </span>
    );
  }, [filters, savedFilterName]);

  useOsRealtimeSync({
    filters: datasetFilters,
  });

  const patchFiltersAndClearSaved = (patch: Parameters<typeof patchFilters>[0]) => {
    if (
      patch.situacao !== undefined ||
      patch.setor !== undefined ||
      patch.prioridade !== undefined ||
      "nrOs" in patch ||
      "nrOsList" in patch ||
      patch.anos !== undefined ||
      patch.ano !== undefined ||
      patch.anoMode !== undefined ||
      patch.produto !== undefined ||
      patch.produtos !== undefined ||
      patch.titulo !== undefined ||
      patch.processo !== undefined ||
      patch.solicitante !== undefined ||
      patch.solicitantes !== undefined ||
      patch.categorias !== undefined ||
      patch.maquinas !== undefined ||
      patch.formatos !== undefined ||
      patch.papel !== undefined ||
      patch.cores !== undefined ||
      patch.acabamento !== undefined ||
      patch.observacao !== undefined ||
      patch.dataEntradaDe !== undefined ||
      patch.dataEntradaAte !== undefined
    ) {
      setSavedFilterName(null);
      setSavedFilterId("");
    }
    if (osHomePatchTriggersFetch(patch, filters)) {
      markUserListFetch();
    }
    patchFilters(patch);
  };

  const handleResetFilters = useCallback(() => {
    markUserListFetch();
    clearSavedFilterSelection();
    setSelected(null);
    useOsFiltersStore.getState().resetFilters();
  }, [markUserListFetch, setSelected]);

  /** Limpa seleção só se a OS principal saiu da lista (Sub OS permanece enquanto o pai existir). */
  useEffect(() => {
    if (!selected) {
      return;
    }
    if (!isParentOsInSearchResults(selected, rows)) {
      setSelected(null);
    }
  }, [rows, selected, setSelected]);

  useEffect(() => {
    const last = lastOsSearchRow(rows);
    const effectiveSelected =
      selected && isParentOsInSearchResults(selected, rows) ? selected : null;
    const decision = shouldAutoSelectLastOsRow({
      lastRow: last,
      selected: effectiveSelected,
      lastAutoKey: lastAutoKeyRef.current,
      editing: historyEditing,
    });
    if (!decision) {
      return;
    }
    lastAutoKeyRef.current = decision.nextAutoKey;
    setSelected(decision.select);
  }, [historyEditing, rows, selected, setSelected]);

  useEffect(() => {
    if (!selected) {
      setMobileView("list");
    }
  }, [selected]);

  // Só o clique do usuário leva aos detalhes; o auto-select da última OS mantém a lista.
  const handleSelectRow = useCallback(
    (row: OsSearchRow | null) => {
      setSelected(row);
      if (row) {
        setMobileView("details");
      }
    },
    [setSelected],
  );

  const handleSortChange = useCallback(
    (sorts: OsSortKey[]) => {
      const patch = { ...sortsToFilterPatch(sorts), page: 1 as const };
      if (osHomePatchTriggersFetch(patch, filters)) {
        markUserListFetch();
      }
      patchFilters(patch);
    },
    [filters, markUserListFetch, patchFilters],
  );

  const handleOpenGerenciaDetail = useCallback(
    (row: OsSearchRow) => {
      if (!can("ctx_detalhes_os") && !can("ctx_editar_os")) {
        return;
      }
      const target: OsSearchRow =
        row.is_sub_os || row.kind === "sub_os"
          ? {
              ...row,
              nr_os: row.parent_nr_os ?? row.nr_os,
              ano: row.parent_ano ?? row.ano,
              is_sub_os: undefined,
              kind: "main_os",
              parent_nr_os: undefined,
              parent_ano: undefined,
              sub_os_id: undefined,
              componente_nome: undefined,
              display_label: undefined,
            }
          : row;
      setSelected(target);
      setGerenciaRowOverride(null);
      setGerenciaDetailOpen(true);
    },
    [can, setSelected],
  );

  const handleExportReport = useCallback(async () => {
    if (textBelowMinLength) {
      toast.warning(getTextFilterMinLengthHint(filters) ??
          "Complete os filtros de texto antes de exportar.",);
      return;
    }
    setIsExportingReport(true);
    try {
      const blob = await exportOsListXlsx(searchFilters);
      downloadOsListXlsx(blob);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Falha ao gerar relatório.",);
    } finally {
      setIsExportingReport(false);
    }
  }, [filters, searchFilters, textBelowMinLength]);

  return (
    <div
      className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto md:h-full md:overflow-hidden"
      data-impede-atualizacao={historyEditing || manualRefresh || isExportingReport}
    >
      <OsFiltersPanel
        onRefresh={handleRefresh}
        isFetching={isListFetching}
        savedFilters={savedFiltersQuery.data ?? []}
        savedFilterId={savedFilterId}
        onSavedFilterChange={handleSavedFilterChange}
        titleStatus={titleStatus}
        onPatchFilters={patchFiltersAndClearSaved}
        onResetFilters={handleResetFilters}
        onOpenSettings={
          can("sb_configuracoes")
            ? () => setSettingsOpen(true)
            : undefined
        }
        onSaveCurrentFilters={
          can("sb_configuracoes")
            ? () => setSaveFiltersOpen(true)
            : undefined
        }
      />

      {/* Rola em vez de cortar quando a altura útil não comporta lista + detalhes (notebooks ~650px). */}
      <div className="flex min-h-min flex-1 flex-col gap-2 md:min-h-0 md:overflow-y-auto">
        {selected ? (
          <div
            className="flex shrink-0 gap-1 rounded-lg border border-sagra-border bg-white p-1 shadow-sm lg:hidden"
            role="tablist"
            aria-label="Alternar lista, detalhes e andamentos"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mobileView === "list"}
              onClick={() => setMobileView("list")}
              data-testid={homeTestIds.osTabLista}
              className={cn(
                "min-h-11 flex-1 rounded-md px-2 text-xs font-semibold transition-colors sm:px-3",
                mobileView === "list"
                  ? "bg-secondary-blue text-white"
                  : "text-neutral-600 hover:bg-slate-50",
              )}
            >
              Lista de OS
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mobileView === "details"}
              onClick={() => setMobileView("details")}
              data-testid={homeTestIds.osTabDetalhes}
              className={cn(
                "min-h-11 flex-1 rounded-md px-2 text-xs font-semibold transition-colors sm:px-3",
                mobileView === "details"
                  ? "bg-secondary-blue text-white"
                  : "text-neutral-600 hover:bg-slate-50",
              )}
            >
              Detalhes
            </button>
            <button
              type="button"
              role="tab"
              data-tour="os-mobile-history-tab"
              data-testid={homeTestIds.osTabAndamentos}
              aria-selected={mobileView === "history"}
              onClick={() => setMobileView("history")}
              className={cn(
                "min-h-11 flex-1 rounded-md px-2 text-xs font-semibold transition-colors sm:px-3",
                mobileView === "history"
                  ? "bg-secondary-blue text-white"
                  : "text-neutral-600 hover:bg-slate-50",
              )}
            >
              Andamentos
            </button>
          </div>
        ) : null}

        <div
          className={osHomeListPaneClassName(
            listExpanded,
            mobileView,
          )}
        >
          <OsOrdersTable
            rows={rows}
            meta={meta}
            isLoading={
              listQuery.hideStalePlaceholder ||
              (!listSource.data &&
                (fastQuery.isLoading || fullQuery.isLoading))
            }
            isFetching={isListFetching}
            isError={Boolean(listSource.isError) && !listSource.data}
            errorMessage={
              listSource.error instanceof Error
                ? listSource.error.message
                : undefined
            }
            onRetry={handleRefresh}
            selectedRow={selected}
            onSelectRow={handleSelectRow}
            selectionLocked={historyEditing}
            sortBy={filters.sortBy}
            sortDir={filters.sortDir}
            sorts={filters.sorts}
            onSortChange={handleSortChange}
            onExportReport={() => void handleExportReport()}
            isExporting={isExportingReport}
            exportDisabled={textBelowMinLength}
            onOpenGerenciaDetail={handleOpenGerenciaDetail}
            listExpanded={listExpanded}
            onListExpandedChange={setListExpanded}
          />
        </div>

        <section
          id={homeTestIds.osHomeDetailsHistory}
          data-testid={homeTestIds.osHomeDetailsHistory}
          className={osHomeDetailsPaneClassName(listExpanded, mobileView)}
          aria-label="Detalhes e histórico da OS"
        >
          <div
            className={cn(
              "flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm",
              mobileView === "history" && "hidden lg:flex",
            )}
          >
            <OsDetailsPanel
              key={
                selected
                  ? `details-${selected.ano}-${selected.nr_os}`
                  : "details-none"
              }
              selected={selected}
              embedded
            />
          </div>
          <div
            className={cn(
              "flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm",
              mobileView === "details" && "hidden lg:flex",
            )}
          >
            <OsHistoryPanel
              key={
                selected
                  ? `history-${selected.ano}-${selected.nr_os}`
                  : "history-none"
              }
              selected={selected}
              embedded
              onEditingChange={setHistoryEditing}
            />
          </div>
        </section>
      </div>

      <OsVincularModal
        row={vincularRow ?? selected}
        open={vincularOpen}
        onClose={() => { setVincularOpen(false); setVincularRow(null); }}
        onNovaOsCriada={(novaOs) => {
          setVincularOpen(false);
          setVincularRow(null);
          setGerenciaRowOverride(novaOs);
          setGerenciaDetailOpen(true);
        }}
      />

      <OsAuditLogModal
        row={selected}
        open={auditLogOpen}
        onClose={() => setAuditLogOpen(false)}
      />

      {gerenciaDetailOpen ? (
        <OsGerenciaDetailModal
          row={gerenciaRowOverride ?? selected}
          open={gerenciaDetailOpen}
          onClose={() => { setGerenciaDetailOpen(false); setGerenciaRowOverride(null); }}
          onNovaOsCriada={setGerenciaRowOverride}
        />
      ) : null}

      <OsPrintModeModal
        open={printModePickerOpen}
        osLabel={
          selected ? `${selected.nr_os}/${selected.ano}` : undefined
        }
        onClose={() => setPrintModePickerOpen(false)}
        onSelect={(mode, provaCor) => {
          setPrintMode(mode);
          setProvaCorOptions(mode === "prova_ficha" ? provaCor : undefined);
          setPrintModePickerOpen(false);
          setPrintOpen(true);
        }}
      />

      <OsPrintFichaModal
        row={selected}
        open={printOpen}
        mode={printMode}
        provaCor={provaCorOptions}
        onClose={() => {
          setPrintOpen(false);
          setProvaCorOptions(undefined);
        }}
      />

      <OsFolderBrowserModal
        row={selected}
        open={folderBrowserOpen}
        onClose={() => setFolderBrowserOpen(false)}
      />

      <OsMoverPastasModal
        row={selected}
        open={moverPastasOpen}
        onClose={() => setMoverPastasOpen(false)}
      />

      <OsNotificarModal
        row={selected}
        open={notificarOpen}
        onClose={() => setNotificarOpen(false)}
      />

      <OsSeparadorModal
        row={selected}
        open={separadorOpen}
        onClose={() => setSeparadorOpen(false)}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
      />

      <OsSaveCurrentFiltersModal
        open={saveFiltersOpen}
        onClose={() => setSaveFiltersOpen(false)}
        onSaved={(nome) => setSavedFilterName(nome)}
      />

      {/* Expõe abertura de modais para o menu de contexto via eventos customizados */}
      <OsHomeModalsBridge
        onVincular={(row) => { setVincularRow(row); setVincularOpen(true); }}
        onAuditLog={() => setAuditLogOpen(true)}
        onFolderBrowser={() => setFolderBrowserOpen(true)}
        onMoverPastas={() => setMoverPastasOpen(true)}
        onPrintPicker={() => {
          if (!selected) {
            toast.warning("Selecione uma OS.");
            return;
          }
          setPrintModePickerOpen(true);
        }}
        onNotificar={() => setNotificarOpen(true)}
        onSeparador={() => {
          if (!selected) {
            toast.warning("Selecione uma OS.");
            return;
          }
          setSeparadorOpen(true);
        }}
      />
    </div>
  );
}

/** Permite ao menu de contexto abrir modais sem acoplar props profundas. */
function OsHomeModalsBridge({
  onVincular,
  onAuditLog,
  onFolderBrowser,
  onMoverPastas,
  onPrintPicker,
  onNotificar,
  onSeparador,
}: {
  onVincular: (row: OsSearchRow | null) => void;
  onAuditLog: () => void;
  onFolderBrowser: () => void;
  onMoverPastas: () => void;
  onPrintPicker: () => void;
  onNotificar: () => void;
  onSeparador: () => void;
}) {
  useEffect(() => {
    const onVinc = (event: Event) => onVincular((event as CustomEvent<OsSearchRow>).detail ?? null);
    const onAudit = () => onAuditLog();
    const onFolder = () => onFolderBrowser();
    const onMove = () => onMoverPastas();
    const onPrintPickerEvent = () => onPrintPicker();
    const onNotificarEvent = () => onNotificar();
    const onSeparadorEvent = () => onSeparador();
    window.addEventListener("sagra:os-vincular", onVinc);
    window.addEventListener("sagra:os-audit-log", onAudit);
    window.addEventListener("sagra:os-folder-browser", onFolder);
    window.addEventListener("sagra:os-mover-pastas", onMove);
    window.addEventListener("sagra:os-print-ficha", onPrintPickerEvent);
    window.addEventListener("sagra:os-notificar", onNotificarEvent);
    window.addEventListener("sagra:os-separador", onSeparadorEvent);
    return () => {
      window.removeEventListener("sagra:os-vincular", onVinc);
      window.removeEventListener("sagra:os-audit-log", onAudit);
      window.removeEventListener("sagra:os-folder-browser", onFolder);
      window.removeEventListener("sagra:os-mover-pastas", onMove);
      window.removeEventListener("sagra:os-print-ficha", onPrintPickerEvent);
      window.removeEventListener("sagra:os-notificar", onNotificarEvent);
      window.removeEventListener("sagra:os-separador", onSeparadorEvent);
    };
  }, [
    onAuditLog,
    onFolderBrowser,
    onMoverPastas,
    onNotificar,
    onPrintPicker,
    onSeparador,
    onVincular,
  ]);
  return null;
}
