import { beforeEach, describe, expect, it, vi } from "vitest";

import { passo } from "./atualizacaoSilenciosa";
import type { ResultadoTroca } from "./trocarVersao";

function cenario(resultado: ResultadoTroca = "trocada") {
  const estado: Parameters<typeof passo>[0] = { candidata: null, falhas: 0 };
  const deps = {
    buildAtual: "A",
    consultar: vi.fn(async (): Promise<string | null> => "B"),
    podeAgora: vi.fn(() => true),
    trocar: vi.fn(async () => resultado),
    recarregar: vi.fn(),
  };
  return { deps, rodar: () => passo(estado, deps) };
}

describe("passo da atualização silenciosa", () => {
  beforeEach(() => sessionStorage.clear());

  it("não faz nada na mesma versão ou sem resposta do servidor", async () => {
    const { deps, rodar } = cenario();
    deps.consultar.mockResolvedValue("A");
    await rodar();
    deps.consultar.mockResolvedValue(null);
    await rodar();
    expect(deps.trocar).not.toHaveBeenCalled();
  });

  it("só troca depois de confirmar a versão numa segunda leitura", async () => {
    const { deps, rodar } = cenario();
    expect(await rodar()).toBeGreaterThanOrEqual(5_000);
    expect(deps.trocar).not.toHaveBeenCalled();
    expect(await rodar()).toBeNull();
    expect(deps.trocar).toHaveBeenCalledWith("B");
  });

  it("espera enquanto o usuário está usando a tela", async () => {
    const { deps, rodar } = cenario();
    deps.podeAgora.mockReturnValue(false);
    for (let i = 0; i < 5; i += 1) await rodar();
    expect(deps.trocar).not.toHaveBeenCalled();
    deps.podeAgora.mockReturnValue(true);
    expect(await rodar()).toBeNull();
  });

  it.each(["indisponivel", "adiada"] as const)("nunca recarrega com resultado %s", async (r) => {
    const { deps, rodar } = cenario(r);
    for (let i = 0; i < 10; i += 1) expect(await rodar()).not.toBeNull();
    expect(deps.recarregar).not.toHaveBeenCalled();
  });

  it("recarrega uma única vez por versão após três falhas", async () => {
    const { deps, rodar } = cenario("falhou");
    for (let i = 0; i < 3; i += 1) await rodar();
    expect(deps.recarregar).not.toHaveBeenCalled();
    for (let i = 0; i < 10; i += 1) await rodar();
    expect(deps.recarregar).toHaveBeenCalledTimes(1);
  });

  it("não recarrega se o usuário voltou a usar a tela", async () => {
    const { deps, rodar } = cenario("sem-suporte");
    await rodar();
    deps.podeAgora.mockReturnValueOnce(true).mockReturnValue(false);
    await rodar();
    expect(deps.trocar).toHaveBeenCalled();
    expect(deps.recarregar).not.toHaveBeenCalled();
  });
});
