import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { queryKeys } from "@/api/query-keys";
import { ANDAMENTOS_TOUR_TITLE } from "@/features/guided-tour/tours/andamentos";
import { useGuidedTourStore } from "@/features/guided-tour/tourStore";

import { SupportHelpMenu } from "./SupportHelpMenu";

const navigate = vi.hoisted(() => vi.fn());

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => navigate,
}));

vi.mock("@/api/support", () => ({
  fetchSupportSettings: vi.fn(async () => ({ usuario_chat_enabled: false })),
  userManualUrl: () => "/manual",
}));

function renderMenu(variant: "sidebar-bottom" | "mobile-nav" = "mobile-nav") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  client.setQueryData(queryKeys.support.settings, {
    usuario_chat_enabled: false,
  });
  return render(
    <QueryClientProvider client={client}>
      <SupportHelpMenu variant={variant} />
    </QueryClientProvider>,
  );
}

describe("SupportHelpMenu tutorial guiado", () => {
  afterEach(() => {
    navigate.mockReset();
    vi.unstubAllEnvs();
    useGuidedTourStore.getState().stop();
  });

  it.each(["sidebar-bottom", "mobile-nav"] as const)(
    "exibe a versão no rodapé do menu %s",
    (variant) => {
      vi.stubEnv("VITE_SAGRA_VERSION", "1.2.3");
      renderMenu(variant);

      fireEvent.click(screen.getByRole("button", { name: "Ajuda" }));

      expect(screen.getByText("Versão 1.2.3")).toBeInTheDocument();
    },
  );

  it("mostra Tutorial guiado e inicia o tour de andamentos", () => {
    renderMenu();

    fireEvent.click(screen.getByRole("button", { name: "Ajuda" }));
    fireEvent.click(screen.getByRole("menuitem", { name: /Tutorial guiado/i }));
    fireEvent.click(
      screen.getByRole("menuitem", { name: ANDAMENTOS_TOUR_TITLE }),
    );

    expect(navigate).toHaveBeenCalledWith({ to: "/" });
    expect(useGuidedTourStore.getState().tourId).toBe("andamentos");
  });
});
