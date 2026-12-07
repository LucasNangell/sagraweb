import { createFileRoute } from "@tanstack/react-router";

import { AuthGuard } from "@/components/auth/AuthGuard";
import { ConfiguracoesPage } from "@/features/configuracoes/components/ConfiguracoesPage";

type ConfiguracoesSearch = { aba?: string };

export const Route = createFileRoute("/_authenticated/admin/configuracoes")({
  // ?aba=custos abre direto numa aba (ex.: aviso de papel sem vínculo no orçamento).
  validateSearch: (search: Record<string, unknown>): ConfiguracoesSearch =>
    typeof search["aba"] === "string" && search["aba"] ? { aba: search["aba"] } : {},
  component: ConfiguracoesRoute,
});

function ConfiguracoesRoute() {
  const { aba } = Route.useSearch();
  return (
    <AuthGuard requiredPermission="sb_admin_configuracoes">
      <ConfiguracoesPage initialTab={aba} />
    </AuthGuard>
  );
}
