import {
  getPapelariaMockupConfig,
  mockupConfigMatchesRequest,
  PAPELARIA_MOCKUP_CONFIG_LIST,
  type PapelariaMockupConfig,
  type PapelariaMockupResolveInput,
} from "@/features/papelaria/mockup";

type DimensionConfig = {
  larguraAbertaMm: number;
  alturaAbertaMm: number;
  larguraFechadaMm?: number;
  alturaFechadaMm?: number;
};

/** Dimensões do produto exibido: fechado quando existir; senão aberto. */
export function resolveProductDimensionsMm(config: DimensionConfig): {
  widthMm: number;
  heightMm: number;
} {
  return {
    widthMm: config.larguraFechadaMm ?? config.larguraAbertaMm,
    heightMm: config.alturaFechadaMm ?? config.alturaAbertaMm,
  };
}

function sameDimensions(a: DimensionConfig, b: DimensionConfig): boolean {
  const left = resolveProductDimensionsMm(a);
  const right = resolveProductDimensionsMm(b);
  return (
    a.larguraAbertaMm === b.larguraAbertaMm &&
    a.alturaAbertaMm === b.alturaAbertaMm &&
    left.widthMm === right.widthMm &&
    left.heightMm === right.heightMm
  );
}

function presetCopiedFrom(config: PapelariaMockupConfig): PapelariaMockupConfig | null {
  const id = config.id?.trim();
  if (!id) return null;
  return PAPELARIA_MOCKUP_CONFIG_LIST.find((preset) => preset.id === id) ?? null;
}

/**
 * Medida exibida na prova.
 * JSON de outro produto, ainda com o tamanho original do preset (ex.: folha A4
 * gravada no Bloco A5), não substitui o tamanho do produto resolvido pelo nome.
 * Tamanho editado no JSON continua valendo.
 */
export function resolveProofMockupDimensionsMm(
  input: PapelariaMockupResolveInput,
): { widthMm: number; heightMm: number } {
  const resolved = getPapelariaMockupConfig(input);
  if (
    resolved.source === "db" &&
    !mockupConfigMatchesRequest(resolved.config, input)
  ) {
    const donor = presetCopiedFrom(resolved.config);
    const preset = getPapelariaMockupConfig({ ...input, mockupConfigJson: null });
    if (donor && preset.source === "preset" && sameDimensions(resolved.config, donor)) {
      return resolveProductDimensionsMm(preset.config);
    }
  }
  return resolveProductDimensionsMm(resolved.config);
}

export function formatDimensionMm(value: number): string {
  if (!Number.isFinite(value) || value <= 0) return "—";
  const rounded = Math.round(value * 10) / 10;
  return Number.isInteger(rounded) ? String(rounded) : String(rounded);
}

export function formatProvaLabel(versao?: string | number | null): string | null {
  if (versao == null) return null;
  const raw = String(versao).trim();
  if (!raw) return null;
  return `Prova ${raw}`;
}
