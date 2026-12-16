import { describe, expect, it } from "vitest";
import type { AnaliseLabItem, AnaliseLabSession } from "@/api/analiseLab";
import type { AnaliseFileReview } from "../analise/types";
import { labReviewStatus, labVersions, selectLabSources } from "./analiseLabSelection";

const versions = ["Original", "Original V2", "Original V3"].map((folder, i) => ({
  version: i + 1, label: `v${i + 1} (${folder})`, path: `C:\\os\\${folder}`,
}));
const cover = { name: "Capa.pdf", path: "Original/Capa.pdf", pages: 2 };
const body = { name: "Miolo.pdf", path: "Original/Miolo.pdf", pages: 48 };
const v1 = [cover, body];
const v2 = [{ ...body, path: "Original V2/Miolo.pdf" }];
const v3 = [{ ...cover, path: "Original V3/Capa.pdf" }];
const reviews: AnaliseFileReview[] = [{
  pasta: "original",
  arquivos: [
    { nome: cover.name, componente: "Capa", semProblemas: true },
    { nome: body.name, componente: "Miolo", semProblemas: false },
  ],
}];
const plan = selectLabSources(versions.slice(0, 2), { v1, v2 }, "Livro", reviews)!;
const session = { versaoLabel: plan.versao_label, modo: plan.modo, fontes: plan.fontes } as AnaliseLabSession;

describe("montagem automática", () => {
  it("abre um PDF único, sem adivinhar a ordem de dois PDFs ambíguos", () => {
    const file = { name: "cartaz.pdf", path: "Original/cartaz.pdf", pages: 1 };
    expect(selectLabSources(versions.slice(0, 1), { v1: [file] }, "Cartaz", [])?.modo).toBe("unico");
    expect(selectLabSources(versions.slice(0, 1), { v1: [file, { ...file, name: "b.pdf" }] }, "Cartaz", [])).toBeNull();
  });

  it("combina a capa v1 com o miolo v2 e depois a capa v3 com o miolo v2", () => {
    expect(plan).toMatchObject({ modo: "capa_miolo", arquivo_capa: cover.path, arquivo_miolo: v2[0]!.path });
    const next = selectLabSources(versions, { v1, v2, v3 }, "Livro", reviews, session);
    expect(next).toMatchObject({ arquivo_capa: v3[0]!.path, arquivo_miolo: v2[0]!.path });
    expect(selectLabSources(versions.slice(0, 2), { v1, v2 }, "Livro", reviews, session)).toBeNull();
  });

  it("preserva todos os PDFs de um componente", () => {
    const extra = { ...body, name: "Miolo 2.pdf", path: "Original/Miolo 2.pdf" };
    expect(selectLabSources(versions.slice(0, 1), { v1: [...v1, extra] }, "", [])?.fontes)
      .toContainEqual({ path: extra.path, componente: "Miolo", ordem: 1 });
  });

  it("ordena catálogos e usa o caminho de origem sem precisar da pasta de rede", () => {
    const result = labVersions([], [2, 1].map((revision) => ({
      Estado: "ready", Evento: String(revision), Versao: revision,
      Catalogo: { revision, files: [{ path: "a.pdf", sourcePath: `V${revision}/a.pdf`, key: "key", pages: [] }] },
    })));
    expect(result.map((v) => v.version)).toEqual([1, 2]);
    expect(result[1]?.prepared?.[0]?.path).toBe("V2/a.pdf");
  });
});

describe("resultado por arquivo", () => {
  it("só indica JÁ ANALISADO com conclusão favorável e sem problemas pendentes", () => {
    const get = (history: AnaliseFileReview[], items: AnaliseLabItem[] = []) =>
      labReviewStatus(versions, session, history, items).watermarks;
    expect(get(reviews).get(cover.path)).toBe("JÁ ANALISADO");
    expect(get(reviews).has(v2[0]!.path)).toBe(false);
    expect(get([]).get(cover.path)).toBe("VERSÃO ATUAL NÃO ENVIADA");
    expect(get([{ pasta: "Original", arquivos: [
      { nome: "Capa.pdf", componente: "Capa", semProblemas: false },
    ] }]).get(cover.path)).toBe("VERSÃO ATUAL NÃO ENVIADA");
    expect(get(reviews, [{ componente: "Capa", versaoLabel: "v1" } as AnaliseLabItem]).get(cover.path))
      .toBe("VERSÃO ATUAL NÃO ENVIADA");
  });

  it("avisa sobre reenvio sem problemas prévios até concluir a versão atual", () => {
    const next = selectLabSources(versions, { v1, v2, v3 }, "Livro", reviews)!;
    const current = { ...session, versaoLabel: next.versao_label, fontes: next.fontes };
    expect(labReviewStatus(versions, session, reviews, []).alerts).toEqual([]);
    const status = labReviewStatus(versions, current, reviews, []);
    expect(status.alerts).toEqual(["Capa · Capa.pdf"]);
    expect(status.watermarks.get(v2[0]!.path)).toBe("VERSÃO ATUAL NÃO ENVIADA");
    expect(labReviewStatus(versions, current, [...reviews, {
      pasta: "Original V3", arquivos: [reviews[0]!.arquivos[0]!],
    }], []).alerts).toEqual([]);
  });
});
