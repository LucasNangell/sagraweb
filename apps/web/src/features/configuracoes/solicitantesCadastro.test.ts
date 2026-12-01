import { describe, expect, it } from "vitest";

import type { SolicitanteCategoriaMeta, SolicitanteItem } from "@/api/solicitantes";
import {
  FILTRO_VAZIO,
  filtrarSolicitantes,
  validarFormulario,
  valoresAlterados,
  valoresDoItem,
} from "./solicitantesCadastro";

const item = (dados: Record<string, string | boolean | null>): SolicitanteItem =>
  ({ ultimo: false, ...dados }) as SolicitanteItem;

const deputados = [
  item({ cod: "Dep-00001", nome: "JOÃO", NomeDep: "JOÃO", NomeCivil: "João da Silva", NroGab: "101", CodigoRequisic: "31403", Inativo: false }),
  item({ cod: "Dep-00002", nome: "MARIA", NomeDep: "MARIA", NomeCivil: "Maria Souza", NroGab: "202", CodigoRequisic: null, Inativo: true }),
];

const metaDep: SolicitanteCategoriaMeta = {
  chave: "Deputado",
  rotulo: "Deputados",
  campo_cod: "CodDep",
  campo_nome: "NomeDep",
  pode_criar: true,
  pode_excluir: true,
  tem_inativo: true,
  editaveis: ["NomeDep", "NomeCivil", "NroGab", "CodigoRequisic"],
  obrigatorios_criacao: ["NomeDep", "NomeCivil"],
  campos: [
    { nome: "NomeDep", rotulo: "Nome do deputado", tamanho: 51 },
    { nome: "NomeCivil", rotulo: "Nome civil", tamanho: 90 },
    { nome: "NroGab", rotulo: "Gabinete", tamanho: 5 },
    { nome: "CodigoRequisic", rotulo: "Código RS", tamanho: 10 },
  ],
};

describe("filtrarSolicitantes", () => {
  it("esconde deputados inativos por padrão", () => {
    expect(filtrarSolicitantes(deputados, "Deputado", FILTRO_VAZIO).map((d) => d.cod)).toEqual([
      "Dep-00001",
    ]);
    expect(
      filtrarSolicitantes(deputados, "Deputado", { ...FILTRO_VAZIO, incluirInativos: true }),
    ).toHaveLength(2);
  });

  it("filtra por nome (sem acento, inclui nome civil), RS e gabinete", () => {
    const todos = { ...FILTRO_VAZIO, incluirInativos: true };
    expect(filtrarSolicitantes(deputados, "Deputado", { ...todos, nome: "joao" })).toHaveLength(1);
    expect(filtrarSolicitantes(deputados, "Deputado", { ...todos, nome: "souza" })[0]?.cod).toBe(
      "Dep-00002",
    );
    expect(filtrarSolicitantes(deputados, "Deputado", { ...todos, rs: "314" })).toHaveLength(1);
    expect(filtrarSolicitantes(deputados, "Deputado", { ...todos, sigla: "20" })[0]?.cod).toBe(
      "Dep-00002",
    );
  });
});

describe("formulário", () => {
  it("envia só os campos alterados e vazio vira null", () => {
    const form = { ...valoresDoItem(metaDep, deputados[0]!), NroGab: "", NomeDep: "JOÃO " };
    expect(valoresAlterados(metaDep, deputados[0]!, form)).toEqual({ NroGab: null });
  });

  it("na criação envia os campos preenchidos", () => {
    const form = { ...valoresDoItem(metaDep, null), NomeDep: "NOVO", NomeCivil: "Novo" };
    expect(valoresAlterados(metaDep, null, form)).toEqual({ NomeDep: "NOVO", NomeCivil: "Novo" });
  });

  it("valida obrigatórios, tamanhos do MDB e RS numérico", () => {
    expect(validarFormulario(metaDep, { NomeDep: "X" }, true)).toBe("Informe nome civil.");
    expect(validarFormulario(metaDep, { NomeDep: "X", NroGab: "123456" }, false)).toBe(
      "Gabinete: máximo de 5 caracteres.",
    );
    expect(validarFormulario(metaDep, { NomeDep: "X", CodigoRequisic: "12a" }, false)).toMatch(
      /apenas números/,
    );
    expect(validarFormulario(metaDep, { NomeDep: "X", NomeCivil: "Y" }, true)).toBeNull();
  });
});
