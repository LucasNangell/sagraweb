import { useEffect, type ReactNode } from "react";

import { OsFilterPreferencesSync } from "@/components/auth/OsFilterPreferencesSync";
import { SessionRecoveryOverlay } from "@/components/auth/SessionRecoveryOverlay";
import { iniciarSessao } from "@/features/atualizacao/passagem";

interface AuthBootstrapProps {
  children: ReactNode;
}

/** Dispara hidratação da sessão uma vez ao abrir o app (não bloqueia o router). */
export function AuthBootstrap({ children }: AuthBootstrapProps) {
  useEffect(() => {
    void iniciarSessao();
  }, []);

  return (
    <>
      <OsFilterPreferencesSync />
      {children}
      <SessionRecoveryOverlay />
    </>
  );
}
