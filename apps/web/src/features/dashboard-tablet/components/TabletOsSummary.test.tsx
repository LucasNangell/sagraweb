import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { DashboardOsItem } from "@/features/dashboard-setor/types";

import { TabletOsSummary } from "./TabletOsSummary";

const fetchOsDetails = vi.fn();
const fetchTerminalOsResumo = vi.fn();

vi.mock("@/api/os", () => ({
  fetchOsDetails: (...args: unknown[]) => fetchOsDetails(...args),
}));
vi.mock("@/api/painelTerminal", () => ({
  fetchTerminalOsResumo: (...args: unknown[]) => fetchTerminalOsResumo(...args),
}));

const item = {
  nr_os: 10,
  ano: 2026,
  uniqueKey: "10-2026",
  pcp_ordem: null,
  displaySituacao: "Em Execução",
  priorityType: null,
  isNew: false,
} as DashboardOsItem;

function wrap(node: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{node}</QueryClientProvider>;
}

afterEach(cleanup);

describe("TabletOsSummary", () => {
  beforeEach(() => {
    fetchOsDetails.mockReset().mockResolvedValue({ Titulo: "Pelo tablet" });
    fetchTerminalOsResumo.mockReset().mockResolvedValue({ Titulo: "Pelo terminal" });
  });

  it("no tablet usa os detalhes da OS (sessão)", async () => {
    render(wrap(<TabletOsSummary item={item} />));
    expect(await screen.findByText("Pelo tablet")).toBeInTheDocument();
    expect(fetchTerminalOsResumo).not.toHaveBeenCalled();
  });

  it("no terminal sem login usa a rota do terminal", async () => {
    render(wrap(<TabletOsSummary item={item} terminal />));
    expect(await screen.findByText("Pelo terminal")).toBeInTheDocument();
    expect(fetchTerminalOsResumo).toHaveBeenCalledWith(2026, 10);
    expect(fetchOsDetails).not.toHaveBeenCalled();
  });
});
