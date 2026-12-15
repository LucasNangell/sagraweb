import type { AreaFrac } from "./papelariaPreviaOtimista";

/** Desloca a área (frações da página) em pt, sem sair da página. */
export function deslocarArea(
  area: AreaFrac,
  dxPt: number,
  dyPt: number,
  pageW: number,
  pageH: number,
): AreaFrac {
  const [x0, y0, x1, y1] = area;
  const w = x1 - x0;
  const h = y1 - y0;
  const nx = Math.max(0, Math.min(1 - w, x0 + dxPt / pageW));
  const ny = Math.max(0, Math.min(1 - h, y0 + dyPt / pageH));
  return [nx, ny, nx + w, ny + h];
}

export type ModoAlinhar = "esquerda" | "centro" | "direita" | "topo" | "meio" | "base";

/** Alinha as áreas pela caixa que envolve todas (como no Corel). */
export function alinharAreas(areas: AreaFrac[], modo: ModoAlinhar): AreaFrac[] {
  if (areas.length < 2) return areas;
  const minX = Math.min(...areas.map((a) => a[0]));
  const maxX = Math.max(...areas.map((a) => a[2]));
  const minY = Math.min(...areas.map((a) => a[1]));
  const maxY = Math.max(...areas.map((a) => a[3]));
  return areas.map(([x0, y0, x1, y1]) => {
    const w = x1 - x0;
    const h = y1 - y0;
    switch (modo) {
      case "esquerda":
        return [minX, y0, minX + w, y1];
      case "direita":
        return [maxX - w, y0, maxX, y1];
      case "centro": {
        const nx = (minX + maxX) / 2 - w / 2;
        return [nx, y0, nx + w, y1];
      }
      case "topo":
        return [x0, minY, x1, minY + h];
      case "base":
        return [x0, maxY - h, x1, maxY];
      case "meio": {
        const ny = (minY + maxY) / 2 - h / 2;
        return [x0, ny, x1, ny + h];
      }
    }
  });
}

/**
 * Espaço igual entre as áreas no eixo (as das pontas ficam onde estão).
 * Devolve na mesma ordem da entrada; com menos de 3 não muda nada.
 */
export function distribuirAreas(areas: AreaFrac[], eixo: "h" | "v"): AreaFrac[] {
  if (areas.length < 3) return areas;
  const ini = eixo === "h" ? 0 : 1;
  const fim = eixo === "h" ? 2 : 3;
  const ordem = areas.map((a, i) => i).sort((i, j) => areas[i]![ini] - areas[j]![ini]);
  const primeira = areas[ordem[0]!]!;
  const ultima = areas[ordem[ordem.length - 1]!]!;
  const ocupado = areas.reduce((s, a) => s + (a[fim] - a[ini]), 0);
  const vao = (ultima[fim] - primeira[ini] - ocupado) / (areas.length - 1);
  const out = areas.slice();
  let pos = primeira[ini];
  for (const i of ordem) {
    const a = areas[i]!;
    const tam = a[fim] - a[ini];
    const nova = a.slice() as AreaFrac;
    nova[ini] = pos;
    nova[fim] = pos + tam;
    out[i] = nova;
    pos += tam + vao;
  }
  return out;
}
