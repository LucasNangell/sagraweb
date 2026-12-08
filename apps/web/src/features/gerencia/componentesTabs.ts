/**
 * Regras das abas de componentes (Detalhes Técnicos).
 *
 * O nome do componente vira rótulo nos memos do Access ("Capa: …", "Miolo: …",
 * "Nome livre: …" em PapelDescricao / CoresDescricao / DescAcabamento) e é lido de
 * volta pelo parser do backend. Por isso o nome não pode ter ":" "|" ";" nem quebra
 * de linha, não pode repetir outro componente e "Arquivo" fica reservado para o
 * componente genérico (linhas sem rótulo no Access).
 */
import { PRODUTOS_COM_CAPA } from "./constants";
import {
  COMPONENTE_LABELS,
  COMPONENTE_TIPOS,
  createComponente,
  createDefaultLote,
  createGenericoComponente,
  getComponenteLabel,
  isGenericoComponente,
  type ComponenteTipo,
  type TechSpec,
  type TechSpecComponente,
  type TechSpecLote,
} from "./techSpec";

export const COMPONENTE_NOME_MAX = 40;

function normKey(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim();
}

/** Remove separadores usados nos memos do Access e limita o tamanho. */
export function sanitizeComponenteNome(raw: string): string {
  return String(raw ?? "")
    .replace(/[:|;\r\n\t]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, COMPONENTE_NOME_MAX)
    .trim();
}

/** Tipo legado (CAPA/MIOLO/ENCARTE) cujo rótulo é exatamente o nome. */
export function tipoForComponenteNome(nome: string): ComponenteTipo | undefined {
  const key = normKey(nome);
  return COMPONENTE_TIPOS.find((t) => normKey(COMPONENTE_LABELS[t]) === key);
}

export type RenameResult = { spec: TechSpec } | { error: string };

export function renameComponenteAt(
  spec: TechSpec,
  index: number,
  rawNome: string,
): RenameResult {
  const comp = spec.componentes[index];
  if (!comp) return { error: "Componente não encontrado." };
  const nome = sanitizeComponenteNome(rawNome);
  if (!nome) return { error: "Informe um nome para o componente." };
  if (nome === getComponenteLabel(comp)) return { spec };

  const key = normKey(nome);
  const duplicado = spec.componentes.some(
    (c, i) => i !== index && normKey(getComponenteLabel(c)) === key,
  );
  if (duplicado) return { error: `Já existe um componente chamado "${nome}".` };

  const virouGenerico = isGenericoComponente({ nome, lotes: [] });
  if (virouGenerico && spec.componentes.length > 1) {
    return {
      error:
        '"Arquivo" é reservado para o trabalho sem divisão em componentes. Escolha outro nome.',
    };
  }

  // Nome igual a um rótulo legado assume o tipo (cálculos de capa/miolo/encarte),
  // desde que nenhum outro componente já o ocupe. Renomear "Capa" para "Capa dura"
  // mantém o tipo; dar a ele o nome de outro tipo troca.
  let tipo = comp.tipo;
  const tipoDoNome = virouGenerico ? undefined : tipoForComponenteNome(nome);
  if (virouGenerico) {
    tipo = undefined;
  } else if (tipoDoNome) {
    const ocupado = spec.componentes.some(
      (c, i) => i !== index && c.tipo === tipoDoNome,
    );
    if (!ocupado) tipo = tipoDoNome;
  }

  const next: TechSpecComponente = { ...comp, nome, tipo };
  if (!next.tipo) delete next.tipo;
  return {
    spec: {
      ...spec,
      componentes: spec.componentes.map((c, i) => (i === index ? next : c)),
    },
  };
}

/** Nome livre ainda não usado: "Componente 2", "Componente 3"… */
export function nextComponenteNome(spec: TechSpec): string {
  const usados = new Set(spec.componentes.map((c) => normKey(getComponenteLabel(c))));
  for (let n = spec.componentes.length + 1; n < 1000; n += 1) {
    const nome = `Componente ${n}`;
    if (!usados.has(normKey(nome))) return nome;
  }
  return `Componente ${Date.now()}`;
}

export function produtoTemCapa(produto: string | undefined | null): boolean {
  const key = normKey(String(produto ?? ""));
  if (!key) return false;
  for (const p of PRODUTOS_COM_CAPA) {
    if (normKey(p) === key) return true;
  }
  return false;
}

function lotePristine(lote: TechSpecLote): boolean {
  return (
    !lote.papel_link.trim() &&
    !lote.papel_desc.trim() &&
    !lote.cores_link.trim() &&
    !lote.cores_desc.trim() &&
    !String(lote.impressao ?? "").trim() &&
    !String(lote.formato ?? "").trim() &&
    !String(lote.faixa_paginas ?? "").trim() &&
    (lote.acabamentos ?? []).length === 0
  );
}

function componentePristine(comp: TechSpecComponente): boolean {
  return (
    comp.componente_id == null &&
    comp.lotes.length === 1 &&
    (comp.acabamentos ?? []).length === 0 &&
    lotePristine(comp.lotes[0])
  );
}

function isPristineGenerico(spec: TechSpec): boolean {
  return (
    spec.componentes.length === 1 &&
    isGenericoComponente(spec.componentes[0]) &&
    componentePristine(spec.componentes[0])
  );
}

function isPristineCapaMiolo(spec: TechSpec): boolean {
  if (spec.componentes.length !== 2) return false;
  const [a, b] = spec.componentes;
  return (
    a.tipo === "CAPA" &&
    b.tipo === "MIOLO" &&
    normKey(a.nome) === normKey(COMPONENTE_LABELS.CAPA) &&
    normKey(b.nome) === normKey(COMPONENTE_LABELS.MIOLO) &&
    componentePristine(a) &&
    componentePristine(b)
  );
}

/**
 * Estrutura padrão por produto: com capa → abas Capa + Miolo; sem capa → Arquivo.
 * Só troca enquanto os componentes ainda estão no padrão vazio (nada escolhido
 * além de páginas/máquina) — nunca reestrutura uma OS já especificada.
 * Retorna `null` quando não há o que mudar.
 */
export function componentesPadraoParaProduto(
  spec: TechSpec,
  produto: string,
): TechSpec | null {
  if (produtoTemCapa(produto)) {
    if (!isPristineGenerico(spec)) return null;
    const base = spec.componentes[0].lotes[0];
    const total = Number(base.paginas) || 0;
    const capa = createComponente("CAPA");
    const miolo = createComponente("MIOLO", {
      paginasInicial: total > 4 ? total - 4 : undefined,
    });
    capa.lotes[0].maquina_link = base.maquina_link;
    miolo.lotes[0].maquina_link = base.maquina_link;
    return { ...spec, componentes: [capa, miolo] };
  }
  if (!isPristineCapaMiolo(spec)) return null;
  const [capa, miolo] = spec.componentes;
  const paginas =
    (Number(capa.lotes[0].paginas) || 0) + (Number(miolo.lotes[0].paginas) || 0);
  const maqCapa = capa.lotes[0].maquina_link.trim();
  const maqMiolo = miolo.lotes[0].maquina_link.trim();
  const generico = createGenericoComponente({
    paginas,
    maquina: maqCapa === maqMiolo ? maqCapa : maqMiolo || maqCapa,
  });
  return { ...spec, componentes: [generico] };
}

export type FaixaPaginasResult =
  | { ok: true; normalized: string; count: number }
  | { ok: false; error: string };

/**
 * Lê "1-4, 9, 12 a 16" → "1-4, 9, 12-16" (ordenado, sem sobreposição).
 * Vazio ou "todas" = todas as páginas (normalized "").
 */
export function parseFaixaPaginas(raw: string): FaixaPaginasResult {
  const text = String(raw ?? "").trim();
  if (!text || normKey(text) === "todas") return { ok: true, normalized: "", count: 0 };
  const ranges: [number, number][] = [];
  for (const part of text.split(/[,;]+/)) {
    const p = part.trim();
    if (!p) continue;
    const m = /^(\d+)\s*(?:(?:-|–|a|até|ate)\s*(\d+))?$/i.exec(p);
    if (!m) return { ok: false, error: `Trecho inválido: "${p}". Use, por exemplo, 1-4, 9.` };
    const a = Number(m[1]);
    const b = m[2] != null ? Number(m[2]) : a;
    if (a < 1 || b < 1) return { ok: false, error: "As páginas começam em 1." };
    if (b < a) return { ok: false, error: `Intervalo invertido: "${p}".` };
    ranges.push([a, b]);
  }
  if (!ranges.length) return { ok: true, normalized: "", count: 0 };
  ranges.sort((x, y) => x[0] - y[0]);
  const merged: [number, number][] = [];
  for (const [a, b] of ranges) {
    const last = merged[merged.length - 1];
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
    else merged.push([a, b]);
  }
  return {
    ok: true,
    normalized: merged.map(([a, b]) => (a === b ? `${a}` : `${a}-${b}`)).join(", "),
    count: merged.reduce((s, [a, b]) => s + (b - a + 1), 0),
  };
}

/** Nova linha logo abaixo: herda formato, papel, cores, impressão e máquina. */
export function createLoteFrom(lote: TechSpecLote): TechSpecLote {
  const next = createDefaultLote(lote.maquina_link);
  next.papel_link = lote.papel_link;
  next.papel_desc = lote.papel_desc;
  next.cores_link = lote.cores_link;
  next.cores_desc = lote.cores_desc;
  next.impressao = lote.impressao ?? "";
  next.frente_verso = lote.frente_verso;
  if (String(lote.formato ?? "").trim()) next.formato = lote.formato;
  return next;
}
