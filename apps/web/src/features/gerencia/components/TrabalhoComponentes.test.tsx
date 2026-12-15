import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { TrabalhoComponentes } from "./TrabalhoComponentes";

vi.mock("@/api/auxLookups", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/api/auxLookups")>()),
  fetchPapeisLombada: vi.fn(async () => [
    { codPapel: 1, papel: "CF 250g", espessura: 250 },
    { codPapel: 2, papel: "Offset 90", espessura: 110 },
  ]),
}));

function withQuery(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{ui}</QueryClientProvider>;
}

vi.mock("@/features/lombada/components/LombadaCalculatorForm", () => ({
  LombadaCalculatorPanel: ({ onUseInObs }: { onUseInObs?: (obs: string) => void }) => (
    <button type="button" onClick={() => onUseInObs?.("9 mm")}>
      Usar sugerida
    </button>
  ),
}));
import { formatAcabamentoLabel, type TechSpec } from "../techSpec";

const spec: TechSpec = {
  version: 1,
  componentes: [
    {
      nome: "Capa",
      tipo: "CAPA",
      lotes: [
        {
          id: "l1",
          paginas: 4,
          maquina_link: "Offset",
          papel_link: "CF 250g",
          cores_link: "4x4",
          papel_desc: "",
          cores_desc: "",
          frente_verso: true,
          acabamentos: [{ label: "Laminação" }],
        },
        {
          id: "l2",
          paginas: 4,
          maquina_link: "Digital",
          papel_link: "Offset 90",
          cores_link: "P/B",
          papel_desc: "",
          cores_desc: "",
          frente_verso: false,
          acabamentos: [{ label: "Grampo" }],
        },
      ],
    },
    {
      nome: "Miolo",
      tipo: "MIOLO",
      lotes: [
        {
          id: "m1",
          paginas: 40,
          maquina_link: "Digital",
          papel_link: "Offset 90",
          cores_link: "P/B",
          papel_desc: "",
          cores_desc: "",
          frente_verso: true,
          acabamentos: [],
        },
      ],
    },
  ],
};

function renderComp(
  props: Partial<Parameters<typeof TrabalhoComponentes>[0]> = {},
) {
  const onChange = props.onChange ?? vi.fn();
  render(
    withQuery(<TrabalhoComponentes
      spec={spec}
      onChange={onChange}
      readOnly={false}
      maquinas={["Offset", "Digital"]}
      papeis={["CF 250g", "Offset 90"]}
      cores={["4x4", "P/B"]}
      acabamentos={[]}
      {...props}
    />),
  );
  return onChange as ReturnType<typeof vi.fn>;
}

function lastSpec(onChange: ReturnType<typeof vi.fn>): TechSpec {
  return onChange.mock.calls.at(-1)![0] as TechSpec;
}

describe("TrabalhoComponentes — lista de componentes", () => {
  it("mostra todos os componentes numa tabela, separados por divisores", () => {
    renderComp();
    const table = screen.getByRole("table", { name: "Componentes do trabalho" });
    const headers = within(table)
      .getAllByRole("columnheader")
      .map((h) => h.textContent);
    expect(headers.slice(0, 9)).toEqual([
      "Qt. Pg.",
      "Páginas",
      "Formato",
      "Papel",
      "Impressão",
      "Cores",
      "F/V",
      "Máquina",
      "Acabamentos",
    ]);
    expect(headers).not.toContain("Descrição");
    const grupos = within(table).getAllByRole("rowgroup");
    expect(within(grupos[1]!).getByText("Capa")).toBeInTheDocument();
    expect(within(grupos[1]!).getByText("8 pg")).toBeInTheDocument();
    expect(within(grupos[2]!).getByText("Miolo")).toBeInTheDocument();
    expect(screen.getByLabelText("Papel Capa 2")).toHaveTextContent("Offset 90");
    expect(screen.getByLabelText("Papel Miolo 1")).toHaveTextContent("Offset 90");
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
  });

  it("renomeia o componente com duplo clique no divisor", () => {
    const onChange = renderComp();
    fireEvent.doubleClick(screen.getByText("Miolo"));
    const input = screen.getByLabelText("Nome do componente");
    fireEvent.change(input, { target: { value: "Miolo: colorido" } });
    fireEvent.keyDown(input, { key: "Enter" });
    const next = lastSpec(onChange);
    expect(next.componentes[1]!.nome).toBe("Miolo colorido");
    expect(next.componentes[1]!.tipo).toBe("MIOLO");
  });

  it("recusa nome repetido", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByRole("button", { name: "Renomear Miolo" }));
    const input = screen.getByLabelText("Nome do componente");
    fireEvent.change(input, { target: { value: "capa" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(onChange).not.toHaveBeenCalled();
  });

  it("adiciona componentes pelo + no fim da lista", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByRole("button", { name: "Adicionar componente" }));
    const menu = screen.getByRole("menu", { name: "Adicionar componente" });
    expect(within(menu).queryByText("Capa")).not.toBeInTheDocument();
    expect(within(menu).queryByText("Arquivo")).not.toBeInTheDocument();
    fireEvent.click(within(menu).getByText("Encarte"));
    const next = lastSpec(onChange);
    expect(next.componentes.map((c) => c.nome)).toEqual(["Capa", "Miolo", "Encarte"]);
    expect(next.componentes[2]!.lotes[0]!.maquina_link).toBe("Offset");
  });

  it("somente leitura: sem renomear, sem + e sem remover", () => {
    renderComp({ readOnly: true });
    expect(screen.queryByRole("button", { name: "Adicionar componente" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Remover|Renomear/ })).not.toBeInTheDocument();
    fireEvent.doubleClick(screen.getByText("Capa"));
    expect(screen.queryByLabelText("Nome do componente")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Páginas Capa 1")).toHaveTextContent("Todas");
  });
});

describe("TrabalhoComponentes — tabela de variações", () => {
  it("cada célula abre a lista e grava a escolha", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByLabelText("Papel Capa 2"));
    const list = screen.getByRole("listbox", { name: "Papel Capa 2" });
    fireEvent.click(within(list).getByText("CF 250g"));
    expect(lastSpec(onChange).componentes[0]!.lotes[1]!.papel_link).toBe("CF 250g");
  });

  it("papel fora do catálogo vai para papel_desc", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByLabelText("Papel Capa 1"));
    const busca = screen.getByLabelText("Buscar Papel Capa 1");
    fireEvent.change(busca, { target: { value: "Kraft 300g" } });
    fireEvent.keyDown(busca, { key: "Enter" });
    const lote = lastSpec(onChange).componentes[0]!.lotes[0];
    expect(lote.papel_link).toBe("");
    expect(lote.papel_desc).toBe("Kraft 300g");
  });

  it("impressão 4/0 desmarca frente e verso", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByLabelText("Impressão Capa 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("4/0"));
    const lote = lastSpec(onChange).componentes[0]!.lotes[0];
    expect(lote.impressao).toBe("4/0");
    expect(lote.frente_verso).toBe(false);
  });

  it("formato mostra o da OS e só grava override quando diferente", () => {
    const formatos = [
      { formato: "A4", altura_mm: 297, largura_mm: 210 },
      { formato: "A5", altura_mm: 148, largura_mm: 210 },
    ];
    const onChange = renderComp({ formatos, formatoOs: "A4" });
    expect(screen.getByLabelText("Formato Capa 1")).toHaveTextContent("A4");
    fireEvent.click(screen.getByLabelText("Formato Capa 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("A5"));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]!.formato).toBe("A5");
  });

  it("escolher o formato da OS remove o override", () => {
    const onChange = vi.fn();
    const withFmt: TechSpec = {
      ...spec,
      componentes: spec.componentes.map((c, i) =>
        i === 0 ? { ...c, lotes: c.lotes.map((l) => ({ ...l, formato: "A5" })) } : c,
      ),
    };
    renderComp({
      spec: withFmt,
      onChange,
      formatoOs: "A4",
      formatos: [
        { formato: "A4", altura_mm: 297, largura_mm: 210 },
        { formato: "A5", altura_mm: 148, largura_mm: 210 },
      ],
    });
    expect(screen.getByLabelText("Formato Capa 1")).toHaveTextContent("A5");
    fireEvent.click(screen.getByLabelText("Formato Capa 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("A4"));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]!.formato).toBeUndefined();
  });

  it("o + no fim da linha insere variação abaixo herdando papel e máquina", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByRole("button", { name: "Adicionar variação após Capa 1" }));
    const lotes = lastSpec(onChange).componentes[0]!.lotes;
    expect(lotes).toHaveLength(3);
    expect(lotes[1]).toMatchObject({ paginas: 0, papel_link: "CF 250g", maquina_link: "Offset", acabamentos: [] });
    expect(lotes[2]!.id).toBe("l2");
  });

  it("Impressão define Cores e F/V quando determinável", () => {
    const onChange = renderComp({ cores: ["4x4", "P/B", "Policromia", "Preto"] });
    fireEvent.click(screen.getByLabelText("Impressão Capa 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("1/0"));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]).toMatchObject({
      impressao: "1/0",
      frente_verso: false,
      cores_link: "Preto",
      cores_desc: "",
    });
  });

  it("F/V Não passa a impressão para N/0 e mostra Sim/Não", () => {
    const onChange = renderComp({ cores: ["4x4", "Policromia", "Preto"] });
    expect(screen.getByLabelText("F/V Capa 1")).toHaveTextContent("Sim");
    expect(screen.getByLabelText("F/V Capa 2")).toHaveTextContent("Não");
    fireEvent.click(screen.getByLabelText("F/V Capa 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("Não"));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]).toMatchObject({
      impressao: "4/0",
      frente_verso: false,
      cores_link: "Policromia",
    });
  });

  it("Cores Preto troca a impressão para 1/x mantendo o verso", () => {
    const onChange = renderComp({ cores: ["Policromia", "Preto"] });
    fireEvent.click(screen.getByLabelText("Cores Miolo 1"));
    fireEvent.click(within(screen.getByRole("listbox")).getByText("Policromia"));
    expect(lastSpec(onChange).componentes[1]!.lotes[0]).toMatchObject({
      cores_link: "Policromia",
      impressao: "4/4",
      frente_verso: true,
    });
  });

  it("Páginas vem como Todas e aceita páginas específicas (Qt. Pg. = contagem)", () => {
    const onChange = renderComp();
    const cell = screen.getByLabelText("Páginas Miolo 1");
    expect(cell).toHaveTextContent("Todas");
    fireEvent.click(cell);
    const input = screen.getByLabelText("Páginas específicas");
    fireEvent.change(input, { target: { value: "9-12, 1 a 4" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(lastSpec(onChange).componentes[1]!.lotes[0]).toMatchObject({
      faixa_paginas: "1-4, 9-12",
      paginas: 8,
    });
  });

  it("Páginas recusa intervalo inválido", () => {
    const onChange = renderComp();
    fireEvent.click(screen.getByLabelText("Páginas Miolo 1"));
    const input = screen.getByLabelText("Páginas específicas");
    fireEvent.change(input, { target: { value: "8-3" } });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByRole("alert")).toHaveTextContent("Intervalo invertido");
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe("TrabalhoComponentes — acabamentos", () => {
  const catalog = [
    { id: 1, label: "Verniz", variacoes: [] },
    {
      id: 2,
      label: "Laminação",
      variacoes: [
        { id: 21, label: "Fosca" },
        { id: 22, label: "Brilho" },
      ],
    },
    { id: 3, label: "Lombada", variacoes: [] },
  ];

  it("inclui acabamento simples e mostra o + para o próximo", () => {
    const onChange = renderComp({ acabamentos: catalog });
    fireEvent.click(screen.getAllByRole("button", { name: "Adicionar acabamento" })[0]!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Verniz" }));
    const acab = lastSpec(onChange).componentes[0]!.lotes[0]!.acabamentos;
    expect(acab.at(-1)).toEqual({ catalog_id: 1, label: "Verniz" });
  });

  it("acabamento com variações abre submenu à direita", () => {
    const onChange = renderComp({ acabamentos: catalog });
    fireEvent.click(screen.getAllByRole("button", { name: "Adicionar acabamento" })[0]!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Laminação" }));
    const sub = screen.getByRole("menu", { name: "Variações de Laminação" });
    fireEvent.click(within(sub).getByRole("menuitem", { name: "Fosca" }));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]!.acabamentos.at(-1)).toEqual({
      catalog_id: 2,
      label: "Laminação",
      variacao_id: 21,
      variacao_label: "Fosca",
    });
  });

  it("lombada abre o modal de configuração e grava o valor digitado", () => {
    const onChange = renderComp({ acabamentos: catalog });
    fireEvent.click(screen.getAllByRole("button", { name: "Adicionar acabamento" })[0]!);
    fireEvent.click(screen.getByRole("menuitem", { name: "Lombada" }));
    const dialog = screen.getByRole("dialog", { name: "Configurar lombada" });
    fireEvent.change(within(dialog).getByLabelText("Valor da lombada"), {
      target: { value: "12 mm" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirmar" }));
    expect(lastSpec(onChange).componentes[0]!.lotes[0]!.acabamentos.at(-1)).toEqual({
      catalog_id: 3,
      label: "Lombada",
      obs: "12 mm",
    });
  });

  it("lombada usa o valor sugerido pela calculadora", () => {
    const onChange = renderComp({ acabamentos: catalog });
    fireEvent.click(screen.getByRole("button", { name: "Selecionar Acabamentos Miolo 1" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Lombada" }));
    const dialog = screen.getByRole("dialog", { name: "Configurar lombada" });
    fireEvent.click(within(dialog).getByText("Usar sugerida"));
    expect(within(dialog).getByLabelText("Valor da lombada")).toHaveValue("9 mm");
    fireEvent.click(within(dialog).getByRole("button", { name: "Confirmar" }));
    expect(lastSpec(onChange).componentes[1]!.lotes[0]!.acabamentos).toEqual([
      { catalog_id: 3, label: "Lombada", obs: "9 mm" },
    ]);
  });

  it("ao incluir, pede a descrição que entra junto com o nome", () => {
    const orelhas = [{ id: 9, label: "Orelhas", variacoes: [] }];
    let atual: TechSpec = spec;
    function Host() {
      const [s, setS] = useState(spec);
      atual = s;
      return (
        <TrabalhoComponentes
          spec={s}
          onChange={setS}
          readOnly={false}
          maquinas={[]}
          papeis={[]}
          cores={[]}
          acabamentos={orelhas}
        />
      );
    }
    render(withQuery(<Host />));
    fireEvent.click(screen.getByRole("button", { name: "Selecionar Acabamentos Miolo 1" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Orelhas" }));
    const input = screen.getByLabelText("Descrição do acabamento");
    fireEvent.change(input, { target: { value: "30mm" } });
    expect(screen.getByTestId("acabamento-desc-preview")).toHaveTextContent("Orelhas 30mm");
    fireEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    const item = atual.componentes[1]!.lotes[0]!.acabamentos[0];
    expect(item).toEqual({ catalog_id: 9, label: "Orelhas", obs: "30mm" });
    expect(formatAcabamentoLabel(item)).toBe("Orelhas 30mm");
    expect(screen.getByRole("button", { name: "Remover Orelhas 30mm" })).toBeInTheDocument();

    // Cancelar descarta a edição e mantém a descrição anterior.
    fireEvent.click(screen.getByRole("button", { name: "Orelhas 30mm" }));
    const dialog = screen.getByRole("dialog", { name: "Editar descrição do acabamento" });
    const botoes = within(dialog).getAllByRole("button").map((b) => b.textContent);
    expect(botoes).toEqual(["Cancelar", "Confirmar"]);
    fireEvent.change(within(dialog).getByLabelText("Descrição do acabamento"), {
      target: { value: "40mm" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(atual.componentes[1]!.lotes[0]!.acabamentos[0]!.obs).toBe("30mm");
  });

  it("miolo acima de 80 páginas inclui Lombada calculada nos acabamentos do produto", async () => {
    const grande: TechSpec = {
      ...spec,
      componentes: spec.componentes.map((c, i) =>
        i === 1 ? { ...c, lotes: [{ ...c.lotes[0], paginas: 100 }] } : c,
      ),
    };
    const onChange = renderComp({ spec: grande, acabamentos: catalog });
    await waitFor(() => expect(onChange).toHaveBeenCalled());
    const gerais = lastSpec(onChange).acabamentosGerais ?? [];
    // (100/2)*0,110 + 250/500 + 0,5 + 1 = 7,5 → 8 mm
    expect(gerais.at(-1)).toEqual({ catalog_id: 3, label: "Lombada", obs: "8 mm", auto: true });
  });

  it("remove acabamento pelo x do chip", () => {
    const onChange = renderComp({ acabamentos: catalog });
    fireEvent.click(screen.getAllByRole("button", { name: "Remover Grampo" })[0]!);
    expect(lastSpec(onChange).componentes[0]!.lotes[1]!.acabamentos).toEqual([]);
  });
});
