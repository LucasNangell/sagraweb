import type { PapelariaField } from "./types";

export type GrupoCamposId = "identificacao" | "gabinete" | "contato" | "outros";

export type GrupoCampos = {
  id: GrupoCamposId;
  titulo: string;
  campos: PapelariaField[];
};

const TITULOS: Record<GrupoCamposId, string> = {
  identificacao: "Identificação",
  gabinete: "Gabinete e endereço",
  contato: "Contato",
  outros: "Outros",
};

const ORDEM: GrupoCamposId[] = ["identificacao", "gabinete", "contato", "outros"];

/** Palavras da chave do campo → seção (a primeira que casar vence). */
const REGRAS: Array<[GrupoCamposId, RegExp]> = [
  ["contato", /(e_?mail|tel|fone|ramal|celular|whats|fax|site|url|contato)/],
  ["gabinete", /(gabinete|anexo|andar|sala|endereco|cep|cidade|bairro|predio|bloco|local)/],
  ["identificacao", /(nome|genero|cargo|partido|^uf$|_uf$|titul|tratamento|funcao|lider|mandato|orgao|sigla|assessor|deputad|lotacao|setor)/],
];

export function grupoDoCampo(campo: Pick<PapelariaField, "key">): GrupoCamposId {
  const chave = campo.key.toLowerCase();
  for (const [grupo, re] of REGRAS) {
    if (re.test(chave)) return grupo;
  }
  return "outros";
}

/** Campos do formulário em seções, na ordem do modelo dentro de cada seção. */
export function agruparCampos(campos: PapelariaField[]): GrupoCampos[] {
  const porGrupo = new Map<GrupoCamposId, PapelariaField[]>();
  for (const campo of campos) {
    const g = grupoDoCampo(campo);
    porGrupo.set(g, [...(porGrupo.get(g) ?? []), campo]);
  }
  return ORDEM.filter((id) => porGrupo.get(id)?.length).map((id) => ({
    id,
    titulo: TITULOS[id],
    campos: porGrupo.get(id) ?? [],
  }));
}

const CAMPO_LARGO_RE = /(nome|e_?mail|endereco|site|url|cargo|titul|lider|funcao|tratamento|lotacao)/;

/** Campo que ocupa a linha inteira da seção (textos longos). */
export function campoOcupaLinha(campo: Pick<PapelariaField, "key" | "type">): boolean {
  if (campo.type === "textarea") return true;
  return CAMPO_LARGO_RE.test(campo.key.toLowerCase());
}
