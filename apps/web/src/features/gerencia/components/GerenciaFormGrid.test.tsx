import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createEmptyGerenciaForm } from "../defaults";
import { createEmptyTechSpec } from "../techSpec";
import type { GerenciaFormState } from "../types";
import { GerenciaFormGrid } from "./GerenciaFormGrid";
import { GERENCIA_MODAL_SECTIONS, GERENCIA_SECTIONS } from "./GerenciaFormSections";

function renderGrid(formPatch: Partial<GerenciaFormState> = {}, update = vi.fn()) {
  const result = render(
    <GerenciaFormGrid
      form={{ ...createEmptyGerenciaForm(), ...formPatch }}
      update={update}
      readOnly={false}
      categorias={[]}
      produtos={[]}
      maquinas={[]}
      papeis={[]}
      cores={[]}
      formatos={[]}
      formasEntrega={[]}
      responsaveisGrafica={[]}
      acabamentos={[]}
      techSpec={createEmptyTechSpec()}
      onTechSpecChange={vi.fn()}
    />,
  );
  return { ...result, update };
}

describe("GerenciaFormGrid", () => {
  it("alinha a ordem da página incluindo Elementos", () => {
    expect(GERENCIA_SECTIONS.map((s) => s.id)).toEqual([
      "solicitante",
      "ordem",
      "material",
      "elementos",
      "entrega",
      "tecnicos",
      "custos",
    ]);
  });

  it("omite Elementos da nav do modal e rotula a aba como Material", () => {
    expect(GERENCIA_MODAL_SECTIONS.map((s) => s.id)).toEqual([
      "solicitante",
      "ordem",
      "material",
      "entrega",
      "tecnicos",
      "custos",
    ]);
    expect(
      GERENCIA_MODAL_SECTIONS.find((s) => s.id === "material")?.label,
    ).toBe("Material");
    expect(
      GERENCIA_MODAL_SECTIONS.find((s) => s.id === "custos")?.label,
    ).toBe("Cota e Orçamento");
    expect(GERENCIA_SECTIONS.map((s) => s.id)).not.toContain("historico");
    expect(GERENCIA_MODAL_SECTIONS.map((s) => s.id)).not.toContain("historico");
  });

  it("põe Elementos abaixo da Ordem e Mídia abaixo do Material", () => {
    renderGrid();

    const headings = screen
      .getAllByRole("heading", { level: 3 })
      .map((el) => el.textContent);

    expect(headings).toEqual([
      "Informações do Solicitante",
      "Ordem de Produção",
      "Elementos Gráficos",
      "Material Entregue",
      "Mídia Digital",
      "Entrega",
      "Detalhes Técnicos",
      "Cota e Orçamento",
    ]);
  });

  it("não mostra o botão Orçamento sem permissão ctx_orcamento", () => {
    renderGrid();
    expect(
      screen.queryByRole("link", { name: "Orçamento" }),
    ).not.toBeInTheDocument();
  });

  it("usa checks compactos em Elementos na página", () => {
    renderGrid();

    expect(
      screen.queryByText("Selecione os elementos institucionais:"),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Brasão")).toBeInTheDocument();
    expect(screen.getByLabelText("Timbre")).toBeInTheDocument();
    expect(screen.getByLabelText("Arte Gab.")).toBeInTheDocument();
    expect(screen.getByLabelText("Assinatura")).toBeInTheDocument();
    expect(screen.getByLabelText("Amostra")).toBeInTheDocument();
    expect(screen.getByLabelText("Insumos Fornecidos")).toBeInTheDocument();
  });

  it("mostra Acabamentos à esquerda de Obs em Detalhes Técnicos", () => {
    renderGrid();
    expect(screen.getByLabelText("Acabamentos")).toBeInTheDocument();
    expect(screen.getByLabelText("Obs")).toBeInTheDocument();
    expect(screen.queryByLabelText("Acabamento")).not.toBeInTheDocument();
  });

  it("edita Acabamentos como texto livre sem abrir seletor", () => {
    const update = vi.fn();
    renderGrid({ txt_acabamento: "Dobra manual" }, update);

    const field = screen.getByLabelText("Acabamentos");
    expect(field.tagName).toBe("TEXTAREA");

    fireEvent.click(field);
    expect(screen.queryByRole("dialog", { name: "Incluir acabamentos" })).not.toBeInTheDocument();

    fireEvent.change(field, { target: { value: "Dobra manual\nRefile" } });
    expect(update).toHaveBeenCalledWith({
      txt_acabamento: "Dobra manual\nRefile",
    });
  });

  it("torna Data Entrega obrigatória quando a prioridade não é Normal", () => {
    renderGrid({ val_prioridade: "Solicitado p/" });
    const field = screen.getByLabelText(/Data Entrega/);
    expect(field).toHaveAttribute("required");
    expect(field).toHaveAttribute("aria-required", "true");
  });

  it("não exige Data Entrega quando a prioridade é Normal", () => {
    renderGrid();
    const field = screen.getByLabelText("Data Entrega");
    expect(field).not.toHaveAttribute("required");
  });

  it("mantém Formato, Altura e Largura na mesma linha de Produto e Qt. Modelos", () => {
    renderGrid();
    const produto = screen.getByLabelText("Produto");
    const modelos = screen.getAllByLabelText("Qt. Modelos")[0];
    const formato = screen.getByLabelText("Formato");
    const altura = screen.getByLabelText("Altura (mm)");
    const largura = screen.getByLabelText("Largura (mm)");
    expect(
      produto.compareDocumentPosition(modelos) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      modelos.compareDocumentPosition(formato) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      formato.compareDocumentPosition(altura) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      altura.compareDocumentPosition(largura) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(produto.closest(".grid")).toBe(formato.closest(".grid"));
  });
});

describe("Acabamentos do produto", () => {
  it("mostra a lombada com a medida e inclui acabamento do produto pelo +", () => {
    const onTechSpecChange = vi.fn();
    const livre = { label: "Dobra manual" };
    const lombada = { catalog_id: 3, label: "Lombada", obs: "8 mm", auto: true };
    render(
      <GerenciaFormGrid
        form={createEmptyGerenciaForm()}
        update={vi.fn()}
        readOnly={false}
        categorias={[]}
        produtos={[]}
        maquinas={[]}
        papeis={[]}
        cores={[]}
        formatos={[]}
        formasEntrega={[]}
        responsaveisGrafica={[]}
        acabamentos={[
          { id: 1, label: "Refile", variacoes: [] },
          { id: 3, label: "Lombada", variacoes: [] },
        ]}
        techSpec={{ ...createEmptyTechSpec(), acabamentosGerais: [livre, lombada] }}
        onTechSpecChange={onTechSpecChange}
      />,
    );

    const produto = screen.getByLabelText("Acabamentos do produto");
    expect(produto).toHaveTextContent("Lombada 8 mm");
    // Texto livre do banco fica só no campo de texto.
    expect(produto).not.toHaveTextContent("Dobra manual");

    fireEvent.click(screen.getByRole("button", { name: "Adicionar acabamento do produto" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Refile" }));
    expect(onTechSpecChange).toHaveBeenLastCalledWith(
      expect.objectContaining({
        acabamentosGerais: [livre, lombada, { catalog_id: 1, label: "Refile" }],
      }),
    );
  });
});
