import { useEffect, useState, type ReactNode } from "react";

import { fetchPainelScopePermissions } from "@/features/auth/api";
import { useAuthStore } from "@/features/auth/authStore";
import {
  canAccessPainelRoute,
  parsePermissionsFromApi,
} from "@/features/auth/permissions";
import type { Permissions } from "@/features/auth/types";
import {
  PainelTerminalContext,
  usePainelTerminalKey,
} from "@/features/painel-terminal/usePainelTerminalKey";

type PainelRoute = "/painel/global" | "/painel/setor";

interface PainelAccessGuardProps {
  route: PainelRoute;
  children: ReactNode;
  /**
   * Usa a chave do terminal (cookie) junto com o IP: mantém o acesso quando o
   * IP do terminal muda e permite pedir liberação ao admin. Só sem login.
   */
  terminalKey?: boolean;
}

export function PainelAccessGuard({
  route,
  children,
  terminalKey = false,
}: PainelAccessGuardProps) {
  const isHydrating = useAuthStore((s) => s.isHydrating);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const sessionPermissions = useAuthStore((s) => s.permissions);
  const [ipPermissions, setIpPermissions] = useState<Permissions | null>(null);
  const [ipCheckState, setIpCheckState] = useState<
    "idle" | "loading" | "ready" | "denied"
  >("idle");

  const terminal = usePainelTerminalKey(
    terminalKey && !isHydrating && !isAuthenticated,
  );
  const terminalRevision = terminal.state.revision;

  useEffect(() => {
    if (isHydrating || isAuthenticated || !terminal.ready) {
      return;
    }

    let cancelled = false;
    // Revalidações (ex.: terminal liberado, IP migrado) não voltam ao spinner.
    setIpCheckState((prev) =>
      prev === "ready" || prev === "denied" ? prev : "loading",
    );

    void fetchPainelScopePermissions()
      .then((raw) => {
        if (cancelled) {
          return;
        }
        setIpPermissions(parsePermissionsFromApi(raw));
        setIpCheckState("ready");
      })
      .catch(() => {
        if (!cancelled) {
          // Falha numa revalidação não derruba um painel que já estava liberado.
          setIpCheckState((prev) => (prev === "ready" ? prev : "denied"));
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, isHydrating, terminal.ready, terminalRevision]);

  const waitingIpCheck =
    !isAuthenticated &&
    (!terminal.ready || ipCheckState === "idle" || ipCheckState === "loading");

  if (isHydrating || waitingIpCheck) {
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-3 text-neutral-400">
        <div className="size-10 animate-spin rounded-full border-4 border-primary-green border-t-transparent" />
        <p className="text-sm">Verificando permissões do painel…</p>
      </div>
    );
  }

  const effectivePermissions = isAuthenticated ? sessionPermissions : ipPermissions;
  const allowed =
    effectivePermissions != null && canAccessPainelRoute(effectivePermissions, route);

  if (!allowed) {
    const label = route === "/painel/global" ? "Painel global" : "Painel setor";
    const pendingCode =
      !isAuthenticated && terminal.state.status === "pendente"
        ? terminal.state.codigo
        : undefined;
    return (
      <div className="flex min-h-[50vh] flex-col items-center justify-center gap-2 p-6 text-center">
        <p className="text-lg font-semibold text-sagra-danger">Acesso negado</p>
        {pendingCode ? (
          <>
            <p className="max-w-md text-sm text-neutral-400">
              Este terminal pediu liberação ao administrador dos painéis. Informe
              o código abaixo para aprovar; a página abre sozinha quando o
              pedido for aprovado.
            </p>
            <p
              className="mt-2 font-mono text-4xl font-bold tracking-widest text-neutral-100"
              aria-label={`Código do terminal ${pendingCode}`}
            >
              {pendingCode}
            </p>
          </>
        ) : (
          <p className="max-w-md text-sm text-neutral-400">
            {label} não está liberado para este terminal ou usuário. Solicite a
            permissão em Controle de Acesso (Terminais ou Usuários).
          </p>
        )}
      </div>
    );
  }

  return (
    <PainelTerminalContext.Provider value={terminalKey ? terminal.state : null}>
      {children}
    </PainelTerminalContext.Provider>
  );
}
