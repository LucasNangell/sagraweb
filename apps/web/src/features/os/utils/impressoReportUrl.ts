import type { PermissionKey } from "@/features/auth/types";
import { apiUrl } from "@/lib/api";

/** Impressos do Access servidos por GET /api/reports/impressos/{tipo}. */
export type ImpressoTipo = "checklist" | "guia" | "boneca_ficha" | "boneca_rs";

export interface ImpressoInfo {
  tipo: ImpressoTipo;
  /** Rótulo curto (menus e botões). */
  label: string;
  /** Título do visualizador. */
  titulo: string;
  permission: PermissionKey;
}

export const IMPRESSOS: readonly ImpressoInfo[] = [
  {
    tipo: "checklist",
    label: "Checklist",
    titulo: "Checklist",
    permission: "ctx_imprimir_checklist",
  },
  {
    tipo: "guia",
    label: "Guia SECOG/SEDIR",
    titulo: "Guia SECOG/SEDIR",
    permission: "ctx_imprimir_guia",
  },
  {
    tipo: "boneca_ficha",
    label: "Boneca - Ficha",
    titulo: "Boneca - Ficha da OS",
    permission: "ctx_imprimir_boneca_ficha",
  },
  {
    tipo: "boneca_rs",
    label: "Boneca - RS",
    titulo: "Boneca - RS CGRAF",
    permission: "ctx_imprimir_boneca_rs",
  },
];

export function impressoInfo(tipo: ImpressoTipo): ImpressoInfo {
  const info = IMPRESSOS.find((i) => i.tipo === tipo);
  if (!info) {
    throw new Error(`Impresso desconhecido: ${tipo}`);
  }
  return info;
}

/** Limite aceito pela API (parse_lista_os). */
export const IMPRESSO_MAX_OS = 200;

export interface ImpressoOsRef {
  ano: number;
  nro: number;
}

export interface ImpressoRequest {
  tipo: ImpressoTipo;
  itens: ImpressoOsRef[];
}

export interface ImpressoUrlParams extends ImpressoRequest {
  encaminhadoPor?: string;
  para?: string;
}

/** Remove duplicadas mantendo a ordem pedida. */
export function normalizarItens(itens: ImpressoOsRef[]): ImpressoOsRef[] {
  const vistos = new Set<string>();
  const out: ImpressoOsRef[] = [];
  for (const it of itens) {
    const ano = Number(it.ano);
    const nro = Number(it.nro);
    if (!Number.isInteger(ano) || !Number.isInteger(nro) || nro <= 0) continue;
    const key = `${ano}-${nro}`;
    if (vistos.has(key)) continue;
    vistos.add(key);
    out.push({ ano, nro });
  }
  return out;
}

export function buildImpressoUrl({
  tipo,
  itens,
  encaminhadoPor,
  para,
}: ImpressoUrlParams): string {
  const params = new URLSearchParams();
  for (const it of normalizarItens(itens)) {
    params.append("os", `${it.ano}-${it.nro}`);
  }
  if (tipo === "guia") {
    const enc = encaminhadoPor?.trim();
    const dest = para?.trim();
    if (enc) params.set("encaminhado_por", enc);
    if (dest) params.set("para", dest);
  }
  return apiUrl(`/reports/impressos/${tipo}?${params.toString()}`);
}

export const IMPRESSO_EVENT = "sagra:os-impresso";

/** Pede ao host global (OsImpressosHost) que abra o impresso. */
export function abrirImpresso(tipo: ImpressoTipo, itens: ImpressoOsRef[]): void {
  window.dispatchEvent(
    new CustomEvent<ImpressoRequest>(IMPRESSO_EVENT, {
      detail: { tipo, itens },
    }),
  );
}
