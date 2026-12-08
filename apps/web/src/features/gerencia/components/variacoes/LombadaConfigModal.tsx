import { Ruler, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import {
  LombadaCalculatorPanel,
  type LombadaCalculatorDefaults,
} from "@/features/lombada/components/LombadaCalculatorForm";

import { LOMBADA_SEM_MEDIDA } from "../../lombadaAuto";
import { gerenciaInputClass } from "../gerenciaFormUi";
import { FLOATING_ATTR } from "./FloatingPanel";

/**
 * Configuração do acabamento de lombada: a calculadora sugere o valor e o
 * usuário pode usá-lo ou digitar o próprio. O valor vai para a obs do
 * acabamento — no Access sai como "- Lombada 12 mm" em DescAcabamento.
 */
export function LombadaConfigModal({
  titulo,
  initialObs,
  defaults,
  onCancel,
  onConfirm,
}: {
  titulo: string;
  initialObs?: string;
  defaults?: LombadaCalculatorDefaults;
  onCancel: () => void;
  onConfirm: (obs: string) => void;
}) {
  const [valor, setValor] = useState(initialObs ?? "");
  /** Último valor posto pela calculadora: enquanto o usuário não digitar, acompanha o cálculo. */
  const autoRef = useRef<string | null>(null);

  const onSugestao = useCallback((sugestao: string | null) => {
    if (!sugestao) return;
    setValor((atual) => {
      const v = atual.trim();
      const automatico = !v || v === LOMBADA_SEM_MEDIDA || v === autoRef.current;
      if (!automatico) return atual;
      autoRef.current = sugestao;
      return sugestao;
    });
  }, []);

  const usarValor = useCallback((v: string) => {
    autoRef.current = v;
    setValor(v);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      onCancel();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onCancel]);

  return createPortal(
    <div
      {...{ [FLOATING_ATTR]: "" }}
      className="fixed inset-0 z-[10040] flex items-center justify-center bg-black/50 p-4"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="lombada-config-title"
        className="flex max-h-[min(46rem,92vh)] w-full max-w-lg flex-col overflow-hidden rounded-xl bg-white shadow-2xl"
      >
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="flex size-8 items-center justify-center rounded-lg bg-slate-100 text-secondary-blue">
              <Ruler className="size-4" aria-hidden />
            </span>
            <div>
              <h2 id="lombada-config-title" className="text-sm font-bold text-slate-800">
                Configurar lombada
              </h2>
              <p className="text-[0.65rem] text-slate-500">{titulo}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="Fechar"
          >
            <X className="size-4" />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto p-4">
          <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-3">
            <p className="mb-2 text-[0.65rem] font-semibold uppercase tracking-wide text-slate-500">
              Calculadora de lombada
            </p>
            <LombadaCalculatorPanel
              compact
              defaults={defaults}
              onUseInObs={usarValor}
              onSuggestionChange={onSugestao}
            />
          </div>
        </div>

        {/* Fora da área com rolagem: o valor fica sempre visível. */}
        <label className="block shrink-0 border-t border-slate-100 px-4 py-3">
          <span className="text-xs font-semibold text-slate-600">Valor da lombada</span>
          <input
            autoFocus
            value={valor}
            onChange={(e) => setValor(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                onConfirm(valor.trim());
              }
            }}
            placeholder="Ex.: 12 mm"
            className={gerenciaInputClass}
            aria-label="Valor da lombada"
          />
          <span className="mt-1 block text-[0.65rem] text-slate-500">
            Preenchido com o valor sugerido pela calculadora — altere se precisar.
          </span>
        </label>

        <footer className="flex justify-end gap-2 border-t border-slate-100 bg-slate-50/80 px-4 py-3">
          <button type="button" onClick={onCancel} className="sagra-btn sagra-btn--outline sagra-btn--sm">
            Cancelar
          </button>
          <button
            type="button"
            onClick={() => onConfirm(valor.trim())}
            className="sagra-btn sagra-btn--secondary sagra-btn--md"
          >
            Confirmar
          </button>
        </footer>
      </div>
    </div>,
    document.body,
  );
}
