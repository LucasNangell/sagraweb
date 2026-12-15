import { useState } from "react";
import type { AnaliseLabCropScope } from "@/api/analiseLab";
import { emptyCropSides, type CropSidesMm } from "@/api/provaWeb";
import { CROP_SCOPE_LABELS } from "./analiseLabFontes";

const sides = [
  ["top", "Superior"], ["right", "Direita"], ["bottom", "Inferior"], ["left", "Esquerda"],
] as const;
const scopes = ["page", "file", "component", "all"] as const;

interface Props {
  source: string;
  page: number;
  widthMm: number;
  heightMm: number;
  initialCrop?: CropSidesMm | null;
  saving: boolean;
  onApply: (crop: CropSidesMm, scope: AnaliseLabCropScope, remover?: boolean) => void;
  onCancel: () => void;
}

export function AnaliseLabVisualCropPanel(props: Props) {
  const [crop, setCrop] = useState(props.initialCrop ?? emptyCropSides());
  const [scope, setScope] = useState<AnaliseLabCropScope>("page");
  const valid = sides.every(([side]) => Number.isFinite(crop[side]) && crop[side] >= 0)
    && props.widthMm - crop.left - crop.right >= 5
    && props.heightMm - crop.top - crop.bottom >= 5;
  const insets = [crop.top / props.heightMm, crop.right / props.widthMm,
    crop.bottom / props.heightMm, crop.left / props.widthMm].map((value) => `${value * 100}%`);

  return (
    <div className="grid gap-2 rounded border border-sagra-border bg-white p-3">
      <div className="flex flex-wrap items-center gap-2">
        <label className="text-sm">Escopo{" "}
          <select value={scope} onChange={(event) => setScope(event.target.value as AnaliseLabCropScope)}>
            {scopes.map((value) => <option key={value} value={value}>{CROP_SCOPE_LABELS[value]}</option>)}
          </select>
        </label>
        <span className="text-sm">Página de origem {props.page}</span>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {sides.map(([side, label]) => (
          <label key={side} className="text-sm">{label} (mm)
            <input type="number" step="0.1" min="0" className="block w-full rounded border px-2 py-1"
              value={crop[side]} onChange={(event) => setCrop({ ...crop, [side]: Number(event.target.value) })} />
          </label>
        ))}
      </div>
      <div className="mx-auto bg-neutral-200">
        <img src={props.source} alt={`Prévia da página ${props.page}`} className="block max-h-52 max-w-full"
          style={valid ? { clipPath: `inset(${insets.join(" ")})` } : undefined} />
      </div>
      {!valid ? <p role="alert" className="text-sm text-sagra-danger">A área útil precisa medir pelo menos 5 mm em cada eixo.</p> : null}
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="sagra-btn sagra-btn--outline" onClick={props.onCancel}>Cancelar</button>
        <button type="button" disabled={props.saving} className="sagra-btn sagra-btn--outline"
          onClick={() => props.onApply(emptyCropSides(), "page")}>Sem corte nesta página</button>
        <button type="button" disabled={props.saving} className="sagra-btn sagra-btn--outline"
          onClick={() => props.onApply(crop, scope, true)}>Remover ajuste deste escopo</button>
        <button type="button" disabled={props.saving || !valid} className="sagra-btn sagra-btn--primary"
          onClick={() => props.onApply(crop, scope)}>Aplicar crop</button>
      </div>
    </div>
  );
}
