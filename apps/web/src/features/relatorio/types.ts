export type RelatorioSortOrder = "ASC" | "DESC";

export interface ReportColumn {
  id: string;
  label: string;
  db_field: string;
}

export interface ReportRequest {
  filters: Record<string, unknown>;
  columns: ReportColumn[];
  generated_by: string;
  sort_by: string;
  sort_order: RelatorioSortOrder;
}

export type ReportFormat = "html" | "xlsx";

export interface ReportPreviewResponse {
  rows: Record<string, unknown>[];
  has_next: boolean;
}
