/** Contratos de /api/admin/system/custos/materia-prima (ver custos_materia_prima_routes.py). */

export interface MateriaPrimaInsumo {
  id: number;
  codigo: string;
  categoria: string;
  especificacao: string;
  unidade?: string | null;
  qtd_embalagem: number;
  preco_bruto: number;
  /** Com custo de estoque ligado, a API substitui por ele; o cálculo usa `preco_cadastro`. */
  preco_unitario: number;
  preco_cadastro?: number;
  preco_bruto_digital?: number;
  preco_unitario_digital?: number;
  rendimento_a4?: number | null;
  formato_folha?: string | null;
  aliases: string[];
  atualizado_em?: string | null;
  ativo: boolean;
  estoque_sku_id?: number | null;
  estoque_sku_codigo?: string | null;
  custo_estoque?: number | null;
}

export interface MateriaPrimaInsumoPayload {
  codigo: string;
  categoria: string;
  especificacao: string;
  unidade: string | null;
  qtd_embalagem: number;
  preco_bruto: number;
  preco_bruto_digital: number;
  rendimento_a4: number | null;
  formato_folha: string | null;
  aliases: string[];
  ativo: boolean;
}

export type RegraAcabamento =
  | "laminacao_bopp"
  | "cola_lombada"
  | "grampo"
  | "espiral"
  | "capa_pvc"
  | "por_exemplar"
  | "por_folha_matriz"
  | "por_a4"
  | "fixo_por_os";

export type TecnologiaVinculo = "qualquer" | "digital" | "offset";

export interface MateriaPrimaMeta {
  regras: { id: RegraAcabamento; label: string }[];
  tecnologias: TecnologiaVinculo[];
  origens_papel: string[];
}

export interface VinculoPapel {
  id: number;
  papel_chave: string;
  papel_rotulo: string;
  cod_papel: number | null;
  insumo_id: number;
  insumo_codigo: string | null;
  insumo_especificacao: string | null;
  insumo_ativo: boolean;
  origem: "manual" | "sugerido" | string;
  atualizado_em?: string | null;
  atualizado_por?: string | null;
}

export type PapelStatusKind = "vinculado" | "sugerido" | "sem_vinculo";

export interface PapelStatus {
  papel_rotulo: string;
  papel_chave: string;
  cod_papel: number | null;
  /** false = papel fora da lista atual, mas com vínculo (vale para OS antigas). */
  no_cadastro: boolean;
  status: PapelStatusKind;
  vinculo: VinculoPapel | null;
  sugestao: {
    insumo_id: number;
    insumo_codigo: string | null;
    insumo_especificacao: string | null;
  } | null;
}

export interface PapelEmUso {
  papel_rotulo: string;
  papel_chave: string;
  qtd_os: number;
  vinculo: VinculoPapel | null;
}

export interface VinculoPapelPayload {
  papel_rotulo: string;
  insumo_id: number;
  cod_papel?: number | null;
  origem?: "manual" | "sugerido";
}

export interface VinculoAcabamento {
  id: number;
  catalog_id: number;
  variacao_id: number | null;
  acabamento_rotulo: string | null;
  variacao_rotulo: string | null;
  insumo_id: number;
  insumo_codigo: string | null;
  insumo_especificacao: string | null;
  insumo_categoria: string | null;
  insumo_ativo: boolean;
  regra: RegraAcabamento | string;
  regra_label: string;
  fator: number;
  tecnologia: TecnologiaVinculo | string;
  ativo: boolean;
  orfao: boolean;
}

export interface AcabamentoVinculoStatus {
  /** null = grupo de vínculos de acabamentos inativos/removidos do catálogo. */
  id: number | null;
  label: string;
  variacoes: { id: number; label: string }[];
  vinculos: VinculoAcabamento[];
}

export interface VinculoAcabamentoPayload {
  catalog_id: number;
  variacao_id: number | null;
  insumo_id: number;
  regra: RegraAcabamento;
  fator: number;
  tecnologia: TecnologiaVinculo;
  ativo: boolean;
}
