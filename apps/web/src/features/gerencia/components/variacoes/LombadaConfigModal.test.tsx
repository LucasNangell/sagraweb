import { fireEvent, render, screen } from "@testing-library/react";
import { useEffect } from "react";
import { describe, expect, it, vi } from "vitest";

let sugestao: string | null = "9 mm";

vi.mock("@/features/lombada/components/LombadaCalculatorForm", () => ({
  LombadaCalculatorPanel: ({
    onSuggestionChange,
  }: {
    onSuggestionChange?: (obs: string | null) => void;
  }) => {
    useEffect(() => onSuggestionChange?.(sugestao), [onSuggestionChange]);
    return <div>calculadora</div>;
  },
}));

import { LombadaConfigModal } from "./LombadaConfigModal";

function renderModal(initialObs?: string) {
  const onConfirm = vi.fn();
  render(
    <LombadaConfigModal titulo="Lombada" initialObs={initialObs} onCancel={vi.fn()} onConfirm={onConfirm} />,
  );
  return onConfirm;
}

describe("LombadaConfigModal", () => {
  it("preenche o valor com a sugestão da calculadora", () => {
    sugestao = "9 mm";
    const onConfirm = renderModal();
    expect(screen.getByLabelText("Valor da lombada")).toHaveValue("9 mm");
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    expect(onConfirm).toHaveBeenCalledWith("9 mm");
  });

  it("troca o xx mm pela sugestão, mas não um valor informado", () => {
    sugestao = "9 mm";
    renderModal("xx mm");
    expect(screen.getByLabelText("Valor da lombada")).toHaveValue("9 mm");
  });

  it("mantém o valor já informado pelo usuário", () => {
    sugestao = "9 mm";
    renderModal("33 mm");
    expect(screen.getByLabelText("Valor da lombada")).toHaveValue("33 mm");
  });
});
