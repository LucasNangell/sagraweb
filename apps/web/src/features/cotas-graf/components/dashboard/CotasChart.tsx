import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  DoughnutController,
  Filler,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
  type ChartConfiguration,
} from "chart.js";
import ChartDataLabels from "chartjs-plugin-datalabels";
import { useEffect, useRef } from "react";

ChartJS.register(
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  DoughnutController,
  Filler,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
  ChartDataLabels,
);

/** Paleta categórica validada (ordem fixa) + neutros do eixo. */
export const CHART_COLORS = {
  serie1: "#257de0",
  serie2: "#f47230",
  serie3: "#00b894",
  referencia: "#9ca3af",
  grid: "#e5e7eb",
  ticks: "#64748b",
  texto: "#334155",
} as const;

export function CotasChart({
  config,
  height = 280,
  ariaLabel,
}: {
  config: ChartConfiguration;
  height?: number;
  ariaLabel: string;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    ChartJS.getChart(canvas)?.destroy();
    const chart = new ChartJS(canvas, config);
    return () => chart.destroy();
  }, [config]);

  return (
    <div style={{ height }} className="relative w-full">
      <canvas ref={canvasRef} role="img" aria-label={ariaLabel} />
    </div>
  );
}
