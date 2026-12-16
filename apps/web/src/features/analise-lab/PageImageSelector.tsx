import { useId } from "react";
import type { LabPageImageMode } from "./analiseLabViewPrefs";

export function PageImageSelector({ value, onChange }: {
  value: LabPageImageMode;
  onChange: (mode: LabPageImageMode) => void;
}) {
  const name = useId();
  return (
    <div
      role="radiogroup"
      aria-label="Imagem da página"
      className="inline-flex h-7 shrink-0 rounded-full border border-sagra-border bg-neutral-100 p-0.5"
    >
      <div className="relative grid grid-cols-2">
        <span
          aria-hidden
          className={`absolute inset-y-0 left-0 w-1/2 rounded-full bg-primary-green shadow-sm transition-transform duration-200 motion-reduce:transition-none ${value === "cropped" ? "translate-x-full" : "translate-x-0"}`}
        />
        {(["original", "cropped"] as const).map((mode) => (
          <label key={mode} className="relative cursor-pointer">
            <input
              type="radio"
              name={name}
              value={mode}
              checked={value === mode}
              onChange={() => onChange(mode)}
              className="peer sr-only"
            />
            <span className="flex h-full items-center justify-center rounded-full px-2 text-xs font-medium text-neutral-700 peer-checked:text-white peer-focus-visible:ring-2 peer-focus-visible:ring-primary-green peer-focus-visible:ring-offset-2">
              {mode === "original" ? "Original" : "Recortada"}
            </span>
          </label>
        ))}
      </div>
    </div>
  );
}
