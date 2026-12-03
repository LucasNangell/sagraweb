import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { OrcamentoCamposPanel } from "./OrcamentoCamposPanel";
import { stubOrcamentoResponse } from "@/features/orcamento/orcamentoTestFixtures";

describe("OrcamentoCamposPanel compact", () => {
  it("mostra comparativo Digital × Offset e não mostra a prévia do ofício", () => {
    const data = stubOrcamentoResponse();
    render(
      <OrcamentoCamposPanel
        variant="compact"
        entrada={data.entrada}
        computed={data}
        onEntradaChange={vi.fn()}
      />,
    );

    expect(screen.getByText("Comparativo Digital × Offset")).toBeInTheDocument();
    expect(screen.getByText("Dados do serviço")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Digital/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Offset/ })).toBeInTheDocument();
    expect(screen.queryByText(/CÂMARA DOS DEPUTADOS/)).not.toBeInTheDocument();
    expect(screen.queryByText(/\(prévia\)/)).not.toBeInTheDocument();
    expect(screen.queryByText("ORÇAMENTO")).not.toBeInTheDocument();
  });

  it("mostra Material com insumos detalhados, não Papel como linha-pai", () => {
    const data = stubOrcamentoResponse();
    render(
      <OrcamentoCamposPanel
        variant="compact"
        entrada={data.entrada}
        computed={data}
        onEntradaChange={vi.fn()}
      />,
    );

    const detalhe = screen.getByText(/Detalhamento/).closest("div");
    expect(detalhe).toBeTruthy();
    expect(within(detalhe as HTMLElement).getByText("Material")).toBeInTheDocument();
    expect(within(detalhe as HTMLElement).getByText("Papel")).toBeInTheDocument();
    expect(within(detalhe as HTMLElement).queryByText(/Papel —/)).not.toBeInTheDocument();
    expect(within(detalhe as HTMLElement).queryByText("Cliques (Digital)")).not.toBeInTheDocument();
  });

  it("mostra um badge junto ao papel sem seleção e mantém outros alertas", () => {
    const data = stubOrcamentoResponse();
    data.resultado.alertas = ["Papel não selecionado", "Dimensões do formato não informadas."];
    const onEntradaChange = vi.fn();
    const { rerender } = render(
      <OrcamentoCamposPanel
        variant="compact"
        entrada={data.entrada}
        computed={data}
        onEntradaChange={onEntradaChange}
      />,
    );

    const badge = screen.getByText("Papel não selecionado");
    const select = screen.getByRole("combobox", { name: /Papel/ });
    expect(badge.closest("label")).toContainElement(select);
    expect(badge.closest("button, .sagra-btn")).toBeNull();
    expect(screen.getByText("Dimensões do formato não informadas.")).toBeInTheDocument();

    fireEvent.change(select, { target: { value: "p26" } });
    expect(onEntradaChange).toHaveBeenCalledWith({
      ...data.entrada,
      componentes: [{ ...data.entrada.componentes[0], papel_codigo: "p26" }],
    });
    const entradaSelecionada = onEntradaChange.mock.calls[0]![0];
    rerender(
      <OrcamentoCamposPanel
        variant="compact"
        entrada={entradaSelecionada}
        computed={data}
        onEntradaChange={onEntradaChange}
      />,
    );
    expect(screen.queryByText("Papel não selecionado")).not.toBeInTheDocument();
    expect(screen.getByText("Dimensões do formato não informadas.")).toBeInTheDocument();
  });

  it("identifica individualmente componentes sem papel disponível", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes = [
      { ...data.entrada.componentes[0]!, nome: "Capa", papel_codigo: "p26" },
      { ...data.entrada.componentes[0]!, nome: "Miolo", papel_codigo: "inválido" },
    ];
    data.resultado.alertas = ["Papel não selecionado"];
    render(
      <OrcamentoCamposPanel
        variant="compact"
        entrada={data.entrada}
        computed={data}
        onEntradaChange={vi.fn()}
      />,
    );
    const badge = screen.getByText("Papel não selecionado");
    expect(badge.closest("label")?.parentElement?.parentElement).toHaveTextContent("Miolo");
    expect(screen.getAllByText("Papel não selecionado")).toHaveLength(1);
  });

  it("exibe Laminação F/V somente enquanto Laminação estiver marcada", () => {
    const data = stubOrcamentoResponse();
    function Panel() {
      const [entrada, setEntrada] = useState(data.entrada);
      return (
        <OrcamentoCamposPanel
          variant="compact"
          entrada={entrada}
          computed={data}
          onEntradaChange={setEntrada}
        />
      );
    }

    render(<Panel />);
    const laminacao = screen.getByRole("checkbox", { name: "Laminação" });
    expect(screen.queryByRole("checkbox", { name: "Laminação F/V" })).not.toBeInTheDocument();
    fireEvent.click(laminacao);
    const frenteVerso = screen.getByRole("checkbox", { name: "Laminação F/V" });
    expect(frenteVerso).not.toBeChecked();
    fireEvent.click(frenteVerso);
    fireEvent.click(laminacao);
    expect(screen.queryByRole("checkbox", { name: "Laminação F/V" })).not.toBeInTheDocument();
    fireEvent.click(laminacao);
    expect(screen.getByRole("checkbox", { name: "Laminação F/V" })).toBeChecked();
  });

  it("mostra acabamentos adicionais e remove o acabamento identificado ao desmarcá-lo", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.grampo = true;
    data.entrada.componentes[0]!.acabamentos = [
      { catalog_id: 22, label: "Grampo" },
      { catalog_id: 33, label: "Vinco", variacao_label: "Vinco duplo" },
    ];
    const onEntradaChange = vi.fn();
    render(<OrcamentoCamposPanel variant="compact" entrada={data.entrada} computed={data} onEntradaChange={onEntradaChange} />);
    expect(screen.getByText("Outros acabamentos: Vinco duplo")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "Grampo" }));
    expect(onEntradaChange.mock.calls[0]![0].componentes[0]).toMatchObject({
      grampo: false,
      acabamentos: [{ catalog_id: 33, label: "Vinco", variacao_label: "Vinco duplo" }],
    });
  });
});
