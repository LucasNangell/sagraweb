import type { PermissionKey } from "@/features/auth/types";

// ---- Terminais (ip_permissions) ----

export interface IpPermissionRecord {
  id: number;
  ip: string;
  descricao: string | null;
  grupo: string | null;
  ativo: boolean | number;
  ctx_nova_os: boolean | number;
  ctx_duplicar_os: boolean | number;
  ctx_editar_os: boolean | number;
  ctx_vincular_os: boolean | number;
  ctx_abrir_pasta: boolean | number;
  ctx_mover_pastas: boolean | number;
  ctx_imprimir_ficha: boolean | number;
  ctx_imprimir_separador: boolean | number;
  ctx_imprimir_guia: boolean | number;
  ctx_imprimir_checklist: boolean | number;
  ctx_imprimir_boneca_ficha: boolean | number;
  ctx_imprimir_boneca_rs: boolean | number;
  ctx_excluir_os: boolean | number;
  ctx_detalhes_os: boolean | number;
  ctx_orcamento: boolean | number;
  sb_inicio: boolean | number;
  sb_gerencia: boolean | number;
  sb_email: boolean | number;
  sb_analise: boolean | number;
  sb_papelaria: boolean | number;
  sb_usuario: boolean | number;
  sb_configuracoes: boolean | number;
  sb_relatorio: boolean | number;
  sb_dashboard_setor: boolean | number;
  sb_admin_ips: boolean | number;
  sb_admin_configuracoes?: boolean | number;
  cfg_analise?: boolean | number;
  cfg_email?: boolean | number;
  cfg_gerencia?: boolean | number;
  cfg_cotas_graf?: boolean | number;
  cfg_papelaria?: boolean | number;
  cfg_variaveis?: boolean | number;
  cfg_redes_sociais?: boolean | number;
  cfg_credenciais_depol?: boolean | number;
  cfg_caixas?: boolean | number;
  cfg_sistema?: boolean | number;
  cfg_custos?: boolean | number;
  cfg_orcamento?: boolean | number;
  cfg_paineis_setor?: boolean | number;
  cfg_sincronizacao?: boolean | number;
  cfg_desenvolvimento?: boolean | number;
  sb_pcp: boolean | number;
  sb_usuarios: boolean | number;
  sb_active_computers: boolean | number;
  sb_gravacao: boolean | number;
  sb_cotas_graf: boolean | number;
  sb_gravacao_externa: boolean | number;
  sb_gravacao_pendente: boolean | number;
  sb_gravacao_externa_operador: boolean | number;
  sb_gravacao_pendente_excluir: boolean | number;
  sb_gravacao_externa_entrega: boolean | number;
  sb_gravacao_externa_lancar: boolean | number;
  sb_estoque: boolean | number;
  sb_estoque_gerente: boolean | number;
  sb_lombada: boolean | number;
  sb_credenciais_depol: boolean | number;
  sb_manipular_imagem: boolean | number;
  sb_manutencao_gerencia: boolean | number;
  sb_manutencao_operador: boolean | number;
  sb_reiniciar_sistema: boolean | number;
}

export type IpPermissionPayload = Record<PermissionKey, boolean> & {
  ip: string;
  descricao?: string;
  grupo?: string;
  ativo: boolean;
};

export interface IpPermissionUpdatePayload {
  id: number;
  ip?: string;
  descricao?: string;
  grupo?: string;
  ativo?: boolean;
  [key: string]: boolean | number | string | undefined;
}

export interface AccessRequestRecord {
  id: number;
  ip: string;
  nome: string;
  ponto: number;
  secao: string;
  data_solicitacao: string;
}

// ---- Usuários (tabUsuarios) ----

export interface UsuarioRecord {
  Ponto: number;
  Nome: string | null;
  Setor?: string | null;
  Fornecedor?: number | boolean | null;
  UltimoAcesso: string | null;
  IPUltimoAcesso?: string | null;
  IpsCadastrados?: string[];
  Email?: string | null;
  EmailVerified?: number | boolean | null;
  AuthAtivo?: number | boolean | null;
  ContaInternet?: number | boolean | null;
}

export interface UsuarioRow extends UsuarioRecord {
  isOnline: boolean;
}

export interface ForceRefreshPayload {
  type: "force_refresh";
  action: "reload";
  id: number;
  ano: number;
  origem: string;
  overwriteConfig?: boolean;
}
