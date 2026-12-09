import { cn } from "@sagra/ui";
import { Star } from "lucide-react";

import type { PapelariaPartido } from "@/api/adminSystem";
import { apiUrl } from "@/api/client";
import {
  LOGO_PARTIDO_ALTURA_MAX_PT,
  LOGO_PARTIDO_ALTURA_MIN_PT,
  LOGO_PARTIDO_ALTURA_PADRAO_PT,
  mmParaPt,
  ptParaMm,
} from "@/features/papelaria/papelariaCamposExtras";

/** Partido do solicitante (resolvido pelo campo «partido») com suas logos. */
export type PartidoPrevia = Pick<PapelariaPartido, "chave" | "sigla" | "nome" | "logos">;

const ALTURA_MIN_MM = Math.ceil(ptParaMm(LOGO_PARTIDO_ALTURA_MIN_PT) * 10) / 10;
const ALTURA_MAX_MM = Math.floor(ptParaMm(LOGO_PARTIDO_ALTURA_MAX_PT));

/** Altura (pt) limitada ao intervalo aceito pelo servidor. */
export function limitarAlturaLogoPt(pt: number): number {
  if (!Number.isFinite(pt)) return LOGO_PARTIDO_ALTURA_PADRAO_PT;
  return Math.min(LOGO_PARTIDO_ALTURA_MAX_PT, Math.max(LOGO_PARTIDO_ALTURA_MIN_PT, pt));
}

/** Logo escolhida (se for do partido) ou a padrão. */
export function logoEfetivaId(partido: PartidoPrevia | null | undefined, logoId: string | null): string | null {
  const logos = partido?.logos ?? [];
  if (logoId && logos.some((l) => l.id === logoId)) return logoId;
  return logos.find((l) => l.padrao)?.id ?? logos[0]?.id ?? null;
}

/**
 * Escolha do modelo de logo do partido e da altura (mm). Usado ao criar o
 * extra (menu de contexto) e ao editá-lo (clique na logo da prévia).
 */
export function PapelariaPartidoLogoEditor({
  partido,
  logoId,
  onLogoId,
  alturaPt,
  onAlturaPt,
  className,
}: {
  partido: PartidoPrevia | null | undefined;
  logoId: string | null;
  onLogoId: (id: string | null) => void;
  alturaPt: number;
  onAlturaPt: (pt: number) => void;
  className?: string;
}) {
  const ativo = logoEfetivaId(partido, logoId);
  const alturaMm = Number(ptParaMm(alturaPt).toFixed(1));
  return (
    <div className={cn("space-y-2", className)} data-testid="papelaria-partido-logo-editor">
      {partido ? (
        <>
          <p className="text-[11px] text-neutral-600">
            Partido do solicitante: <strong>{partido.sigla}</strong>
            {partido.nome ? <span className="text-neutral-400"> · {partido.nome}</span> : null}
          </p>
          {partido.logos.length ? (
            <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label={`Modelos de logo do ${partido.sigla}`}>
              {partido.logos.map((l) => (
                <button
                  key={l.id}
                  type="button"
                  role="radio"
                  aria-checked={ativo === l.id}
                  aria-label={`Logo ${l.rotulo}`}
                  title={l.padrao ? `${l.rotulo} (padrão)` : l.rotulo}
                  data-testid={`papelaria-partido-logo-${l.id}`}
                  className={cn(
                    "relative flex w-[4.5rem] flex-col items-center gap-0.5 rounded-md border p-1 text-[9px] text-neutral-600",
                    ativo === l.id
                      ? "border-secondary-blue bg-secondary-blue/5 ring-1 ring-secondary-blue"
                      : "border-sagra-border bg-white hover:border-secondary-blue/60",
                  )}
                  onClick={() => onLogoId(l.padrao ? null : l.id)}
                >
                  <img src={apiUrl(l.url)} alt="" className="h-11 w-full object-contain" />
                  <span className="w-full truncate text-center">{l.rotulo}</span>
                  {l.padrao ? (
                    <Star className="absolute right-0.5 top-0.5 size-2.5 fill-amber-400 text-amber-400" aria-hidden />
                  ) : null}
                </button>
              ))}
            </div>
          ) : (
            <p className="text-[11px] text-amber-700">
              {partido.sigla} não tem logo cadastrada (Configurações › Redes sociais).
            </p>
          )}
        </>
      ) : (
        <p className="text-[11px] text-amber-700">
          Informe no campo Partido um partido cadastrado em Configurações › Redes sociais.
        </p>
      )}
      <label className="inline-flex h-7 items-center gap-1.5">
        <span className="text-[10px] font-semibold uppercase tracking-wide text-neutral-500">Altura</span>
        <input
          type="number"
          min={ALTURA_MIN_MM}
          max={ALTURA_MAX_MM}
          step={0.5}
          value={alturaMm}
          aria-label="Altura da logo do partido (mm)"
          data-testid="papelaria-partido-altura"
          className="h-7 w-16 rounded-md border border-sagra-border bg-white px-1.5 text-xs tabular-nums text-neutral-800 outline-none focus:border-secondary-blue focus:ring-1 focus:ring-secondary-blue/30"
          onChange={(e) => {
            const mm = Number(e.target.value);
            if (Number.isFinite(mm) && mm > 0) onAlturaPt(limitarAlturaLogoPt(mmParaPt(mm)));
          }}
        />
        <span className="text-[10px] text-neutral-400">mm</span>
      </label>
    </div>
  );
}
