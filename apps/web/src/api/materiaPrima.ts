/** Aba Custos › Matéria-prima: preços de insumos e vínculos papel/acabamento → insumo. */
import { apiFetch } from "@/api/client";

import type {
  AcabamentoVinculoStatus,
  MateriaPrimaInsumo,
  MateriaPrimaInsumoPayload,
  MateriaPrimaMeta,
  PapelEmUso,
  PapelStatus,
  VinculoAcabamento,
  VinculoAcabamentoPayload,
  VinculoPapel,
  VinculoPapelPayload,
} from "@/features/configuracoes/materiaPrimaTypes";

const BASE = "/admin/system/custos/materia-prima";

function postJson<T>(path: string, body?: unknown): Promise<T> {
  return apiFetch<T>(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function fetchMateriaPrimaMeta(): Promise<MateriaPrimaMeta> {
  return apiFetch(`${BASE}/meta`);
}

export function fetchMateriaPrimaInsumos(
  includeInactive = true,
): Promise<{ items: MateriaPrimaInsumo[] }> {
  return apiFetch(`${BASE}/insumos?include_inactive=${includeInactive ? "true" : "false"}`);
}

export function createMateriaPrimaInsumo(
  payload: MateriaPrimaInsumoPayload,
): Promise<{ item: MateriaPrimaInsumo }> {
  return postJson("/insumos", payload);
}

export function updateMateriaPrimaInsumo(
  id: number,
  payload: MateriaPrimaInsumoPayload,
): Promise<{ item: MateriaPrimaInsumo }> {
  return postJson(`/insumos/${id}`, payload);
}

export function setMateriaPrimaInsumoAtivo(
  id: number,
  ativo: boolean,
): Promise<{ item: MateriaPrimaInsumo }> {
  return postJson(`/insumos/${id}/${ativo ? "ativar" : "desativar"}`);
}

export function fetchPapeisStatus(): Promise<{ items: PapelStatus[] }> {
  return apiFetch(`${BASE}/papeis`);
}

export function fetchPapeisEmUso(desdeAno?: number): Promise<{ items: PapelEmUso[] }> {
  const qs = desdeAno ? `?desde_ano=${desdeAno}` : "";
  return apiFetch(`${BASE}/papeis/em-uso${qs}`);
}

export function salvarVinculoPapel(payload: VinculoPapelPayload): Promise<{ item: VinculoPapel }> {
  return postJson("/papeis/vinculos", payload);
}

export function salvarVinculosPapelLote(
  itens: VinculoPapelPayload[],
): Promise<{ items: VinculoPapel[] }> {
  return postJson("/papeis/vinculos/lote", { itens });
}

export function excluirVinculoPapel(id: number): Promise<{ ok: boolean }> {
  return postJson(`/papeis/vinculos/${id}/excluir`);
}

export function fetchAcabamentosStatus(): Promise<{ items: AcabamentoVinculoStatus[] }> {
  return apiFetch(`${BASE}/acabamentos`);
}

export function criarVinculoAcabamento(
  payload: VinculoAcabamentoPayload,
): Promise<{ item: VinculoAcabamento }> {
  return postJson("/acabamentos/vinculos", payload);
}

export function atualizarVinculoAcabamento(
  id: number,
  payload: VinculoAcabamentoPayload,
): Promise<{ item: VinculoAcabamento }> {
  return postJson(`/acabamentos/vinculos/${id}`, payload);
}

export function setVinculoAcabamentoAtivo(
  id: number,
  ativo: boolean,
): Promise<{ item: VinculoAcabamento }> {
  return postJson(`/acabamentos/vinculos/${id}/${ativo ? "ativar" : "desativar"}`);
}

export function excluirVinculoAcabamento(id: number): Promise<{ ok: boolean }> {
  return postJson(`/acabamentos/vinculos/${id}/excluir`);
}
