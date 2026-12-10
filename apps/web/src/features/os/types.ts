/** Linha retornada por GET /api/os/search */
export interface OsSearchRow {
  nr_os: number;
  ano: number;
  titulo?: string | null;
  solicitante?: string | null;
  situacao?: string | null;
  prioridade?: string | null;
  produto?: string | null;
  /** Tiragem de tabDetalhesServico, preenchida por GET /api/os/search. */
  tiragem?: string | number | null;
  maquina?: string | null;
  formato?: string | null;
  setor?: string | null;
  data_entrada?: string | null;
  data_entrega?: string | null;
  entreg_periodo?: string | null;
  last_update?: string | null;
  andamento_usuario?: string | null;
  /** Ponto do andamento atual, preenchido por GET /api/os/search. */
  andamento_ponto?: string | null;
  observacao?: string | null;
  andamento_anterior?: {
    situacao?: string | null;
    setor?: string | null;
    last_update?: string | null;
    observacao?: string | null;
    andamento_usuario?: string | null;
  } | null;
  andamentos_anteriores?: NonNullable<OsSearchRow["andamento_anterior"]>[] | null;
  /** Preenchido por GET /api/os/search (opcional, retrocompatível). */
  has_sub_os?: boolean;
  sub_os_count?: number;
  /** Preenchido por GET /api/os/search quando filtro bate no status da Sub OS. */
  matched_via_sub_os?: boolean;
  /** Sub OS lógica (não é linha de busca server-side). */
  kind?: "main_os" | "sub_os";
  is_sub_os?: boolean;
  sub_os_id?: number;
  componente_id?: number;
  componente_nome?: string;
  display_label?: string;
  parent_nr_os?: number;
  parent_ano?: number;
  congelada?: boolean;
  /** Preenchido por GET /api/os/search?painel=1 quando setor = Grav. Externa. */
  fornecedor_ponto?: string | null;
  fornecedor_nome?: string | null;
  fornecedores?: { ponto?: string | null; nome?: string | null }[] | null;
}

export interface OsSearchMeta {
  page: number;
  limit: number;
  has_next?: boolean;
  simple_pagination?: boolean;
  total_records?: number;
  total_pages?: number;
}

export interface OsSearchResponse {
  data: OsSearchRow[];
  meta: OsSearchMeta;
}

export type OsSortDir = "asc" | "desc";

/** Colunas ordenáveis na busca (espelha OS_SEARCH_SORT_COLUMNS no backend). */
export type OsSortColumn =
  | "nr_os"
  | "ano"
  | "produto"
  | "titulo"
  | "solicitante"
  | "situacao"
  | "setor"
  | "prioridade"
  | "data_entrada"
  | "data_entrega";

export type YearFilterMode = "from" | "specific";

export interface OsSearchFilters {
  /** Primeiro Nr OS digitado (âncora/lookup exato). */
  nrOs?: number;
  /** Vários Nr OS (campo separado por vírgula). Só com 2+ números; inclui `nrOs`. */
  nrOsList?: number[];
  /** @deprecated Preferir `anos` (home). Mantido para compatibilidade legado. */
  ano?: number;
  /** @deprecated Home usa anos específicos via `anos`. */
  anoMode?: YearFilterMode;
  /** Anos específicos (multiselect). Vazio = todos. */
  anos: number[];
  /** Legado — texto livre; ignorado quando `produtos` tem itens. */
  produto?: string;
  produtos: string[];
  titulo?: string;
  /** Processo solicitação — máscara 00.000.000/0000. */
  processo?: string;
  /** Legado — texto livre; ignorado quando `solicitantes` tem itens. */
  solicitante?: string;
  solicitantes: string[];
  categorias: string[];
  maquinas: string[];
  situacao: string[];
  setor: string[];
  prioridade: string[];
  /** Formatos (detalhes) — multi, estilo produto. */
  formatos?: string[];
  papel?: string;
  cores?: string;
  acabamento?: string;
  /** Observação do detalhe (`tabDetalhesServico.Observ`), não do andamento. */
  observacao?: string;
  /** Intervalo de data de entrada (YYYY-MM-DD). */
  dataEntradaDe?: string;
  dataEntradaAte?: string;
  includeFinished: boolean;
  includeOs: boolean;
  includeSp: boolean;
  page: number;
  limit: number;
  sortBy?: OsSortColumn;
  sortDir?: OsSortDir;
  /** Fila cumulativa da home (1º, 2º, …). `sortBy`/`sortDir` espelham o primeiro. */
  sorts?: Array<{ column: OsSortColumn; dir: OsSortDir }>;
  /** Busca por Nr OS: fast path SQL; situação/setor/prioridade/OS/SP aplicados após enrich. */
  exactOsLookup?: boolean;
  /** Home: GET /os/search com teto alto (sem paginação de UI). */
  fetchAll?: boolean;
  /**
   * Quando false, omite include_total no GET (primeira página rápida).
   * Default/omitido: total incluído fora de exactOsLookup.
   */
  includeTotal?: boolean;
}

/** Primeira página da home (progressivo) — time-to-first-row. */
export const OS_HOME_FAST_PAGE_SIZE = 80;

export interface AuxOption {
  value: string;
  label: string;
}

export const PRIORIDADE_OPTIONS: AuxOption[] = [
  { value: "Normal", label: "Normal" },
  { value: "Solicitado p/", label: "Solicitado p/" },
  { value: "Prometido p/", label: "Prometido p/" },
];

/** Tamanho padrão de página da listagem de OS (preview/relatório e callers paginados). */
export const DEFAULT_PAGE_SIZE = 20;

/** GET /api/os/{ano}/{id}/details */
export interface OsDetails {
  MaquinaLink?: string | null;
  Tiragem?: string | number | null;
  EntregPrazoLink?: string | null;
  FormatoLink?: string | null;
  ModelosArq?: string | null;
  Pags?: string | number | null;
  EntregData?: string | null;
  EntregPeriodo?: string | null;
  DescAcabamento?: string | null;
  PapelLink?: string | null;
  PapelDescricao?: string | null;
  Cores?: string | null;
  CoresDescricao?: string | null;
  Observ?: string | null;
  ContatoTrab?: string | null;
  FrenteVerso?: boolean | number | null;
}

export interface OsComponenteRow {
  id: number;
  nome: string;
  nome_normalizado: string;
  tipo?: string | null;
  ordem: number;
  ativo: boolean;
  lotes: unknown[];
  acabamentos?: Array<{
    catalog_id?: number;
    label?: string;
    variacao_id?: number;
    variacao_label?: string;
    obs?: string;
  }>;
  acabamentos_gerais?: Array<{
    catalog_id?: number;
    label?: string;
    variacao_id?: number;
    variacao_label?: string;
    obs?: string;
  }>;
  verso_em_branco?: boolean;
}

export interface SubOsRow {
  id: number;
  display_name: string;
  componente_id: number;
  componente_nome: string;
  componente_tipo?: string | null;
  situacao?: string | null;
  setor?: string | null;
  data?: string | null;
  situacao_atual?: string | null;
  setor_atual?: string | null;
  observacao_atual?: string | null;
  data_atual?: string | null;
  ultimo_status_id?: number | null;
  has_history?: boolean;
  row_kind?: "sub_os";
  congelada: boolean;
  ativo: boolean;
}

export interface SubOsHistoryRow {
  id: number;
  situacao: string;
  setor: string;
  observacao?: string | null;
  data?: string | null;
  ultimo_status: boolean;
  ponto?: string | null;
  usuario_nome?: string | null;
  cod_status_espelho?: string | null;
  source_type?: string | null;
  source_cod_status?: string | null;
  herdado_da_os_principal?: boolean;
}

export interface SubOsHistoryPayload {
  situacao: string;
  setor: string;
  obs: string;
  usuario: string;
}

/** GET /api/os/{ano}/{id}/history */
export interface OsHistoryRow {
  CodStatus: string;
  SituacaoLink?: string | null;
  SetorLink?: string | null;
  Data?: string | null;
  Ponto?: string | null;
  usuario_nome?: string | null;
  Observaçao?: string | null;
}

/** Dados de entrega gravados em tabProtocolos ao lançar andamento Entregue. */
export interface ProtocoloEntregaPayload {
  data?: string;
  armazenado_em?: string;
  recado_com?: string;
  entregue_para?: string;
  nr_ponto?: string;
  data_entrega?: string;
  entregue_por?: string;
  setor?: string;
}

export interface GravacaoPendenteArquivoInput {
  absolute_path: string;
  nome: string;
  maquina?: string | null;
}

export interface GravacaoPendenteChapaInput {
  maquina: string;
  quantidade: number;
}

export interface HistoryPayload {
  situacao: string;
  setor: string;
  obs: string;
  usuario: string;
  cod_status?: string;
  /** Obrigatório quando a OS possui Sub OSs ativas e o destino é a OS principal. */
  confirm_main_os_target?: boolean;
  /** Reúne Sub OSs na OS principal e aplica o andamento a todos os componentes. */
  unir_sub_os?: boolean;
  protocolo_entrega?: ProtocoloEntregaPayload;
  gravacao_pendente_arquivos?: GravacaoPendenteArquivoInput[];
  gravacao_pendente_chapas?: GravacaoPendenteChapaInput[];
  gravacao_pendente_juntadas?: { numero: number; ano: number }[];
  gravacao_pendente_componente?: "todos" | "capa" | "miolo";
  /** Texto exclusivo da sessão de Gravação Pendente/Externa; não inclui observação digitada na home. */
  gravacao_pendente_observacao_biro?: string;
  /** Painel tablet: token do reconhecimento facial (sobrescreve usuario no backend). */
  face_token?: string;
  from_tablet?: boolean;
  /** Alvo da replicação em grupo: juntada de gravação ou vínculo. */
  replicar_alvo?: "juntada" | "vinculo";
  /** Papelaria: lança «Saída p/ Gravação» em todas as SPs da juntada pronta. */
  papelaria_juntada_gravacao?: boolean;
}

/** GET /api/os/{ano}/{id}/audit-log */
export interface OsAuditLogRow {
  id: number;
  evento_em?: string | null;
  acao: string;
  entidade: string;
  campo?: string | null;
  valor_anterior?: string | null;
  valor_novo?: string | null;
  ponto?: string | null;
  client_ip?: string | null;
  /** API, ANALISE, EMAIL, PORTAL_CLIENTE, BACKFILL… ou ACCESS (gravado pelo sync a partir do MDB). */
  origem?: string | null;
  descricao?: string | null;
  usuario_nome?: string | null;
  /** Alterações do Access (sync_eventos): máquina, login do Windows e rotina do Access. */
  maquina?: string | null;
  usuario_rede?: string | null;
  rotina?: string | null;
}

export interface OsVinculo {
  numero: number;
  ano: number;
  data_vinculo?: string | null;
}

export interface OsVinculoGrupoMembro {
  numero: number;
  ano: number;
}

export interface OsVinculoGrupoAndamento {
  situacao: string;
  setor: string;
}

export interface OsVinculoGrupoConfig {
  grupo_id?: number | null;
  situacao?: string | null;
  setor?: string | null;
  criado_por_ponto?: string | null;
  membros: OsVinculoGrupoMembro[];
  andamentos?: OsVinculoGrupoAndamento[];
}

export interface OsVinculoReplicacaoCheck {
  requires_confirmation: boolean;
  legacy?: boolean;
  origem?: "juntada" | "vinculo" | null;
  grupo_id?: number | null;
  juntada_grupo_id?: string | null;
  situacao_grupo?: string | null;
  setor_grupo?: string | null;
  criado_por_ponto?: string | null;
  membros: OsVinculoGrupoMembro[];
  andamentos?: OsVinculoGrupoAndamento[];
}

export interface SavedFilterCriterios {
  nr_os?: number | null;
  /** Vários Nr OS (2+); inclui `nr_os`. */
  nr_os_list?: number[];
  anos: number[];
  processo: string;
  categorias: string[];
  solicitantes: string[];
  titulo: string;
  produtos: string[];
  maquinas: string[];
  prioridade: string[];
}

export function emptySavedFilterCriterios(): SavedFilterCriterios {
  return {
    nr_os: null,
    nr_os_list: [],
    anos: [],
    processo: "",
    categorias: [],
    solicitantes: [],
    titulo: "",
    produtos: [],
    maquinas: [],
    prioridade: [],
  };
}

export interface SavedFilter {
  id: number;
  nome: string;
  situacoes: string[];
  setores: string[];
  /** Critérios extras; ausente/legado = vazio. */
  criterios?: SavedFilterCriterios;
  is_default: boolean;
}

export interface UserFiltersDefault {
  usuario?: string;
  ponto: string;
  situacoes: string[];
  setores: string[];
  criterios?: SavedFilterCriterios;
  nome_filtro?: string;
}

export interface AppNotification {
  Id: number;
  NroProtocolo?: number | null;
  AnoProtocolo?: number | null;
  Mensagem?: string | null;
  DetalhesJson?: string | null;
  DataCriacao?: string | null;
}
