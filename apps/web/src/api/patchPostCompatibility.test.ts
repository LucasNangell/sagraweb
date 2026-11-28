import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({ apiFetch: vi.fn(), apiUrl: vi.fn() }));

import { apiFetch } from "@/lib/api";
import { patchAnaliseLabCrop, updateAnaliseLabItem, updateAnaliseLabMark } from "./analiseLab";
import { updateEstoqueSku } from "./estoque";
import {
  patchGravacaoPendenteControle,
  patchGravacaoPendenteObservacao,
  patchGravacaoPendentePagamentoNf,
} from "./gravacaoPendente";

describe("atualizações compatíveis com o acesso externo", () => {
  beforeEach(() => vi.clearAllMocks());

  it.each([
    ["recorte", () => patchAnaliseLabCrop(2026, 1, { scope: "all" }), "/os/2026/1/analise-lab/crop/atualizar", { scope: "all" }],
    ["marca", () => updateAnaliseLabMark(2026, 1, 2, { rotulo: "teste" }), "/os/2026/1/analise-lab/marcas/2/atualizar", { rotulo: "teste" }],
    ["item", () => updateAnaliseLabItem(2026, 1, 2, { titulo: "teste" }), "/os/2026/1/analise-lab/itens/2/atualizar", { titulo: "teste" }],
    ["estoque", () => updateEstoqueSku(2, { estoque_minimo: 5 }), "/estoque/skus/2/atualizar", { estoque_minimo: 5 }],
    ["pagamento", () => patchGravacaoPendentePagamentoNf(2, null), "/gravacao-pendente/controle/2/pagamento-nf/atualizar", { pagamento_nf_em: null }],
    ["controle", () => patchGravacaoPendenteControle(2, { chapas: [] }), "/gravacao-pendente/controle/2/atualizar", { chapas: [] }],
    ["observação", () => patchGravacaoPendenteObservacao(2026, 1, "teste", 3), "/gravacao-pendente/2026/1/observacao/atualizar?gravacao_pendente_id=3", { observacao: "teste" }],
  ])("envia %s como POST JSON", async (_name, call, path, body) => {
    await call();
    expect(apiFetch).toHaveBeenCalledWith(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  });
});
