/**
 * Rascunho local das edições da prévia por OS (sobrevive a F5):
 * extras, tipografia, textos, redes e valores alterados na prévia.
 */

import type { PapelariaRedeEstilo } from "@/features/papelaria/types";

import {
  camposEstiloParaDados,
  normalizarCamposEstilo,
  type CampoEstilo,
} from "./papelariaCamposEstilo";
import {
  camposExtrasParaDados,
  normalizarCamposExtras,
  type CampoExtra,
} from "./papelariaCamposExtras";
import type { RedeEscolha } from "./components/PapelariaRedesPicker";

export const PAPELARIA_EXTRAS_DRAFT_PREFIX = "sagra_papelaria_extras_draft:";

export type PapelariaPreviaDraft = {
  extras: CampoExtra[];
  estilos: Record<string, CampoEstilo>;
  textos: Record<string, string>;
  fieldValues: Record<string, string>;
  redes: RedeEscolha[];
  redesEstilo: PapelariaRedeEstilo | null;
  updatedAt: number;
};

/** @deprecated use PapelariaPreviaDraft */
export type PapelariaExtrasDraft = PapelariaPreviaDraft;

const ESTILOS_REDE: PapelariaRedeEstilo[] = [
  "quadrado_policromia",
  "quadrado_pb",
  "policromia",
  "pb",
];

export function extrasDraftKey(ano: number, nro: number): string {
  return `${PAPELARIA_EXTRAS_DRAFT_PREFIX}${ano}:${nro}`;
}

function normalizarFieldValues(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(raw as Record<string, unknown>)) {
    if (!k || k.startsWith("__")) continue;
    out[k] = String(v ?? "");
  }
  return out;
}

function normalizarTextos(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  return Object.fromEntries(
    Object.entries(raw as Record<string, unknown>).map(([k, v]) => [k, String(v ?? "")]),
  );
}

function normalizarRedesDraft(raw: unknown): RedeEscolha[] {
  if (!Array.isArray(raw)) return [];
  const out: RedeEscolha[] = [];
  const seen = new Set<string>();
  for (const item of raw) {
    if (!item || typeof item !== "object") continue;
    const o = item as Record<string, unknown>;
    const chave = String(o["chave"] ?? "").trim().toLowerCase();
    if (!chave || seen.has(chave)) continue;
    seen.add(chave);
    out.push({
      chave,
      valor: String(o["valor"] ?? ""),
      ativo: Boolean(o["ativo"]),
    });
  }
  return out;
}

function normalizarRedesEstilo(raw: unknown): PapelariaRedeEstilo | null {
  const s = String(raw ?? "").trim().toLowerCase();
  return (ESTILOS_REDE as string[]).includes(s) ? (s as PapelariaRedeEstilo) : null;
}

function draftVazio(d: Omit<PapelariaPreviaDraft, "updatedAt">): boolean {
  return (
    !d.extras.length &&
    !Object.keys(d.estilos).length &&
    !Object.keys(d.textos).length &&
    !Object.keys(d.fieldValues).length &&
    !d.redes.some((r) => r.ativo || r.valor.trim()) &&
    !d.redesEstilo
  );
}

export function loadPreviaDraft(ano: number, nro: number): PapelariaPreviaDraft | null {
  if (!Number.isFinite(ano) || !Number.isFinite(nro) || ano <= 0 || nro <= 0) return null;
  try {
    const raw = localStorage.getItem(extrasDraftKey(ano, nro));
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    const o = parsed as Record<string, unknown>;
    const draft: PapelariaPreviaDraft = {
      extras: normalizarCamposExtras(o["extras"] ?? o["__campos_extras"]),
      estilos: normalizarCamposEstilo(o["estilos"] ?? o["__campos_estilo"]),
      textos: normalizarTextos(o["textos"] ?? o["__textos"]),
      fieldValues: normalizarFieldValues(o["fieldValues"] ?? o["campos"]),
      redes: normalizarRedesDraft(o["redes"]),
      redesEstilo: normalizarRedesEstilo(o["redesEstilo"] ?? o["__redes_estilo"]),
      updatedAt: Number(o["updatedAt"]) || Date.now(),
    };
    if (draftVazio(draft)) return null;
    return draft;
  } catch {
    return null;
  }
}

/** Compat: mesmo que ``loadPreviaDraft``. */
export function loadExtrasDraft(ano: number, nro: number): PapelariaPreviaDraft | null {
  return loadPreviaDraft(ano, nro);
}

export type SavePreviaDraftInput = {
  extras: CampoExtra[];
  estilos: Record<string, CampoEstilo>;
  textos: Record<string, string>;
  fieldValues: Record<string, string>;
  redes: RedeEscolha[];
  redesEstilo: PapelariaRedeEstilo | null;
};

export function savePreviaDraft(ano: number, nro: number, input: SavePreviaDraftInput): void {
  if (!Number.isFinite(ano) || !Number.isFinite(nro) || ano <= 0 || nro <= 0) return;
  const key = extrasDraftKey(ano, nro);
  const body: Omit<PapelariaPreviaDraft, "updatedAt"> = {
    extras: input.extras,
    estilos: input.estilos,
    textos: input.textos,
    fieldValues: normalizarFieldValues(input.fieldValues),
    redes: input.redes,
    redesEstilo: input.redesEstilo,
  };
  if (draftVazio(body)) {
    localStorage.removeItem(key);
    return;
  }
  const payload = {
    extras: JSON.parse(camposExtrasParaDados(body.extras) || "[]") as unknown[],
    estilos: JSON.parse(camposEstiloParaDados(body.estilos) || "{}") as Record<string, unknown>,
    textos: body.textos,
    fieldValues: body.fieldValues,
    redes: body.redes.map((r) => ({
      chave: r.chave,
      valor: r.valor,
      ativo: r.ativo,
    })),
    redesEstilo: body.redesEstilo,
    updatedAt: Date.now(),
  };
  localStorage.setItem(key, JSON.stringify(payload));
}

/** Compat antiga (só extras/estilo) — grava mantendo demais campos do rascunho. */
export function saveExtrasDraft(
  ano: number,
  nro: number,
  extras: CampoExtra[],
  estilos: Record<string, CampoEstilo>,
): void {
  const prev = loadPreviaDraft(ano, nro);
  savePreviaDraft(ano, nro, {
    extras,
    estilos,
    textos: prev?.textos ?? {},
    fieldValues: prev?.fieldValues ?? {},
    redes: prev?.redes ?? [],
    redesEstilo: prev?.redesEstilo ?? null,
  });
}

export function clearExtrasDraft(ano: number, nro: number): void {
  if (!Number.isFinite(ano) || !Number.isFinite(nro) || ano <= 0 || nro <= 0) return;
  localStorage.removeItem(extrasDraftKey(ano, nro));
}

export const clearPreviaDraft = clearExtrasDraft;

/** Extrai extras/estilo de um mapa de internos (`__campos_extras` / `__campos_estilo`). */
export function extrasDeInternos(internos: Record<string, string> | null | undefined): {
  extras: CampoExtra[];
  estilos: Record<string, CampoEstilo>;
} {
  if (!internos) return { extras: [], estilos: {} };
  return {
    extras: normalizarCamposExtras(internos["__campos_extras"]),
    estilos: normalizarCamposEstilo(internos["__campos_estilo"]),
  };
}
