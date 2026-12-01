import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createComponente, createGenericoComponente, type TechSpec } from "../techSpec";
import { TrabalhoComponentes } from "./TrabalhoComponentes";

function renderSpec(spec: TechSpec, totalPaginas: string) {
  return render(
    <TrabalhoComponentes
      spec={spec}
      totalPaginas={totalPaginas}
      onChange={vi.fn()}
      readOnly
      maquinas={[]}
      papeis={[]}
      cores={[]}
      acabamentos={[]}
    />,
  );
}

describe("badge Múltiplo de 4", () => {
  it("fica ao lado do cabeçalho ARQUIVO com check verde", () => {
    renderSpec({ version: 1, componentes: [createGenericoComponente({ paginas: 8 })] }, "8");
    const badge = screen.getByText("Múltiplo de 4");
    expect(badge.closest("[data-multiplo]")?.getAttribute("data-multiplo")).toBe("1");
    expect(badge.parentElement?.textContent).toContain("Arquivo");
    expect(badge.className).toMatch(/emerald/);
  });

  it("avisa em amarelo quando não é múltiplo, só no card do miolo", () => {
    renderSpec(
      {
        version: 1,
        componentes: [
          createComponente("CAPA"),
          createComponente("MIOLO", { paginasInicial: 30 }),
        ],
      },
      "34",
    );
    const badges = screen.getAllByText("Não é múltiplo de 4");
    expect(badges).toHaveLength(1);
    expect(badges[0]!.className).toMatch(/amber/);
    expect(badges[0]!.parentElement?.textContent).toMatch(/miolo/i);
  });
});
