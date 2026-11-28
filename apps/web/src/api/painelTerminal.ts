import { apiFetch } from "@/lib/api";

/** Estado da chave deste terminal (painel aberto sem login). */
export type PainelTerminalStatus = "ativa" | "pendente" | "negada" | "revogada";

export interface PainelTerminalChaveResponse {
  status: PainelTerminalStatus;
  /** Código curto exibido no terminal enquanto o pedido espera o admin. */
  codigo?: string;
  motivo?: string;
  aviso?: string;
  ipMigrado?: { de: string; para: string };
}

/** Valida, renova ou entrega a chave (cookie httpOnly); abre pedido se não houver. */
export function requestPainelTerminalChave(
  clientId: string,
): Promise<PainelTerminalChaveResponse> {
  return apiFetch("/painel-terminal/chave", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ clientId }),
  });
}

export interface PainelTerminalPedido {
  id: number;
  clientId: string;
  codigo: string;
  ip: string;
  userAgent: string;
  ipCadastrado: boolean;
  criadoEm: string | null;
  expiraEm: string | null;
}

export interface PainelTerminalChave {
  id: number;
  clientId: string;
  ip: string;
  ipAtual: string;
  descricao: string;
  origem: string;
  aprovadoPor: string;
  userAgent: string;
  criadaEm: string | null;
  ultimoUsoEm: string | null;
}

export interface PainelTerminalEvento {
  id: number;
  chaveId: number | null;
  pedidoId: number | null;
  tipo: string;
  ipAnterior: string;
  ipNovo: string;
  detalhe: string;
  por: string;
  criadoEm: string | null;
}

export interface PainelTerminaisOverview {
  autoEmissao: boolean;
  pedidos: PainelTerminalPedido[];
  terminais: PainelTerminalChave[];
  eventos: PainelTerminalEvento[];
}

export function fetchPainelTerminais(): Promise<PainelTerminaisOverview> {
  return apiFetch("/admin/painel/terminais");
}

export function aprovarPainelTerminalPedido(
  pedidoId: number,
  body: { codigo: string; descricao?: string; liberarTablet?: boolean },
): Promise<{ status: string; ipPermissionId: number; cadastroCriado: boolean }> {
  return apiFetch(`/admin/painel/terminais/pedidos/${pedidoId}/aprovar`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function rejeitarPainelTerminalPedido(
  pedidoId: number,
): Promise<{ status: string }> {
  return apiFetch(`/admin/painel/terminais/pedidos/${pedidoId}/rejeitar`, {
    method: "POST",
  });
}

export function revogarPainelTerminal(
  chaveId: number,
): Promise<{ status: string }> {
  return apiFetch(`/admin/painel/terminais/${chaveId}/revogar`, {
    method: "POST",
  });
}
