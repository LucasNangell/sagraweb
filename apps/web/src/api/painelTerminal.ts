import type { HistoryPayload } from "@/features/os/types";
import { apiFetch, apiUrl } from "@/lib/api";

/** Estado da chave deste terminal (painel aberto sem login). */
export type PainelTerminalStatus = "ativa" | "pendente" | "negada" | "revogada";

export interface PainelTerminalChaveResponse {
  status: PainelTerminalStatus;
  /** Código curto exibido no terminal enquanto o pedido espera o admin. */
  codigo?: string;
  motivo?: string;
  aviso?: string;
  ipMigrado?: { de: string; para: string };
  /** Chave ativa, IP do cadastro e permissão de painel tablet: pode lançar andamento. */
  podeLancar?: boolean;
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

// ---------------------------------------------------------------------------
// Lançamento de andamento pelo terminal sem login
// ---------------------------------------------------------------------------

export interface TerminalIdentityResult {
  ponto: number;
  nome: string;
  score?: number;
  face_token: string;
}

/** Reconhece o operador pelo rosto (token preso a este terminal e à OS). */
export async function verifyTerminalFace(
  blob: Blob,
  osAno: number,
  osId: number,
): Promise<TerminalIdentityResult> {
  const form = new FormData();
  form.append("file", blob, "capture.jpg");
  form.append("os_ano", String(osAno));
  form.append("os_id", String(osId));
  const res = await fetch(apiUrl("/painel-terminal/face/verify"), {
    method: "POST",
    body: form,
    credentials: "include",
  });
  if (!res.ok) {
    let detail = "Falha no reconhecimento facial.";
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await res.json()) as TerminalIdentityResult;
}

/** Identifica o operador pelo ponto digitado (usuário já cadastrado). */
export function verifyTerminalPonto(
  ponto: number,
  osAno: number,
  osId: number,
): Promise<TerminalIdentityResult> {
  return apiFetch("/painel-terminal/ponto/verify", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ponto, os_ano: osAno, os_id: osId }),
  });
}

/** Lança o andamento pelo terminal; o autor é o operador do token. */
export function addTerminalAndamento(
  osAno: number,
  osId: number,
  payload: HistoryPayload,
): Promise<{ new_id?: string }> {
  return apiFetch(`/painel-terminal/os/${osAno}/${osId}/andamento`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      situacao: payload.situacao,
      setor: payload.setor,
      obs: payload.obs,
      face_token: payload.face_token,
      confirm_main_os_target: payload.confirm_main_os_target ?? true,
      protocolo_entrega: payload.protocolo_entrega ?? null,
    }),
  });
}

/** Resumo da OS para o modal do terminal (só os campos exibidos). */
export function fetchTerminalOsResumo(
  osAno: number,
  osId: number,
): Promise<Record<string, unknown>> {
  return apiFetch(`/painel-terminal/os/${osAno}/${osId}/resumo`, {
    method: "POST",
  });
}

export function fetchTerminalOsConsulta(osAno: number, osId: number): Promise<Record<string, unknown>> {
  return apiFetch(`/painel-terminal/os/${osAno}/${osId}/consulta`, { method: "POST" });
}
