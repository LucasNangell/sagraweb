/** Estilo tipográfico de campos do modelo na prévia — `dados.__campos_estilo`. */

import type { CampoExtraAlignH, CampoExtraAlignV } from "./papelariaCamposExtras";

export const CAMPOS_ESTILO_DADOS_KEY = "__campos_estilo";

export type CampoEstilo = {
  tamanho_pt?: number | null;
  align_h?: CampoExtraAlignH;
  align_v?: CampoExtraAlignV;
  /** Âncora absoluta na página (pt), mesmo semântica dos extras. */
  x_pt?: number | null;
  y_pt?: number | null;
  /** Objeto gráfico da réplica: fator sobre o tamanho original. */
  escala?: number | null;
  /** Agrupado na prévia: campos empilhados, cada um com a sua fonte. */
  grupo?: string | null;
  /** Texto que nasce em negrito: o texto editado só tem negrito onde houver `**`. */
  negrito_manual?: boolean;
};

const GRUPO_RE = /^[A-Za-z0-9_-]{1,40}$/;

const ESCALA_MIN = 0.05;
const ESCALA_MAX = 20;

/** Fator de tamanho dentro da faixa aceita pelo servidor (null = original). */
export function escalaEstilo(raw: unknown): number | null {
  const n = Number(raw);
  if (raw == null || raw === "" || !Number.isFinite(n) || n <= 0) return null;
  return Math.max(ESCALA_MIN, Math.min(ESCALA_MAX, n));
}

function coordEstilo(raw: unknown): number | null {
  if (raw == null || raw === "") return null;
  const n = Number(raw);
  if (!Number.isFinite(n) || n < -5000 || n > 5000) return null;
  return n;
}

export function camposEstiloParaDados(mapa: Record<string, CampoEstilo>): string | null {
  const limpo: Record<string, CampoEstilo> = {};
  for (const [chave, est] of Object.entries(mapa)) {
    if (!chave || !est) continue;
    const entry: CampoEstilo = {};
    if (est.tamanho_pt != null && Number.isFinite(est.tamanho_pt)) {
      entry.tamanho_pt = Math.max(4, Math.min(72, Number(est.tamanho_pt)));
    }
    if (est.align_h) entry.align_h = est.align_h;
    if (est.align_v) entry.align_v = est.align_v;
    const x = coordEstilo(est.x_pt);
    const y = coordEstilo(est.y_pt);
    if (x != null) entry.x_pt = x;
    if (y != null) entry.y_pt = y;
    const escala = escalaEstilo(est.escala);
    if (escala != null) entry.escala = escala;
    if (est.grupo && GRUPO_RE.test(est.grupo)) entry.grupo = est.grupo;
    if (est.negrito_manual) entry.negrito_manual = true;
    if (
      entry.tamanho_pt != null ||
      entry.align_h ||
      entry.align_v ||
      entry.x_pt != null ||
      entry.y_pt != null ||
      entry.escala != null ||
      entry.grupo ||
      entry.negrito_manual
    ) {
      limpo[chave] = entry;
    }
  }
  return Object.keys(limpo).length ? JSON.stringify(limpo) : null;
}

export function normalizarCamposEstilo(raw: unknown): Record<string, CampoEstilo> {
  if (raw == null || raw === "") return {};
  let obj: unknown = raw;
  if (typeof raw === "string") {
    try {
      obj = JSON.parse(raw);
    } catch {
      return {};
    }
  }
  if (!obj || typeof obj !== "object" || Array.isArray(obj)) return {};
  const out: Record<string, CampoEstilo> = {};
  for (const [chave, valor] of Object.entries(obj as Record<string, unknown>)) {
    if (!chave || !valor || typeof valor !== "object") continue;
    const v = valor as Record<string, unknown>;
    const entry: CampoEstilo = {};
    const tam = v["tamanho_pt"] == null || v["tamanho_pt"] === "" ? null : Number(v["tamanho_pt"]);
    if (tam != null && Number.isFinite(tam) && tam >= 4 && tam <= 72) entry.tamanho_pt = tam;
    const ah = String(v["align_h"] ?? "").toLowerCase();
    if (ah === "esquerda" || ah === "centro" || ah === "direita") entry.align_h = ah;
    const av = String(v["align_v"] ?? "").toLowerCase();
    if (av === "topo" || av === "meio" || av === "base") entry.align_v = av;
    const x = coordEstilo(v["x_pt"]);
    const y = coordEstilo(v["y_pt"]);
    if (x != null) entry.x_pt = x;
    if (y != null) entry.y_pt = y;
    const escala = escalaEstilo(v["escala"]);
    if (escala != null) entry.escala = escala;
    const grupo = String(v["grupo"] ?? "");
    if (GRUPO_RE.test(grupo)) entry.grupo = grupo;
    if (v["negrito_manual"] === true) entry.negrito_manual = true;
    if (
      entry.tamanho_pt != null ||
      entry.align_h ||
      entry.align_v ||
      entry.x_pt != null ||
      entry.y_pt != null ||
      entry.escala != null ||
      entry.grupo ||
      entry.negrito_manual
    ) {
      out[chave] = entry;
    }
  }
  return out;
}
