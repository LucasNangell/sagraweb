import { useId } from "react";

import type { AnaliseLabMarkCor } from "@/api/analiseLab";

import { COLOR_OPTIONS, labelCor } from "./analiseLabLabels";
import { MARK_HALO, markCorToHex } from "./analiseLabMarkColor";

interface AnaliseLabColorSwatchesProps {
  value: string;
  onChange: (cor: AnaliseLabMarkCor) => void;
  disabled?: boolean;
}

/** Seletor único de cor das marcas (rádios nativos: setas do teclado e leitor de tela de graça). */
export function AnaliseLabColorSwatches({
  value,
  onChange,
  disabled = false,
}: AnaliseLabColorSwatchesProps) {
  const name = useId();
  return (
    <div
      role="radiogroup"
      aria-label="Cor da marca"
      className="flex items-center gap-1"
    >
      {COLOR_OPTIONS.map((c) => (
        <label key={c} title={labelCor(c)} className="relative inline-flex">
          <input
            type="radio"
            name={name}
            value={c}
            checked={value === c}
            disabled={disabled}
            onChange={() => onChange(c)}
            aria-label={labelCor(c)}
            className="peer sr-only"
          />
          <span
            aria-hidden
            className="size-6 cursor-pointer rounded-full ring-offset-1 transition peer-checked:ring-2 peer-checked:ring-neutral-900 peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-primary-green peer-disabled:cursor-not-allowed peer-disabled:opacity-50"
            style={{
              backgroundColor: markCorToHex(c),
              boxShadow: `inset 0 0 0 1.5px ${MARK_HALO}`,
            }}
          />
        </label>
      ))}
    </div>
  );
}
