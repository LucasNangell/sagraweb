import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CotasGrafDashboard as Dashboard } from "@/api/cotasGraf";

const useCotasGrafDashboard = vi.fn();
vi.mock("@/api/hooks/useCotasGraf", () => ({
  useCotasGrafDashboard: (params: unknown) => useCotasGrafDashboard(params),
}));
vi.mock("./CotasChart", () => ({
  CHART_COLORS: { serie1: "", serie2: "", serie3: "", referencia: "", grid: "", ticks: "", texto: "" },
  CotasChart: ({ ariaLabel }: { ariaLabel: string }) => <div data-testid="chart">{ariaLabel}</div>,
}));

import { CotasGrafDashboard } from "./CotasGrafDashboard";

const semestre = (id: number, rotulo: string, status: string) => ({
  id,
  rotulo,
  ano: 2026,
  numero: 1,
  status,
  data_inicio: "2026-01-01",
  data_fim: "2026-06-30",
  limite_os: 120000,
  limite_sp: 10000,
  dias_total: 181,
  dias_decorridos: 90,
});

const data: Dashboard = {
  tipo: "ambos",
  semestre: semestre(2, "2026/1", "aberto"),
  comparado: semestre(1, "2025/2", "fechado"),
  semestres: [
    { id: 2, rotulo: "2026/1", status: "aberto", atual: true },
    { id: 1, rotulo: "2025/2", status: "fechado", atual: false },
  ],
  aviso_semestre: null,
  total_deputados: 513,
  deputados_sem_vinculo: 3,
  kpis: {
    cota_total_os: 61_560_000,
    cota_total_sp: 5_130_000,
    consumo_dep_os: 20_076_186,
    consumo_dep_sp: 378_852,
    pct_os: 32.61,
    pct_sp: 7.39,
    projecao_pct_os: 65.6,
    projecao_pct_sp: 14.9,
    consumo_total_os: 28_880_960,
    consumo_total_sp: 378_853,
    consumo_grafica_rapida: 220_024,
    qtd_os: 1052,
    qtd_sp: 975,
    deputados_usuarios: 415,
    pct_adesao: 80.9,
    deputados_alerta: 73,
    deputados_esgotados: 67,
    comparado: {
      rotulo: "2025/2",
      consumo_os: 1,
      consumo_sp: 1,
      consumo_dep_os: 1,
      consumo_dep_sp: 1,
      pct_os: 35.35,
      pct_sp: 5.51,
      deputados_usuarios: 351,
      pct_adesao: 68.42,
    },
  },
  evolucao: { semanas: [1], atual_os: [1], atual_sp: [1], comparado_os: [1], comparado_sp: [1], ritmo_linear: [4] },
  top_deputados: [],
  faixas_uso: [],
  participacao: [],
  por_orgao: [],
  por_produto: [],
  por_partido: [],
  por_uf: [],
  comparativo: [],
};

describe("CotasGrafDashboard", () => {
  beforeEach(() => {
    useCotasGrafDashboard.mockReset();
  });

  it("mostra os KPIs com comparação ao semestre anterior", () => {
    useCotasGrafDashboard.mockReturnValue({ data, isLoading: false, isError: false, isFetching: false });
    render(<CotasGrafDashboard />);

    expect(screen.getByText("32,6%")).toBeInTheDocument();
    expect(screen.getByText("−2,7 p.p. vs 2025/2")).toBeInTheDocument();
    expect(screen.getByText("415 de 513 deputados")).toBeInTheDocument();
    expect(screen.getByText("Projeção ao fim do semestre")).toBeInTheDocument();
    expect(screen.getByText(/67 esgotada/)).toBeInTheDocument();
    expect(screen.getByText("Sem consumo de deputados no período.")).toBeInTheDocument();
    expect(screen.getByText(/3 deputado\(s\) com consumo/)).toBeInTheDocument();
  });

  it("refaz a consulta ao trocar o tipo de cota", () => {
    useCotasGrafDashboard.mockReturnValue({ data, isLoading: false, isError: false, isFetching: false });
    render(<CotasGrafDashboard />);

    fireEvent.click(screen.getByRole("button", { name: "SP" }));
    expect(useCotasGrafDashboard).toHaveBeenLastCalledWith(
      expect.objectContaining({ tipo: "sp" }),
    );
  });

  it("avisa quando o semestre do calendário não foi iniciado", () => {
    useCotasGrafDashboard.mockReturnValue({
      data: { ...data, aviso_semestre: "O semestre 2026/2 ainda não foi iniciado." },
      isLoading: false,
      isError: false,
      isFetching: false,
    });
    render(<CotasGrafDashboard />);
    expect(screen.getByRole("status")).toHaveTextContent("2026/2 ainda não foi iniciado");
  });

  it("mostra erro quando a API falha", () => {
    useCotasGrafDashboard.mockReturnValue({ data: undefined, isLoading: false, isError: true, isFetching: false });
    render(<CotasGrafDashboard />);
    expect(screen.getByText(/Não foi possível carregar o dashboard/)).toBeInTheDocument();
  });
});
