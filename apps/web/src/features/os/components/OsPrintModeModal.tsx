import { FileText, Printer, X } from "lucide-react";
import { useEffect, useState } from "react";

import {
  DEFAULT_PROVA_FICHA_COR,
  type ProvaFichaCorOptions,
  type ProvaFichaCorTipo,
  type RequisicaoPrintMode,
} from "../utils/requisicaoReportUrl";
import { homeTestIds } from "@/lib/testId";

interface OsPrintModeModalProps {
  open: boolean;
  osLabel?: string;
  onSelect: (
    mode: RequisicaoPrintMode,
    provaCor?: ProvaFichaCorOptions,
  ) => void;
  onClose: () => void;
  provaOnly?: boolean;
}

function CorOptionRow({
  label,
  value,
  onChange,
}: {
  label: string;
  value: ProvaFichaCorTipo;
  onChange: (next: ProvaFichaCorTipo) => void;
}) {
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-sm text-neutral-700">
      <span className="font-medium">{label}:</span>
      <label className="inline-flex cursor-pointer items-center gap-1.5">
        <input
          type="checkbox"
          className="size-4 accent-[#d35400]"
          checked={value === "policromia"}
          onChange={() => onChange("policromia")}
        />
        policromia
      </label>
      <label className="inline-flex cursor-pointer items-center gap-1.5">
        <input
          type="checkbox"
          className="size-4 accent-[#d35400]"
          checked={value === "pb"}
          onChange={() => onChange("pb")}
        />
        PB
      </label>
    </div>
  );
}

export function OsPrintModeModal({
  open,
  osLabel,
  onSelect,
  onClose,
  provaOnly = false,
}: OsPrintModeModalProps) {
  const [provaFichaOpen, setProvaFichaOpen] = useState(false);
  const [provaCor, setProvaCor] = useState<ProvaFichaCorOptions>(
    DEFAULT_PROVA_FICHA_COR,
  );

  useEffect(() => {
    setProvaFichaOpen(open && provaOnly);
    if (!open) setProvaCor(DEFAULT_PROVA_FICHA_COR);
  }, [open, provaOnly]);

  if (!open) {
    return null;
  }

  const handleProvaFichaOk = () => {
    onSelect("prova_ficha", provaCor);
  };

  return (
    <div
      className="fixed inset-0 z-[10005] flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Selecionar tipo de impressão"
      data-testid={homeTestIds.osPrintRoot}
    >
      <div className="relative w-full max-w-md rounded-lg border-t-4 border-primary-green bg-white p-6 text-center shadow-xl">
        <button
          type="button"
          onClick={onClose}
          className="absolute right-3 top-3 text-neutral-500 hover:text-neutral-800"
          aria-label="Fechar"
          data-testid={homeTestIds.osPrintClose}
        >
          <X className="size-5" />
        </button>

        <h3 className="text-lg font-semibold text-primary-green">
          Imprimir Ficha
        </h3>
        {osLabel ? (
          <p className="mt-1 text-sm text-neutral-600">OS {osLabel}</p>
        ) : null}
        <p className="mt-3 text-sm text-neutral-600">
          Selecione o tipo de impressão desejado:
        </p>

        <div className="mt-5 flex flex-col gap-2.5">
          {!provaOnly ? (
            <>
              <button
                type="button"
                onClick={() => onSelect("normal")}
                className="sagra-btn sagra-btn--secondary sagra-btn--lg w-full"
                data-testid={homeTestIds.osPrintConfirm}
              >
                <FileText className="size-5" />
                Ficha OS (Normal)
              </button>
              <button
                type="button"
                onClick={() => onSelect("prova")}
                className="sagra-btn sagra-btn--previa sagra-btn--lg w-full"
              >
                <Printer className="size-5" />
                Ficha de Prévia
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={() => setProvaFichaOpen((prev) => !prev)}
            className="sagra-btn sagra-btn--prova sagra-btn--lg w-full"
            aria-expanded={provaFichaOpen}
          >
            <Printer className="size-5" />
            Ficha de Prova
          </button>

          {provaFichaOpen ? (
            <div className="rounded-lg border border-[#d35400]/30 bg-[#fff8f3] px-3 py-3 text-left">
              <CorOptionRow
                label="Capa"
                value={provaCor.capa}
                onChange={(capa) => setProvaCor((prev) => ({ ...prev, capa }))}
              />
              <div className="mt-2">
                <CorOptionRow
                  label="Miolo"
                  value={provaCor.miolo}
                  onChange={(miolo) =>
                    setProvaCor((prev) => ({ ...prev, miolo }))
                  }
                />
              </div>
              <div className="mt-3 flex justify-center">
                <button
                  type="button"
                  onClick={handleProvaFichaOk}
                  className="sagra-btn sagra-btn--prova sagra-btn--md"
                >
                  OK
                </button>
              </div>
            </div>
          ) : null}
        </div>

        <div className="mt-5">
          <button
            type="button"
            onClick={onClose}
            className="sagra-btn sagra-btn--cancel sagra-btn--md"
          >
            Cancelar
          </button>
        </div>
      </div>
    </div>
  );
}
