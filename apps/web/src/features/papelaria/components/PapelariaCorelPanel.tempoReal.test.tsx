import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

let aoReceber: (msg: unknown) => void = () => {};
vi.mock("@/hooks/useSagraWebSocket", () => ({
  useSagraWebSocket: (o: { onMessage: (msg: unknown) => void }) => {
    aoReceber = o.onMessage;
    return { status: "connected" };
  },
}));

vi.mock("./PapelariaProofPanel", () => ({ PapelariaProofPanel: () => null }));

import { PapelariaCorelPanel } from "./PapelariaCorelPanel";

const modelo = {
  id: 7,
  produto: "Cartão",
  nome: "Cartão",
  campos: {},
  campos_formulario: [
    { key: "nome_deputado", label: "Nome", type: "text", required: false },
    { key: "email", label: "E-mail", type: "text", required: false },
  ],
};

let prefill: Record<string, string>;
let leituras = 0;

beforeEach(() => {
  leituras = 0;
  prefill = { nome_deputado: "Ana Antiga", email: "ana@x" };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: RequestInfo | URL) => {
      const u = String(url);
      let corpo: unknown = u.includes("/jobs") ? [] : { files: [] };
      if (u.includes("/modelos/7")) corpo = modelo;
      if (u.includes("/contexto")) {
        leituras += 1;
        corpo = {
          os: { nro: 6300, ano: 2026, produto: "Cartão", titular: "", solicitante: "" },
          prefill,
          modelos: [modelo],
          autoSelectedModelId: 7,
          autoSelectedModel: modelo,
          warnings: [],
        };
      }
      return new Response(JSON.stringify(corpo), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

it("OS alterada no banco: o formulário aberto recebe o valor novo e mantém o digitado", async () => {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PapelariaCorelPanel osId="6300" osAno="2026" />
    </QueryClientProvider>,
  );
  const nome = await screen.findByDisplayValue("Ana Antiga");
  fireEvent.change(screen.getByDisplayValue("ana@x"), { target: { value: "digitado@x" } });

  prefill = { nome_deputado: "Bia Nova", email: "outro@x" };
  const antes = leituras;
  act(() => aoReceber({ type: "system_update", id: 9999, ano: 2026 }));
  expect(leituras).toBe(antes);
  act(() => aoReceber({ type: "system_update", id: 6300, ano: 2026, action: "db_change" }));

  await waitFor(() => expect(nome).toHaveValue("Bia Nova"));
  expect(screen.getByDisplayValue("digitado@x")).toBeInTheDocument();
});
