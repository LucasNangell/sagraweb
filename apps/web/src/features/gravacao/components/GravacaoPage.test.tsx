import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { GravacaoPage } from "./GravacaoPage";

const query = vi.hoisted(() => vi.fn());
vi.mock("@tanstack/react-query", () => ({ useQuery: (...args: unknown[]) => query(...args) }));

describe("monitor PrintQ", () => {
  it("avisa quando a leitura do arquivo falha sem apresentar fila vazia", () => {
    query.mockReturnValue({ data: { tickets: [], meta: { read_at: null, error: "Arquivo indisponível" } }, isError: false, isPending: false, refetch: vi.fn() });
    render(<GravacaoPage />);
    expect(screen.getByRole("alert").textContent).toContain("Arquivo indisponível");
    expect(screen.queryByText("Nenhum trabalho na fila.")).toBeNull();
    expect(query).toHaveBeenCalledWith(expect.objectContaining({ refetchInterval: 2000 }));
  });

  it("oculta dados antigos quando a consulta à API falha", () => {
    query.mockReturnValue({ data: { tickets: [], meta: { read_at: "2026-11-30T10:00:00Z", error: null } }, isError: true, isPending: false, refetch: vi.fn() });
    render(<GravacaoPage />);
    expect(screen.getByRole("alert").textContent).toContain("Não foi possível consultar");
    expect(screen.queryByText("Nenhum trabalho na fila.")).toBeNull();
  });
});
