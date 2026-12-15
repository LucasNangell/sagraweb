import { describe, expect, it } from "vitest";

import { describeDiferencas } from "./components/EspecificacaoLegado";
import {
  buildDescAcabamentoFromTechSpec,
  techSpecFromEspecificacao,
  type TechSpec,
  type TechSpecLote,
} from "./techSpec";

function lote(patch: Partial<TechSpecLote>): TechSpecLote {
  return {
    id: "l",
    paginas: 0,
    maquina_link: "",
    papel_link: "",
    cores_link: "",
    papel_desc: "",
    cores_desc: "",
    impressao: "",
    frente_verso: false,
    acabamentos: [],
    ...patch,
  };
}

function capaMiolo(
  capaAcab: TechSpecLote["acabamentos"],
  gerais: TechSpec["acabamentosGerais"],
): TechSpec {
  return {
    version: 1,
    componentes: [
      { nome: "Capa", tipo: "CAPA", lotes: [lote({ paginas: 4, acabamentos: capaAcab })] },
      { nome: "Miolo", tipo: "MIOLO", lotes: [lote({ paginas: 100 })] },
    ],
    acabamentosGerais: gerais,
  };
}

// Mesmos casos de app/backend/tests/test_os_legacy_format.py (paridade com o formatador Python).
describe("DescAcabamento no padrão do Access", () => {
  it("componentes primeiro (com o nome), depois os do produto", () => {
    const spec = capaMiolo(
      [{ catalog_id: 5, label: "Laminação", variacao_id: 9, variacao_label: "Laminação Brilho" }],
      [{ catalog_id: 1, label: "Refile" }],
    );
    expect(buildDescAcabamentoFromTechSpec(spec)).toBe("- Capa: Laminação Brilho\n- Refile");
  });

  it("gerais não se repetem por componente", () => {
    const refile = { catalog_id: 1, label: "Refile" };
    expect(buildDescAcabamentoFromTechSpec(capaMiolo([refile], [refile]))).toBe("- Refile");
  });

  it("um componente só não leva prefixo", () => {
    const spec: TechSpec = {
      version: 1,
      componentes: [
        { nome: "Miolo", tipo: "MIOLO", lotes: [lote({ acabamentos: [{ catalog_id: 3, label: "Grampo" }] })] },
      ],
      acabamentosGerais: [],
    };
    expect(buildDescAcabamentoFromTechSpec(spec)).toBe("- Grampo");
  });

  it("memo do Access nos gerais fica literal e não duplica", () => {
    const spec = capaMiolo(
      [{ catalog_id: 5, label: "Laminação Brilho" }],
      [{ label: "- Laminação Brilho na capa\r\n- Lombada de 33mm\r\n- Refile" }],
    );
    expect(buildDescAcabamentoFromTechSpec(spec)).toBe(
      "- Capa: Laminação Brilho\n- Laminação Brilho na capa\n- Lombada de 33mm\n- Refile",
    );
  });
});

describe("especificação vinda do backend", () => {
  const raw = {
    componentes: [
      {
        componente_id: 10,
        nome: "Capa",
        tipo: "CAPA",
        lotes: [lote({ id: "c1", paginas: 4, papel_link: "Couché Fosco 250gr", impressao: "4/0" })],
        acabamentos: [{ catalog_id: 5, label: "Laminação Brilho" }],
      },
      { componente_id: 11, nome: "Miolo", tipo: "MIOLO", lotes: [lote({ id: "m1", paginas: 100 })] },
    ],
    acabamentosGerais: [{ label: "- Furo para wire-o" }],
  };

  it("mantém ids, acabamentos do componente e gerais", () => {
    const spec = techSpecFromEspecificacao(raw);
    expect(spec.componentes.map((c) => c.componente_id)).toEqual([10, 11]);
    expect(spec.componentes[0]!.acabamentos).toEqual([
      expect.objectContaining({ catalog_id: 5, label: "Laminação Brilho" }),
    ]);
    expect(spec.componentes[0]!.lotes[0]!.papel_link).toBe("Couché Fosco 250gr");
    expect(spec.acabamentosGerais?.[0]?.label).toBe("- Furo para wire-o");
  });

  it("duplicar remove os ids do MySQL", () => {
    const spec = techSpecFromEspecificacao(raw, { stripIds: true });
    expect(spec.componentes.every((c) => c.componente_id == null)).toBe(true);
  });

  it("vazio vira spec vazio", () => {
    expect(techSpecFromEspecificacao({ componentes: [] }).componentes).toEqual([]);
    expect(techSpecFromEspecificacao(null).componentes).toEqual([]);
  });

  it("descreve os campos alterados no Access", () => {
    expect(describeDiferencas(["PapelDescricao", "Pags"])).toBe("descrição do papel e páginas");
    expect(describeDiferencas(["Cores"])).toBe("cores");
  });
});
