import type { AnaliseLabItemEscopo, AnaliseLabProblema } from "@/api/analiseLab";

import { toBalloonHtml } from "./analiseLabBalloonHtml";
import type { AnaliseLabItemPanelModel } from "./AnaliseLabItemPanel";

export function buildLibraryDraft(args: {
  problema: AnaliseLabProblema;
  escopo: AnaliseLabItemEscopo;
  pagina: number;
  pageSpec: string;
  componente?: string;
}): AnaliseLabItemPanelModel {
  const titulo = (args.problema.TituloPT || "").trim() || "Problema técnico";
  const rawHtml = args.problema.ProbTecHTML || "";
  // Providências estruturadas da biblioteca do Lab: uma linha por opção, com tipo.
  const providencias = (args.problema.providencias || []).map((p, i) => ({
    id: -(i + 1),
    labItemId: 0,
    texto: p.texto,
    tipo: p.tipo,
    ordem: i,
    selecionada: p.selecionadaPadrao,
    origem: "biblioteca",
  }));
  const pagina =
    args.escopo === "arquivo"
      ? 0
      : args.escopo === "paginas"
        ? 1
        : Math.max(1, args.pagina || 1);
  return {
    idProblemaPadrao: args.problema.origemProblemaPadraoId,
    idProblemaLab: args.problema.ID,
    notaInterna: args.problema.notaInterna || null,
    titulo,
    htmlSnapshot: toBalloonHtml(rawHtml, titulo, { stripProvidencias: true }),
    obs: null,
    componente: args.componente || "Arq. Único",
    escopo: args.escopo,
    pagina,
    paginas:
      args.escopo === "paginas"
        ? args.pageSpec
        : args.escopo === "pagina"
          ? String(pagina)
          : null,
    resolucaoObrigatoria: Boolean(args.problema.resolucaoObrigatoriaPadrao),
    corrigidoSefoc: false,
    obsCorrecaoSefoc: null,
    providencias,
  };
}
