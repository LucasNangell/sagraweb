import { Coins } from "lucide-react";
import { lazy, Suspense } from "react";

import { RoutePageFallback } from "@/components/RoutePageFallback";

import { CotasGrafPage } from "./CotasGrafPage";

const CotasGrafDashboard = lazy(() =>
  import("./dashboard/CotasGrafDashboard").then((m) => ({ default: m.CotasGrafDashboard })),
);

export type CotasGrafAba = "dashboard" | "lancamentos";

const ABAS: { value: CotasGrafAba; label: string }[] = [
  { value: "dashboard", label: "Dashboard" },
  { value: "lancamentos", label: "Lançamentos" },
];

export function CotasGrafHome({
  aba,
  onAbaChange,
}: {
  aba: CotasGrafAba;
  onAbaChange: (aba: CotasGrafAba) => void;
}) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto md:h-full">
      <header className="flex flex-wrap items-center gap-3 rounded-lg border border-sagra-border bg-white px-4 py-3 shadow-sm">
        <Coins className="size-8 text-primary-green" />
        <div>
          <h1 className="text-xl font-semibold text-secondary-blue">Cotas Graf</h1>
          <p className="text-sm text-neutral-600">
            {aba === "dashboard"
              ? "Uso das cotas da gráfica por semestre: deputados, órgãos e produtos"
              : "OS com requisição — situação Cotas conforme ReqEntregue (pendente / atualizado)"}
          </p>
        </div>
        <nav className="ml-auto inline-flex rounded border border-slate-300 p-0.5" role="tablist" aria-label="Seções de Cotas Graf">
          {ABAS.map((item) => (
            <button
              key={item.value}
              type="button"
              role="tab"
              aria-selected={aba === item.value}
              onClick={() => onAbaChange(item.value)}
              className={`rounded px-4 py-1.5 text-sm font-medium ${
                aba === item.value ? "bg-secondary-blue text-white" : "text-secondary-blue hover:bg-slate-100"
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </header>

      {aba === "dashboard" ? (
        <Suspense fallback={<RoutePageFallback />}>
          <CotasGrafDashboard />
        </Suspense>
      ) : (
        <CotasGrafPage />
      )}
    </div>
  );
}
