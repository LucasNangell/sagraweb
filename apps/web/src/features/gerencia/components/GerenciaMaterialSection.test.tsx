import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { createEmptyGerenciaForm } from "../defaults";
import { GerenciaMaterialSection, GerenciaMidiaSection } from "./GerenciaFormSections";

vi.mock("@/features/os/components/OsOriginalFilesPanel", () => ({
  OsOriginalFilesPanel: () => <div>Pastas Original</div>,
}));

describe("GerenciaMaterialSection modal", () => {
  it("une Elementos, Material e Insumos no layout do modal", () => {
    render(
      <GerenciaMaterialSection
        form={{
          ...createEmptyGerenciaForm(),
          op_ano: "2026",
          op_os: "3100",
        }}
        update={vi.fn()}
        readOnly
        layout="modal"
      />,
    );

    expect(screen.getByText("Elementos gráficos")).toBeInTheDocument();
    expect(screen.getByText("Material entregue")).toBeInTheDocument();
    expect(screen.getByLabelText("Insumos Fornecidos")).toBeInTheDocument();
    expect(screen.getByLabelText("Brasão")).toBeInTheDocument();
    expect(screen.getByLabelText("Amostra")).toBeInTheDocument();
    expect(screen.getByLabelText("Fotolito")).toBeInTheDocument();
    expect(screen.getByLabelText("Mod. Dobra")).toBeInTheDocument();
    expect(screen.getByLabelText("Prova Imp.")).toBeInTheDocument();
    expect(
      screen.queryByText("Selecione os elementos institucionais:"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("Pastas Original")).toBeInTheDocument();

    const topGrid = screen.getByText("Elementos gráficos").parentElement?.parentElement;
    // Elementos | Material | Mídia | Insumos (estreito)
    expect(topGrid?.className).toMatch(/lg:grid-cols-\[8\.5rem_8\.5rem_/);
  });

  it("Elementos e Material ficam em uma coluna de 4 linhas compactas", () => {
    render(
      <GerenciaMaterialSection
        form={createEmptyGerenciaForm()}
        update={vi.fn()}
        readOnly={false}
        layout="modal"
      />,
    );
    for (const titulo of ["Elementos gráficos", "Material entregue"]) {
      const lista = screen.getByText(titulo).nextElementSibling as HTMLElement;
      expect(lista.className).toMatch(/flex-col/);
      expect(lista.querySelectorAll("input[type=checkbox]")).toHaveLength(4);
      for (const label of Array.from(lista.querySelectorAll("label"))) {
        expect(label.className).toMatch(/py-1/);
        expect(label.className).toMatch(/text-xs/);
      }
    }
  });

  it("mostra a mídia à esquerda dos insumos, sem CD e Dvd", () => {
    render(
      <GerenciaMaterialSection
        form={{ ...createEmptyGerenciaForm(), midia_tipos: ["eDoc"], midia_obs: "Pdf" }}
        update={vi.fn()}
        readOnly={false}
        layout="modal"
      />,
    );
    const midia = screen.getByText("Mídia digital").parentElement as HTMLElement;
    const insumos = screen.getByLabelText("Insumos Fornecidos");
    expect(
      midia.compareDocumentPosition(insumos) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(screen.getByLabelText("eDoc")).toBeChecked();
    expect(screen.getByLabelText("E-mail")).not.toBeChecked();
    expect(screen.queryByLabelText("CD")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Dvd")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Obs. da mídia")).toHaveValue("Pdf");
  });
});

describe("GerenciaMidiaSection", () => {
  it("exibe tipo legado já gravado (ex.: CD) para não perder o dado", () => {
    render(
      <GerenciaMidiaSection
        form={{ ...createEmptyGerenciaForm(), midia_tipos: ["CD"] }}
        update={vi.fn()}
        readOnly={false}
        midiaTiposDisponiveis={[
          "Arquivo Sefoc",
          "Criação Sefoc",
          "eDoc",
          "E-mail",
          "Pasta Publica",
          "Pen Drive",
          "CD",
        ]}
      />,
    );
    expect(screen.getByLabelText("CD (antigo)")).toBeChecked();
  });

  it("marcar um tipo atualiza midia_tipos na ordem de exibição", () => {
    const update = vi.fn();
    render(
      <GerenciaMidiaSection
        form={{ ...createEmptyGerenciaForm(), midia_tipos: ["Pen Drive"] }}
        update={update}
        readOnly={false}
      />,
    );
    fireEvent.click(screen.getByLabelText("E-mail"));
    const patch = update.mock.calls[0]![0] as (prev: unknown) => unknown;
    expect(patch({ midia_tipos: ["Pen Drive"] })).toEqual({
      midia_tipos: ["E-mail", "Pen Drive"],
    });
  });

  it("bloqueia a edição quando as mídias não puderam ser lidas", () => {
    render(
      <GerenciaMidiaSection
        form={createEmptyGerenciaForm()}
        update={vi.fn()}
        readOnly={false}
        midiaCarregada={false}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("não serão alteradas");
    expect(screen.getByLabelText("eDoc")).toBeDisabled();
  });
});
