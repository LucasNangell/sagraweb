import type {
  SolicitanteCategoria,
  SolicitanteCategoriaMeta,
  SolicitanteItem,
  SolicitanteValores,
} from "@/api/solicitantes";

/** Filtro "Gab." / "Sigla" / "Titular" do formUsuariosRS, por categoria. */
export const CAMPO_SIGLA: Record<SolicitanteCategoria, { campo: string; rotulo: string }> = {
  Deputado: { campo: "NroGab", rotulo: "Gab." },
  Orgao: { campo: "SiglaOrgao", rotulo: "Sigla" },
  Mesa: { campo: "TitularMesa", rotulo: "Titular" },
};

export const ROTULO_CATEGORIA: Record<SolicitanteCategoria, string> = {
  Deputado: "Deputado",
  Orgao: "Órgão",
  Mesa: "Mesa",
};

/** tabDeputados.MotivoAfastamento é Texto(20). */
export const MOTIVO_MAX = 20;

export interface FiltroSolicitantes {
  nome: string;
  rs: string;
  sigla: string;
  incluirInativos: boolean;
}

export const FILTRO_VAZIO: FiltroSolicitantes = {
  nome: "",
  rs: "",
  sigla: "",
  incluirInativos: false,
};

function dobra(valor: unknown): string {
  return String(valor ?? "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

export function textoCampo(item: SolicitanteItem | null | undefined, campo: string): string {
  const v = item?.[campo];
  return v === null || v === undefined ? "" : String(v);
}

export function estaInativo(item: SolicitanteItem): boolean {
  return item["Inativo"] === true;
}

export function filtrarSolicitantes(
  itens: SolicitanteItem[],
  categoria: SolicitanteCategoria,
  filtro: FiltroSolicitantes,
): SolicitanteItem[] {
  const nome = dobra(filtro.nome);
  const rs = filtro.rs.trim();
  const sigla = dobra(filtro.sigla);
  const campoSigla = CAMPO_SIGLA[categoria].campo;
  return itens.filter((item) => {
    if (categoria === "Deputado" && !filtro.incluirInativos && estaInativo(item)) return false;
    if (nome) {
      const alvos = [item.nome, item["NomeCivil"], item["SiglaOrgao"], item.cod].map(dobra);
      if (!alvos.some((a) => a.includes(nome))) return false;
    }
    if (rs && !textoCampo(item, "CodigoRequisic").startsWith(rs)) return false;
    if (sigla && !dobra(item[campoSigla]).includes(sigla)) return false;
    return true;
  });
}

/** Valores iniciais do formulário (campos editáveis da categoria). */
export function valoresDoItem(
  meta: SolicitanteCategoriaMeta,
  item: SolicitanteItem | null,
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const campo of meta.editaveis) out[campo] = textoCampo(item, campo);
  return out;
}

/** Só os campos alterados (texto vazio vira null, como no Access). */
export function valoresAlterados(
  meta: SolicitanteCategoriaMeta,
  item: SolicitanteItem | null,
  form: Record<string, string>,
): SolicitanteValores {
  const out: SolicitanteValores = {};
  for (const campo of meta.editaveis) {
    const novo = (form[campo] ?? "").trim();
    const atual = textoCampo(item, campo).trim();
    if (item === null ? novo !== "" : novo !== atual) out[campo] = novo === "" ? null : novo;
  }
  return out;
}

export function rotuloCampo(meta: SolicitanteCategoriaMeta, campo: string): string {
  return meta.campos.find((c) => c.nome === campo)?.rotulo ?? campo;
}

export function tamanhoCampo(meta: SolicitanteCategoriaMeta, campo: string): number | undefined {
  return meta.campos.find((c) => c.nome === campo)?.tamanho;
}

/** Validação local (o servidor repete as mesmas regras). */
export function validarFormulario(
  meta: SolicitanteCategoriaMeta,
  form: Record<string, string>,
  criando: boolean,
): string | null {
  const obrigatorios = criando ? meta.obrigatorios_criacao : [meta.campo_nome];
  for (const campo of obrigatorios) {
    if (!(form[campo] ?? "").trim()) return `Informe ${rotuloCampo(meta, campo).toLowerCase()}.`;
  }
  for (const campo of meta.editaveis) {
    const valor = (form[campo] ?? "").trim();
    const max = tamanhoCampo(meta, campo);
    if (max && valor.length > max) {
      return `${rotuloCampo(meta, campo)}: máximo de ${max} caracteres.`;
    }
  }
  const rs = (form["CodigoRequisic"] ?? "").trim();
  if (rs && !/^\d{1,10}$/.test(rs)) return "Código RS deve conter apenas números.";
  return null;
}
