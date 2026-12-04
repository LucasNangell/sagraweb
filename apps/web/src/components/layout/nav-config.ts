import type { LucideIcon } from "lucide-react";
import {
  BarChart3,
  Calculator,
  ClipboardList,
  Coins,
  Disc3,
  FileText,
  HardDrive,
  Home,
  IdCard,
  Image,
  Inbox,
  LayoutDashboard,
  Mail,
  Monitor,
  Package,
  Printer,
  Settings,
  Shield,
  Wrench,
} from "lucide-react";

import { isPainelConfigAdminPonto } from "@/features/auth/painelConfigAdmin";
import {
  hasPainelGlobalAccess,
  hasPainelSetorAccess,
  hasPainelTabletAccess,
  hasPermission,
} from "@/features/auth/permissions";
import type { PermissionKey, Permissions } from "@/features/auth/types";
import { normalizeAppRedirect } from "@/lib/normalizeRedirect";

export type NavAction = "lombada-calculator";

export interface NavItem {
  label: string;
  /** Rota TanStack; omitir quando `action` abre modal. */
  to?: string;
  /** Ação sem navegação (ex.: abrir calculadora). */
  action?: NavAction;
  icon: LucideIcon;
  permission: PermissionKey;
  /** Abre em nova janela em modo tela cheia (sem AppShell). */
  opensInNewWindow?: boolean;
}

export function navItemKey(item: NavItem): string {
  if (item.action) {
    return `action:${item.action}`;
  }
  return item.to ?? item.label;
}

export const NAV_ITEMS: NavItem[] = [
  { label: "Início", to: "/", icon: Home, permission: "sb_inicio" },
  { label: "E-mail", to: "/email", icon: Mail, permission: "sb_email" },
  { label: "Papelaria", to: "/papelaria", icon: Printer, permission: "sb_papelaria" },
  {
    label: "Credenciais DEPOL",
    to: "/credenciais-depol",
    icon: IdCard,
    permission: "sb_credenciais_depol",
  },
  {
    label: "Manipular Imagem",
    to: "/manipular-imagem",
    icon: Image,
    permission: "sb_manipular_imagem",
  },
  {
    label: "Relatórios",
    to: "/relatorios",
    icon: FileText,
    permission: "sb_relatorio",
  },
  {
    label: "Painel setor",
    to: "/painel/setor-moderno",
    icon: LayoutDashboard,
    permission: "sb_dashboard_setor",
    opensInNewWindow: true,
  },
  {
    label: "Painel global",
    to: "/painel/global",
    icon: BarChart3,
    permission: "sb_dashboard_global",
    opensInNewWindow: true,
  },
  { label: "PCP", to: "/pcp", icon: ClipboardList, permission: "sb_pcp" },
  { label: "Cotas Graf", to: "/cotas-graf", icon: Coins, permission: "sb_cotas_graf" },
  { label: "Estoque", to: "/estoque", icon: Package, permission: "sb_estoque" },
  {
    label: "Manutenção",
    to: "/manutencao",
    icon: Wrench,
    // Visível com sb_manutencao_gerencia OU sb_manutencao_operador (ver getVisibleNavItems).
    permission: "sb_manutencao_gerencia",
  },
  { label: "Gravação", to: "/gravacao-externa", icon: HardDrive, permission: "sb_gravacao_externa" },
  { label: "Gravação", to: "/gravacao", icon: Disc3, permission: "sb_gravacao" },
  {
    label: "Controle de Acesso",
    to: "/admin/acesso",
    icon: Shield,
    // Visível com sb_usuarios OU sb_admin_ips (ver getVisibleNavItems).
    permission: "sb_usuarios",
  },
  {
    label: "Mensagens",
    to: "/admin/mensagens",
    icon: Inbox,
    permission: "sb_admin_ips",
  },
  {
    label: "Configurações",
    to: "/admin/configuracoes",
    icon: Settings,
    permission: "sb_admin_configuracoes",
  },
  {
    label: "Painéis OS",
    to: "/admin/paineis",
    icon: Monitor,
    permission: "sb_admin_ips",
  },
  {
    label: "Lombada",
    action: "lombada-calculator",
    icon: Calculator,
    permission: "sb_lombada",
  },
];

/** Controle de Acesso: aba Usuários (sb_usuarios) e/ou aba Terminais (sb_admin_ips). */
export function hasAcessoAdminAccess(permissions: Permissions): boolean {
  return (
    hasPermission(permissions, "sb_usuarios") || hasPermission(permissions, "sb_admin_ips")
  );
}

/** Manutenção: aba Gerência (sb_manutencao_gerencia) e/ou aba Operador (sb_manutencao_operador). */
export function hasManutencaoAccess(permissions: Permissions): boolean {
  return (
    hasPermission(permissions, "sb_manutencao_gerencia") ||
    hasPermission(permissions, "sb_manutencao_operador")
  );
}

/** Itens do menu lateral permitidos para o IP/sessão atual. */
export function getVisibleNavItems(
  permissions: Permissions,
  isAuthenticated: boolean,
  ponto?: number | null,
): NavItem[] {
  if (!isAuthenticated) {
    return [];
  }
  return NAV_ITEMS.filter((item) => {
    if (item.to === "/admin/paineis") {
      return isPainelConfigAdminPonto(ponto);
    }
    if (item.to === "/painel/setor-moderno") {
      return hasPainelSetorAccess(permissions);
    }
    if (item.to === "/painel/global") {
      return hasPainelGlobalAccess(permissions);
    }
    if (item.to === "/gravacao-externa") {
      return (
        hasPermission(permissions, "sb_gravacao_externa") ||
        hasPermission(permissions, "sb_gravacao_pendente")
      );
    }
    if (item.to === "/admin/acesso") {
      return hasAcessoAdminAccess(permissions);
    }
    if (item.to === "/estoque") {
      return (
        hasPermission(permissions, "sb_estoque") ||
        hasPermission(permissions, "sb_estoque_gerente")
      );
    }
    if (item.to === "/manutencao") {
      return hasManutencaoAccess(permissions);
    }
    return hasPermission(permissions, item.permission);
  });
}

/** Mapa rota → permissão (guards de rota). Gerência OS: só pelo menu de contexto da lista. */
export const ROUTE_PERMISSIONS: Record<string, PermissionKey> = {
  "/": "sb_inicio",
  "/gerencia": "sb_gerencia",
  "/orcamento": "ctx_orcamento",
  "/email": "sb_email",
  "/analise": "sb_analise",
  "/analise-lab": "sb_analise",
  "/papelaria": "sb_papelaria",
  "/credenciais-depol": "sb_credenciais_depol",
  "/manipular-imagem": "sb_manipular_imagem",
  "/relatorios": "sb_relatorio",
  "/painel/setor": "sb_dashboard_setor",
  "/painel/setor-moderno": "sb_dashboard_setor",
  "/painel/global": "sb_dashboard_global",
  "/painel/tablet": "sb_dashboard_tablet",
  "/painel/celular": "sb_dashboard_tablet",
  "/painel/gravacao": "sb_dashboard_tablet",
  "/pcp": "sb_pcp",
  "/cotas-graf": "sb_cotas_graf",
  "/estoque": "sb_estoque",
  "/manutencao": "sb_manutencao_gerencia",
  "/gravacao-externa": "sb_gravacao_externa",
  "/gravacao": "sb_gravacao",
  // Rotas legadas (redirecionam para /admin/acesso).
  "/usuarios": "sb_usuarios",
  "/admin/ips": "sb_admin_ips",
  "/admin/mensagens": "sb_admin_ips",
  "/admin/configuracoes": "sb_admin_configuracoes",
};

function normalizeRoutePath(path: string): string {
  const base = path.split("?")[0].split("#")[0].trim() || "/";
  if (base !== "/" && base.endsWith("/")) {
    return base.slice(0, -1);
  }
  return base;
}

/** Verifica se o usuário pode acessar a rota (espelha filtros do menu lateral). */
export function canAccessRoute(
  permissions: Permissions,
  path: string,
  ponto?: number | null,
): boolean {
  const normalized = normalizeRoutePath(path);

  if (normalized === "/admin/paineis" || normalized.startsWith("/admin/paineis/")) {
    return isPainelConfigAdminPonto(ponto);
  }
  if (normalized === "/mensagens") {
    return true;
  }
  if (normalized === "/admin/acesso") {
    return hasAcessoAdminAccess(permissions);
  }
  if (/^\/os\/\d+\/\d+\/fluxo-producao$/.test(normalized)) {
    return hasPermission(permissions, "sb_gerencia");
  }
  if (/^\/os\/\d+\/\d+\/comparar-versoes$/.test(normalized)) {
    return hasPermission(permissions, "ctx_comparar_versoes");
  }
  if (/^\/impressao\/requisicao\/\d+\/\d+$/.test(normalized)) {
    return hasPermission(permissions, "ctx_imprimir_ficha");
  }

  if (normalized === "/painel/setor-moderno" || normalized === "/painel/setor" || normalized.startsWith("/painel/setor/")) {
    return hasPainelSetorAccess(permissions);
  }
  if (normalized === "/painel/global" || normalized.startsWith("/painel/global/")) {
    return hasPainelGlobalAccess(permissions);
  }
  if (normalized === "/painel/tablet" || normalized.startsWith("/painel/tablet/")) {
    return hasPainelTabletAccess(permissions);
  }
  if (
    normalized === "/painel/celular" ||
    normalized.startsWith("/painel/celular/")
  ) {
    return hasPainelTabletAccess(permissions);
  }
  if (
    normalized === "/painel/gravacao" ||
    normalized.startsWith("/painel/gravacao/")
  ) {
    return hasPainelTabletAccess(permissions);
  }
  if (normalized === "/gravacao-externa" || normalized.startsWith("/gravacao-externa/")) {
    return (
      hasPermission(permissions, "sb_gravacao_externa") ||
      hasPermission(permissions, "sb_gravacao_pendente")
    );
  }
  if (normalized === "/estoque" || normalized.startsWith("/estoque/")) {
    return (
      hasPermission(permissions, "sb_estoque") ||
      hasPermission(permissions, "sb_estoque_gerente")
    );
  }
  if (normalized === "/manutencao" || normalized.startsWith("/manutencao/")) {
    return hasManutencaoAccess(permissions);
  }
  if (
    normalized === "/analise-lab" ||
    normalized.startsWith("/analise-lab/")
  ) {
    return hasPermission(permissions, "sb_analise");
  }
  if (
    normalized === "/prova-web" ||
    normalized.startsWith("/prova-web/")
  ) {
    return hasPermission(permissions, "ctx_prova_web");
  }

  const perm = ROUTE_PERMISSIONS[normalized];
  if (!perm) {
    return false;
  }
  return hasPermission(permissions, perm);
}

/**
 * Rota inicial após login ou quando `/` não é permitido.
 * Respeita redirect explícito se o usuário tiver acesso; senão, primeiro item do menu com rota.
 * `/painel/tablet` só entra como fallback (não está no menu) quando não há outra rota.
 */
export function resolveDefaultAppRoute(
  permissions: Permissions,
  redirect?: string | null,
): string {
  const target = normalizeAppRedirect(redirect?.trim() || undefined);
  if (target && canAccessRoute(permissions, target)) {
    return normalizeRoutePath(target);
  }
  const visible = getVisibleNavItems(permissions, true);
  const firstRoute = visible.find((item) => item.to)?.to;
  if (firstRoute) {
    return firstRoute;
  }
  if (hasPainelTabletAccess(permissions)) {
    return "/painel/tablet";
  }
  return "/";
}
