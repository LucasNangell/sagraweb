import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { toast } from "@/components/ui/toastStore";
import { useAuthStore } from "@/features/auth/authStore";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { homeTestIds } from "@/lib/testId";
import { FICHAS_LOTE_EVENT } from "../utils/fichasLote";
import type { ImpressoOsRef } from "../utils/impressoReportUrl";
import { buildRequisicaoReportUrl, fichaOsTitle } from "../utils/requisicaoReportUrl";
import { RequisicaoFichaViewer } from "./RequisicaoFichaViewer";

/**
 * Fichas da OS em lote (seleção múltipla da home). A ficha A5 é um documento
 * por OS; o visualizador percorre a fila e, ao imprimir, avança para a próxima.
 */
export function OsFichasLoteHost() {
  const { can } = useAccessControl();
  const ponto = useAuthStore((s) => s.user?.ponto);
  const [fila, setFila] = useState<ImpressoOsRef[]>([]);
  const [indice, setIndice] = useState(0);

  useEffect(() => {
    const onPedido = (event: Event) => {
      const itens = (event as CustomEvent<{ itens: ImpressoOsRef[] }>).detail?.itens ?? [];
      if (!can("ctx_imprimir_ficha")) {
        toast.warning("Você não tem permissão para esta ação.");
        return;
      }
      if (itens.length === 0) {
        toast.warning("Selecione ao menos uma OS.");
        return;
      }
      setFila(itens);
      setIndice(0);
    };
    window.addEventListener(FICHAS_LOTE_EVENT, onPedido);
    return () => window.removeEventListener(FICHAS_LOTE_EVENT, onPedido);
  }, [can]);

  const fechar = useCallback(() => {
    setFila([]);
    setIndice(0);
  }, []);

  const total = fila.length;
  const atual = fila[indice];

  const aposImprimir = useCallback(() => {
    if (indice + 1 < total) {
      setIndice((i) => i + 1);
      return;
    }
    toast.success(total === 1 ? "Ficha enviada para impressão." : `${total} fichas enviadas para impressão.`);
    fechar();
  }, [fechar, indice, total]);

  if (!atual) return null;

  const src = buildRequisicaoReportUrl({ ano: atual.ano, id: atual.nro, ponto });
  const navegacao =
    total > 1 ? (
      <div className="flex items-center gap-1 text-sm text-neutral-600" data-testid={homeTestIds.osFichasLoteRoot}>
        <button
          type="button"
          onClick={() => setIndice((i) => Math.max(0, i - 1))}
          disabled={indice === 0}
          aria-label="Ficha anterior"
          className="sagra-btn sagra-btn--neutral sagra-btn--sm disabled:opacity-40"
          data-testid={homeTestIds.osFichasLotePrev}
        >
          <ChevronLeft className="size-4" />
        </button>
        <span className="tabular-nums">
          {indice + 1}/{total}
        </span>
        <button
          type="button"
          onClick={() => setIndice((i) => Math.min(total - 1, i + 1))}
          disabled={indice >= total - 1}
          aria-label="Próxima ficha"
          className="sagra-btn sagra-btn--neutral sagra-btn--sm disabled:opacity-40"
          data-testid={homeTestIds.osFichasLoteNext}
        >
          <ChevronRight className="size-4" />
        </button>
      </div>
    ) : null;

  return (
    <RequisicaoFichaViewer
      key={src}
      src={src}
      title={`${fichaOsTitle(atual.nro)} — OS ${atual.nro}/${atual.ano}`}
      variant="modal"
      onClose={fechar}
      headerExtra={navegacao}
      onAfterPrint={aposImprimir}
    />
  );
}
