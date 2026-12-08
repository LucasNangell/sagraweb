import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  AcabamentoVinculoStatus,
  MateriaPrimaInsumo,
  PapelStatus,
} from "@/features/configuracoes/materiaPrimaTypes";

const api = vi.hoisted(() => ({
  fetchMateriaPrimaMeta: vi.fn(),
  fetchMateriaPrimaInsumos: vi.fn(),
  createMateriaPrimaInsumo: vi.fn(),
  updateMateriaPrimaInsumo: vi.fn(),
  setMateriaPrimaInsumoAtivo: vi.fn(),
  fetchPapeisStatus: vi.fn(),
  fetchPapeisEmUso: vi.fn(),
  salvarVinculoPapel: vi.fn(),
  salvarVinculosPapelLote: vi.fn(),
  excluirVinculoPapel: vi.fn(),
  fetchAcabamentosStatus: vi.fn(),
  criarVinculoAcabamento: vi.fn(),
  atualizarVinculoAcabamento: vi.fn(),
  setVinculoAcabamentoAtivo: vi.fn(),
  excluirVinculoAcabamento: vi.fn(),
}));
vi.mock("@/api/materiaPrima", () => api);

import { AcabamentoVinculosPanel } from "./AcabamentoVinculosPanel";
import { InsumosPanel } from "./InsumosPanel";
import { PapelVinculosPanel } from "./PapelVinculosPanel";

const P21: MateriaPrimaInsumo = {
  id: 21,
  codigo: "p21",
  categoria: "papel",
  especificacao: "Papel Couchê fosco 115gr",
  unidade: "Rm",
  qtd_embalagem: 500,
  preco_bruto: 297,
  preco_unitario: 0.9,
  preco_cadastro: 0.594,
  preco_bruto_digital: 625,
  preco_unitario_digital: 1.25,
  rendimento_a4: 8,
  formato_folha: "66x96",
  aliases: ["cf 115"],
  ativo: true,
  custo_estoque: 0.9,
};
const P1: MateriaPrimaInsumo = { ...P21, id: 1, codigo: "p1", especificacao: "Papel Offset 75g", aliases: [] };
const B1: MateriaPrimaInsumo = {
  ...P21,
  id: 31,
  codigo: "b1",
  categoria: "bopp",
  especificacao: "Bobina BOPP fosco",
  qtd_embalagem: 1500,
  preco_bruto: 1700,
  preco_cadastro: 1700,
  preco_unitario_digital: 1700,
  aliases: [],
};
const INATIVO: MateriaPrimaInsumo = { ...P1, id: 99, codigo: "p99", especificacao: "Papel antigo", ativo: false };

function papel(over: Partial<PapelStatus>): PapelStatus {
  return {
    papel_rotulo: "X",
    papel_chave: "x",
    cod_papel: null,
    no_cadastro: true,
    status: "sem_vinculo",
    vinculo: null,
    sugestao: null,
    ...over,
  };
}

const PAPEIS: PapelStatus[] = [
  papel({
    papel_rotulo: "Couchê Fosco 115g",
    papel_chave: "couche fosco 115g",
    cod_papel: 7,
    status: "vinculado",
    vinculo: {
      id: 5,
      papel_chave: "couche fosco 115g",
      papel_rotulo: "Couchê Fosco 115g",
      cod_papel: 7,
      insumo_id: 21,
      insumo_codigo: "p21",
      insumo_especificacao: "Papel Couchê fosco 115gr",
      insumo_ativo: true,
      origem: "manual",
    },
  }),
  papel({
    papel_rotulo: "CF 115",
    papel_chave: "cf 115",
    cod_papel: 8,
    status: "sugerido",
    sugestao: { insumo_id: 21, insumo_codigo: "p21", insumo_especificacao: "Papel Couchê fosco 115gr" },
  }),
  papel({ papel_rotulo: "Papel Vegetal", papel_chave: "papel vegetal" }),
];

const ACABAMENTOS: AcabamentoVinculoStatus[] = [
  {
    id: 5,
    label: "Laminação",
    variacoes: [
      { id: 50, label: "Fosca" },
      { id: 51, label: "Brilho" },
    ],
    vinculos: [
      {
        id: 70,
        catalog_id: 5,
        variacao_id: 50,
        acabamento_rotulo: "Laminação",
        variacao_rotulo: "Fosca",
        insumo_id: 31,
        insumo_codigo: "b1",
        insumo_especificacao: "Bobina BOPP fosco",
        insumo_categoria: "bopp",
        insumo_ativo: true,
        regra: "laminacao_bopp",
        regra_label: "Laminação (fórmula BOPP)",
        fator: 1,
        tecnologia: "qualquer",
        ativo: true,
        orfao: false,
      },
    ],
  },
  { id: 6, label: "Dobra", variacoes: [], vinculos: [] },
];

function renderWithClient(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
}

beforeEach(() => {
  for (const fn of Object.values(api)) fn.mockReset();
  api.fetchMateriaPrimaInsumos.mockResolvedValue({ items: [P21, P1, B1, INATIVO] });
  api.fetchPapeisStatus.mockResolvedValue({ items: PAPEIS });
  api.fetchAcabamentosStatus.mockResolvedValue({ items: ACABAMENTOS });
  api.fetchMateriaPrimaMeta.mockResolvedValue({
    regras: [
      { id: "laminacao_bopp", label: "Laminação (fórmula BOPP)" },
      { id: "por_exemplar", label: "Fator × exemplares" },
      { id: "fixo_por_os", label: "Fator × 1 (valor fixo por OS)" },
    ],
    tecnologias: ["qualquer", "digital", "offset"],
    origens_papel: ["manual", "sugerido"],
  });
});

afterEach(() => vi.restoreAllMocks());

describe("InsumosPanel", () => {
  it("lista por categoria com preço do cadastro e esconde inativos", async () => {
    renderWithClient(<InsumosPanel />);
    const linha = await screen.findByTestId("mp-insumo-p21");
    expect(within(linha).getByText(/0,5940/)).toBeInTheDocument();
    expect(within(linha).getByText(/1,2500/)).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("BOPP (laminação)")).toBeInTheDocument();
    expect(screen.queryByTestId("mp-insumo-p99")).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Mostrar inativos"));
    expect(screen.getByTestId("mp-insumo-p99")).toBeInTheDocument();
  });

  it("editar envia o cadastro completo por POST, sem perder apelidos", async () => {
    api.updateMateriaPrimaInsumo.mockResolvedValue({ item: { ...P21, preco_bruto: 310 } });
    renderWithClient(<InsumosPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Editar p21" }));
    const form = screen.getByRole("form", { name: "Editar insumo" });
    fireEvent.change(within(form).getByLabelText(/Offset \(R\$\)/), { target: { value: "310" } });
    expect(within(form).getByText(/0,6200/)).toBeInTheDocument();
    fireEvent.click(within(form).getByRole("button", { name: /Salvar insumo/ }));
    await waitFor(() => expect(api.updateMateriaPrimaInsumo).toHaveBeenCalledTimes(1));
    expect(api.updateMateriaPrimaInsumo.mock.calls[0]).toEqual([
      21,
      expect.objectContaining({
        preco_bruto: 310,
        preco_bruto_digital: 625,
        aliases: ["cf 115"],
        rendimento_a4: 8,
      }),
    ]);
  });

  it("desativar pede confirmação", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderWithClient(<InsumosPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Desativar p21" }));
    expect(confirm).toHaveBeenCalled();
    expect(api.setMateriaPrimaInsumoAtivo).not.toHaveBeenCalled();
  });
});

describe("PapelVinculosPanel", () => {
  it("mostra status e só oferece insumos de papel ativos", async () => {
    renderWithClient(<PapelVinculosPanel />);
    const linha = await screen.findByTestId("mp-papel-couche fosco 115g");
    expect(within(linha).getByText("Vinculado")).toBeInTheDocument();
    expect(screen.getByText(/Sugestão: p21/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "1 sem vínculo" })).toBeInTheDocument();
    const select = within(linha).getByRole("combobox", { name: "Insumo de Couchê Fosco 115g" });
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    expect(within(select).queryByText(/b1/)).not.toBeInTheDocument();
    expect(within(select).queryByText(/p99/)).not.toBeInTheDocument();
  });

  it("escolher um insumo grava o vínculo manual", async () => {
    api.salvarVinculoPapel.mockResolvedValue({ item: { ...PAPEIS[0]!.vinculo, papel_rotulo: "Papel Vegetal", insumo_codigo: "p1" } });
    renderWithClient(<PapelVinculosPanel />);
    const linha = await screen.findByTestId("mp-papel-papel vegetal");
    const select = within(linha).getByRole("combobox");
    await waitFor(() => expect(within(select).getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(select, { target: { value: "1" } });
    await waitFor(() =>
      expect(api.salvarVinculoPapel).toHaveBeenCalledWith({
        papel_rotulo: "Papel Vegetal",
        insumo_id: 1,
        cod_papel: null,
        origem: "manual",
      }),
    );
  });

  it("aceita sugestões selecionadas em lote", async () => {
    api.salvarVinculosPapelLote.mockResolvedValue({ items: [] });
    renderWithClient(<PapelVinculosPanel />);
    fireEvent.click(await screen.findByLabelText("Selecionar sugestão de CF 115"));
    fireEvent.click(screen.getByRole("button", { name: /Aceitar selecionadas \(1\)/ }));
    await waitFor(() =>
      expect(api.salvarVinculosPapelLote).toHaveBeenCalledWith([
        { papel_rotulo: "CF 115", insumo_id: 21, cod_papel: 8, origem: "sugerido" },
      ]),
    );
  });

  it("remover vínculo pede confirmação", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    api.excluirVinculoPapel.mockResolvedValue({ ok: true });
    renderWithClient(<PapelVinculosPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Remover vínculo de Couchê Fosco 115g" }));
    expect(confirm).toHaveBeenCalled();
    await waitFor(() => expect(api.excluirVinculoPapel).toHaveBeenCalledWith(5));
  });

  it("papéis das OS são consultados só sob demanda", async () => {
    api.fetchPapeisEmUso.mockResolvedValue({
      items: [
        { papel_rotulo: "Papel Reciclado", papel_chave: "papel reciclado", qtd_os: 12, vinculo: null },
        { papel_rotulo: "CF 115", papel_chave: "cf 115", qtd_os: 3, vinculo: null },
      ],
    });
    renderWithClient(<PapelVinculosPanel />);
    await screen.findByTestId("mp-papel-cf 115");
    expect(api.fetchPapeisEmUso).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /Ver papéis usados em OS/ }));
    expect(await screen.findByText("12 OS")).toBeInTheDocument();
    expect(screen.getAllByTestId("mp-papel-cf 115")).toHaveLength(1);
  });
});

describe("AcabamentoVinculosPanel", () => {
  it("lista vínculos por acabamento e explica quando não há", async () => {
    renderWithClient(<AcabamentoVinculosPanel />);
    const card = await screen.findByTestId("mp-acabamento-5");
    expect(within(card).getByText("Fosca")).toBeInTheDocument();
    expect(within(card).getByText(/Bobina BOPP fosco/)).toBeInTheDocument();
    expect(within(screen.getByTestId("mp-acabamento-6")).getByText(/regra antiga/)).toBeInTheDocument();
  });

  it("novo vínculo sugere a regra pela categoria e grava por POST", async () => {
    api.criarVinculoAcabamento.mockResolvedValue({ item: { ...ACABAMENTOS[0]!.vinculos[0], id: 71 } });
    renderWithClient(<AcabamentoVinculosPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Vincular insumo a Laminação" }));
    const form = screen.getByRole("form", { name: "Vínculo de Laminação" });
    await waitFor(() => expect(within(form).getByRole("option", { name: /Fator × exemplares/ })).toBeInTheDocument());
    const [variacao, insumo, regra] = within(form).getAllByRole("combobox");
    fireEvent.change(variacao!, { target: { value: "51" } });
    fireEvent.change(insumo!, { target: { value: "31" } });
    expect((regra as HTMLSelectElement).value).toBe("laminacao_bopp");
    fireEvent.change(within(form).getByLabelText("Fator"), { target: { value: "1,5" } });
    fireEvent.click(within(form).getByRole("button", { name: "Incluir vínculo" }));
    await waitFor(() =>
      expect(api.criarVinculoAcabamento).toHaveBeenCalledWith({
        catalog_id: 5,
        variacao_id: 51,
        insumo_id: 31,
        regra: "laminacao_bopp",
        fator: 1.5,
        tecnologia: "qualquer",
        ativo: true,
      }),
    );
  });

  it("excluir pede confirmação", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    renderWithClient(<AcabamentoVinculosPanel />);
    fireEvent.click(await screen.findByRole("button", { name: "Excluir vínculo b1" }));
    expect(confirm).toHaveBeenCalled();
    expect(api.excluirVinculoAcabamento).not.toHaveBeenCalled();
  });
});
