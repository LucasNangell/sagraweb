import type { ProvaPdfRegiao } from "@/api/papelariaProvaPdf";

/** Chave dos dados do job com os textos editados na prévia (`modelo:pagina:marcador` → texto). */
export const TEXTOS_DADOS_KEY = "__textos";

/** Texto sem os pares `**…**` (mesma regra do servidor) e os trechos que eles marcavam. */
function lerNegrito(texto: string): { texto: string; negrito: Array<[number, number]> } {
  const negrito: Array<[number, number]> = [];
  let out = "";
  let i = 0;
  while (i < texto.length) {
    if (texto.startsWith("**", i)) {
      const fim = texto.indexOf("**", i + 2);
      if (fim < 0) {
        out += texto.slice(i);
        break;
      }
      if (fim > i + 2) negrito.push([out.length, out.length + fim - i - 2]);
      out += texto.slice(i + 2, fim);
      i = fim + 2;
      continue;
    }
    out += texto[i];
    i += 1;
  }
  return { texto: out, negrito };
}

/** Remove pares `**…**` (mesma regra do servidor) e devolve o texto plano. */
export function semNegrito(texto: string): string {
  return lerNegrito(texto).texto;
}

function semLinhasFinaisVazias(texto: string): string {
  const linhas = texto.replace(/\r\n?/g, "\n").split("\n");
  while (linhas.length && !(linhas[linhas.length - 1] ?? "").trim()) linhas.pop();
  return linhas.join("\n");
}

const VARIAVEL_RE = /\{([^{}]+)\}/g;
const MARCA = "\u0000";

const escapar = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Nome do campo do formulário de uma variável do template. */
function chaveDoCampo(nome: string): string {
  const k = nome.trim();
  return k === "nome_acessor" ? "nome_assessor" : k;
}

/** Texto que o servidor desenharia com o template e os valores da região. */
function textoDoTemplate(template: string, valores: Record<string, string>, livre?: string): string {
  const bruto = template.replace(VARIAVEL_RE, (_m, nome: string) =>
    nome === livre ? MARCA : (valores[nome] ?? ""),
  );
  return semLinhasFinaisVazias(semNegrito(bruto));
}

export type EdicaoTexto =
  /** O texto novo só muda uma variável: atualiza o campo do formulário. */
  | { tipo: "variavel"; chave: string; valor: string }
  /**
   * O texto novo é o template com outros valores em mais de uma variável (ou
   * volta ao texto do template): atualiza esses campos do formulário.
   */
  | { tipo: "variaveis"; valores: Record<string, string> }
  /** Qualquer outra mudança: o texto do campo passa a ser o digitado. */
  | { tipo: "texto"; texto: string };

/** Molde do template com cada variável editável trocada por uma marca numerada. */
function moldeComMarcas(
  template: string,
  valores: Record<string, string>,
  editaveis: string[],
): string {
  const bruto = template.replace(VARIAVEL_RE, (_m, nome: string) => {
    const i = editaveis.indexOf(nome);
    return i >= 0 ? `${MARCA}${i}${MARCA_FIM}` : (valores[nome] ?? "");
  });
  return semLinhasFinaisVazias(semNegrito(bruto));
}

const MARCA_FIM = "\u0001";
const MARCA_RE = new RegExp(`${MARCA}(\\d+)${MARCA_FIM}`);

/** Valores das variáveis que explicam o texto (null = não explica ou é ambíguo). */
function decomporTemplate(molde: string, texto: string, quantas: number): string[] | null {
  const partes = molde.split(MARCA_RE);
  const montar = (grupo: string) => {
    const vistos: number[] = [];
    let corpo = "";
    partes.forEach((parte, i) => {
      if (i % 2 === 0) {
        corpo += escapar(parte);
        return;
      }
      const idx = Number(parte);
      const pos = vistos.indexOf(idx);
      if (pos >= 0) {
        corpo += `\\${pos + 1}`;
      } else {
        vistos.push(idx);
        corpo += grupo;
      }
    });
    const m = new RegExp(`^${corpo}$`).exec(texto);
    if (!m) return null;
    const out: string[] = Array.from({ length: quantas }, () => "");
    vistos.forEach((idx, pos) => {
      out[idx] = m[pos + 1] ?? "";
    });
    return out;
  };
  const curto = montar("([\\s\\S]*?)");
  const longo = montar("([\\s\\S]*)");
  if (!curto || !longo) return null;
  // Mais de uma divisão possível (ex.: «{nome} {sobrenome}») → ambíguo.
  return curto.every((v, i) => v === longo[i]) ? curto : null;
}

/**
 * Decide como aplicar o texto digitado na prévia. Quando a mudança cabe nas
 * variáveis do template (ex.: trocar o nome e a UF em «Dep. {nome}/{uf}»),
 * atualiza os campos do formulário — assim o formulário e as outras partes que
 * usam a variável acompanham. Vale também para um texto já editado antes (pelo
 * template original). Senão, guarda o texto digitado para aquele campo do PDF.
 */
export function interpretarEdicao(
  regiao: ProvaPdfRegiao,
  novoTexto: string,
  camposEditaveis: ReadonlySet<string>,
  negrito: Array<[number, number]> = regiao.negrito ?? [],
): EdicaoTexto {
  const edicao = interpretarTexto(regiao, novoTexto, camposEditaveis);
  if (edicao.tipo !== "texto") {
    // Só vale atualizar os campos se o template desenhar o mesmo negrito que o operador deixou.
    const novos = edicao.tipo === "variavel" ? { [edicao.chave]: edicao.valor } : edicao.valores;
    const template = (regiao.editado ? regiao.template_base : regiao.template) ?? "";
    const valores = (regiao.editado ? regiao.valores_base : regiao.valores) ?? {};
    const desenhado = lerNegrito(
      template.replace(VARIAVEL_RE, (_m, nome: string) => novos[chaveDoCampo(nome)] ?? valores[nome] ?? ""),
    );
    const texto = semLinhasFinaisVazias(novoTexto);
    const doTemplate: Array<[number, number]> = regiao.fonte_negrito ? [[0, texto.length]] : desenhado.negrito;
    if (mesmoNegrito(texto, doTemplate, negrito)) return edicao;
  }
  return { tipo: "texto", texto: textoComMarcasNegrito(semLinhasFinaisVazias(novoTexto), negrito) };
}

/** Os dois conjuntos de trechos deixam as mesmas letras em negrito (espaço não conta). */
function mesmoNegrito(texto: string, a: Array<[number, number]>, b: Array<[number, number]>): boolean {
  const em = (ranges: Array<[number, number]>, i: number) => ranges.some(([x, y]) => i >= x && i < y);
  return [...texto.matchAll(/\S/g)].every(({ index }) => em(a, index) === em(b, index));
}

function interpretarTexto(
  regiao: ProvaPdfRegiao,
  novoTexto: string,
  camposEditaveis: ReadonlySet<string>,
): EdicaoTexto {
  const texto = semLinhasFinaisVazias(novoTexto);
  const template = (regiao.editado ? regiao.template_base : regiao.template) ?? "";
  const valores = (regiao.editado ? regiao.valores_base : regiao.valores) ?? {};
  const confiavel = regiao.editado
    ? Boolean(template)
    : Boolean(template) && textoDoTemplate(template, valores) === regiao.texto;
  if (confiavel) {
    const nomes = [...new Set([...template.matchAll(VARIAVEL_RE)].map((m) => m[1] ?? ""))];
    const editaveis = nomes.filter((nome) => camposEditaveis.has(chaveDoCampo(nome)));
    // 1. Uma variável só (as outras fixas).
    const mudancas: Array<{ chave: string; valor: string }> = [];
    for (const nome of editaveis) {
      const molde = textoDoTemplate(template, valores, nome);
      if (!molde.includes(MARCA)) continue;
      // A mesma variável repetida deve receber o mesmo valor (\1).
      const corpo = molde
        .split(MARCA)
        .map(escapar)
        .reduce((acc, parte, i) => (i === 0 ? parte : `${acc}${i === 1 ? "([\\s\\S]*)" : "\\1"}${parte}`), "");
      const m = new RegExp(`^${corpo}$`).exec(texto);
      const valor = m?.[1];
      if (valor !== undefined && valor !== (valores[nome] ?? "")) mudancas.push({ chave: chaveDoCampo(nome), valor });
    }
    const [unica] = mudancas;
    if (mudancas.length === 1 && unica) return { tipo: "variavel", chave: unica.chave, valor: unica.valor };
    // 2. Várias variáveis de uma vez, quando a divisão do texto é única.
    if (mudancas.length === 0 && editaveis.length) {
      const decomposto = decomporTemplate(moldeComMarcas(template, valores, editaveis), texto, editaveis.length);
      if (decomposto) {
        const novos: Record<string, string> = {};
        editaveis.forEach((nome, i) => {
          const valor = decomposto[i] ?? "";
          if (valor !== (valores[nome] ?? "")) novos[chaveDoCampo(nome)] = valor;
        });
        const chaves = Object.keys(novos);
        const primeira = chaves[0];
        if (chaves.length === 1 && primeira) return { tipo: "variavel", chave: primeira, valor: novos[primeira] ?? "" };
        if (chaves.length > 1 || regiao.editado) return { tipo: "variaveis", valores: novos };
      }
    }
  }
  return { tipo: "texto", texto };
}

/** Aplica intervalos [inicio, fim) como `**…**` (do fim para o início). */
export function textoComMarcasNegrito(
  texto: string,
  ranges: Array<[number, number]>,
): string {
  if (!texto || !ranges.length) return texto;
  const ordenados = [...ranges]
    .map(([a, b]) => [Math.max(0, a), Math.min(texto.length, b)] as [number, number])
    .filter(([a, b]) => b > a)
    .sort((u, v) => v[0] - u[0] || v[1] - u[1]);
  let out = texto;
  for (const [a, b] of ordenados) {
    out = `${out.slice(0, a)}**${out.slice(a, b)}**${out.slice(b)}`;
  }
  return out;
}

/** Textos editados → valor da chave `__textos` (vazio quando não há edição). */
export function textosParaDados(textos: Record<string, string>): string | null {
  return Object.keys(textos).length ? JSON.stringify(textos) : null;
}

/** Campos, textos (`modelo:pagina:marcador`) e redes que o cliente alterou. */
export type AlteracoesClientePrevia = {
  campos: string[];
  textos: string[];
  redes: string[];
};

/**
 * A região da prévia mostra algo que o cliente alterou: um texto que ele
 * editou na prévia, um campo do formulário usado no template ou uma rede.
 */
export function regiaoAlteradaPeloCliente(
  regiao: ProvaPdfRegiao,
  alteracoes: AlteracoesClientePrevia | null | undefined,
): boolean {
  if (!alteracoes) return false;
  if (regiao.tipo === "rede") return Boolean(regiao.rede_chave && alteracoes.redes.includes(regiao.rede_chave));
  if (regiao.tipo === "campo_extra" || regiao.tipo === "rede_extra" || regiao.tipo === "partido_extra") {
    return false;
  }
  if (alteracoes.textos.includes(regiao.chave)) return true;
  // Texto livre na região: os campos do formulário não aparecem nela.
  if (regiao.editado) return false;
  const campos = new Set(alteracoes.campos);
  return [...(regiao.template ?? "").matchAll(VARIAVEL_RE)].some((m) => campos.has(chaveDoCampo(m[1] ?? "")));
}

type RegiaoGrupo = Pick<ProvaPdfRegiao, "chave" | "texto" | "area" | "negrito">;

/** Membros do grupo de cima para baixo (mesma ordem da pilha no servidor). */
export function ordenarGrupo<T extends RegiaoGrupo>(regioes: T[]): T[] {
  return [...regioes].sort((a, b) => a.area[1] - b.area[1] || a.area[0] - b.area[0]);
}

/**
 * Agrupar campos da prévia (ex.: linhas da repetição de SP): cada campo continua
 * com a sua fonte e formatação, mas todos passam a ser redesenhados numa pilha
 * (grupo em `__campos_estilo`) — se um ganhar linhas, os de baixo descem.
 */
export function agruparCampos(
  regioes: RegiaoGrupo[],
  textos: Record<string, string>,
): Record<string, string> | null {
  if (regioes.length < 2) return null;
  const out = { ...textos };
  for (const r of regioes) out[r.chave] = textos[r.chave] ?? textoComMarcasNegrito(r.texto, r.negrito ?? []);
  return out;
}

/** Texto único do grupo para o editor (linhas apagadas ficam de fora). */
export function textoDoGrupo(regioes: RegiaoGrupo[]): { texto: string; negrito: Array<[number, number]> } {
  const partes: string[] = [];
  const negrito: Array<[number, number]> = [];
  let pos = 0;
  for (const r of ordenarGrupo(regioes)) {
    if (!r.texto) continue;
    if (partes.length) pos += 1;
    for (const [a, b] of r.negrito ?? []) negrito.push([a + pos, b + pos]);
    partes.push(r.texto);
    pos += r.texto.length;
  }
  return { texto: partes.join("\n"), negrito };
}

/**
 * Texto do editor → um texto por campo do grupo: a 1ª linha no 1º campo vivo,
 * a 2ª no 2º…; linhas a mais ficam no último (na fonte dele); campos que
 * sobram ficam vazios (some o espaço). Campos já apagados continuam vazios.
 */
export function distribuirGrupo(
  regioes: RegiaoGrupo[],
  texto: string,
  negrito: Array<[number, number]> = [],
): Record<string, string> {
  const ordem = ordenarGrupo(regioes);
  const vivos = ordem.filter((r) => r.texto);
  const alvo = vivos.length ? vivos : ordem.slice(0, 1);
  const linhas = semLinhasFinaisVazias(texto).split("\n");
  const out: Record<string, string> = {};
  for (const r of ordem) out[r.chave] = "";
  let pos = 0;
  alvo.forEach((r, i) => {
    const doCampo = i === alvo.length - 1 ? linhas.slice(i) : linhas.slice(i, i + 1);
    if (!doCampo.length) return;
    const trecho = doCampo.join("\n");
    const locais = negrito
      .map(([a, b]) => [Math.max(a, pos) - pos, Math.min(b, pos + trecho.length) - pos] as [number, number])
      .filter(([a, b]) => b > a);
    out[r.chave] = textoComMarcasNegrito(trecho, locais);
    pos += trecho.length + 1;
  });
  return out;
}

/** Campo ou objeto gráfico do modelo/repetição apagado na prévia (texto editado vazio). */
function apagado(r: ProvaPdfRegiao): boolean {
  return r.editado && !r.texto && (!r.tipo || r.tipo === "campo" || r.tipo === "objeto");
}

/** Todos os campos do grupo da região (ela mesma, se não for agrupada). */
export function membrosDoGrupo(regioes: ProvaPdfRegiao[], r: ProvaPdfRegiao): ProvaPdfRegiao[] {
  if (!r.grupo) return [r];
  return regioes.filter((m) => m.grupo === r.grupo && m.pagina_saida === r.pagina_saida);
}

/**
 * O que a prévia mostra: cada grupo vira UMA região (área das linhas com texto,
 * texto unido, alinhamento do grupo, chave do 1º campo vivo); campos apagados somem.
 */
export function regioesParaExibir(regioes: ProvaPdfRegiao[]): ProvaPdfRegiao[] {
  const out: ProvaPdfRegiao[] = [];
  const vistos = new Set<string>();
  for (const r of regioes) {
    if (!r.grupo) {
      if (!apagado(r)) out.push(r);
      continue;
    }
    const id = `${r.grupo}|${r.pagina_saida}`;
    if (vistos.has(id)) continue;
    vistos.add(id);
    const membros = membrosDoGrupo(regioes, r);
    const vivos = ordenarGrupo(membros.filter((m) => m.texto));
    const [cabeca] = vivos;
    if (!cabeca) continue;
    const area: ProvaPdfRegiao["area"] = [
      Math.min(...vivos.map((v) => v.area[0])),
      Math.min(...vivos.map((v) => v.area[1])),
      Math.max(...vivos.map((v) => v.area[2])),
      Math.max(...vivos.map((v) => v.area[3])),
    ];
    out.push({
      ...cabeca,
      ...textoDoGrupo(vivos),
      area,
      editado: membros.some((m) => m.editado),
      align_v: r.grupo_align_v ?? "topo",
      align_h: r.grupo_align_h ?? "esquerda",
    });
  }
  return out;
}

/** Campos apagados da página que «Restaurar campos apagados» devolve (grupos só se vazios por inteiro). */
export function apagadosDaPagina(regioes: ProvaPdfRegiao[], pagina: number): ProvaPdfRegiao[] {
  return regioes.filter(
    (r) =>
      r.pagina_saida === pagina &&
      apagado(r) &&
      (!r.grupo || membrosDoGrupo(regioes, r).every((m) => !m.texto)),
  );
}
