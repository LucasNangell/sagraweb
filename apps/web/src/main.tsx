import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createRouter } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { AuthBootstrap } from "@/components/auth/AuthBootstrap";
import { PwaProvider } from "@/components/pwa/PwaUpdatePrompt";
import { resolveClientBuildId } from "@/components/pwa/pwaUpdateUtils";
import { AppErrorBoundary } from "@/components/ui/AppErrorBoundary";
import { AppToastHost } from "@/components/ui/AppToastHost";
import { iniciarAtualizacaoSilenciosa } from "@/features/atualizacao/atualizacaoSilenciosa";
import {
  encerrarPassagem,
  receberPassagem,
  type MontarApp,
} from "@/features/atualizacao/passagem";
import { installChunkReloadHandler } from "@/lib/chunkReload";
import { queryClient } from "@/lib/query-client";
import { routeTree } from "./routeTree.gen";
import "./index.css";

const routerBasepath =
  import.meta.env.BASE_URL === "/"
    ? undefined
    : import.meta.env.BASE_URL.replace(/\/$/, "");

const criarRouter = () =>
  createRouter({
    routeTree,
    basepath: routerBasepath,
    context: {
      queryClient,
    },
    defaultPreload: "intent",
    defaultNotFoundComponent: () => (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-sagra-bg p-6 text-center">
        <p className="text-lg font-semibold text-secondary-blue">Página não encontrada</p>
        <a
          href={`${import.meta.env.BASE_URL}login`}
          className="text-sm text-primary-green underline"
        >
          Ir para o login
        </a>
      </div>
    ),
  });

declare module "@tanstack/react-router" {
  interface Register {
    router: ReturnType<typeof criarRouter>;
  }
}

installChunkReloadHandler();

const montar: MontarApp = (passagem) => {
  const container = passagem?.container ?? document.getElementById("root");
  if (!container) {
    throw new Error("Elemento #root não encontrado");
  }
  if (passagem) receberPassagem(passagem, queryClient);

  const router = criarRouter();
  const root = createRoot(container, {
    onCaughtError: (error, info) => {
      console.error(error, info.componentStack);
      passagem?.falhou(error);
    },
    onUncaughtError: (error, info) => {
      console.error(error, info.componentStack);
      passagem?.falhou(error);
    },
  });
  let pararAtualizacao: (() => void) | undefined;
  const desmontar = () => {
    pararAtualizacao?.();
    root.unmount();
    router.history.destroy();
    queryClient.clear();
  };

  root.render(
    <StrictMode>
      <AppErrorBoundary>
        <PwaProvider>
          <QueryClientProvider client={queryClient}>
            <AuthBootstrap>
              <RouterProvider router={router} />
              <AppToastHost />
            </AuthBootstrap>
          </QueryClientProvider>
        </PwaProvider>
      </AppErrorBoundary>
    </StrictMode>,
  );

  return {
    ocupado: () => queryClient.isFetching() > 0,
    ativar: () => {
      encerrarPassagem();
      if (import.meta.env.PROD) {
        pararAtualizacao = iniciarAtualizacaoSilenciosa({ container, queryClient, desmontar });
      }
    },
    desmontar,
  };
};

(window.__SAGRA_VERSOES__ ??= {})[resolveClientBuildId()] = montar;
// Aberto pela versão anterior do sistema: ela decide quando montar (ver features/atualizacao).
if (!window.__SAGRA_PREPARANDO__) montar(null).ativar();
