import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ImposicaoVariantesResponse } from "@/features/papelaria/imposicao/perfil/types";

const previaMock = vi.fn();
vi.mock("@/api/imposicaoPerfil", () => ({
  fetchPreviaJuntada: (...args: unknown[]) => previaMock(...args),
}));

import {
  expandirSlotsSugestao,
  PapelariaImposicaoSetupPanel,
  varianteInicial,
} from "./PapelariaImposicaoSetupPanel";

function opcoes(): ImposicaoVariantesResponse {
  return {
    produto: "Timbrado A4",
    variantes: {
      offset: {
        disponivel: true,
        fonte: "perfil",
        resumo: "745×605 · 4 slots",
        destino_pdf: "offset",
        erros: [],
        layout: {
          capacidade: 4,
          colunas: 2,
          linhas: 2,
          celulas: [
            { index: 0, id: 1, col: 0, row: 0 },
            { index: 1, id: 2, col: 1, row: 0 },
            { index: 2, id: 3, col: 0, row: 1 },
            { index: 3, id: 4, col: 1, row: 1 },
          ],
        },
      },
      digital: {
        disponivel: false,
        fonte: null,
        resumo: null,
        destino_pdf: null,
        erros: ["Não configurado"],
      },
    },
    juntada: {
      offset: {
        situacao: "Aguard. Juntada",
        max_os: 4,
        max_slots: 4,
        sugestao: [
          { ano: 2026, nro: 6101 },
          { ano: 2026, nro: 6102 },
        ],
        slots_sugeridos: [2, 1, 1],
        layout: {
          capacidade: 4,
          colunas: 2,
          linhas: 2,
          celulas: [
            { index: 0, id: 1, col: 0, row: 0 },
            { index: 1, id: 2, col: 1, row: 0 },
            { index: 2, id: 3, col: 0, row: 1 },
            { index: 3, id: 4, col: 1, row: 1 },
          ],
        },
        ancora: { ano: 2026, nro: 6000, tiragem: 1000, label: "06000" },
        candidatas: [
          { ano: 2026, nro: 6101, produto: "Timbrado A4", tiragem: 500, label: "A" },
          { ano: 2026, nro: 6102, produto: "Timbrado A4", tiragem: 500, label: "B" },
          { ano: 2026, nro: 6103, produto: "Timbrado A4", tiragem: 500, label: "C" },
        ],
      },
    },
    variantes_disponiveis: ["offset"],
  };
}

describe("expandirSlotsSugestao", () => {
  it("espalha 1000 em 2 slots e dois 500", () => {
    expect(
      expandirSlotsSugestao({
        ancora: { ano: 2026, nro: 6000 },
        sugestao: [
          { ano: 2026, nro: 6101 },
          { ano: 2026, nro: 6102 },
        ],
        slotsSugeridos: [2, 1, 1],
        capacidade: 4,
      }),
    ).toEqual([
      { slot: 0, ano: 2026, nro: 6000 },
      { slot: 1, ano: 2026, nro: 6000 },
      { slot: 2, ano: 2026, nro: 6101 },
      { slot: 3, ano: 2026, nro: 6102 },
    ]);
  });
});

function opcoesComDigital(): ImposicaoVariantesResponse {
  const base = opcoes();
  return {
    ...base,
    variantes: {
      ...base.variantes,
      digital: {
        disponivel: true,
        fonte: "perfil",
        resumo: "A4 · 1 slot",
        destino_pdf: "digital",
        erros: [],
        layout: {
          capacidade: 1,
          colunas: 1,
          linhas: 1,
          celulas: [{ index: 0, id: 1, col: 0, row: 0 }],
        },
      },
    },
    variantes_disponiveis: ["offset", "digital"],
  };
}

describe("PapelariaImposicaoSetupPanel", () => {
  beforeEach(() => previaMock.mockReset());

  it("pré-preenche a grade Offset e gera com slot_os", async () => {
    previaMock.mockResolvedValue({
      ok: true,
      slots: [2, 1, 1],
      total_slots: 4,
      folhas: 500,
      max_slots: 4,
    });
    const onGenerate = vi.fn();
    render(
      <PapelariaImposicaoSetupPanel
        ano={2026}
        nro={6000}
        modeloId={7}
        opcoes={opcoes()}
        onGenerate={onGenerate}
      />,
    );
    expect(screen.getByTestId("papelaria-imposicao-setup")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("imposicao-setup-slot-0")).toHaveTextContent("06000"),
    );
    expect(screen.getByTestId("imposicao-setup-slot-1")).toHaveTextContent("06000");
    expect(screen.getByTestId("imposicao-setup-slot-2")).toHaveTextContent("06101");
    expect(screen.getByTestId("imposicao-setup-slot-3")).toHaveTextContent("06102");
    await waitFor(() => expect(screen.getByText(/Slots: 2 \+ 1 \+ 1/)).toBeInTheDocument());
    fireEvent.click(screen.getByTestId("imposicao-setup-gerar"));
    expect(onGenerate).toHaveBeenCalledWith({
      variante: "offset",
      juntada_os: [
        { ano: 2026, nro: 6101 },
        { ano: 2026, nro: 6102 },
      ],
      slot_os: [
        { slot: 0, ano: 2026, nro: 6000 },
        { slot: 1, ano: 2026, nro: 6000 },
        { slot: 2, ano: 2026, nro: 6101 },
        { slot: 3, ano: 2026, nro: 6102 },
      ],
    });
  });

  it("Digital mostra grade só de prévia e Confirmar envia sem juntada", () => {
    previaMock.mockResolvedValue({
      ok: true,
      slots: [1],
      total_slots: 1,
      folhas: 1,
      max_slots: 1,
    });
    const onGenerate = vi.fn();
    const digitalOnly = opcoesComDigital();
    digitalOnly.variantes_disponiveis = ["digital"];
    render(
      <PapelariaImposicaoSetupPanel
        ano={2026}
        nro={6000}
        modeloId={7}
        opcoes={digitalOnly}
        onGenerate={onGenerate}
      />,
    );
    expect(screen.getByTestId("papelaria-imposicao-setup")).toHaveAttribute(
      "data-modo",
      "digital-previa",
    );
    expect(screen.queryByTestId("imposicao-setup-auto-preencher")).not.toBeInTheDocument();
    expect(screen.queryByTestId("imposicao-setup-gerar")).not.toBeInTheDocument();
    expect(screen.getByTestId("imposicao-setup-slot-0")).toHaveTextContent("06000");
    expect(screen.getByTestId("imposicao-setup-slot-0").tagName).toBe("DIV");
    fireEvent.click(screen.getByTestId("imposicao-setup-confirmar-digital"));
    expect(onGenerate).toHaveBeenCalledWith({
      variante: "digital",
      juntada_os: [],
      slot_os: [],
    });
    expect(previaMock).not.toHaveBeenCalled();
  });

  it("pré-seleciona Digital pela máquina da SP e avisa ao trocar para Offset", async () => {
    previaMock.mockResolvedValue({ ok: true, slots: [4], total_slots: 4, folhas: 1, max_slots: 4 });
    const op = { ...opcoesComDigital(), maquina: "Digital Cor", variante_maquina: "digital" as const };
    render(
      <PapelariaImposicaoSetupPanel ano={2026} nro={6000} modeloId={7} opcoes={op} onGenerate={vi.fn()} />,
    );
    expect(screen.getByTestId("papelaria-imposicao-setup")).toHaveAttribute("data-modo", "digital-previa");
    expect(screen.getByTestId("imposicao-setup-maquina")).toHaveTextContent("Digital Cor (Digital)");
    expect(screen.queryByTestId("imposicao-setup-aviso-maquina")).not.toBeInTheDocument();

    fireEvent.click(screen.getByTestId("imposicao-setup-variante-offset"));
    expect(screen.getByTestId("imposicao-setup-aviso-maquina")).toHaveTextContent(
      "esta SP está definida para a máquina Digital Cor, que é Digital",
    );
    fireEvent.click(screen.getByTestId("imposicao-setup-variante-digital"));
    expect(screen.queryByTestId("imposicao-setup-aviso-maquina")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("imposicao-setup-slot-0")).toHaveTextContent("06000"));
  });

  it("OS atualizada: mantém a montagem à mão e acompanha a troca de máquina", async () => {
    previaMock.mockResolvedValue({ ok: true, slots: [1], total_slots: 4, folhas: 1, max_slots: 4 });
    const painel = (o: ImposicaoVariantesResponse) => (
      <PapelariaImposicaoSetupPanel ano={2026} nro={6000} modeloId={7} opcoes={o} onGenerate={vi.fn()} />
    );
    const naMaquina = (maquina: string, variante: "offset" | "digital") => ({
      ...opcoesComDigital(),
      maquina,
      variante_maquina: variante,
    });
    const { rerender } = render(painel(naMaquina("SM 74", "offset")));
    await waitFor(() =>
      expect(screen.getByTestId("imposicao-setup-slot-2")).toHaveTextContent("06101"),
    );
    fireEvent.click(screen.getByTestId("imposicao-setup-slot-2"));
    fireEvent.click(screen.getByText("Limpar slot"));
    rerender(painel(naMaquina("SM 74", "offset")));
    expect(screen.getByTestId("imposicao-setup-slot-2")).not.toHaveTextContent("06101");

    rerender(painel(naMaquina("Digital Cor", "digital")));
    expect(screen.getByText("Digital Cor")).toBeInTheDocument();
    expect(screen.getByTestId("imposicao-setup-confirmar-digital")).toBeInTheDocument();
  });

  it("máquina offset pré-seleciona Offset mesmo com Digital disponível", () => {
    const op = { ...opcoesComDigital(), maquina: "Komori", variante_maquina: "offset" as const };
    op.variantes_disponiveis = ["digital", "offset"];
    expect(varianteInicial(op)).toBe("offset");
    expect(varianteInicial({ ...op, variante_maquina: "digital" })).toBe("digital");
    expect(varianteInicial({ ...opcoes(), variante_maquina: "digital" })).toBe("offset");
  });

  it("avisa quando a variante da máquina não está configurada", () => {
    previaMock.mockResolvedValue({ ok: true, slots: [4], total_slots: 4, folhas: 1, max_slots: 4 });
    render(
      <PapelariaImposicaoSetupPanel
        ano={2026}
        nro={6000}
        modeloId={7}
        opcoes={{ ...opcoes(), maquina: "Digital PB", variante_maquina: "digital" }}
        onGenerate={vi.fn()}
      />,
    );
    expect(screen.getByTestId("imposicao-setup-aviso-maquina")).toHaveTextContent(
      "Não há imposição Digital configurada",
    );
  });
});
