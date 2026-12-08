import type { PcpQueueItem } from "@/api/pcp";
import type { InboxOsRef } from "@/features/email/types";

import {
  DASHBOARD_NEW_HIGHLIGHT_MS,
  INBOX_COLUMN_SOURCE,
  INBOX_DISPLAY_SITUACAO,
} from "./constants";
import { pickHighestSoundSlot } from "./notificationSounds";
import type {
  DashboardColumnConfig,
  DashboardConfig,
  DashboardDisplayColumn,
  DashboardOsItem,
  DashboardPriorityType,
  DashboardSoundSlot,
} from "./types";

export function isInboxColumn(
  col: Pick<DashboardColumnConfig, "source">,
): boolean {
  return col.source === INBOX_COLUMN_SOURCE;
}

export function dashboardConfigHasInboxColumn(config: DashboardConfig): boolean {
  return config.columns.some(isInboxColumn);
}

export function hashInboxOsRefs(
  refs: Iterable<{ os: number; ano: number; date?: string | null }>,
): string {
  return [...refs]
    .map((ref) => `${ref.os}-${ref.ano}:${ref.date ?? ""}`)
    .sort()
    .join(";");
}

function resolvePriorityType(prioridade?: string | null): DashboardPriorityType {
  if (!prioridade) {
    return null;
  }
  if (prioridade.includes("Prometido")) {
    return "priority-high";
  }
  if (prioridade.includes("Solicitado")) {
    return "priority-medium";
  }
  return null;
}

function resolveDisplaySituacao(item: PcpQueueItem): string {
  const situacao = item.situacao ?? "";
  const obsText = String(item.observacao ?? "").toLowerCase();
  if (situacao === "Em Execução" && obsText.includes("dar prosseguimento")) {
    return "Dar prosseguimento";
  }
  if (situacao === "Em Execução" && obsText.includes("analis")) {
    return "Analisar arquivo";
  }
  return situacao;
}

/**
 * Andamentos exactos batem só iguais; filtros de destino que terminam em "/"
 * (ex.: "Saída p/") aceitam o valor completo "Saída p/ SEFOC".
 * Evita "Gravação" capturar "Gravação Pendente" / "Gravação Externa".
 */
export function matchesColumnStatus(
  situacao: string,
  statusFilter: string,
): boolean {
  const value = situacao.trim();
  const filter = statusFilter.trim();
  if (!filter) return false;
  if (value === filter) return true;
  if (filter.endsWith("/")) {
    return value.startsWith(filter);
  }
  return false;
}

function getSortWeight(os: DashboardOsItem): number {
  const prio = os.prioridade || "";
  if (prio.includes("Prometido p/")) {
    return 0;
  }
  if (prio.includes("Solicitado p/")) {
    return 1;
  }
  const nr = parseInt(String(os.nr_os), 10);
  if (!Number.isNaN(nr) && nr < 5000) {
    return 2;
  }
  return 3;
}

/** OS reprográfica (< 5000) sempre acima de SP (>= 5000). */
function dashboardProtocolGroup(os: DashboardOsItem): number {
  const nr = parseInt(String(os.nr_os), 10);
  if (!Number.isNaN(nr) && nr < 5000) {
    return 0;
  }
  return 1;
}

function sortByPcp(a: DashboardOsItem, b: DashboardOsItem): number {
  const groupA = dashboardProtocolGroup(a);
  const groupB = dashboardProtocolGroup(b);
  if (groupA !== groupB) {
    return groupA - groupB;
  }

  const hasPcpA = Number.isInteger(a.pcp_ordem);
  const hasPcpB = Number.isInteger(b.pcp_ordem);

  if (hasPcpA || hasPcpB) {
    if (hasPcpA && hasPcpB) {
      return (a.pcp_ordem as number) - (b.pcp_ordem as number);
    }
    if (hasPcpA) {
      return -1;
    }
    return 1;
  }

  const wA = getSortWeight(a);
  const wB = getSortWeight(b);
  if (wA !== wB) {
    return wA - wB;
  }

  const dA = a.last_update ? new Date(a.last_update).getTime() : 0;
  const dB = b.last_update ? new Date(b.last_update).getTime() : 0;
  return dA - dB;
}

export function formatOsNumber(nrOs: number | string, ano: number): string {
  const nr = parseInt(String(nrOs), 10);
  const prefix = !Number.isNaN(nr) && nr < 5000 ? "OS" : "SP";
  const yearSuffix = String(ano).slice(-2);
  return `${prefix} ${nrOs}/${yearSuffix}`;
}

export function formatQueueDisplayLabel(item: PcpQueueItem): string {
  if (item.row_kind === "sub_os") {
    return formatOsNumber(
      item.parent_nr_os ?? item.nr_os,
      item.parent_ano ?? item.ano,
    );
  }
  return formatOsNumber(item.nr_os, item.ano);
}

/** Subtítulo do card: situação; Sub OS prefixa `[componente]`. */
export function formatQueueDisplaySituacao(item: PcpQueueItem): string {
  const situacao = resolveDisplaySituacao(item);
  if (item.row_kind !== "sub_os") {
    return situacao;
  }
  const comp = item.componente_nome?.trim();
  if (!comp) {
    return situacao;
  }
  const prefix = `[${comp}]`;
  if (situacao.startsWith(prefix)) {
    return situacao;
  }
  return situacao ? `${prefix} ${situacao}` : prefix;
}

const FINISHED_SITUACOES = new Set(["Entregue", "Cancelada", "Cancelado"]);

export function osBelongsToDashboardSector(
  item: PcpQueueItem,
  sector: string,
): boolean {
  const situacao = (item.situacao ?? "").trim();
  if (FINISHED_SITUACOES.has(situacao)) {
    return false;
  }

  const itemSetor = (item.setor ?? "").trim();
  return itemSetor === sector.trim();
}

export function osBelongsToAnyDashboardSector(
  item: PcpQueueItem,
  sectors: string[],
): boolean {
  return sectors.some((sector) => osBelongsToDashboardSector(item, sector) || (
    item.row_kind !== "sub_os" &&
    (item.situacao ?? "").trim().toLocaleLowerCase("pt-BR").startsWith("saída parcial") &&
    (item.andamentos_anteriores ?? (item.andamento_anterior ? [item.andamento_anterior] : []))
      .some((previous) => (previous.setor ?? "").trim() === sector.trim())
  ));
}

/** Resolve o setor efetivo da coluna (override ou herança do painel). */
export function resolveColumnSector(
  col: Pick<DashboardColumnConfig, "sector">,
  boardSector: string,
): string {
  const override = (col.sector ?? "").trim();
  return override || boardSector.trim();
}

/** Setores únicos monitorados pelo painel (board + overrides de coluna). */
export function collectDashboardSectors(config: DashboardConfig): string[] {
  const seen = new Set<string>();
  const sectors: string[] = [];
  const push = (raw: string) => {
    const sector = raw.trim();
    if (!sector || seen.has(sector)) {
      return;
    }
    seen.add(sector);
    sectors.push(sector);
  };
  push(config.sector);
  for (const col of config.columns) {
    if (isInboxColumn(col)) {
      continue;
    }
    push(resolveColumnSector(col, config.sector));
  }
  return sectors;
}

/** Remove OS principal e Sub OS associadas do mapa incremental. */
export function removeOsKeysFromMap(
  itemsMap: Map<string, PcpQueueItem>,
  nrOs: number,
  ano: number,
): void {
  const prefix = `${nrOs}-${ano}`;
  for (const key of [...itemsMap.keys()]) {
    if (key === prefix || key.startsWith(`${prefix}-sub-`)) {
      itemsMap.delete(key);
    }
  }
}

/** Atualiza apenas ordem PCP nos itens já exibidos (reordenação manual). */
export function mergePcpOrderIntoItems(
  items: PcpQueueItem[],
  pcpItems: PcpQueueItem[],
): { items: PcpQueueItem[]; changed: boolean } {
  const pcpByKey = new Map(pcpItems.map((item) => [dashboardItemKey(item), item]));
  let changed = false;
  const merged = items.map((item) => {
    const pcp = pcpByKey.get(dashboardItemKey(item));
    if (!pcp) {
      return item;
    }
    const pcp_ordem = pcp.pcp_ordem ?? item.pcp_ordem ?? null;
    const pcp_ultima_atualizacao =
      pcp.pcp_ultima_atualizacao ?? item.pcp_ultima_atualizacao ?? null;
    if (
      pcp_ordem === item.pcp_ordem &&
      pcp_ultima_atualizacao === item.pcp_ultima_atualizacao
    ) {
      return item;
    }
    changed = true;
    return {
      ...item,
      pcp_ordem,
      pcp_ultima_atualizacao,
    };
  });
  return { items: merged, changed };
}

export function dashboardItemKey(item: PcpQueueItem): string {
  if (item.dashboard_anterior) {
    return `${item.nr_os}-${item.ano}-anterior-${item.dashboard_anterior_indice ?? 0}`;
  }
  if (item.row_kind === "sub_os" && item.sub_os_id != null) {
    return `${item.parent_nr_os ?? item.nr_os}-${item.parent_ano ?? item.ano}-sub-${item.sub_os_id}`;
  }
  return `${item.nr_os}-${item.ano}`;
}

/**
 * Une a lista materializada (/os/search — mesma fonte da home) com a fila PCP
 * (ordem manual e cards de Sub OS). A busca materializada prevalece para OS
 * principal; entradas exclusivas da fila PCP (ex.: Sub OS) são preservadas.
 */
export function mergeDashboardQueueSources(
  searchItems: PcpQueueItem[],
  pcpItems: PcpQueueItem[],
): PcpQueueItem[] {
  const pcpMainByKey = new Map<string, PcpQueueItem>();
  for (const item of pcpItems) {
    if (item.row_kind === "sub_os") {
      continue;
    }
    pcpMainByKey.set(dashboardItemKey(item), item);
  }

  const seen = new Set<string>();
  const merged: PcpQueueItem[] = [];

  for (const item of searchItems) {
    const key = dashboardItemKey(item);
    seen.add(key);
    const pcp = pcpMainByKey.get(key);
    merged.push(
      pcp
        ? {
            ...item,
            pcp_ordem: pcp.pcp_ordem ?? item.pcp_ordem ?? null,
            pcp_ultima_atualizacao:
              pcp.pcp_ultima_atualizacao ?? item.pcp_ultima_atualizacao ?? null,
          }
        : item,
    );
  }

  for (const item of pcpItems) {
    const key = dashboardItemKey(item);
    if (seen.has(key)) {
      continue;
    }
    seen.add(key);
    merged.push(item);
  }

  return merged;
}

function resolvePcpOrder(raw: number | null | undefined): number | null {
  return Number.isFinite(Number(raw)) ? Number(raw) : null;
}

function findColumnId(
  config: DashboardConfig,
  item: PcpQueueItem,
): string | null {
  const situacao = item.situacao ?? "";
  const colIndex = config.columns.findIndex((col) => {
    if (isInboxColumn(col)) {
      return false;
    }
    const columnSector = resolveColumnSector(col, config.sector);
    if (!osBelongsToDashboardSector(item, columnSector)) {
      return false;
    }
    return col.statuses.some((statusFilter) =>
      matchesColumnStatus(situacao, statusFilter),
    );
  });
  return colIndex !== -1 ? config.columns[colIndex]!.id : null;
}

function markItemHighlighted(item: DashboardOsItem, now: number): void {
  item.isNew = true;
  item.highlightUntil = now + DASHBOARD_NEW_HIGHLIGHT_MS;
}

function syncItemHighlightState(item: DashboardOsItem, now: number): void {
  item.isNew = (item.highlightUntil ?? 0) > now;
}

function patchDashboardOsItem(
  item: DashboardOsItem,
  os: PcpQueueItem,
): void {
  item.situacao = os.situacao;
  item.setor = os.setor;
  item.titulo = os.titulo;
  item.produto = os.produto;
  item.prioridade = os.prioridade;
  item.last_update = os.last_update;
  item.andamento_usuario = os.andamento_usuario ?? null;
  item.observacao = os.observacao;
  item.data_entrega = os.data_entrega;
  item.entreg_periodo = os.entreg_periodo;
  item.pcp_ordem = resolvePcpOrder(os.pcp_ordem);
  item.pcp_ultima_atualizacao = os.pcp_ultima_atualizacao ?? null;
  item.priorityType = resolvePriorityType(os.prioridade);
  item.displaySituacao = formatQueueDisplaySituacao(os);
  item.row_kind = os.row_kind;
  item.sub_os_id = os.sub_os_id;
  item.componente_nome = os.componente_nome;
  item.parent_nr_os = os.parent_nr_os;
  item.parent_ano = os.parent_ano;
  item.fornecedor_ponto = os.fornecedor_ponto ?? null;
  item.fornecedor_nome = os.fornecedor_nome ?? null;
  item.fornecedores = os.fornecedores ?? null;
}

export function hashDashboardItems(items: Iterable<PcpQueueItem>): string {
  return [...items]
    .map((item) => {
      const key = dashboardItemKey(item);
      return [
        key,
        item.situacao ?? "",
        item.setor ?? "",
        item.pcp_ordem ?? "",
        item.last_update ?? "",
        item.observacao ?? "",
        item.prioridade ?? "",
        item.andamento_usuario ?? "",
        JSON.stringify(item.andamentos_anteriores ?? item.andamento_anterior ?? null),
      ].join("|");
    })
    .sort()
    .join(";");
}

export function hashDashboardBoard(columns: DashboardDisplayColumn[]): string {
  return columns
    .map((col) =>
      [
        col.id,
        col.title,
        (col.sector ?? "").trim(),
        col.hideWhenEmpty === true ? "1" : "0",
        String(col.displayColumns ?? 1),
        String(col.spaceAfter ?? 0),
        isInboxColumn(col) ? INBOX_COLUMN_SOURCE : "",
        col.headerBg ?? "",
        col.headerBg2 ?? "",
        col.statuses.join("\u001f"),
        col.items
          .map(
            (item) =>
              `${item.uniqueKey}:${item.displaySituacao}:${item.pcp_ordem ?? ""}:${item.isNew ? 1 : 0}:${item.last_update ?? ""}:${item.observacao ?? ""}:${item.prioridade ?? ""}:${item.andamento_usuario ?? ""}`,
          )
          .join(","),
      ].join("="),
    )
    .join("|");
}

/** Expira destaques verdes vencidos; retorna true se algum item mudou. */
export function refreshDashboardHighlights(
  masterOpsMap: Map<string, DashboardOsItem>,
  now = Date.now(),
): boolean {
  let changed = false;
  for (const item of masterOpsMap.values()) {
    const shouldBeNew = (item.highlightUntil ?? 0) > now;
    if (item.isNew !== shouldBeNew) {
      item.isNew = shouldBeNew;
      changed = true;
    }
  }
  return changed;
}

function inboxItemKey(os: number, ano: number): string {
  return `inbox:${os}-${ano}`;
}

function emailTime(value?: string | null): number {
  if (!value) {
    return 0;
  }
  const t = new Date(value).getTime();
  return Number.isFinite(t) ? t : 0;
}

export function sortInboxItemsNewestFirst(
  a: DashboardOsItem,
  b: DashboardOsItem,
): number {
  const delta = emailTime(b.last_update) - emailTime(a.last_update);
  if (delta !== 0) {
    return delta;
  }
  return a.uniqueKey.localeCompare(b.uniqueKey, "pt-BR", { numeric: true });
}

function buildInboxDashboardItem(
  ref: InboxOsRef,
  sourceItem: DashboardOsItem | undefined,
): DashboardOsItem {
  const nr_os = ref.os;
  const ano = ref.ano;
  const last_update = ref.date || sourceItem?.last_update || null;
  if (sourceItem) {
    return {
      ...sourceItem,
      nr_os,
      ano,
      uniqueKey: inboxItemKey(nr_os, ano),
      displaySituacao: INBOX_DISPLAY_SITUACAO,
      last_update,
      lastColumnId: null,
      isNew: false,
      highlightUntil: 0,
      row_kind: "main_os",
      sub_os_id: undefined,
      componente_nome: null,
    };
  }
  return {
    nr_os,
    ano,
    uniqueKey: inboxItemKey(nr_os, ano),
    priorityType: null,
    isNew: false,
    displaySituacao: INBOX_DISPLAY_SITUACAO,
    pcp_ordem: null,
    last_update,
    situacao: INBOX_DISPLAY_SITUACAO,
  };
}

function fillInboxColumns(
  columns: DashboardDisplayColumn[],
  config: DashboardConfig,
  masterOpsMap: Map<string, DashboardOsItem>,
  inboxOs: InboxOsRef[] | undefined,
): void {
  const refs = inboxOs ?? [];
  for (let i = 0; i < config.columns.length; i += 1) {
    const col = config.columns[i];
    if (!col || !isInboxColumn(col)) {
      continue;
    }
    const uniqueRefs = new Map<string, InboxOsRef>();
    for (const ref of refs) {
      const os = Number(ref.os);
      const ano = Number(ref.ano);
      if (!Number.isFinite(os) || !Number.isFinite(ano) || os <= 0 || ano <= 0) {
        continue;
      }
      const pairKey = `${os}-${ano}`;
      const previous = uniqueRefs.get(pairKey);
      if (previous && emailTime(previous.date) >= emailTime(ref.date)) {
        continue;
      }
      uniqueRefs.set(pairKey, { os, ano, date: ref.date });
    }
    const items = [...uniqueRefs.values()].map((ref) =>
      buildInboxDashboardItem(
        ref,
        masterOpsMap.get(`${ref.os}-${ref.ano}`),
      ),
    );
    items.sort(sortInboxItemsNewestFirst);
    columns[i]!.items = items;
  }
}

export function processDashboardData(
  rawData: PcpQueueItem[],
  config: DashboardConfig,
  masterOpsMap: Map<string, DashboardOsItem>,
  options?: { now?: number; isInitialLoad?: boolean; inboxOs?: InboxOsRef[] },
): {
  columns: DashboardDisplayColumn[];
  unmappedItems: DashboardOsItem[];
  hiddenCount: number;
  hasNewItems: boolean;
  hasSectorArrivals: boolean;
  arrivalPriority: DashboardSoundSlot | null;
  newItemPriority: DashboardSoundSlot | null;
} {
  const now = options?.now ?? Date.now();
  const isInitialLoad = options?.isInitialLoad === true;
  const incomingIds = new Set<string>();
  let hasNewItems = false;
  const newItemPriorities: DashboardPriorityType[] = [];
  const sectors = collectDashboardSectors(config);
  const expandedData = rawData.flatMap((item) => {
    const history = item.andamentos_anteriores ?? (item.andamento_anterior ? [item.andamento_anterior] : []);
    if (item.row_kind === "sub_os" || !history.length ||
        !(item.situacao ?? "").trim().toLocaleLowerCase("pt-BR").startsWith("saída parcial")) {
      return [item];
    }
    const entries: PcpQueueItem[] = [item, ...history.map((previous, index) => ({
      ...item, ...previous, andamento_anterior: null, andamentos_anteriores: null,
      dashboard_anterior: true, dashboard_anterior_indice: index,
    }))];
    const seenColumns = new Set<string>();
    return entries.filter((entry) => {
      if (!sectors.some((sector) => osBelongsToDashboardSector(entry, sector))) return false;
      const column = findColumnId(config, entry);
      if (column && seenColumns.has(column)) return false;
      if (column) seenColumns.add(column);
      return true;
    });
  });
  const presenceKeys = (item: PcpQueueItem) =>
    sectors
      .filter((sector) => osBelongsToDashboardSector(item, sector))
      .map(
        (sector) =>
          `${item.parent_nr_os ?? item.nr_os}-${item.parent_ano ?? item.ano}:${sector}`,
      );
  // Compara a presença da OS no setor antes de alterar os objetos do mapa.
  // Outra coluna ou outro componente da mesma OS não representa uma chegada.
  const previousPresence = new Set(
    [...masterOpsMap.values()].flatMap(presenceKeys),
  );
  const arrivalPriorities: DashboardPriorityType[] = [];
  if (!isInitialLoad) {
    for (const item of expandedData) {
      if (presenceKeys(item).some((key) => !previousPresence.has(key))) {
        arrivalPriorities.push(resolvePriorityType(item.prioridade));
      }
    }
  }
  const hasSectorArrivals = arrivalPriorities.length > 0;

  const tempColumns: DashboardDisplayColumn[] = config.columns.map((col) => ({
    ...col,
    items: [],
  }));
  const tempUnmapped: DashboardOsItem[] = [];
  let hidden = 0;

  for (const os of expandedData) {
    const uniqueKey = dashboardItemKey(os);
    incomingIds.add(uniqueKey);
    const currentColumnId = findColumnId(config, os);

    let item: DashboardOsItem;
    if (masterOpsMap.has(uniqueKey)) {
      item = masterOpsMap.get(uniqueKey)!;
      patchDashboardOsItem(item, os);
      syncItemHighlightState(item, now);
    } else {
      item = {
        ...os,
        uniqueKey,
        priorityType: resolvePriorityType(os.prioridade),
        isNew: false,
        pcp_ordem: resolvePcpOrder(os.pcp_ordem),
        displaySituacao: formatQueueDisplaySituacao(os),
        lastColumnId: null,
        highlightUntil: 0,
      };
      if (!isInitialLoad) {
        markItemHighlighted(item, now);
        hasNewItems = true;
        newItemPriorities.push(item.priorityType);
      }
      masterOpsMap.set(uniqueKey, item);
    }

    if (
      !isInitialLoad &&
      currentColumnId &&
      item.lastColumnId &&
      item.lastColumnId !== currentColumnId
    ) {
      markItemHighlighted(item, now);
      hasNewItems = true;
      newItemPriorities.push(item.priorityType);
    }

    item.lastColumnId = currentColumnId;

    const colIndex = config.columns.findIndex((col) => col.id === currentColumnId);
    if (colIndex !== -1) {
      tempColumns[colIndex]!.items.push(item);
    } else {
      hidden += 1;
      tempUnmapped.push(item);
    }
  }

  for (const key of [...masterOpsMap.keys()]) {
    if (!incomingIds.has(key)) {
      masterOpsMap.delete(key);
    }
  }

  fillInboxColumns(tempColumns, config, masterOpsMap, options?.inboxOs);

  for (const col of tempColumns) {
    if (isInboxColumn(col)) {
      continue;
    }
    col.items.sort(sortByPcp);
  }
  tempUnmapped.sort(sortByPcp);

  return {
    columns: tempColumns,
    unmappedItems: tempUnmapped,
    hiddenCount: hidden,
    hasNewItems,
    hasSectorArrivals,
    arrivalPriority: hasSectorArrivals
      ? pickHighestSoundSlot(arrivalPriorities)
      : null,
    newItemPriority: hasNewItems
      ? pickHighestSoundSlot(newItemPriorities)
      : null,
  };
}

export function emptyDisplayColumns(
  config: DashboardConfig,
): DashboardDisplayColumn[] {
  return config.columns.map((col) => ({ ...col, items: [] }));
}

/** Colunas a renderizar no board (respeita hideWhenEmpty). */
export function getVisibleDashboardColumns(
  columns: DashboardDisplayColumn[],
): DashboardDisplayColumn[] {
  return columns.filter(
    (col) => !col.hideWhenEmpty || col.items.length > 0,
  );
}

export function buildDashboardConfigSignature(config: DashboardConfig): string {
  return JSON.stringify({
    sector: config.sector,
    headerTitle: config.headerTitle ?? null,
    columnCount: config.columnCount,
    showAndamentoTime: config.showAndamentoTime !== false,
    // Admin liga/desliga o lançamento pelo card remotamente: precisa contar
    // na assinatura para o painel aplicar a mudança.
    cardLaunch: config.cardLaunch?.enabled
      ? config.cardLaunch.identityMode
      : null,
    terminalConsulta: config.terminalConsulta ?? null,
    cardStyle: config.cardStyle ?? null,
    theme: config.theme ?? null,
    notificationSound: config.notificationSound ?? null,
    notificationSounds: config.notificationSounds ?? null,
    columns: config.columns.map((col) => ({
      id: col.id,
      title: col.title,
      statuses: col.statuses,
      sector: (col.sector ?? "").trim() || undefined,
      hideWhenEmpty: col.hideWhenEmpty === true ? true : undefined,
      displayColumns: col.displayColumns ?? 1,
      spaceAfter: col.spaceAfter ?? 0,
      source: isInboxColumn(col) ? INBOX_COLUMN_SOURCE : undefined,
      headerBg: col.headerBg || undefined,
      headerBg2: col.headerBg2 || undefined,
    })),
  });
}
