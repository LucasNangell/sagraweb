import { useEffect, useMemo, useState } from "react";

import type {
  AnaliseLabComponente,
  AnaliseLabCropScope,
} from "@/api/analiseLab";
import {
  analiseLabSourcePdfUrl,
  fetchAnaliseLabCropMeta,
} from "@/api/analiseLab";
import {
  emptyCropSides,
  type CropSidesMm,
  type ProvaWebCapaCrop,
  type ProvaWebCropJson,
} from "@/api/provaWeb";
import { defaultCapaCrop, ProvaWebCoverWizard } from "@/features/prova-web/ProvaWebCoverWizard";
import { ProvaWebCropPanel } from "@/features/prova-web/ProvaWebCropPanel";
import { coverSpreadTargetMm } from "@/features/prova-web/provaWebCenteredCrop";
import type { ProvaWebCropSource } from "@/features/prova-web/provaWebCropSource";

import { CROP_SCOPE_LABELS, resolveLabPageCrop } from "./analiseLabFontes";

interface AnaliseLabCropToolPanelProps {
  ano: number;
  osId: number;
  sourcePath: string;
  sourcePage: number;
  sequencePage?: number | null;
  componente: AnaliseLabComponente | string;
  isSpreadHalf?: boolean;
  initialCrop?: CropSidesMm;
  cropJson: ProvaWebCropJson | null;
  modo: "unico" | "capa_miolo" | string;
  capaPath: string | null;
  mioloPath: string | null;
  formato?: string | null;
  formatoAlturaMm?: number | null;
  formatoLarguraMm?: number | null;
  saving?: boolean;
  onApply: (payload: {
    crop: CropSidesMm;
    scope: AnaliseLabCropScope;
    path: string;
    sourcePage: number;
    sequencePage?: number | null;
    componente: string;
    capa?: ProvaWebCapaCrop | null;
    remover?: boolean;
  }) => void;
}

export function AnaliseLabCropToolPanel({
  ano,
  osId,
  sourcePath,
  sourcePage,
  sequencePage = null,
  componente,
  isSpreadHalf = false,
  cropJson,
  initialCrop,
  modo,
  capaPath,
  mioloPath,
  formato = null,
  formatoAlturaMm = null,
  formatoLarguraMm = null,
  saving = false,
  onApply,
}: AnaliseLabCropToolPanelProps) {
  const cropSource = useMemo<ProvaWebCropSource>(
    () => ({
      keyPrefix: "analise-lab-crop-meta",
      pdfUrl: (relativePath) => analiseLabSourcePdfUrl(ano, osId, relativePath),
      fetchMeta: (relativePath, opts) =>
        fetchAnaliseLabCropMeta(ano, osId, relativePath, opts),
    }),
    [ano, osId],
  );

  const isCapaContext = String(componente) === "Capa";
  const isMioloContext = String(componente) === "Miolo";

  const [crop, setCrop] = useState<CropSidesMm>(() =>
    initialCrop ?? resolveLabPageCrop(cropJson, {
      path: sourcePath,
      sourcePage,
      componente,
      sequencePage,
    }),
  );
  const [scope, setScope] = useState<AnaliseLabCropScope>("page");
  const [capa, setCapa] = useState<ProvaWebCapaCrop>(() =>
    cropJson?.capa
      ? { ...defaultCapaCrop("pages"), ...cropJson.capa, ...(isCapaContext && initialCrop ? { crop: initialCrop } : {}) }
      : defaultCapaCrop("pages"),
  );
  const [pageIndex, setPageIndex] = useState(Math.max(0, sourcePage - 1));

  useEffect(() => {
    setCrop(
      initialCrop ?? resolveLabPageCrop(cropJson, {
        path: sourcePath,
        sourcePage,
        componente,
        sequencePage,
      }),
    );
    setPageIndex(Math.max(0, sourcePage - 1));
    setCapa(
      cropJson?.capa
        ? { ...defaultCapaCrop("pages"), ...cropJson.capa, ...(isCapaContext && initialCrop ? { crop: initialCrop } : {}) }
        : defaultCapaCrop("pages"),
    );
  }, [componente, cropJson, sequencePage, sourcePage, sourcePath, initialCrop, isCapaContext]);

  useEffect(() => {
    if (scope === "miolo_central" && !isMioloContext) {
      setScope("page");
    }
  }, [isMioloContext, scope]);

  const scopes: AnaliseLabCropScope[] =
    modo === "capa_miolo" && isMioloContext
      ? ["page", "file", "component", "miolo_central", "all"]
      : ["page", "file", "component", "all"];
  const showCover = modo === "capa_miolo" && Boolean(capaPath);
  /** No contexto capa, o crop mm vem só do CoverWizard. */
  const showMainCropPanel = !showCover || !isCapaContext;
  // Capa aberta: «Centralizar no formato» mira o tamanho da folha aberta (faces + lombada + orelhas).
  const coverSpread =
    (isCapaContext || isSpreadHalf) && capa.layout === "spread";
  const spreadTarget =
    coverSpread && formatoLarguraMm && formatoAlturaMm
      ? coverSpreadTargetMm({
          faceWidthMm: formatoLarguraMm,
          faceHeightMm: formatoAlturaMm,
          lombadaMm: capa.lombadaMm ?? 0,
          orelhaEsquerdaMm: capa.orelhaEsquerdaMm ?? 0,
          orelhaDireitaMm: capa.orelhaDireitaMm ?? 0,
        })
      : null;

  return (
    <div className="max-h-[46vh] overflow-y-auto border-b border-sagra-border bg-white px-3 py-2">
      {isSpreadHalf ? (
        <p className="mb-2 text-[11px] text-amber-800">
          O corte desta face vale para a folha inteira da capa no PDF de origem.
        </p>
      ) : null}
      {showMainCropPanel ? (
        <ProvaWebCropPanel
          ano={ano}
          osId={osId}
          relativePath={sourcePath}
          title={`Corte — ${componente}`}
          crop={crop}
          onChange={setCrop}
          pageIndex={pageIndex}
          onPageIndexChange={setPageIndex}
          autoSeedCrop={false}
          formatoLabel={formato}
          formatoLarguraMm={formatoLarguraMm}
          formatoAlturaMm={formatoAlturaMm}
          seedTargetWidthMm={spreadTarget?.w ?? null}
          seedTargetHeightMm={spreadTarget?.h ?? null}
          coverGuides={
            coverSpread
              ? {
                  lombadaMm: capa.lombadaMm ?? 0,
                  orelhaEsquerdaMm: capa.orelhaEsquerdaMm ?? 0,
                  orelhaDireitaMm: capa.orelhaDireitaMm ?? 0,
                }
              : undefined
          }
          cropSource={cropSource}
        />
      ) : null}

      {showMainCropPanel ? (
        <fieldset className="mt-3">
          <legend className="text-[11px] font-semibold uppercase tracking-wide text-neutral-600">
            Aplicar em
          </legend>
          <div className="mt-1 flex flex-wrap gap-2">
            {scopes.map((id) => (
              <label
                key={id}
                className={
                  scope === id
                    ? "inline-flex cursor-pointer items-center gap-1.5 rounded border border-primary-green bg-primary-green/10 px-2 py-1 text-[11px] text-primary-green"
                    : "inline-flex cursor-pointer items-center gap-1.5 rounded border border-sagra-border px-2 py-1 text-[11px]"
                }
              >
                <input
                  type="radio"
                  name="lab-crop-scope"
                  className="sr-only"
                  checked={scope === id}
                  onChange={() => setScope(id)}
                />
                {CROP_SCOPE_LABELS[id]}
              </label>
            ))}
          </div>
          {scope === "miolo_central" ? (
            <p className="mt-1.5 text-[11px] text-neutral-600">
              Recorta a margem da lombada: esquerda nas páginas ímpares do miolo
              concatenado, direita nas pares. Topo e base valem para todas.
            </p>
          ) : null}
        </fieldset>
      ) : null}

      {showCover ? (
        <details
          className={
            showMainCropPanel
              ? "mt-3 rounded border border-sagra-border p-2"
              : "rounded border border-sagra-border p-2"
          }
          open={isCapaContext || undefined}
        >
          <summary className="cursor-pointer text-[11px] font-semibold text-neutral-700">
            Configuração da capa
          </summary>
          <div className="mt-2">
            <ProvaWebCoverWizard
              ano={ano}
              osId={osId}
              capaPath={capaPath || sourcePath}
              mioloPath={mioloPath}
              mioloCrop={
                isMioloContext ? crop : (cropJson?.miolo ?? emptyCropSides())
              }
              value={capa}
              onChange={setCapa}
              formatoLabel={formato}
              formatoLarguraMm={formatoLarguraMm}
              formatoAlturaMm={formatoAlturaMm}
              cropSource={cropSource}
              preserveInitialConfig
              hideCropPanel={isMioloContext}
            />
          </div>
        </details>
      ) : null}

      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <button type="button" disabled={saving} className="sagra-btn sagra-btn--outline sagra-btn--md"
          onClick={() => onApply({ crop, scope, path: sourcePath, sourcePage, sequencePage, componente, remover: true })}>
          Remover ajuste deste escopo
        </button>
        <button
          type="button"
          disabled={saving}
          onClick={() => {
            const applyCrop =
              isCapaContext && showCover
                ? (capa.crop ?? emptyCropSides())
                : crop;
            // Respeita o escopo escolhido pelo usuário (não força component na capa).
            const applyScope: AnaliseLabCropScope = scope;
            // Só envia capa no contexto capa, ou se layout/lombada/crop da capa
            // mudaram de fato (normalizado). Enviar capa em todo apply do miolo
            // fazia o backend cair em regen completa.
            const prevCapa = {
              ...defaultCapaCrop(
                (cropJson?.capa?.layout as "pages" | "spread" | undefined) ||
                  "pages",
              ),
              ...(cropJson?.capa ?? {}),
            };
            const capaSnapshot = (c: typeof capa) =>
              JSON.stringify({
                layout: c.layout,
                lombadaMm: c.lombadaMm ?? 0,
                orelhaEsquerdaMm: c.orelhaEsquerdaMm ?? 0,
                orelhaDireitaMm: c.orelhaDireitaMm ?? 0,
                sheets: c.sheets ?? [],
                crop: c.crop ?? emptyCropSides(),
              });
            const capaChanged =
              showCover && capaSnapshot(capa) !== capaSnapshot(prevCapa);
            onApply({
              crop: applyCrop,
              scope: applyScope,
              path: sourcePath,
              sourcePage,
              sequencePage,
              componente,
              capa:
                showCover && (isCapaContext || capaChanged) ? capa : null,
            });
          }}
          className="sagra-btn sagra-btn--secondary sagra-btn--md"
        >
          {saving ? "Aplicando…" : "Aplicar corte"}
        </button>
      </div>
    </div>
  );
}
