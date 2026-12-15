import type { AnaliseLabMarkCor } from "@/api/analiseLab";

/** Tons fluorescentes; o contorno escuro (MARK_HALO) garante contraste em qualquer fundo. */
export const MARK_COLOR_HEX: Record<AnaliseLabMarkCor, string> = {
  red: "#ff1744",
  orange: "#ff6d00",
  yellow: "#eeff00",
  green: "#39ff14",
  blue: "#00e5ff",
  purple: "#ff00e5",
  // Legado: não aparecem no seletor, mas marcas antigas continuam desenhadas.
  black: "#111827",
  white: "#f8fafc",
};

export const MARK_HALO = "#0b0b0f";

/** Contorno escuro fino (CSS filter) em volta das marcas e da prévia de desenho. */
export const MARK_HALO_FILTER = `drop-shadow(0 0 0.6px ${MARK_HALO}) drop-shadow(0 0 0.6px ${MARK_HALO})`;

export function markCorToHex(cor: string): string {
  return MARK_COLOR_HEX[cor as AnaliseLabMarkCor] || MARK_COLOR_HEX.red;
}
