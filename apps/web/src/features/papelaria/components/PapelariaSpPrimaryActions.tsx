import { Loader2 } from "lucide-react";

type Props = {
  corelEditMode: boolean;
  disabled: boolean;
  finalizarPending: boolean;
  onFinalizarCorel: () => void;
};

const buttonClass =
  "inline-flex items-center gap-1.5 rounded-md bg-secondary-blue px-3 py-1.5 text-xs font-semibold text-white hover:bg-secondary-blue/90 disabled:cursor-not-allowed disabled:opacity-55";

/** Ações fora do menu de contexto da lista: só "Finalizar" a edição aberta no Corel. */
export function PapelariaSpPrimaryActions({
  corelEditMode,
  disabled,
  finalizarPending,
  onFinalizarCorel,
}: Props) {
  if (!corelEditMode) return null;

  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" className={buttonClass} disabled={disabled || finalizarPending} onClick={onFinalizarCorel}>
        {finalizarPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
        Finalizar
      </button>
    </div>
  );
}
