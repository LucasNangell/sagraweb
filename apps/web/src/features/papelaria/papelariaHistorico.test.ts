import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  avancar,
  empilhar,
  HISTORICO_LIMITE,
  historicoVazio,
  juntarNoUltimo,
  usePapelariaHistorico,
  voltar,
} from "./papelariaHistorico";

describe("papelariaHistorico (funções)", () => {
  it("empilhar limpa o futuro e respeita o limite", () => {
    let h = historicoVazio<number>();
    for (let i = 0; i < HISTORICO_LIMITE + 5; i++) h = empilhar(h, { estado: i });
    expect(h.passado).toHaveLength(HISTORICO_LIMITE);
    expect(h.passado[0]!.estado).toBe(5);
    h = { ...h, futuro: [{ estado: 99 }] };
    expect(empilhar(h, { estado: 1 }).futuro).toEqual([]);
  });

  it("voltar e avançar trocam o estado e só os campos do passo", () => {
    const h = empilhar(historicoVazio<string>(), { estado: "a", campos: { nome: "Ana" } });
    const v = voltar(h, "b", { nome: "Bia", outro: "x" })!;
    expect(v.alvo).toEqual({ estado: "a", campos: { nome: "Ana" } });
    expect(v.historico.futuro).toEqual([{ estado: "b", campos: { nome: "Bia" } }]);
    const a = avancar(v.historico, "a", { nome: "Ana" })!;
    expect(a.alvo).toEqual({ estado: "b", campos: { nome: "Bia" } });
    expect(a.historico.passado).toEqual([{ estado: "a", campos: { nome: "Ana" } }]);
    expect(voltar(historicoVazio<string>(), "x", {})).toBeNull();
  });

  it("juntarNoUltimo guarda o primeiro valor de cada campo", () => {
    const h = empilhar(historicoVazio<string>(), { estado: "a", campos: { nome: "Ana" } });
    const j = juntarNoUltimo(h, { nome: "Outro", uf: "SP" });
    expect(j.passado[0]!.campos).toEqual({ nome: "Ana", uf: "SP" });
  });
});

describe("usePapelariaHistorico", () => {
  function montar(chave = "sp1") {
    const estado = { atual: "v0", valores: {} as Record<string, string> };
    const hook = renderHook(
      ({ chave: c, ativo }: { chave: string; ativo: boolean }) =>
        usePapelariaHistorico({
          estado: estado.atual,
          valores: estado.valores,
          aplicar: (e) => {
            estado.atual = e;
          },
          chave: c,
          ativo,
        }),
      { initialProps: { chave, ativo: true } },
    );
    return { estado, hook };
  }

  it("desfaz e refaz uma ação; ações no mesmo tique viram um passo", async () => {
    const { estado, hook } = montar();
    act(() => {
      hook.result.current.registrar();
      hook.result.current.registrar();
    });
    estado.atual = "v1";
    await act(async () => {});
    hook.rerender({ chave: "sp1", ativo: true });
    expect(hook.result.current.controle?.podeDesfazer).toBe(true);
    act(() => hook.result.current.controle!.desfazer());
    expect(estado.atual).toBe("v0");
    expect(hook.result.current.controle?.podeDesfazer).toBe(false);
    hook.rerender({ chave: "sp1", ativo: true });
    act(() => hook.result.current.controle!.refazer());
    expect(estado.atual).toBe("v1");
  });

  it("ações da mesma série em sequência viram um passo", async () => {
    const { hook } = montar();
    act(() => hook.result.current.registrar([], "setas"));
    await act(async () => {});
    act(() => hook.result.current.registrar([], "setas"));
    await act(async () => {});
    act(() => hook.result.current.registrar([], "outra"));
    await act(async () => {});
    hook.rerender({ chave: "sp1", ativo: true });
    act(() => hook.result.current.controle!.desfazer());
    hook.rerender({ chave: "sp1", ativo: true });
    act(() => hook.result.current.controle!.desfazer());
    hook.rerender({ chave: "sp1", ativo: true });
    expect(hook.result.current.controle?.podeDesfazer).toBe(false);
  });

  it("trocar de SP limpa; inativo não registra nem expõe controle", () => {
    const { hook } = montar();
    act(() => hook.result.current.registrar());
    hook.rerender({ chave: "sp2", ativo: true });
    expect(hook.result.current.controle?.podeDesfazer).toBe(false);
    hook.rerender({ chave: "sp2", ativo: false });
    act(() => hook.result.current.registrar());
    expect(hook.result.current.controle).toBeNull();
    hook.rerender({ chave: "sp2", ativo: true });
    expect(hook.result.current.controle?.podeDesfazer).toBe(false);
  });
});
