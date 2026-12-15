/** Chaves RBAC retornadas por GET /api/permissions */
export type PermissionKey =
  | "ctx_nova_os"
  | "ctx_duplicar_os"
  | "ctx_editar_os"
  | "ctx_vincular_os"
  | "ctx_abrir_pasta"
  | "ctx_mover_pastas"
  | "ctx_imprimir_ficha"
  | "ctx_imprimir_separador"
  | "ctx_imprimir_guia"
  | "ctx_imprimir_checklist"
  | "ctx_imprimir_boneca_ficha"
  | "ctx_imprimir_boneca_rs"
  | "ctx_excluir_os"
  | "ctx_detalhes_os"
  | "ctx_prova_web"
  | "ctx_comparar_versoes"
  | "ctx_orcamento"
  | "sb_inicio"
  | "sb_gerencia"
  | "sb_email"
  | "sb_analise"
  | "sb_papelaria"
  | "sb_usuario"
  | "sb_configuracoes"
  | "sb_relatorio"
  | "sb_dashboard_setor"
  | "sb_dashboard_global"
  | "sb_dashboard_tablet"
  | "sb_admin_ips"
  | "sb_admin_configuracoes"
  | "cfg_analise"
  | "cfg_email"
  | "cfg_gerencia"
  | "cfg_cotas_graf"
  | "cfg_papelaria"
  | "cfg_variaveis"
  | "cfg_redes_sociais"
  | "cfg_credenciais_depol"
  | "cfg_caixas"
  | "cfg_sistema"
  | "cfg_custos"
  | "cfg_orcamento"
  | "cfg_paineis_setor"
  | "cfg_sincronizacao"
  | "cfg_desenvolvimento"
  | "sb_pcp"
  | "sb_usuarios"
  | "sb_active_computers"
  | "sb_gravacao"
  | "sb_cotas_graf"
  | "sb_gravacao_externa"
  | "sb_gravacao_pendente"
  | "sb_gravacao_externa_operador"
  | "sb_gravacao_pendente_excluir"
  | "sb_gravacao_externa_entrega"
  | "sb_gravacao_externa_lancar"
  | "sb_estoque"
  | "sb_estoque_gerente"
  | "sb_lombada"
  | "sb_credenciais_depol"
  | "sb_manipular_imagem"
  | "sb_manutencao_gerencia"
  | "sb_manutencao_operador"
  | "sb_reiniciar_sistema";

export interface Permissions extends Record<PermissionKey, boolean> {
  painelSetores: string[];
  /** Legado: sb_dashboard_setor sem lista explícita = todos os setores. */
  painelSetoresLegacyAll: boolean;
}

export const PERMISSION_KEYS: PermissionKey[] = [
  "ctx_nova_os",
  "ctx_duplicar_os",
  "ctx_editar_os",
  "ctx_vincular_os",
  "ctx_abrir_pasta",
  "ctx_mover_pastas",
  "ctx_imprimir_ficha",
  "ctx_imprimir_separador",
  "ctx_imprimir_guia",
  "ctx_imprimir_checklist",
  "ctx_imprimir_boneca_ficha",
  "ctx_imprimir_boneca_rs",
  "ctx_excluir_os",
  "ctx_detalhes_os",
  "ctx_prova_web",
  "ctx_comparar_versoes",
  "ctx_orcamento",
  "sb_inicio",
  "sb_gerencia",
  "sb_email",
  "sb_analise",
  "sb_papelaria",
  "sb_usuario",
  "sb_configuracoes",
  "sb_relatorio",
  "sb_dashboard_setor",
  "sb_dashboard_global",
  "sb_dashboard_tablet",
  "sb_admin_ips",
  "sb_admin_configuracoes",
  "cfg_analise",
  "cfg_email",
  "cfg_gerencia",
  "cfg_cotas_graf",
  "cfg_papelaria",
  "cfg_variaveis",
  "cfg_redes_sociais",
  "cfg_credenciais_depol",
  "cfg_caixas",
  "cfg_sistema",
  "cfg_custos",
  "cfg_orcamento",
  "cfg_paineis_setor",
  "cfg_sincronizacao",
  "cfg_desenvolvimento",
  "sb_pcp",
  "sb_usuarios",
  "sb_active_computers",
  "sb_gravacao",
  "sb_cotas_graf",
  "sb_gravacao_externa",
  "sb_gravacao_pendente",
  "sb_gravacao_externa_operador",
  "sb_gravacao_pendente_excluir",
  "sb_gravacao_externa_entrega",
  "sb_gravacao_externa_lancar",
  "sb_estoque",
  "sb_estoque_gerente",
  "sb_lombada",
  "sb_credenciais_depol",
  "sb_manipular_imagem",
  "sb_manutencao_gerencia",
  "sb_manutencao_operador",
  "sb_reiniciar_sistema",
];

export interface SessionUser {
  ponto: number;
  nome: string;
  ip: string;
  auth_mode?: string;
  setor?: string | null;
  fornecedor?: boolean;
  /** false quando o IP atual difere do IP da sessão (modo local). */
  ip_matches?: boolean;
}

export interface PermissionsResponse {
  ip: string;
  ponto?: number | null;
  ctx_nova_os?: boolean;
  ctx_duplicar_os?: boolean;
  ctx_editar_os?: boolean;
  ctx_vincular_os?: boolean;
  ctx_abrir_pasta?: boolean;
  ctx_mover_pastas?: boolean;
  ctx_imprimir_ficha?: boolean;
  ctx_imprimir_separador?: boolean;
  ctx_imprimir_guia?: boolean;
  ctx_imprimir_checklist?: boolean;
  ctx_imprimir_boneca_ficha?: boolean;
  ctx_imprimir_boneca_rs?: boolean;
  ctx_excluir_os?: boolean;
  ctx_detalhes_os?: boolean;
  ctx_prova_web?: boolean;
  ctx_comparar_versoes?: boolean;
  ctx_orcamento?: boolean;
  sb_inicio?: boolean;
  sb_gerencia?: boolean;
  sb_email?: boolean;
  sb_analise?: boolean;
  sb_papelaria?: boolean;
  sb_usuario?: boolean;
  sb_configuracoes?: boolean;
  sb_relatorio?: boolean;
  sb_dashboard_setor?: boolean;
  sb_dashboard_global?: boolean;
  sb_dashboard_tablet?: boolean;
  painel_setores?: string[];
  painel_setores_legacy_all?: boolean;
  sb_admin_ips?: boolean;
  sb_admin_configuracoes?: boolean;
  cfg_analise?: boolean;
  cfg_email?: boolean;
  cfg_gerencia?: boolean;
  cfg_cotas_graf?: boolean;
  cfg_papelaria?: boolean;
  cfg_variaveis?: boolean;
  cfg_redes_sociais?: boolean;
  cfg_credenciais_depol?: boolean;
  cfg_caixas?: boolean;
  cfg_sistema?: boolean;
  cfg_custos?: boolean;
  cfg_orcamento?: boolean;
  cfg_paineis_setor?: boolean;
  cfg_sincronizacao?: boolean;
  cfg_desenvolvimento?: boolean;
  sb_pcp?: boolean;
  sb_usuarios?: boolean;
  sb_active_computers?: boolean;
  sb_gravacao?: boolean;
  sb_cotas_graf?: boolean;
  sb_gravacao_externa?: boolean;
  sb_gravacao_pendente?: boolean;
  sb_gravacao_externa_operador?: boolean;
  sb_gravacao_pendente_excluir?: boolean;
  sb_gravacao_externa_entrega?: boolean;
  sb_gravacao_externa_lancar?: boolean;
  sb_estoque?: boolean;
  sb_estoque_gerente?: boolean;
  sb_lombada?: boolean;
  sb_credenciais_depol?: boolean;
  sb_manipular_imagem?: boolean;
  sb_manutencao_gerencia?: boolean;
  sb_manutencao_operador?: boolean;
  sb_reiniciar_sistema?: boolean;
}

export interface SessionCreateResponse {
  status: string;
  message: string;
  user: SessionUser;
}

export interface SessionMeResponse {
  ponto: number;
  nome: string;
  ip: string;
  auth_mode?: string;
  setor?: string | null;
  fornecedor?: boolean;
  ip_matches?: boolean;
}
