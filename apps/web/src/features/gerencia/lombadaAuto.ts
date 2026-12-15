/**
 * Regras automáticas ligadas à encadernação:
 * - badge "múltiplo de 4" só quando há lombada ou grampo canoa;
 * - miolo acima de 80 páginas → acabamento Lombada do produto, com a medida
 *   calculada (mesma conta da calculadora / CalcularLombada2010) ou "xx mm".
 */
import type { AcabamentoCatalogItem, PapelLombadaItem } from "@/api/auxLookups";
import {
  ajustarFcad,
  ajustarFcola,
  calcularLombadaMm,
  DIF_LOMBADA_DEFAULT,
  lombadaSugeridaMm,
  tipoAcabamento,
} from "@/features/lombada/lombadaCalc";
import {
  isLombadaAcabamentoLabel,
  matchPapelLombada,
} from "@/features/lombada/lombadaPapelMatch";

import { lombadaInputFromTechSpec } from "./lombadaFromTechSpec";
import {
  formatAcabamentoLabel,
  type TechSpec,
  type TechSpecAcabamento,
  type TechSpecComponente,
} from "./techSpec";

export const MIOLO_PAGINAS_LOMBADA = 80;
export const LOMBADA_SEM_MEDIDA = "xx mm";

function norm(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

function allAcabamentos(spec: TechSpec): TechSpecAcabamento[] {
  return [
    ...(spec.acabamentosGerais ?? []),
    ...spec.componentes.flatMap((c) => [
      ...(c.acabamentos ?? []),
      ...c.lotes.flatMap((l) => l.acabamentos ?? []),
    ]),
  ];
}

function isLombadaItem(item: TechSpecAcabamento): boolean {
  if (isLombadaAcabamentoLabel(item.label)) return true;
  // Texto livre (memo do Access): "- Lombada de 33mm".
  return /\blombada\b/.test(norm(formatAcabamentoLabel(item)));
}

function isGrampoCanoaItem(item: TechSpecAcabamento): boolean {
  const text = norm(formatAcabamentoLabel({ ...item, obs: undefined }));
  return /\bcanoa\b/.test(text) || text === "grampo" || text === "grampeado";
}

/** Badge "múltiplo de 4" só faz sentido com lombada ou grampo canoa. */
export function specExigeMult4(spec: TechSpec): boolean {
  return allAcabamentos(spec).some((i) => isLombadaItem(i) || isGrampoCanoaItem(i));
}

function paginasDe(comp: TechSpecComponente | undefined): number {
  return comp ? comp.lotes.reduce((s, l) => s + (Number(l.paginas) || 0), 0) : 0;
}

/**
 * Medida da lombada a partir dos componentes ("12 mm"), com os fatores padrão da
 * calculadora. `null` quando faltam dados: páginas do miolo, papel da capa ou do
 * miolo sem espessura cadastrada, ou páginas fora da tabela de F Cola.
 */
export function calcularLombadaObs(
  spec: TechSpec,
  papeis: PapelLombadaItem[],
): string | null {
  const input = lombadaInputFromTechSpec(spec);
  const pgs = input.pgs ?? 0;
  if (pgs <= 0 || !input.capaPapel || !input.mioloPapel || !papeis.length) return null;
  const capa = matchPapelLombada(input.capaPapel, papeis);
  const miolo = matchPapelLombada(input.mioloPapel, papeis);
  if (!capa || !miolo) return null;
  const fcola = ajustarFcola(pgs, DIF_LOMBADA_DEFAULT);
  const fcad = ajustarFcad(DIF_LOMBADA_DEFAULT);
  if (fcola == null || fcad == null) return null;
  const mm = calcularLombadaMm({
    pgs,
    mioloEspUm: miolo.espessura,
    capaEspUm: capa.espessura,
    fcola,
    fcad,
  });
  // Igual à calculadora: lombada quadrada → valor sugerido (inteiro); senão o calculado.
  if (tipoAcabamento(mm) === "lombada_quadrada") return `${lombadaSugeridaMm(mm)} mm`;
  return `${mm.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} mm`;
}

function isAutoLombada(item: TechSpecAcabamento): boolean {
  return Boolean(item.auto) && isLombadaItem(item);
}

export function specTemLombadaAutomatica(spec: TechSpec): boolean {
  return allAcabamentos(spec).some(isAutoLombada);
}

/** Tira lombadas automáticas dos componentes (versões antigas a punham na Capa). */
function semAutoNosComponentes(spec: TechSpec): TechSpec {
  const temNosComponentes = spec.componentes.some(
    (c) =>
      (c.acabamentos ?? []).some(isAutoLombada) ||
      c.lotes.some((l) => (l.acabamentos ?? []).some(isAutoLombada)),
  );
  if (!temNosComponentes) return spec;
  return {
    ...spec,
    componentes: spec.componentes.map((c) => ({
      ...c,
      ...(c.acabamentos ? { acabamentos: c.acabamentos.filter((a) => !isAutoLombada(a)) } : {}),
      lotes: c.lotes.map((l) => ({
        ...l,
        acabamentos: (l.acabamentos ?? []).filter((a) => !isAutoLombada(a)),
      })),
    })),
  };
}

/**
 * Lombada automática nos acabamentos do produto (acabamentosGerais) quando o
 * miolo passa de 80 páginas.
 * - Só a lombada marcada `auto` é gerenciada aqui: a medida acompanha as
 *   especificações e ela sai quando o miolo deixa de passar de 80 páginas.
 * - Lombada informada pelo usuário (ou no texto do Access) tem prioridade.
 * - `dispensada`: o usuário removeu a automática nesta edição — não volta.
 * Retorna `null` quando não há mudança.
 */
export function aplicarLombadaAutomatica(
  spec: TechSpec,
  opts: {
    catalog: AcabamentoCatalogItem[];
    papeis: PapelLombadaItem[];
    dispensada?: boolean;
  },
): TechSpec | null {
  const miolo = spec.componentes.find((c) => c.tipo === "MIOLO");
  const precisa = paginasDe(miolo) > MIOLO_PAGINAS_LOMBADA;
  const manual = allAcabamentos(spec).some((a) => !a.auto && isLombadaItem(a));
  const tinha = specTemLombadaAutomatica(spec);

  let obs: string | null = null;
  if (precisa && !manual && (tinha || !opts.dispensada)) {
    obs = calcularLombadaObs(spec, opts.papeis) ?? LOMBADA_SEM_MEDIDA;
  }

  const gerais = spec.acabamentosGerais ?? [];
  const limpo = semAutoNosComponentes(spec);
  const atual = gerais.filter(isAutoLombada);
  const jaCerto =
    limpo === spec &&
    (obs == null ? atual.length === 0 : atual.length === 1 && atual[0]?.obs === obs);
  if (jaCerto) return null;

  let nextGerais: TechSpecAcabamento[];
  if (obs == null) {
    nextGerais = gerais.filter((a) => !isAutoLombada(a));
  } else if (atual.length) {
    let feito = false;
    nextGerais = gerais.flatMap((a) => {
      if (!isAutoLombada(a)) return [a];
      if (feito) return [];
      feito = true;
      return [{ ...a, obs }];
    });
  } else {
    const cat = opts.catalog.find((c) => isLombadaAcabamentoLabel(c.label));
    nextGerais = [
      ...gerais,
      { ...(cat ? { catalog_id: cat.id } : {}), label: cat?.label ?? "Lombada", obs, auto: true },
    ];
  }
  return { ...limpo, acabamentosGerais: nextGerais };
}
