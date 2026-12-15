import type { AnaliseLabMark } from "@/api/analiseLab";

type Geometry = AnaliseLabMark["geometria"];

const POINT_KEYS: Array<[string, string]> = [
  ["xMm", "yMm"],
  ["x1Mm", "y1Mm"],
  ["x2Mm", "y2Mm"],
];

/**
 * Desloca a marca em mm. Retorna null para marcas presas às bordas
 * (offset, faixa, sangria, grade), que se ajustam pelos campos do editor.
 */
export function nudgeMarkGeometry(
  mark: Pick<AnaliseLabMark, "tipo" | "geometria">,
  dxMm: number,
  dyMm: number,
): Geometry | null {
  const g = mark.geometria;
  const next: Geometry = { ...g };
  let moved = false;
  for (const [kx, ky] of POINT_KEYS) {
    if (typeof g[kx] === "number" && typeof g[ky] === "number") {
      next[kx] = round((g[kx] as number) + dxMm);
      next[ky] = round((g[ky] as number) + dyMm);
      moved = true;
    }
  }
  if (mark.tipo === "livre" && Array.isArray(g["points"])) {
    next["points"] = (g["points"] as number[][]).map((p) => [
      round((p[0] ?? 0) + dxMm),
      round((p[1] ?? 0) + dyMm),
    ]);
    moved = true;
  }
  return moved ? next : null;
}

function round(v: number): number {
  // 3 casas: mesma precisão gravada; evita lixo de ponto flutuante sem mexer no eixo parado.
  return Math.round(v * 1000) / 1000;
}

/** Atalhos não devem disparar enquanto se digita num campo. */
export function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag !== "INPUT") return false;
  const type = (target as HTMLInputElement).type;
  return !["checkbox", "radio", "button", "range", "color"].includes(type);
}
