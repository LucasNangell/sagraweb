import { createFileRoute } from "@tanstack/react-router";
import { lazy, Suspense } from "react";

import { AuthGuard } from "@/components/auth/AuthGuard";
import { RoutePageFallback } from "@/components/RoutePageFallback";

const CotasGrafHome = lazy(() =>
  import("@/features/cotas-graf/components/CotasGrafHome").then((m) => ({
    default: m.CotasGrafHome,
  })),
);

type CotasGrafSearch = { aba?: "lancamentos" };

export const Route = createFileRoute("/_authenticated/cotas-graf")({
  validateSearch: (search: Record<string, unknown>): CotasGrafSearch =>
    search["aba"] === "lancamentos" ? { aba: "lancamentos" } : {},
  component: CotasGrafRoute,
});

function CotasGrafRoute() {
  const { aba } = Route.useSearch();
  const navigate = Route.useNavigate();
  return (
    <AuthGuard requiredPermission="sb_cotas_graf">
      <Suspense fallback={<RoutePageFallback />}>
        <CotasGrafHome
          aba={aba ?? "dashboard"}
          onAbaChange={(next) =>
            void navigate({
              search: next === "lancamentos" ? { aba: "lancamentos" } : {},
              replace: true,
            })
          }
        />
      </Suspense>
    </AuthGuard>
  );
}
