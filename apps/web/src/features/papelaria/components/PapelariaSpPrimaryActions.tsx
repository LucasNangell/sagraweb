import { Loader2 } from "lucide-react";

import { isTimbradoA4DigitalProduct } from "../papelariaSession";

type Props = {
  produto: string;
  corelEditMode: boolean;
  disabled: boolean;
  digitalPending: boolean;
  finalizarPending: boolean;
  onTimbradoDigital: () => void;
  onFinalizarCorel: () => void;
};

const buttonClass =
  "inline-flex items-center gap-1.5 rounded-md bg-secondary-blue px-3 py-1.5 text-xs font-semibold text-white hover:bg-secondary-blue/90 disabled:cursor-not-allowed disabled:opacity-55";

export function PapelariaSpPrimaryActions({
  produto,
  corelEditMode,
  disabled,
  digitalPending,
  finalizarPending,
  onTimbradoDigital,
  onFinalizarCorel,
}: Props) {
  const isDigital = isTimbradoA4DigitalProduct(produto);
  if (!isDigital && !corelEditMode) return null;

  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {isDigital ? (
        <button type="button" className={buttonClass} disabled={disabled || digitalPending} onClick={onTimbradoDigital}>
          {digitalPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
          Timbrado Digital
        </button>
      ) : null}
      {corelEditMode ? (
        <button type="button" className={buttonClass} disabled={disabled || finalizarPending} onClick={onFinalizarCorel}>
          {finalizarPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
          Finalizar
        </button>
      ) : null}
    </div>
  );
}
