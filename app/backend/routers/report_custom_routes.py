from fastapi import APIRouter, HTTPException, Body
from fastapi.responses import HTMLResponse, StreamingResponse
from typing import List, Optional, Any, Dict, Union
from pydantic import BaseModel, Field
from services.os_search_service import OS_SEARCH_MAX_LIMIT, execute_os_search
from database import db
import logging
import datetime
from io import BytesIO
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

router = APIRouter()
logger = logging.getLogger(__name__)
_REPORT_DEFAULT_SORT = "p.AnoProtocolo DESC, p.NroProtocolo"

class ReportColumn(BaseModel):
    id: str
    label: str
    db_field: str

class ReportRequest(BaseModel):
    filters: Dict[str, Any]
    columns: List[ReportColumn]
    generated_by: Optional[str] = None
    sort_by: Optional[str] = None
    sort_order: Optional[str] = "DESC"


class HomeSearchFilters(BaseModel):
    nr_os: Optional[int] = None
    nros: List[int] = Field(default_factory=list)
    anos: List[int] = Field(default_factory=list)
    produtos: List[str] = Field(default_factory=list)
    titulo: Optional[str] = None
    solicitantes: List[str] = Field(default_factory=list)
    situacao: List[str] = Field(default_factory=list)
    setor: List[str] = Field(default_factory=list)
    prioridade: List[str] = Field(default_factory=list)
    processo: Optional[str] = None
    categorias: List[str] = Field(default_factory=list)
    maquinas: List[str] = Field(default_factory=list)
    formatos: List[str] = Field(default_factory=list)
    papel: Optional[str] = None
    cores: Optional[str] = None
    acabamento: Optional[str] = None
    observacao: Optional[str] = None
    data_entrada_de: Optional[str] = None
    data_entrada_ate: Optional[str] = None
    include_finished: bool = True
    include_os: bool = True
    include_sp: bool = True
    debitar_cgraf: bool = False
    exact_os_lookup: bool = False


def _home_search_report_keys(filters: dict) -> list:
    """Usa a mesma busca da home para selecionar os protocolos do relatório."""
    from pydantic import ValidationError
    try:
        search = HomeSearchFilters.model_validate(filters).model_dump()
        # O atalho exato da API ignora parte dos filtros, aplicados localmente na home.
        search['exact_os_lookup'] = False
        keys = set()
        page = 1
        while True:
            result = execute_os_search(**search, page=page, limit=OS_SEARCH_MAX_LIMIT,
                                       simple_pagination=True, include_total=False)
            for row in result.get('data') or []:
                if row.get('nr_os') is not None and row.get('ano') is not None:
                    keys.add((int(row['nr_os']), int(row['ano'])))
            if not result.get('meta', {}).get('has_next'):
                break
            if page >= 100:
                raise ValueError('O relatório excede o limite de registros; refine os filtros.')
            page += 1
        return sorted(keys)
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

def fetch_report_data(req: ReportRequest, *, limit: Optional[int] = None, offset: int = 0) -> List[dict]:
    # 1. Build Query
    select_parts = []
    for col in req.columns:
        select_parts.append(f"{col.db_field} AS `{col.label}`")

    base_query = """
        FROM tabProtocolos AS p
        LEFT JOIN tabDetalhesServico AS d ON (p.NroProtocolo = d.NroProtocoloLinkDet) AND (p.AnoProtocolo = d.AnoProtocoloLinkDet)
        LEFT JOIN tabAndamento AS a ON (p.NroProtocolo = a.NroProtocoloLink) AND (p.AnoProtocolo = a.AnoProtocoloLink)
        LEFT JOIN tabMidiaDigital AS md ON (p.NroProtocolo = md.NroProtocoloLinkMidia) AND (p.AnoProtocolo = md.AnoProtocoloLinkMidia)
    """

    filters = " WHERE a.UltimoStatus = 1"
    params = {}

    f = req.filters
    if f.get('home_search') is True:
        base_query = base_query.replace('LEFT JOIN tabAndamento AS a ON (p.NroProtocolo = a.NroProtocoloLink) AND (p.AnoProtocolo = a.AnoProtocoloLink)', 'LEFT JOIN tabAndamento AS a ON (p.NroProtocolo = a.NroProtocoloLink) AND (p.AnoProtocolo = a.AnoProtocoloLink) AND a.UltimoStatus = 1')
        filters = ' WHERE 1=1'
        keys = _home_search_report_keys(f)
        if not keys:
            return []
        placeholders = []
        for i, (nr_os, ano) in enumerate(keys):
            placeholders.append(f"(%(nr_{i})s, %(ano_{i})s)")
            params[f'nr_{i}'] = nr_os
            params[f'ano_{i}'] = ano
        filters += f" AND (p.NroProtocolo, p.AnoProtocolo) IN ({', '.join(placeholders)})"
    else:
        # Apply Filters (Same logic as search_os)
        f = req.filters
        if isinstance(f.get('include_finished'), str):
                include_finished = f.get('include_finished').lower() == 'true'
        else:
                include_finished = bool(f.get('include_finished'))

        if not include_finished:
            filters += " AND a.SituacaoLink NOT IN ('Entregue', 'Cancelada', 'Cancelado')"

        if f.get('nr_os'):
            filters += " AND p.NroProtocolo = %(nr_os)s"
            params['nr_os'] = f.get('nr_os')
        if f.get('ano'):
            filters += " AND p.AnoProtocolo = %(ano)s"
            params['ano'] = f.get('ano')
        if f.get('produto'):
            filters += " AND d.TipoPublicacaoLink LIKE %(produto)s"
            params['produto'] = f"%{f.get('produto')}%"
        if f.get('titulo'):
            filters += " AND d.Titulo LIKE %(titulo)s"
            params['titulo'] = f"%{f.get('titulo')}%"
        if f.get('solicitante'):
            filters += " AND p.NomeUsuario LIKE %(solicitante)s"
            params['solicitante'] = f"%{f.get('solicitante')}%"

        # List filters
        situacao = f.get('situacao')
        if situacao:
            if isinstance(situacao, str): situacao = [situacao]
            if len(situacao) > 0:
                clean_list = [s for s in situacao if s] # Basic cleanup
                if clean_list:
                    placeholders = ', '.join([f'%(situacao_{i})s' for i in range(len(clean_list))])
                    filters += f" AND a.SituacaoLink IN ({placeholders})"
                    for i, s in enumerate(clean_list):
                        params[f'situacao_{i}'] = s

        setor = f.get('setor')
        if setor:
            if isinstance(setor, str): setor = [setor]
            if len(setor) > 0:
                clean_list = [s for s in setor if s]
                if clean_list:
                    placeholders = ', '.join([f'%(setor_{i})s' for i in range(len(clean_list))])
                    filters += f" AND a.SetorLink IN ({placeholders})"
                    for i, s in enumerate(clean_list):
                        params[f'setor_{i}'] = s

        prioridade = f.get('prioridade')
        if prioridade:
            if isinstance(prioridade, str): prioridade = [prioridade]
            if len(prioridade) > 0:
                clean_list = [s for s in prioridade if s]
                if clean_list:
                    placeholders = ', '.join([f'%(prio_{i})s' for i in range(len(clean_list))])
                    filters += f" AND p.EntregPrazoLink IN ({placeholders})"
                    for i, s in enumerate(clean_list):
                        params[f'prio_{i}'] = s

    # Ordering
    sort_by = req.sort_by
    sort_order = req.sort_order if req.sort_order in ['ASC', 'DESC'] else 'DESC'

    if sort_by and sort_by.strip():
         # Basic sanitization to prevent injection if it's not a known field
         # Ideally we validate against a whitelist of columns, but for now specific characters check
         # or rely on frontend sending valid "table.column"
         safe_sort = sort_by.replace(';', '').replace('DROP', '').replace('DELETE', '').strip()

         # Special case: default composite sort
         if safe_sort == _REPORT_DEFAULT_SORT:
             order_by = f" ORDER BY p.AnoProtocolo {sort_order}, p.NroProtocolo {sort_order}"
         elif 'Num' in safe_sort or 'Ano' in safe_sort:
             order_by = f" ORDER BY {safe_sort} {sort_order}"
         else:
             order_by = f" ORDER BY {safe_sort} {sort_order}, p.AnoProtocolo DESC, p.NroProtocolo DESC"
    else:
        order_by = " ORDER BY p.AnoProtocolo DESC, p.NroProtocolo DESC, p.DataEntrada DESC"

    full_query = f"SELECT {', '.join(select_parts)} {base_query} {filters} {order_by}"

    if limit is not None:
        full_query += " LIMIT %(report_limit)s OFFSET %(report_offset)s"
        params['report_limit'] = limit
        params['report_offset'] = offset
    return db.execute_query(full_query, params)


class ReportPreviewRequest(ReportRequest):
    page: int = Field(default=1, ge=1, le=10000)
    page_size: int = Field(default=50, ge=1, le=100)


# Os identificadores SQL não podem ser passados como parâmetros do driver.
# Esta lista corresponde aos campos disponíveis na página de relatórios.
_REPORT_PREVIEW_FIELDS = {
    "p.NroProtocolo",
    "p.AnoProtocolo",
    "p.DataEntrada",
    "a.SituacaoLink",
    "a.SetorLink",
    "p.NomeUsuario",
    "p.CodUsuarioLink",
    "p.Titular",
    "p.OrgInteressado",
    "p.SiglaOrgao",
    "p.GabSalaUsuario",
    "p.RamalUsuario",
    "p.ContatoTrab",
    "d.Titulo",
    "d.TipoPublicacaoLink",
    "d.FormatoLink",
    "d.MaquinaLink",
    "d.Tiragem",
    "d.TiragemSolicitada",
    "d.Pags",
    "d.FrenteVerso",
    "d.ModelosArq",
    "d.PapelLink",
    "d.PapelDescricao",
    "d.Cores",
    "d.CoresDescricao",
    "d.DescAcabamento",
    "d.Observ",
    "p.EntregPrazoLink",
    "p.EntregData",
    "p.EntregaFormaLink",
    "p.ResponsavelGrafLink",
    "p.ProcessoSolicit",
    "p.CSnro",
    "p.CotaRepro",
    "p.CotaCartao",
    "md.MidiaDigitDescricao",
}


@router.post("/reports/preview")
def report_preview(req: ReportPreviewRequest):
    import re

    if not req.columns or any(
        column.db_field not in _REPORT_PREVIEW_FIELDS
        or not re.fullmatch(r"[\w .()/Á-ú-]{1,80}", column.label)
        for column in req.columns
    ):
        raise HTTPException(status_code=400, detail="Campos de relatório inválidos.")
    if req.sort_by and req.sort_by not in _REPORT_PREVIEW_FIELDS and req.sort_by != _REPORT_DEFAULT_SORT:
        raise HTTPException(status_code=400, detail="Ordenação inválida.")
    rows = fetch_report_data(req, limit=req.page_size + 1, offset=(req.page - 1) * req.page_size)
    return {"rows": rows[:req.page_size], "has_next": len(rows) > req.page_size}


@router.post("/reports/preview-count")
def report_preview_count(filters: Dict[str, Any] = Body(...)):
    return {"count": len(_home_search_report_keys(filters))}


@router.post("/reports/custom")
def generate_custom_report(req: ReportRequest):
    try:
        rows = fetch_report_data(req)
        return HTMLResponse(content=render_report_html(rows, req.columns, req.generated_by))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating HTML report: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/reports/custom/xlsx")
def generate_custom_report_xlsx(req: ReportRequest):
    try:
        rows = fetch_report_data(req)

        # Create Excel
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Relatório"

        # Headers
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="4CAF50", end_color="4CAF50", fill_type="solid")

        for col_idx, col in enumerate(req.columns, 1):
            cell = ws.cell(row=1, column=col_idx, value=col.label)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal='center')

        # Data
        for row_idx, row_data in enumerate(rows, 2):
            for col_idx, col in enumerate(req.columns, 1):
                val = row_data.get(col.label)

                # Format dates
                if isinstance(val, (datetime.date, datetime.datetime)):
                     # Excel handles date objects natively if we keep them as objects,
                     # but string format is safer for consistency unless we set number_format
                     val = val.strftime("%d/%m/%Y")

                ws.cell(row=row_idx, column=col_idx, value=val)

        # Auto-adjust column widths
        for col in ws.columns:
            max_length = 0
            column = col[0].column_letter # Get the column name
            for cell in col:
                try:
                    if len(str(cell.value)) > max_length:
                        max_length = len(str(cell.value))
                except:
                    pass
            adjusted_width = (max_length + 2)
            ws.column_dimensions[column].width = min(adjusted_width, 50) # Cap width

        # Save to buffer
        output = BytesIO()
        wb.save(output)
        output.seek(0)

        filename = f"Relatorio_Sagra_{datetime.datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"

        headers = {
            'Content-Disposition': f'attachment; filename="{filename}"'
        }

        return StreamingResponse(output, headers=headers, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generating XLSX report: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def render_report_html(rows: List[dict], columns: List[ReportColumn], user: str):
    # CSS for printing support
    css = """
    body { font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; font-size: 12px; margin: 20px; }
    h1 { color: #2c3e50; border-bottom: 2px solid #2ecc71; padding-bottom: 10px; }
    .meta { color: #7f8c8d; margin-bottom: 20px; font-size: 0.9em; }
    table { width: 100%; border-collapse: collapse; margin-top: 10px; }
    th { background-color: #f2f2f2; border: 1px solid #ddd; padding: 8px; text-align: left; font-weight: 600; color: #333; }
    td { border: 1px solid #ddd; padding: 6px 8px; vertical-align: top; }
    tr:nth-child(even) { background-color: #f9f9f9; }
    tr:hover { background-color: #f1f1f1; }
    @media print {
        @page { size: landscape; margin: 10mm; }
        body { margin: 0; -webkit-print-color-adjust: exact; }
    }
    """

    headers = "".join([f"<th>{col.label}</th>" for col in columns])

    rows_html = ""
    for row in rows:
        cells = ""
        for col in columns:
            val = row.get(col.label)

            # Format dates nicely
            if isinstance(val, datetime.date) or isinstance(val, datetime.datetime):
                val = val.strftime("%d/%m/%Y")

            # None to empty
            if val is None: val = ""

            cells += f"<td>{val}</td>"
        rows_html += f"<tr>{cells}</tr>"

    date_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    user_str = f"Gerado por: {user} - " if user else ""
    total = len(rows)

    html = f"""
    <!DOCTYPE html>
    <html lang="pt-BR">
    <head>
        <meta charset="UTF-8">
        <title>Relatório Personalizado - SAGRA</title>
        <style>{css}</style>
    </head>
    <body>
        <h1>Relatório de Protocolos</h1>
        <div class="meta">
            {user_str}{date_str}<br>
            <strong>Total de Registros: {total}</strong>
        </div>
        <table>
            <thead>
                <tr>{headers}</tr>
            </thead>
            <tbody>
                {rows_html}
            </tbody>
        </table>
        <script>
            // Auto open print dialog optionally?
            // window.print();
        </script>
    </body>
    </html>
    """
    return html

