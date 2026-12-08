import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import {
  createComponente,
  createGenericoComponente,
  type TechSpec,
  type TechSpecAcabamento,
} from "../techSpec";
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

function comAcabamento(spec: TechSpec, item: TechSpecAcabamento): TechSpec {
  const [first, ...rest] = spec.componentes;
  return {
    ...spec,
    componentes: [
      { ...first, lotes: [{ ...first.lotes[0], acabamentos: [item] }, ...first.lotes.slice(1)] },
      ...rest,
    ],
  };
}

const GRAMPO_CANOA: TechSpecAcabamento = {
  catalog_id: 4,
  label: "Grampo",
  variacao_id: 41,
  variacao_label: "Canoa",
};

describe("badge Múltiplo de 4", () => {
  it("fica à direita do cabeçalho ARQUIVO com check verde", () => {
    renderSpec(
      comAcabamento({ version: 1, componentes: [createGenericoComponente({ paginas: 8 })] }, GRAMPO_CANOA),
      "8",
    );
    const badge = screen.getByText("Qtd. de páginas múltipla de 4");
    expect(badge.closest("[data-multiplo]")?.getAttribute("data-multiplo")).toBe("1");
    expect(badge.parentElement?.parentElement?.textContent).toContain("Arquivo");
    expect(badge.className).toMatch(/emerald/);
  });

  it("avisa em amarelo quando não é múltiplo, só no card do miolo", () => {
    renderSpec(
      comAcabamento(
        {
          version: 1,
          componentes: [
            createComponente("CAPA"),
            createComponente("MIOLO", { paginasInicial: 30 }),
          ],
        },
        { catalog_id: 3, label: "Lombada", obs: "12 mm" },
      ),
      "34",
    );
    const badges = screen.getAllByText("Qtd. de páginas não é múltipla de 4");
    expect(badges).toHaveLength(1);
    expect(badges[0]!.className).toMatch(/amber/);
    expect(badges[0]!.parentElement?.parentElement?.textContent).toMatch(/miolo/i);
  });

  it("não aparece sem lombada nem grampo canoa", () => {
    renderSpec(
      comAcabamento(
        { version: 1, componentes: [createGenericoComponente({ paginas: 10 })] },
        { catalog_id: 9, label: "Grampo", variacao_id: 91, variacao_label: "Lateral" },
      ),
      "10",
    );
    expect(screen.queryByText(/Qtd. de páginas/)).not.toBeInTheDocument();
  });

  it("aparece com lombada vinda do texto do Access", () => {
    renderSpec(
      {
        version: 1,
        acabamentosGerais: [{ label: "- Lombada de 33mm\r\n- Refile" }],
        componentes: [createGenericoComponente({ paginas: 10 })],
      },
      "10",
    );
    expect(screen.getByText("Qtd. de páginas não é múltipla de 4")).toBeInTheDocument();
  });
});
