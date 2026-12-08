import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useAuthStore } from "@/features/auth/authStore";
import { createDeniedPermissions } from "@/features/auth/permissions";
import { stubOrcamentoResponse } from "@/features/orcamento/orcamentoTestFixtures";
import type {
  OrcamentoComponenteResultado,
  OrcamentoResponse,
} from "@/features/orcamento/types";

import { OrcamentoCamposPanel } from "./OrcamentoCamposPanel";
import { acabamentosTexto, CUSTOS_CONFIG_HREF, papelSituacao } from "./OrcamentoResumoServico";

function resultadoComp(over: Partial<OrcamentoComponenteResultado> = {}): OrcamentoComponenteResultado {
  return {
    nome: "Único",
    tipo: "UNICO",
    formato: "A4",
    paginas: 2,
    cor: true,
    a4_equivalentes: 0,
    folhas_matriz: 0,
    custo_papel: 0,
    custo_clique: 0,
    qtd_chapas: 0,
    custo_pre: 0,
    custo_tinta: 0,
    custo_acabamento: 0,
    ...over,
  };
}

function comResultado(data: OrcamentoResponse, comp: OrcamentoComponenteResultado) {
  data.resultado.escolhido = { ...data.resultado.escolhido, componentes: [comp] };
  return data;
}

function renderResumo(data: OrcamentoResponse, onEntradaChange = vi.fn()) {
  render(
    <OrcamentoCamposPanel
      variant="compact"
      readOnly
      entrada={data.entrada}
      computed={data}
      onEntradaChange={onEntradaChange}
    />,
  );
  return onEntradaChange;
}

function dadosDoServico() {
  return screen.getByRole("heading", { name: "Dados do serviço" }).parentElement as HTMLElement;
}

beforeEach(() => useAuthStore.setState({ permissions: createDeniedPermissions() }));

describe("Cota e Orçamento no modal — resumo somente leitura", () => {
  it("mostra os dados do serviço como texto, sem campos editáveis nem checkboxes", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.papel_nome_os = "Couchê fosco 300gr";
    data.entrada.componentes[0]!.impressao = "4/0";
    renderResumo(data);

    const dados = dadosDoServico();
    expect(within(dados).queryAllByRole("textbox")).toHaveLength(0);
    expect(within(dados).queryAllByRole("spinbutton")).toHaveLength(0);
    expect(within(dados).queryAllByRole("combobox")).toHaveLength(0);
    expect(within(dados).queryAllByRole("checkbox")).toHaveLength(0);
    expect(within(dados).getByText("Marcador de livro")).toBeInTheDocument();
    expect(within(dados).getByText("100")).toBeInTheDocument();
    expect(within(dados).getByText("55 × 200 mm")).toBeInTheDocument();
    expect(within(dados).getByText("4/0")).toBeInTheDocument();
    expect(within(dados).getByText("Couchê fosco 300gr")).toBeInTheDocument();
    expect(within(dados).getByText(/edite a aba Detalhes Técnicos/)).toBeInTheDocument();
  });

  it("lista só os acabamentos selecionados em Detalhes Técnicos, como texto", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.grampo = true;
    data.entrada.componentes[0]!.acabamentos = [
      { catalog_id: 22, label: "Grampo" },
      { catalog_id: 33, label: "Vinco", variacao_label: "Vinco duplo" },
    ];
    renderResumo(data);
    expect(within(dadosDoServico()).getByText("Grampo · Vinco duplo")).toBeInTheDocument();
    expect(screen.queryByText("Laminação")).not.toBeInTheDocument();
  });

  it("sem acabamentos mostra Nenhum", () => {
    renderResumo(stubOrcamentoResponse());
    expect(within(dadosDoServico()).getByText("Nenhum")).toBeInTheDocument();
  });

  it("mostra o custeio dos acabamentos vinculados na aba Custos", () => {
    const data = comResultado(
      stubOrcamentoResponse(),
      resultadoComp({
        acabamentos_custeados: [
          {
            vinculo_id: 1,
            acabamento: "Laminação Fosca",
            insumo_codigo: "b1",
            insumo_especificacao: "Bobina BOPP fosco",
            regra: "laminacao_bopp",
            fator: 1,
            preco_unitario: 1700,
            valor: 12.5,
          },
          {
            vinculo_id: 2,
            acabamento: "Grampo",
            insumo_codigo: "g1",
            regra: "grampo",
            fator: 1,
            preco_unitario: 0.02,
            valor: 0,
            cobrado_em_outro_componente: true,
          },
        ],
      }),
    );
    renderResumo(data);
    const dados = dadosDoServico();
    expect(within(dados).getByText(/Laminação Fosca → b1 \(Bobina BOPP fosco\) · R\$\s12,50/)).toBeInTheDocument();
    expect(within(dados).getByText(/Grampo → g1 · já cobrado em outro componente/)).toBeInTheDocument();
  });

  it("papel vinculado mostra o insumo do vínculo", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.papel_nome_os = "CF 115";
    comResultado(
      data,
      resultadoComp({
        papel_codigo: "p21",
        papel_vinculo: {
          rotulo: "CF 115",
          origem: "vinculo",
          insumo_codigo: "p21",
          insumo_especificacao: "Couchê fosco 115gr",
        },
      }),
    );
    renderResumo(data);
    const dados = dadosDoServico();
    expect(within(dados).getByText("Vinculado")).toBeInTheDocument();
    expect(within(dados).getByText("Preço de: p21 — Couchê fosco 115gr")).toBeInTheDocument();
    expect(within(dados).queryByText(/aba Custos/)).not.toBeInTheDocument();
  });

  it("papel aproximado avisa e mostra o link da aba Custos para quem tem permissão", () => {
    useAuthStore.setState({
      permissions: { ...createDeniedPermissions(), sb_admin_configuracoes: true, cfg_custos: true },
    });
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.papel_nome_os = "Couche 300";
    comResultado(
      data,
      resultadoComp({
        papel_vinculo: { rotulo: "Couche 300", origem: "aproximado", insumo_codigo: "p26", insumo_especificacao: "Couché fosco 300g" },
      }),
    );
    renderResumo(data);
    const dados = dadosDoServico();
    expect(within(dados).getByText("Aproximado")).toBeInTheDocument();
    const link = within(dados).getByRole("link", { name: "vincular na aba Custos" });
    expect(link).toHaveAttribute("href", CUSTOS_CONFIG_HREF);
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("sem permissão de Custos o aviso fica só em texto", () => {
    const data = stubOrcamentoResponse();
    data.entrada.componentes[0]!.papel_nome_os = "Papel exótico";
    renderResumo(data);
    const dados = dadosDoServico();
    expect(within(dados).getByText("Sem vínculo")).toBeInTheDocument();
    expect(within(dados).queryByRole("link")).not.toBeInTheDocument();
    expect(within(dados).getByText(/vincule em Configurações › Custos/)).toBeInTheDocument();
  });

  it("cards Digital × Offset continuam clicáveis como simulação", () => {
    const onEntradaChange = renderResumo(stubOrcamentoResponse());
    expect(screen.getByText(/simular nessa máquina \(não altera a OS\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Offset/ }));
    expect(onEntradaChange.mock.calls[0]![0]).toMatchObject({ tecnologia: "offset" });
  });

  it("fora do modal (página /orcamento) os campos continuam editáveis", () => {
    const data = stubOrcamentoResponse();
    render(
      <OrcamentoCamposPanel variant="page" entrada={data.entrada} computed={data} onEntradaChange={vi.fn()} />,
    );
    expect(screen.getByRole("combobox", { name: /Papel/ })).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: "Laminação" })).toBeInTheDocument();
  });
});

describe("helpers do resumo", () => {
  it("acabamentosTexto cai nas marcações antigas quando a OS não tem lista", () => {
    const comp = { ...stubOrcamentoResponse().entrada.componentes[0]!, laminacao: true, laminacao_fv: true, espiral: true };
    expect(acabamentosTexto(comp)).toEqual(["Laminação (frente e verso)", "Espiral"]);
  });

  it("acabamentosTexto não repete o genérico da marcação antiga quando há o específico", () => {
    const comp = {
      ...stubOrcamentoResponse().entrada.componentes[0]!,
      acabamentos: [
        { label: "Laminação Fosca na capa" },
        { catalog_id: 40, label: "Lombada quadrada 16 mm" },
        { label: "Refile" },
        { label: "Laminação" },
        { label: "Cola" },
        { label: "Grampo" },
      ],
    };
    expect(acabamentosTexto(comp)).toEqual([
      "Laminação Fosca na capa",
      "Lombada quadrada 16 mm",
      "Refile",
      "Grampo",
    ]);
  });

  it("acabamentosTexto quebra o texto livre do Access em linhas e cobre todas as famílias citadas", () => {
    const comp = {
      ...stubOrcamentoResponse().entrada.componentes[0]!,
      acabamentos: [
        { label: "- Laminação Fosca na capa\n- Lombada quadrada 16 mm\n- Refile" },
        { label: "Cola" },
      ],
    };
    expect(acabamentosTexto(comp)).toEqual([
      "Laminação Fosca na capa",
      "Lombada quadrada 16 mm",
      "Refile",
    ]);
  });

  it("papelSituacao sem rótulo nem insumo pede o papel em Detalhes Técnicos", () => {
    const comp = stubOrcamentoResponse().entrada.componentes[0]!;
    expect(papelSituacao(comp, undefined, [])).toMatchObject({
      selo: "Papel não informado",
      precisaVinculo: false,
    });
  });

  it("papelSituacao usa o papel da entrada quando ainda não há resultado", () => {
    const comp = { ...stubOrcamentoResponse().entrada.componentes[0]!, papel_codigo: "p26", papel_origem: "vinculo" as const };
    expect(
      papelSituacao(comp, undefined, [{ codigo: "p26", especificacao: "Couché fosco 300g", preco_unitario: 1 }]),
    ).toMatchObject({ selo: "Vinculado", insumo: "p26 — Couché fosco 300g" });
  });
});
