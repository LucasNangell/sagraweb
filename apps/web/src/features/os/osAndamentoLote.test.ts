import { describe, expect, it, vi } from "vitest";

import { lancarAndamentoEmLote, motivoBloqueioLote, resumoFalhasLote } from "./osAndamentoLote";

describe("andamento em lote", () => {
  it("bloqueia situações que exigem formulário por OS", () => {
    expect(motivoBloqueioLote("Entregue")).toMatch(/individualmente/);
    expect(motivoBloqueioLote("Gravação Pendente")).toMatch(/individualmente/);
    expect(motivoBloqueioLote("Saída p/")).toBeNull();
  });

  it("lança em sequência, segue após falha e informa o progresso", async () => {
    const chamadas: string[] = [];
    const adicionar = vi.fn(async (ano: number, nro: number, payload: { confirm_main_os_target?: boolean }) => {
      chamadas.push(`${nro}/${ano}`);
      expect(payload.confirm_main_os_target).toBe(true);
      if (nro === 2) throw new Error("OS em edição por 6.214");
      return { new_id: "x" };
    });
    const progresso = vi.fn();
    const r = await lancarAndamentoEmLote(
      [
        { ano: 2026, nro: 1 },
        { ano: 2026, nro: 2 },
        { ano: 2026, nro: 3 },
      ],
      { situacao: "Saída p/", setor: "SEFOC", obs: "", usuario: "6214" },
      adicionar,
      progresso,
    );
    expect(chamadas).toEqual(["1/2026", "2/2026", "3/2026"]);
    expect(r.ok).toEqual([
      { ano: 2026, nro: 1 },
      { ano: 2026, nro: 3 },
    ]);
    expect(r.falhas).toEqual([{ ano: 2026, nro: 2, erro: "OS em edição por 6.214" }]);
    expect(progresso).toHaveBeenLastCalledWith(3, 3);
    expect(resumoFalhasLote(r.falhas)).toBe("2/2026: OS em edição por 6.214");
  });
});
