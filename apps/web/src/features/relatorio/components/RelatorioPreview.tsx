import { FileSpreadsheet, FileText, Loader2 } from "lucide-react";
import type { ReportColumn, ReportFormat, ReportPreviewResponse } from "../types";

interface RelatorioPreviewProps {
  open: boolean;
  columns: ReportColumn[];
  data?: ReportPreviewResponse;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  page: number;
  onPageChange: (page: number) => void;
  generatingFormat: ReportFormat | null;
  onExportExcel: () => void;
  onGeneratePdf: () => void;
}

function formatValue(value: unknown): string {
  if (value == null) return "";
  if (typeof value === "string") {
    const date = /^(\d{4})-(\d{2})-(\d{2})(?:T.*)?$/.exec(value);
    if (date) return `${date[3]}/${date[2]}/${date[1]}`;
  }
  return String(value);
}

export function RelatorioPreview({ open, columns, data, loading, error, onRetry, page, onPageChange, generatingFormat, onExportExcel, onGeneratePdf }: RelatorioPreviewProps) {
  return (
    <section id="relatorio-visualizacao" className="shrink-0 rounded-lg border border-sagra-border bg-white shadow-sm" aria-label="Visualização do relatório">
      {open ? (
        <div className="p-3">
          {loading ? <p role="status" className="text-sm text-neutral-600">Carregando registros...</p>
            : error ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-red-700"><span>{error}</span><button type="button" onClick={onRetry} className="sagra-btn sagra-btn--outline sagra-btn--sm">Tentar novamente</button></div>
            : columns.length === 0 ? <p className="text-sm text-neutral-600">Selecione pelo menos um campo para visualizar.</p>
            : !data?.rows.length ? <p className="text-sm text-neutral-600">Nenhum registro encontrado.</p>
            : <>
                <div className="max-h-[28rem] overflow-auto rounded border border-sagra-border">
                  <table className="w-full text-left text-sm">
                    <thead className="sticky top-0 bg-slate-100 text-neutral-700"><tr>
                      {columns.map((column) => <th key={column.id} scope="col" className="whitespace-nowrap border-b border-sagra-border px-3 py-2">{column.label}</th>)}
                    </tr></thead>
                    <tbody>{data.rows.map((row, index) => <tr key={index} className="even:bg-slate-50">
                      {columns.map((column) => <td key={column.id} className="max-w-[24rem] border-b border-slate-100 px-3 py-2 align-top">{formatValue(row[column.label])}</td>)}
                    </tr>)}</tbody>
                  </table>
                </div>
                <div className="mt-2 flex items-center justify-end gap-3 text-sm">
                  <button type="button" className="sagra-btn sagra-btn--outline sagra-btn--sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>Anterior</button>
                  <span>Página {page}</span>
                  <button type="button" className="sagra-btn sagra-btn--outline sagra-btn--sm" disabled={!data.has_next} onClick={() => onPageChange(page + 1)}>Próxima</button>
                </div>
              </>}
        </div>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-sagra-border bg-slate-50 px-3 py-2">
        <button type="button" disabled={generatingFormat != null} onClick={onExportExcel} className="flex items-center justify-center gap-1.5 rounded-lg bg-[#217346] px-3 py-2 text-xs font-semibold text-white shadow-sm hover:bg-[#1e6b41] disabled:opacity-60">
          {generatingFormat === "xlsx" ? <Loader2 className="size-3.5 animate-spin" /> : <FileSpreadsheet className="size-3.5" />} Exportar Excel
        </button>
        <button type="button" disabled={generatingFormat != null} onClick={onGeneratePdf} className="sagra-btn sagra-btn--secondary sagra-btn--md shadow-sm hover:opacity-90 disabled:opacity-60">
          {generatingFormat === "html" ? <Loader2 className="size-3.5 animate-spin" /> : <FileText className="size-3.5" />} Gerar PDF
        </button>
      </div>
    </section>
  );
}
