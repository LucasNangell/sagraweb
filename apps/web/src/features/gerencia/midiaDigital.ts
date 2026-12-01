import { MIDIA_TIPOS_PADRAO } from "./constants";

/** Ordena os tipos marcados pela ordem de exibição (evita "dirty" falso ao remarcar). */
export function ordenarMidiaTipos(
  tipos: readonly string[],
  disponiveis: readonly string[] = MIDIA_TIPOS_PADRAO,
): string[] {
  const marcados = new Set(tipos);
  const ordenados = disponiveis.filter((t) => marcados.has(t));
  const extras = tipos.filter((t) => !disponiveis.includes(t));
  return [...ordenados, ...extras.filter((t, i) => extras.indexOf(t) === i)];
}

/** Marca/desmarca um tipo mantendo a ordem de exibição. */
export function toggleMidiaTipo(
  tipos: readonly string[],
  tipo: string,
  marcado: boolean,
  disponiveis: readonly string[] = MIDIA_TIPOS_PADRAO,
): string[] {
  const semTipo = tipos.filter((t) => t !== tipo);
  return ordenarMidiaTipos(marcado ? [...semTipo, tipo] : semTipo, disponiveis);
}

/** O memorando do Access usa CRLF; a textarea trabalha com LF (o backend volta a CRLF). */
export function normalizarQuebrasMidia(texto: string | null | undefined): string {
  return (texto ?? "").replace(/\r\n?/g, "\n");
}

/** id estável para o checkbox de um tipo ("Criação Sefoc" → "midia_criacao_sefoc"). */
export function midiaCheckboxId(tipo: string): string {
  const slug = tipo
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_|_$/g, "");
  return `midia_${slug}`;
}
