import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { agruparCampos, campoOcupaLinha, grupoDoCampo } from "../papelariaCamposGrupos";
import type { PapelariaField } from "../types";
import { PapelariaCamposCliente } from "./PapelariaCamposCliente";

const campo = (key: string, label = key, type = "text"): PapelariaField => ({ key, label, type });

const CAMPOS = [
  campo("nome_deputado", "Nome"),
  campo("genero", "Gênero"),
  campo("partido", "Partido"),
  campo("uf", "UF"),
  campo("gabinete", "Gabinete"),
  campo("anexo", "Anexo"),
  campo("telefone", "Telefone"),
  campo("email", "E-mail", "email"),
  campo("slogan", "Slogan"),
];

describe("papelariaCamposGrupos", () => {
  it("separa os campos em seções pela chave", () => {
    expect(grupoDoCampo({ key: "nome_deputado" })).toBe("identificacao");
    expect(grupoDoCampo({ key: "uf" })).toBe("identificacao");
    expect(grupoDoCampo({ key: "anexo" })).toBe("gabinete");
    expect(grupoDoCampo({ key: "telefone_gabinete" })).toBe("contato");
    expect(grupoDoCampo({ key: "email" })).toBe("contato");
    expect(grupoDoCampo({ key: "slogan" })).toBe("outros");
    expect(agruparCampos(CAMPOS).map((g) => [g.id, g.campos.length])).toEqual([
      ["identificacao", 4],
      ["gabinete", 2],
      ["contato", 2],
      ["outros", 1],
    ]);
  });

  it("textos longos ocupam a linha inteira", () => {
    expect(campoOcupaLinha(campo("nome_deputado"))).toBe(true);
    expect(campoOcupaLinha(campo("obs", "Obs", "textarea"))).toBe(true);
    expect(campoOcupaLinha(campo("uf"))).toBe(false);
  });
});

describe("PapelariaCamposCliente", () => {
  it("mostra as seções e recolhe uma delas", () => {
    render(<PapelariaCamposCliente fields={CAMPOS} isLoading={false} values={{}} onChange={vi.fn()} />);
    const contato = screen.getByTestId("papelaria-grupo-contato");
    expect(within(contato).getByLabelText("Telefone")).toBeInTheDocument();
    fireEvent.click(within(contato).getByRole("button", { expanded: true }));
    expect(within(contato).queryByLabelText("Telefone")).not.toBeInTheDocument();
  });

  it("marca o campo alterado pelo cliente com o valor original e a prova", () => {
    render(
      <PapelariaCamposCliente
        fields={CAMPOS}
        isLoading={false}
        values={{ nome_deputado: "Ana Maria", telefone: "9999" }}
        camposAlterados={{
          nome_deputado: { antes: "Ana", depois: "Ana Maria", versao: "1" },
          telefone: { antes: "1111", depois: "2222", versao: "2" },
        }}
        onChange={vi.fn()}
      />,
    );
    expect(screen.getByText("2 campos alterados pelo cliente")).toBeInTheDocument();
    const nome = screen.getByTestId("papelaria-campo-nome_deputado");
    expect(within(nome).getByTestId("papelaria-badge-alterado-cliente")).toHaveTextContent(
      "Alterado pelo cliente · prova 1",
    );
    expect(nome).toHaveTextContent("Original: Ana");
    expect(nome).not.toHaveTextContent("Pedido do cliente");
    // O operador mudou depois: o badge fica e mostra o que o cliente pediu.
    const fone = screen.getByTestId("papelaria-campo-telefone");
    expect(within(fone).getByTestId("papelaria-badge-alterado-cliente")).toBeInTheDocument();
    expect(fone).toHaveTextContent("Pedido do cliente: 2222");
    expect(screen.queryByTestId("papelaria-campo-uf")).not.toHaveTextContent("Alterado pelo cliente");
    expect(within(screen.getByTestId("papelaria-grupo-identificacao")).getByText("1 alterado")).toBeInTheDocument();
  });

  it("filtro «Só alterados» esconde os demais campos", () => {
    render(
      <PapelariaCamposCliente
        fields={CAMPOS}
        isLoading={false}
        values={{}}
        camposAlterados={{ telefone: { antes: "1", depois: "2" } }}
        onChange={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByTestId("papelaria-campos-so-alterados"));
    expect(screen.getByTestId("papelaria-campo-telefone")).toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-campo-nome_deputado")).not.toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-grupo-gabinete")).not.toBeInTheDocument();
  });

  it("somente leitura com a prova aprovada", () => {
    const onToggle = vi.fn();
    render(
      <PapelariaCamposCliente
        fields={CAMPOS}
        isLoading={false}
        values={{ nome_deputado: "Ana" }}
        onChange={vi.fn()}
        onToggleExclude={onToggle}
        readOnly
      />,
    );
    expect(screen.getByLabelText("Nome")).toHaveAttribute("readonly");
    expect(screen.queryByLabelText("Excluir campo do modelo")).not.toBeInTheDocument();
  });
});
