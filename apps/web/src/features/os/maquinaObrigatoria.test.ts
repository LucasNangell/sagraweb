import { describe, expect, it } from "vitest";
import { createApiError } from "@/lib/api";
import { maquinaObrigatoriaWarning } from "./maquinaObrigatoria";

describe("aviso de máquina obrigatória", () => {
  it("identifica a OS bloqueada durante uma replicação", () => {
    const error = createApiError("Defina a máquina", 400, {
      code: "MAQUINA_OBRIGATORIA", nr_os: 43, ano: 2026, produto: "Folder",
    });
    const warning = maquinaObrigatoriaWarning(error, {
      row: { nr_os: 42, ano: 2026 }, usuario: "6214", subOsId: 7,
    });
    expect(warning?.row).toMatchObject({ nr_os: 43, ano: 2026 });
    expect(warning?.subOsId).toBeNull();
  });

  it("abre os detalhes da OS principal e preserva o componente do andamento", () => {
    const error = createApiError("Defina a máquina", 400, { code: "MAQUINA_OBRIGATORIA", nr_os: 42, ano: 2026 });
    const warning = maquinaObrigatoriaWarning(error, {
      row: { nr_os: 42, ano: 2026, is_sub_os: true, parent_nr_os: 42, parent_ano: 2026, sub_os_id: 7 },
      usuario: "6214", subOsId: 7,
    });
    expect(warning?.row.is_sub_os).toBeFalsy();
    expect(warning?.subOsId).toBe(7);
    expect(maquinaObrigatoriaWarning(new Error("Outra falha"), { row: { nr_os: 42, ano: 2026 }, usuario: "6214" })).toBeNull();
  });
});
