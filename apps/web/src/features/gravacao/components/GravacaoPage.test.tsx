import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { order, ticket } from "../testFixtures";
import { GravacaoPage } from "./GravacaoPage";

const query = vi.hoisted(() => vi.fn());
vi.mock("@tanstack/react-query", () => ({ useQuery: (...args: unknown[]) => query(...args) }));

describe("página Gravação", () => {
  const refreshOrders = vi.fn();
  const refreshQueue = vi.fn();
  type MockQueryResult = { data: unknown; isError: boolean; isPending: boolean; refetch: () => void };
  let queueResult: MockQueryResult;
  let ordersResult: MockQueryResult;
  beforeEach(() => {
    queueResult = { data: { tickets: [ticket], history: [], meta: { read_at: null, error: null } }, isError: false, isPending: false, refetch: refreshQueue };
    ordersResult = { data: { data: [order], meta: {} }, isError: false, isPending: false, refetch: refreshOrders };
    query.mockImplementation(({ queryKey }: { queryKey: string[] }) => queryKey[1] === "printq" ? queueResult : ordersResult);
  });
  it("mantém OSs visíveis se a leitura do PrintQ falhar", () => {
    queueResult.data = { tickets: [], meta: { read_at: null, error: "Arquivo indisponível" } };
    render(<GravacaoPage />);
    expect(screen.getByRole("alert").textContent).toContain("Arquivo indisponível");
    expect(screen.getByText("Relatório anual")).toBeTruthy();
    expect(screen.queryByText("Sem arquivos na fila")).toBeNull();
    expect(query).toHaveBeenCalledWith(expect.objectContaining({ refetchInterval: 2000 }));
  });
  it("oculta dados antigos quando a consulta à API da fila falha", () => {
    queueResult.isError = true;
    render(<GravacaoPage />);
    expect(screen.getByRole("alert").textContent).toContain("Não foi possível consultar a fila");
    expect(screen.queryByText("SM74")).toBeNull();
  });
  it("avisa se a busca de OSs falhar e permite atualizar ambas as consultas", () => {
    ordersResult.isError = true;
    render(<GravacaoPage />);
    expect(screen.getByRole("alert").textContent).toContain("Não foi possível consultar as OSs");
    expect(screen.queryByText("Relatório anual")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Atualizar" }));
    expect(refreshOrders).toHaveBeenCalled();
    expect(refreshQueue).toHaveBeenCalled();
  });
});
