import { AVAILABLE_FIELDS } from "./constants";
import type { ReportColumn } from "./types";
import { buildOsSearchQueryString } from "@/api/os";
import { buildOsHomeSearchFilters, normalizeOsSearchFilters } from "@/features/os/osSearchUtils";
import type { OsSearchFilters } from "@/features/os/types";

export function getDefaultFieldSelection(): Record<string, boolean> {
  const selection: Record<string, boolean> = {};
  for (const group of AVAILABLE_FIELDS) {
    for (const field of group.fields) {
      selection[field.id] = Boolean(field.default);
    }
  }
  return selection;
}

export function getSortOptions(): { value: string; label: string }[] {
  const seen = new Set<string>();
  const options: { value: string; label: string }[] = [];
  for (const group of AVAILABLE_FIELDS) {
    for (const field of group.fields) {
      if (!seen.has(field.db)) {
        seen.add(field.db);
        options.push({ value: field.db, label: field.label });
      }
    }
  }
  return options;
}

/** Compartilha os critérios efetivos da busca da home com prévia e exportação. */
export function reportSearchFilters(filters: OsSearchFilters): OsSearchFilters {
  return normalizeOsSearchFilters(buildOsHomeSearchFilters(filters, filters));
}

export function buildReportFilters(filters: OsSearchFilters, debitarCgraf = false): Record<string, unknown> {
  const params = new URLSearchParams(buildOsSearchQueryString(reportSearchFilters(filters)));
  const lists = new Set(["nros", "anos", "produtos", "solicitantes", "categorias", "maquinas", "situacao", "setor", "prioridade", "formatos"]);
  const result: Record<string, unknown> = { home_search: true };
  for (const [key, value] of params) {
    if (lists.has(key)) {
      result[key] ??= [];
      (result[key] as string[]).push(value);
    } else if (["include_finished", "include_os", "include_sp", "exact_os_lookup"].includes(key)) {
      result[key] = value === "true";
    } else if (!["page", "limit", "fetch_all", "simple_pagination", "include_total", "sorts", "sort_by", "sort_dir"].includes(key)) {
      result[key] = value;
    }
  }
  if (debitarCgraf) result["debitar_cgraf"] = true;
  return result;
}

export function buildSelectedColumns(
  fieldSelection: Record<string, boolean>,
): ReportColumn[] {
  const columns: ReportColumn[] = [];
  for (const group of AVAILABLE_FIELDS) {
    for (const field of group.fields) {
      if (fieldSelection[field.id]) {
        columns.push({
          id: field.id,
          label: field.label,
          db_field: field.db,
        });
      }
    }
  }
  return columns;
}
