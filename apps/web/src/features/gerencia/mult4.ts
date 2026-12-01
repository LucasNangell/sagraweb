import {
  calculateTotalPagesFromTechSpec,
  getComponenteKey,
  isGenericoComponente,
  type TechSpec,
  type TechSpecComponente,
} from "./techSpec";

/** Aviso "Múltiplo de 4" (Access: rotMultDe4 / tabDetalhesServico.Mult4). */
export interface Mult4Info {
  /** Card de componente onde o badge aparece (getComponenteKey). */
  alvoKey: string;
  /** Páginas avaliadas: miolo, ou total da OS em produto de componente único. */
  paginas: number;
  multiplo: boolean;
}

function somaPaginas(comp: TechSpecComponente): number {
  return comp.lotes.reduce((s, l) => s + (Number(l.paginas) || 0), 0);
}

function isMiolo(comp: TechSpecComponente): boolean {
  if (comp.tipo === "MIOLO") return true;
  return (comp.nome || "").trim().toLowerCase() === "miolo";
}

function parsePaginas(raw: string | number | undefined | null): number {
  const n = parseInt(String(raw ?? "").trim(), 10);
  return Number.isFinite(n) && n > 0 ? n : 0;
}

export function isMultiploDe4(paginas: number): boolean {
  return paginas > 0 && paginas % 4 === 0;
}

/**
 * Miolo presente → páginas do miolo, badge no card do miolo.
 * Sem miolo → total de páginas da OS, badge no card "Arquivo" (ou no único componente).
 * Retorna null quando não há card de destino ou nenhuma página informada.
 */
export function resolveMult4(
  spec: TechSpec,
  totalPaginasOs?: string | number | null,
): Mult4Info | null {
  const componentes = spec.componentes ?? [];
  const miolo = componentes.find(isMiolo);
  if (miolo) {
    const paginas = somaPaginas(miolo);
    if (paginas <= 0) return null;
    return { alvoKey: getComponenteKey(miolo), paginas, multiplo: isMultiploDe4(paginas) };
  }
  const alvo =
    componentes.find(isGenericoComponente) ??
    componentes.find((c) => c.tipo !== "CAPA");
  if (!alvo) return null;
  const paginas =
    parsePaginas(totalPaginasOs) || calculateTotalPagesFromTechSpec(spec);
  if (paginas <= 0) return null;
  return { alvoKey: getComponenteKey(alvo), paginas, multiplo: isMultiploDe4(paginas) };
}

/** Valor de Mult4 a gravar: o aviso calculado; sem páginas, mantém o que estava no banco. */
export function mult4ParaSalvar(
  spec: TechSpec,
  totalPaginasOs: string | number | null | undefined,
  atual: boolean,
): boolean {
  const info = resolveMult4(spec, totalPaginasOs);
  return info ? info.multiplo : atual;
}
