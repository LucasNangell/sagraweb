import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { CotasGrafDashboard as Dashboard } from "@/api/cotasGraf";

const useCotasGrafDashboard = vi.fn();
const useCotasGrafOps = vi.fn();
vi.mock("@/api/hooks/useCotasGraf", () => ({
  useCotasGrafDashboard: (params: unknown) => useCotasGrafDashboard(params),
  useCotasGrafOps: (params: unknown) => useCotasGrafOps(params),
}));
vi.mock("@/features/os/components/OsGerenciaDetailModal", () => ({
  OsGerenciaDetailModal: ({ row, hideActions }: { row: { nr_os: number; ano: number }; hideActions?: boolean }) => (
    <div role="dialog">OS {row.nr_os}/{row.ano}{hideActions ? " (consulta)" : ""}</div>
  ),
}));
vi.mock("./CotasChart", () => ({
  CHART_COLORS: { serie1: "", serie2: "", serie3: "", referencia: "", grid: "", ticks: "", texto: "" },
  CotasChart: ({ ariaLabel }: { ariaLabel: string }) => <div data-testid="chart">{ariaLabel}</div>,
}));

import { CotasGrafDashboard } from "./CotasGrafDashboard";

const semestre = (id: number, rotulo: string, atual: boolean) => ({
  id,
  rotulo,
  ano: 2026,
  numero: 1,
  atual,
  data_inicio: "2026-01-01",
  data_fim: "2026-06-30",
  limite_os: 120000,
  limite_sp: 10000,
  dias_total: 181,
  dias_decorridos: 90,
});

const data: Dashboard = {
  tipo: "ambos",
  semestre: semestre(2, "2026/1", true),
  comparado: semestre(1, "2025/2", false),
  semestres: [
    { id: 2, rotulo: "2026/1", atual: true },
    { id: 1, rotulo: "2025/2", atual: false },
  ],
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
    consumo_cgraf_os: 763_463,
    consumo_cgraf_sp: 386_888,
    qtd_cgraf: 1158,
    consumo_cgraf_comparado: 900_000,
    qtd_os: 1052,
    qtd_sp: 975,
    deputados_usuarios: 415,
    pct_adesao: 80.9,
    deputados_alerta: 73,
    deputados_esgotados: 67,
    deputados_saldo_acumulado: 26,
    excedente_saldo_acumulado: 1_500_000,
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
    useCotasGrafOps.mockReset();
    useCotasGrafOps.mockReturnValue({ data: undefined, isLoading: false, isError: false, isSuccess: false });
  });

  it("desce do gráfico por órgão para as OPs do órgão e volta", () => {
    const porOrgao = [{ nome: "Coord. X", cod: "Org-1", nome_usuario: "COORD. X", categoria: "Órgãos", consumo: 5000 }];
    useCotasGrafDashboard.mockReturnValue({ data: { ...data, por_orgao: porOrgao }, isLoading: false, isError: false, isFetching: false });
    useCotasGrafOps.mockImplementation((params) => ({
      data: params ? [{ nr: 10, ano: 2026, data: "2026-03-01", solicitante: "COORD. X", titulo: "Livro", produto: "Livro", cota: 5000 }] : undefined,
      isLoading: false,
      isError: false,
      isSuccess: params != null,
    }));
    render(<CotasGrafDashboard />);

    expect(screen.getByText("Consumo por órgão", { selector: "[data-testid=chart]" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ver OPs de Coord. X" }));
    expect(useCotasGrafOps).toHaveBeenLastCalledWith({ filtro: "orgao", semestreId: 2, cod: "Org-1", nome: "COORD. X", tipo: "ambos" });
    expect(screen.getByText("OPs de Coord. X por cota")).toBeInTheDocument();
    expect(screen.getByText(/1 OP\(s\)/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Abrir OP 10/2026" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("OS 10/2026 (consulta)");

    fireEvent.click(screen.getByRole("button", { name: "Voltar" }));
    expect(screen.getByText("Consumo por órgão", { selector: "[data-testid=chart]" })).toBeInTheDocument();
  });

  it("tem drill-down também em deputados e produtos", () => {
    const top = [{ cod: "Dep-1", nome: "Ana", partido: "PX", uf: "SP", foto: "", consumo_os: 10, consumo_sp: 0, pct_os: 1, pct_sp: 0 }];
    const produtos = [{ produto: "Cartão", consumo: 20, quantidade: 1 }];
    useCotasGrafDashboard.mockReturnValue({
      data: { ...data, top_deputados: top, por_produto: produtos },
      isLoading: false,
      isError: false,
      isFetching: false,
    });
    render(<CotasGrafDashboard />);

    fireEvent.click(screen.getByRole("button", { name: "Ver OPs de Ana (PX/SP)" }));
    expect(useCotasGrafOps).toHaveBeenCalledWith({ filtro: "deputado", cod: "Dep-1", semestreId: 2, tipo: "ambos" });
    fireEvent.click(screen.getByRole("button", { name: "Ver OPs de Cartão" }));
    expect(useCotasGrafOps).toHaveBeenCalledWith({ filtro: "produto", produto: "Cartão", semestreId: 2, tipo: "ambos" });
  });

  it("mostra os KPIs com comparação ao semestre anterior", () => {
    useCotasGrafDashboard.mockReturnValue({ data, isLoading: false, isError: false, isFetching: false });
    render(<CotasGrafDashboard />);

    expect(screen.getByText("32,6%")).toBeInTheDocument();
    expect(screen.getByText("−2,7 p.p. vs 2025/2")).toBeInTheDocument();
    expect(screen.getByText("415 de 513 deputados")).toBeInTheDocument();
    expect(screen.getByText("Projeção ao fim do semestre")).toBeInTheDocument();
    expect(screen.getByText(/67 esgotada/)).toBeInTheDocument();
    expect(screen.getByText("Consumo de cota CGRAF")).toBeInTheDocument();
    expect(screen.getByText(/26 acima da cota por saldo acumulado/)).toBeInTheDocument();
    expect(screen.getByText(/1\.158 OPs solicitadas pela Coord\. de Serviços Gráficos - DEAPA/)).toBeInTheDocument();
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

  it("mostra erro quando a API falha", () => {
    useCotasGrafDashboard.mockReturnValue({ data: undefined, isLoading: false, isError: true, isFetching: false });
    render(<CotasGrafDashboard />);
    expect(screen.getByText(/Não foi possível carregar o dashboard/)).toBeInTheDocument();
  });
});
