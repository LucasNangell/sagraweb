import { describe, expect, it } from "vitest";

import { findFormatoForDimensions, resolveFormatoDimensions } from "./formatoDimensions";
import { createEmptyGerenciaForm } from "./defaults";
import casosCota from "./__fixtures__/cota-cores-casos.json";
import type { GerenciaFormState } from "./types";
import type { TechSpec, TechSpecComponente } from "./techSpec";
import {
  calculateCoefA4,
  detailsToForm,
  formatCoefA4Display,
  formatCotaEstimada,
  getGerenciaCotaPaginas,
  isDeputadoOsQuotaRule,
  parseCoefA4Value,
  parseCotaEstimadaValue,
  patchFormatoDimensions,
  patchFormatoFromDimensions,
  computeTiragemMaximaFromForm,
  parseGerenciaModelos,
  patchCotaEstimadaSeMudou,
  recalculateGerenciaCalcs,
  resolveGerenciaCoefA4,
  roundCoefA4,
  setGerenciaCoefA4PorProduto,
  toCheck,
  validateEntregaDataForSave,
  defaultEntradaInicialSetor,
} from "./utils";

describe("cota por categoria em paridade com o Access", () => {
  it.each(casosCota.cotas)("confere $nome", (caso) => {
    const spec: TechSpec = {
      version: 1,
      componentes: caso.componentes.map((comp) => ({
        ...comp,
        nome: "Arquivo",
        tipo: ("tipo" in comp ? comp.tipo : undefined) as TechSpecComponente["tipo"],
        lotes: comp.lotes.map((lote, index) => ({
          id: String(index), maquina_link: "", papel_link: "", papel_desc: "",
          cores_link: "", cores_desc: "", frente_verso: false, acabamentos: [], ...lote,
        })),
      })),
    };
    const form = {
      ...createEmptyGerenciaForm(),
      req_categoria: caso.categoria, op_os: String(caso.nro),
      val_cores: ("cores" in caso ? caso.cores : "") ?? "",
      txt_cores_desc: ("cores_descricao" in caso ? caso.cores_descricao : "") ?? "",
      val_modelos: "3", calc_tiragem: "10", calc_coef_a4: "1,3",
    };
    expect(getGerenciaCotaPaginas(form, { techSpec: spec })).toBe(caso.soma_access);
    expect(recalculateGerenciaCalcs(form, { techSpec: spec, updateCota: true }).calc_cota_total)
      .toBe(formatCotaEstimada(caso.soma_access * 3 * 10 / 1.3));
  });

  it.each(["Pantone", "Duas Cores", "PB + Pantone", "Azul", "Diversas", ""])(
    "aplica fator 4 sem especificação técnica: %s", (cores) => {
      const form = { ...createEmptyGerenciaForm(), req_categoria: "Deputado", op_os: "100", val_pgs: "6", val_cores: cores };
      expect(getGerenciaCotaPaginas(form)).toBe(24);
    },
  );

  it("aplica a cor especial também quando o lote tem formato próprio", () => {
    const form = {
      ...createEmptyGerenciaForm(), req_categoria: "Deputado", op_os: "100",
      val_cores: "Preto", calc_tiragem: "10", val_modelos: "1", calc_coef_a4: "1,3",
    };
    const spec: TechSpec = {
      version: 1,
      componentes: [{ nome: "Miolo", tipo: "MIOLO", lotes: [{
        id: "especial", paginas: 8, maquina_link: "", papel_link: "", papel_desc: "",
        cores_link: "Pantone", cores_desc: "", impressao: "1/1", frente_verso: true,
        formato: "A4", acabamentos: [],
      }] }],
    };
    const cota = recalculateGerenciaCalcs(form, { techSpec: spec, updateCota: true });
    expect(cota.calc_cota_total).toBe(formatCotaEstimada(8 * 4 * 10 / 0.9));
  });
});

describe("defaultEntradaInicialSetor", () => {
  it("usa o setor do usuário quando informado", () => {
    expect(defaultEntradaInicialSetor("SEORG")).toBe("SEORG");
    expect(defaultEntradaInicialSetor("  SECOG  ")).toBe("SECOG");
  });

  it("cai em SEFOC quando o usuário não tem setor", () => {
    expect(defaultEntradaInicialSetor(null)).toBe("SEFOC");
    expect(defaultEntradaInicialSetor("")).toBe("SEFOC");
    expect(defaultEntradaInicialSetor(undefined)).toBe("SEFOC");
  });
});

describe("validateEntregaDataForSave", () => {
  it("não exige data quando a prioridade é Normal", () => {
    expect(
      validateEntregaDataForSave({ val_prioridade: "Normal", val_data: "" }),
    ).toBeNull();
  });

  it("bloqueia salvamento sem data quando a prioridade não é Normal", () => {
    expect(
      validateEntregaDataForSave({
        val_prioridade: "Solicitado p/",
        val_data: "",
      }),
    ).toBe("Informe a Data Entrega.");
    expect(
      validateEntregaDataForSave({
        val_prioridade: "Prometido p/",
        val_data: "  ",
      }),
    ).toBe("Informe a Data Entrega.");
  });

  it("aceita data preenchida com prioridade diferente de Normal", () => {
    expect(
      validateEntregaDataForSave({
        val_prioridade: "Solicitado p/",
        val_data: "2026-08-28",
      }),
    ).toBeNull();
  });
});

describe("toCheck", () => {
  it("interpreta 0/1 e booleanos corretamente (FrenteVerso da OS)", () => {
    expect(toCheck(0)).toBe(false);
    expect(toCheck(1)).toBe(true);
    expect(toCheck(false)).toBe(false);
    expect(toCheck(true)).toBe(true);
    expect(toCheck(null)).toBe(false);
    expect(toCheck(undefined)).toBe(false);
  });

  it("não trata string '0' como marcada (Boolean('0') seria true)", () => {
    expect(toCheck("0")).toBe(false);
    expect(toCheck("1")).toBe(true);
    expect(toCheck("false")).toBe(false);
    expect(toCheck("true")).toBe(true);
    expect(toCheck("\u0000")).toBe(false);
  });
});

function baseForm(
  patch: Partial<GerenciaFormState> = {},
): Pick<
  GerenciaFormState,
  | "req_categoria"
  | "op_os"
  | "val_produto"
  | "val_pgs"
  | "val_modelos"
  | "chk_fv"
  | "calc_capa_color"
  | "calc_capa_pb"
  | "calc_miolo_color"
  | "calc_miolo_pb"
  | "calc_encarte_color"
  | "calc_encarte_pb"
  | "calc_tiragem"
  | "calc_altura"
  | "calc_largura"
  | "val_cores"
  | "txt_cores_desc"
  | "val_cores_capa1"
  | "val_cores_capa2"
  | "val_cores_mio"
  | "val_cores_mio2"
> {
  return {
    req_categoria: "Deputado",
    op_os: "1234",
    val_produto: "",
    val_pgs: "1",
    val_modelos: "",
    chk_fv: false,
    calc_capa_color: "",
    calc_capa_pb: "",
    calc_miolo_color: "",
    calc_miolo_pb: "",
    calc_encarte_color: "",
    calc_encarte_pb: "",
    calc_tiragem: "100",
    calc_altura: "210",
    calc_largura: "297",
    val_cores: "4x4",
    txt_cores_desc: "",
    val_cores_capa1: "",
    val_cores_capa2: "",
    val_cores_mio: "",
    val_cores_mio2: "",
    ...patch,
  };
}

describe("isDeputadoOsQuotaRule", () => {
  it("aplica só para Deputado com OS reprográfica (<5000)", () => {
    expect(
      isDeputadoOsQuotaRule({ req_categoria: "Deputado", op_os: "1234" }),
    ).toBe(true);
    expect(
      isDeputadoOsQuotaRule({ req_categoria: "DEPUTADO", op_os: "1234" }),
    ).toBe(true);
    expect(
      isDeputadoOsQuotaRule({ req_categoria: "Orgao", op_os: "1234" }),
    ).toBe(false);
    expect(
      isDeputadoOsQuotaRule({ req_categoria: "Deputado", op_os: "5000" }),
    ).toBe(false);
    expect(
      isDeputadoOsQuotaRule({ req_categoria: "Deputado", op_os: "6000" }),
    ).toBe(false);
  });
});

describe("getGerenciaCotaPaginas", () => {
  it("panfleto A4 só frente em policromia consome 4 páginas de cota", () => {
    expect(getGerenciaCotaPaginas(baseForm())).toBe(4);
  });

  it("panfleto P/B não multiplica páginas", () => {
    expect(
      getGerenciaCotaPaginas(
        baseForm({ val_cores: "P/B", calc_miolo_pb: "1" }),
      ),
    ).toBe(1);
  });

  it("policromia classificada nos cálculos multiplica por 4", () => {
    expect(
      getGerenciaCotaPaginas(
        baseForm({ val_cores: "", calc_miolo_color: "1", val_pgs: "1" }),
      ),
    ).toBe(4);
  });

  it("não aplica regra para Órgão nem papelaria", () => {
    expect(
      getGerenciaCotaPaginas(
        baseForm({ req_categoria: "Orgao", calc_miolo_color: "1" }),
      ),
    ).toBe(1);
    expect(
      getGerenciaCotaPaginas(
        baseForm({ op_os: "5001", calc_miolo_color: "1" }),
      ),
    ).toBe(1);
  });

  it("capa 4p com verso em branco conta 2 páginas na cota", () => {
    const spec = {
      version: 1 as const,
      componentes: [
        {
          nome: "Capa",
          tipo: "CAPA" as const,
          verso_em_branco: true,
          lotes: [
            {
              id: "c",
              paginas: 4,
              maquina_link: "",
              papel_link: "",
              cores_link: "4x4",
              papel_desc: "",
              cores_desc: "",
              impressao: "4/0",
              frente_verso: false,
              acabamentos: [],
            },
          ],
        },
      ],
    };
    expect(
      getGerenciaCotaPaginas(
        baseForm({ val_pgs: "4", calc_capa_color: "2" }),
        { techSpec: spec },
      ),
    ).toBe(8);
    expect(
      getGerenciaCotaPaginas(
        baseForm({
          req_categoria: "Orgao",
          val_pgs: "4",
          calc_capa_color: "2",
        }),
        { techSpec: spec },
      ),
    ).toBe(2);
    expect(
      recalculateGerenciaCalcs(
        baseForm({
          val_pgs: "4",
          calc_capa_color: "2",
          calc_tiragem: "100",
          calc_altura: "210",
          calc_largura: "297",
        }),
        { techSpec: spec, updateCota: true },
      ).calc_cota_total,
    ).toBe("889");
  });
});

describe("formatCoefA4Display", () => {
  it("arredonda para 1 casa decimal com separador pt-BR", () => {
    expect(formatCoefA4Display(2.007)).toBe("2,0");
    expect(formatCoefA4Display(10)).toBe("10,0");
    expect(formatCoefA4Display(1.24)).toBe("1,2");
    expect(formatCoefA4Display(1.25)).toBe("1,3");
  });

  it("parseCoefA4Value interpreta formato pt-BR", () => {
    expect(parseCoefA4Value("2,0")).toBe(2);
    expect(parseCoefA4Value("1.234,5")).toBe(1234.5);
  });
});

describe("formatCotaEstimada", () => {
  it("formata com separador de milhar pt-BR", () => {
    expect(formatCotaEstimada(1189)).toBe("1.189");
    expect(formatCotaEstimada(400)).toBe("400");
  });

  it("parseCotaEstimadaValue remove separadores ao salvar", () => {
    expect(parseCotaEstimadaValue("1.189")).toBe(1189);
    expect(parseCotaEstimadaValue("400")).toBe(400);
  });
});

describe("patchCotaEstimadaSeMudou", () => {
  it("recalcula a cota quando a tiragem muda", () => {
    const antes = baseForm();
    const depois = baseForm({ calc_tiragem: String(Number(antes.calc_tiragem || 0) * 2 || 200) });
    const esperado = recalculateGerenciaCalcs(depois, { updateCota: true }).calc_cota_total;
    expect(patchCotaEstimadaSeMudou(antes, depois)).toEqual({ calc_cota_total: esperado });
  });

  it("recalcula quando páginas ou formato mudam", () => {
    const antes = baseForm();
    expect(patchCotaEstimadaSeMudou(antes, baseForm({ calc_miolo_pb: "9", val_pgs: "9" })))
      .toHaveProperty("calc_cota_total");
    expect(
      patchCotaEstimadaSeMudou(antes, baseForm({ calc_altura: "148", calc_largura: "210" })),
    ).toHaveProperty("calc_cota_total");
  });

  it("preserva a cota (inclusive digitada) quando a fórmula não muda", () => {
    const antes = baseForm();
    expect(patchCotaEstimadaSeMudou(antes, { ...antes })).toEqual({});
  });
});

describe("recalculateGerenciaCalcs", () => {
  const recalcCota = (
    form: Parameters<typeof recalculateGerenciaCalcs>[0],
    options?: Parameters<typeof recalculateGerenciaCalcs>[1],
  ) => recalculateGerenciaCalcs(form, { ...options, updateCota: true });

  it("cota estimada = páginas efetivas × tiragem / coef A4", () => {
    const result = recalcCota(baseForm());
    expect(result.calc_cota_total).toBe("445");
    expect(result.calc_total_paginas).toBe("1");
  });

  it("cota estimada arredonda para cima sem decimais", () => {
    const result = recalcCota(
      baseForm({
        calc_tiragem: "100",
        calc_altura: "148",
        calc_largura: "210",
      }),
    );
    expect(result.calc_cota_total).toBe("223");
  });

  it("cota estimada usa coeficiente A4 arredondado (1 casa decimal)", () => {
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_tiragem: "593",
        calc_altura: "148",
        calc_largura: "210",
      }),
    );
    expect(result.calc_coef_a4).toBe("1,8");
    expect(result.calc_cota_total).toBe("330");
  });

  it("produto de papelaria usa coeficiente da tabela independente do nº da OS", () => {
    setGerenciaCoefA4PorProduto({ "Ct Visita": 10 });
    const result = recalcCota(
      baseForm({
        op_os: "1234",
        val_produto: "Ct Visita",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        calc_tiragem: "1000",
        calc_altura: "90",
        calc_largura: "50",
      }),
    );
    expect(result.calc_coef_a4).toBe("10,0");
    expect(result.calc_cota_total).toBe("100");
    setGerenciaCoefA4PorProduto({});
  });

  it("multiplica a tiragem pela quantidade de modelos na cota", () => {
    const one = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_tiragem: "10",
        val_modelos: "1",
      }),
    );
    const three = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_tiragem: "10",
        val_modelos: "3",
      }),
    );
    expect(one.calc_cota_total).toBe("12");
    expect(three.calc_cota_total).toBe("34");
  });

  it("trata modelos vazio ou 0 como 1 na cota", () => {
    const empty = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_tiragem: "10",
        val_modelos: "",
      }),
    );
    const zero = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_tiragem: "10",
        val_modelos: "0",
      }),
    );
    expect(empty.calc_cota_total).toBe("12");
    expect(zero.calc_cota_total).toBe("12");
  });

  it("meia folha só frente divide pelo coef (2 páginas → cota 1)", () => {
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        calc_tiragem: "1",
        calc_altura: "130",
        calc_largura: "210",
        chk_fv: false,
      }),
    );
    expect(result.calc_coef_a4).toBe("2,0");
    expect(result.calc_cota_total).toBe("1");
  });

  it("meia folha F/V conta cada face (2 páginas → cota 2) e mantém o coef exibido", () => {
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        calc_tiragem: "1",
        calc_altura: "130",
        calc_largura: "210",
        chk_fv: true,
      }),
    );
    expect(result.calc_coef_a4).toBe("2,0");
    expect(result.calc_cota_total).toBe("2");
  });

  it("detecta F/V pelo lote da spec mesmo com chk_fv desmarcado", () => {
    const spec = {
      version: 1 as const,
      componentes: [
        {
          nome: "Miolo",
          tipo: "MIOLO" as const,
          lotes: [
            {
              id: "m",
              paginas: 2,
              maquina_link: "",
              papel_link: "",
              cores_link: "P/B",
              papel_desc: "",
              cores_desc: "",
              impressao: "1/1",
              frente_verso: true,
              acabamentos: [],
            },
          ],
        },
      ],
    };
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "2",
        val_pgs: "2",
        calc_tiragem: "1",
        calc_altura: "130",
        calc_largura: "210",
        chk_fv: false,
      }),
      { techSpec: spec },
    );
    expect(result.calc_cota_total).toBe("2");
  });

  it("livro F/V com várias páginas conta as páginas (não usa imposição de folha única)", () => {
    const livro = (paginas: number) =>
      recalcCota(
        baseForm({
          req_categoria: "Orgao",
          val_cores: "P/B",
          calc_miolo_pb: String(paginas),
          val_pgs: String(paginas),
          calc_tiragem: "340",
          calc_altura: "210",
          calc_largura: "148",
          chk_fv: true,
        }),
      );
    expect(livro(683).calc_coef_a4).toBe("1,8");
    expect(livro(683).calc_cota_total).toBe(formatCotaEstimada(Math.ceil((683 * 340) / 1.8)));
    expect(livro(600).calc_cota_total).not.toBe(livro(683).calc_cota_total);
  });

  it("7 modelos F/V coef 6,1 e tiragem 1 junta na folha (cota 4, não 14)", () => {
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        val_modelos: "7",
        calc_tiragem: "1",
        calc_altura: "75",
        calc_largura: "110",
        chk_fv: true,
      }),
    );
    expect(result.calc_coef_a4).toBe("6,1");
    expect(result.calc_cota_total).toBe("4");
  });

  it("recalcula a cota quando o coeficiente A4 da OS muda", () => {
    const form = baseForm({
      req_categoria: "Orgao",
      val_cores: "P/B",
      calc_miolo_pb: "1",
      val_pgs: "2",
      val_modelos: "7",
      calc_tiragem: "1",
      calc_altura: "75",
      calc_largura: "110",
      chk_fv: true,
    });
    expect(recalcCota(form).calc_cota_total).toBe("4");
    expect(
      recalcCota({ ...form, calc_coef_a4: "7,0" }).calc_cota_total,
    ).toBe("2");
  });

  it("7 modelos F/V coef 6,1 e tiragem 10 n-up por modelo", () => {
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        val_modelos: "7",
        calc_tiragem: "10",
        calc_altura: "75",
        calc_largura: "110",
        chk_fv: true,
      }),
    );
    expect(result.calc_cota_total).toBe("28");
  });

  it("coef A4 digitado prevalece sobre o geométrico na cota", () => {
    const stored = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        val_modelos: "9",
        calc_tiragem: "1",
        calc_altura: "75",
        calc_largura: "110",
        calc_coef_a4: "4,0",
        chk_fv: true,
      }),
    );
    expect(stored.calc_coef_a4).toBe("4,0");
    expect(stored.calc_cota_total).toBe("6");
    const refreshed = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        val_modelos: "9",
        calc_tiragem: "1",
        calc_altura: "75",
        calc_largura: "110",
        calc_coef_a4: "4,0",
        chk_fv: true,
      }),
      { refreshCoef: true },
    );
    expect(refreshed.calc_coef_a4).toBe("6,1");
    expect(refreshed.calc_cota_total).toBe("4");
  });

  it("produto de tabela F/V continua usando o coef da tabela na imposição", () => {
    setGerenciaCoefA4PorProduto({ "Ct Visita": 10 });
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_produto: "Ct Visita",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        calc_tiragem: "1000",
        calc_altura: "90",
        calc_largura: "50",
        chk_fv: true,
      }),
    );
    expect(result.calc_coef_a4).toBe("10,0");
    expect(result.calc_cota_total).toBe("200");
    setGerenciaCoefA4PorProduto({});
  });

  it("miolo A4 + variação A5 soma coeficientes distintos", () => {
    const mixed: TechSpec = {
      version: 1,
      componentes: [
        {
          nome: "Miolo",
          tipo: "MIOLO",
          lotes: [
            {
              id: "a4",
              paginas: 10,
              maquina_link: "",
              papel_link: "",
              cores_link: "P/B",
              papel_desc: "",
              cores_desc: "",
              impressao: "",
              frente_verso: false,
              acabamentos: [],
            },
            {
              id: "a5",
              paginas: 10,
              maquina_link: "",
              papel_link: "",
              cores_link: "P/B",
              papel_desc: "",
              cores_desc: "",
              impressao: "",
              frente_verso: false,
              formato: "A5",
              acabamentos: [],
            },
          ],
        },
      ],
    };
    const allA4 = {
      ...mixed,
      componentes: [
        {
          ...mixed.componentes[0],
          lotes: mixed.componentes[0]!.lotes.map((l) => ({
            ...l,
            formato: undefined,
          })),
        },
      ],
    };
    const form = baseForm({
      req_categoria: "Orgao",
      val_cores: "P/B",
      calc_miolo_pb: "20",
      val_pgs: "20",
      calc_tiragem: "100",
      calc_altura: "210",
      calc_largura: "297",
      chk_fv: false,
    });
    const single = recalcCota(form, { techSpec: allA4 });
    const mixedResult = recalcCota(form, { techSpec: mixed });
    expect(single.calc_coef_a4).toBe("0,9");
    expect(mixedResult.calc_coef_a4).toBe("0,9");
    expect(mixedResult.calc_cota_total).not.toBe(single.calc_cota_total);
    expect(mixedResult.calc_cota_total).toBe("1.667");
    expect(single.calc_cota_total).toBe("2.223");
  });

  it("lote sem formato usa o coef editável da OS", () => {
    const spec: TechSpec = {
      version: 1,
      componentes: [
        {
          nome: "Miolo",
          tipo: "MIOLO",
          lotes: [
            {
              id: "inherit",
              paginas: 10,
              maquina_link: "",
              papel_link: "",
              cores_link: "P/B",
              papel_desc: "",
              cores_desc: "",
              impressao: "",
              frente_verso: false,
              acabamentos: [],
            },
            {
              id: "a5",
              paginas: 10,
              maquina_link: "",
              papel_link: "",
              cores_link: "P/B",
              papel_desc: "",
              cores_desc: "",
              impressao: "",
              frente_verso: false,
              formato: "A5",
              acabamentos: [],
            },
          ],
        },
      ],
    };
    const result = recalcCota(
      baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "20",
        val_pgs: "20",
        calc_tiragem: "100",
        calc_altura: "210",
        calc_largura: "297",
        calc_coef_a4: "2,0",
        chk_fv: false,
      }),
      { techSpec: spec },
    );
    expect(result.calc_coef_a4).toBe("2,0");
    expect(result.calc_cota_total).toBe("1.056");
  });

  it("sem updateCota não devolve calc_cota_total", () => {
    const result = recalculateGerenciaCalcs(baseForm());
    expect(result.calc_cota_total).toBeUndefined();
    expect(result.calc_total_paginas).toBe("1");
  });

  it("preserva CotaRepro em detailsToForm", () => {
    const form = detailsToForm({ CotaRepro: 1189 });
    expect(form.calc_cota_total).toBe("1.189");
  });
});

describe("parseGerenciaModelos", () => {
  it("usa 1 quando vazio, inválido ou ≤ 0", () => {
    expect(parseGerenciaModelos("")).toBe(1);
    expect(parseGerenciaModelos("0")).toBe(1);
    expect(parseGerenciaModelos("-2")).toBe(1);
    expect(parseGerenciaModelos("abc")).toBe(1);
    expect(parseGerenciaModelos("3")).toBe(3);
  });
});

describe("computeTiragemMaximaFromForm", () => {
  it("reduz a tiragem máxima na proporção dos modelos", () => {
    const base = {
      ...baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "1",
        calc_altura: "210",
        calc_largura: "297",
      }),
      op_cota_atual: "120",
    };
    expect(computeTiragemMaximaFromForm({ ...base, val_modelos: "" })).toBe(
      "108",
    );
    expect(computeTiragemMaximaFromForm({ ...base, val_modelos: "3" })).toBe(
      "36",
    );
  });

  it("F/V meia folha busca a maior tiragem cuja cota cabe no saldo", () => {
    const base = {
      ...baseForm({
        req_categoria: "Orgao",
        val_cores: "P/B",
        calc_miolo_pb: "1",
        val_pgs: "2",
        calc_altura: "130",
        calc_largura: "210",
      }),
      op_cota_atual: "120",
    };
    expect(
      computeTiragemMaximaFromForm({ ...base, chk_fv: false }),
    ).toBe("120");
    expect(
      computeTiragemMaximaFromForm({ ...base, chk_fv: true }),
    ).toBe("120");
  });
});

describe("resolveGerenciaCoefA4", () => {
  it("mantém cálculo por dimensões para produto fora da tabela", () => {
    expect(
      resolveGerenciaCoefA4(
        baseForm({ calc_altura: "210", calc_largura: "297" }),
      ),
    ).toBeCloseTo((210 * 297) / (220 * 307), 5);
  });

  it("usa tabela pelo produto, sem depender do nº da OS", () => {
    const coef = resolveGerenciaCoefA4(
      baseForm({
        op_os: "1234",
        val_produto: "Timbrado A4",
        calc_altura: "90",
        calc_largura: "50",
      }),
      { "Timbrado A4": 1 },
    );
    expect(coef).toBe(1);
  });
});

describe("detailsToForm coef A4", () => {
  it("restaura Calculos.coef_a4 salvo na OS", () => {
    const form = detailsToForm({
      Calculos: { coef_a4: 4, altura_mm: 75, largura_mm: 110 },
    });
    expect(form.calc_coef_a4).toBe("4,0");
    expect(form.calc_altura).toBe("75");
    expect(form.calc_largura).toBe("110");
  });
});

describe("formato com unidade no nome → coeficiente A4", () => {
  function coefFromFormato(formato: string): number {
    const dims = resolveFormatoDimensions(formato);
    expect(dims).not.toBeNull();
    return roundCoefA4(calculateCoefA4(dims!.altura, dims!.largura));
  }

  it("soma 10 mm em cada dimensão (sangria 5 mm por lateral)", () => {
    const areaA4 = 210 * 297;
    expect(calculateCoefA4(75, 110)).toBeCloseTo(areaA4 / (85 * 120), 10);
    expect(roundCoefA4(calculateCoefA4(75, 110))).toBe(6.1);
  });

  it('parseia "50mmx50mm" e calcula coef ≈ 17,3', () => {
    expect(resolveFormatoDimensions("50mmx50mm")).toEqual({
      altura: 50,
      largura: 50,
    });
    expect(coefFromFormato("50mmx50mm")).toBe(17.3);
    expect(formatCoefA4Display(coefFromFormato("50mmx50mm"))).toBe("17,3");
  });

  it('parseia "50MM×50MM" e calcula coef ≈ 17,3', () => {
    expect(resolveFormatoDimensions("50MM×50MM")).toEqual({
      altura: 50,
      largura: 50,
    });
    expect(coefFromFormato("50MM×50MM")).toBe(17.3);
  });

  it('parseia "210mm x 297mm" como A4 (coef = 0,9 com sangria)', () => {
    expect(resolveFormatoDimensions("210mm x 297mm")).toEqual({
      altura: 210,
      largura: 297,
    });
    expect(coefFromFormato("210mm x 297mm")).toBe(0.9);
  });

  it('mantém parse sem unidade ("50x50") e ISO ("A4")', () => {
    expect(resolveFormatoDimensions("50x50")).toEqual({
      altura: 50,
      largura: 50,
    });
    expect(resolveFormatoDimensions("A4")).toEqual({
      altura: 210,
      largura: 297,
    });
  });
});

describe("findFormatoForDimensions", () => {
  it("casa medidas com o nome ISO ou do catálogo", () => {
    expect(findFormatoForDimensions(210, 297)).toBe("A4");
    expect(findFormatoForDimensions(297, 210)).toBe("A4 Paisagem");
    expect(
      findFormatoForDimensions(90, 50, [
        { formato: "Cartão", altura_mm: 90, largura_mm: 50 },
      ]),
    ).toBe("Cartão");
  });

  it("preserva o nome atual quando as medidas já correspondem", () => {
    expect(
      findFormatoForDimensions(210, 297, undefined, "210mm x 297mm"),
    ).toBe("210mm x 297mm");
  });

  it("gera rótulo H x L quando não há formato cadastrado", () => {
    expect(findFormatoForDimensions(91, 52)).toBe("91 x 52");
  });
});

describe("patchFormatoFromDimensions", () => {
  it("atualiza Formato ao editar altura/largura", () => {
    const prev = {
      ...createEmptyGerenciaForm(),
      val_formato: "A4",
      calc_altura: "210",
      calc_largura: "297",
    };
    expect(
      patchFormatoFromDimensions(prev, { calc_altura: "148", calc_largura: "210" }),
    ).toEqual({
      calc_altura: "148",
      calc_largura: "210",
      val_formato: "A5",
    });
    expect(patchFormatoDimensions(prev, "A5").calc_altura).toBe("148");
    expect(patchFormatoDimensions(prev, "A5").calc_largura).toBe("210");
  });
});
