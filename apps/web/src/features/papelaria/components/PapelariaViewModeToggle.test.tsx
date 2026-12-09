import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PapelariaViewModeToggle } from "./PapelariaViewModeToggle";

describe("PapelariaViewModeToggle", () => {
  it("mostra os três modos", () => {
    render(<PapelariaViewModeToggle value="previa" onChange={vi.fn()} />);
    expect(screen.getAllByRole("radio")).toHaveLength(3);
  });

  it("prova aprovada: sem a opção Prévia", () => {
    render(<PapelariaViewModeToggle value="prova" onChange={vi.fn()} ocultar={["previa"]} />);
    expect(screen.queryByTestId("papelaria-view-mode-previa")).not.toBeInTheDocument();
    expect(screen.getByTestId("papelaria-view-mode-prova")).toHaveAttribute("aria-checked", "true");
    expect(screen.getAllByRole("radio")).toHaveLength(2);
  });
});
