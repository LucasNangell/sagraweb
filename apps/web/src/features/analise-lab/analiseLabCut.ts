import type { ProvaWebCapaCrop, ProvaWebCropJson, ProvaWebPageMeta } from "@/api/provaWeb";
import { centeredCropMm, fitCoverSpreadTargetMm } from "../prova-web/provaWebCenteredCrop";
import { normalizeRelPath, pageCropKey, resolveLabPageCrop } from "./analiseLabFontes";
import { roleToComponente } from "./analiseLabComponente";

export type Format = { width: number; height: number };

export function mediaSize(page: ProvaWebPageMeta): Format {
  return {
    width: (page.masterWidthPt || page.widthPt) * 25.4 / 72,
    height: (page.masterHeightPt || page.heightPt) * 25.4 / 72,
  };
}

export function looksLikeSpread(page: ProvaWebPageMeta, format: Format) {
  const { width, height } = mediaSize(page);
  if (!format.width || !format.height) return width / height >= 1.35;
  return ([[format.width, format.height], [format.height, format.width]] as const).some(
    ([w, h]) => width >= w * 1.95 && height >= h - 0.5 && height <= h * 1.3,
  );
}

export function automaticCut(page: ProvaWebPageMeta, format: Format, cover?: ProvaWebCapaCrop) {
  const { width, height } = mediaSize(page);
  const trim = page.trim;
  if (trim && width - trim.left - trim.right >= 5 && height - trim.top - trim.bottom >= 5) {
    return { ...trim, source: "trimbox" };
  }
  if (!format.width || !format.height) return null;
  if (cover?.layout === "spread") {
    const target = fitCoverSpreadTargetMm({
      faceWidthMm: format.width, faceHeightMm: format.height,
      lombadaMm: cover.lombadaMm,
      orelhaEsquerdaMm: cover.orelhaEsquerdaMm ?? 0,
      orelhaDireitaMm: cover.orelhaDireitaMm ?? 0,
    }, width, height);
    if (target.w > width + 0.05 || target.h > height + 0.05) return null;
    return centeredCropMm(width, height, target.w, target.h);
  }
  return centeredCropMm(width, height, format.width, format.height);
}

export function projectLabPages(
  pages: ProvaWebPageMeta[], settings: ProvaWebCropJson | null, modo: string, format: Format,
) {
  const projected: ProvaWebPageMeta[] = [];
  for (const page of pages) {
    const previous = projected.at(-1);
    if (page.blank) {
      projected.push(previous ? { ...page, widthPt: previous.widthPt, heightPt: previous.heightPt } : page);
      continue;
    }
    const component = page.componente || roleToComponente(page.role, modo);
    const cover = component === "Capa" ? settings?.capa : undefined;
    const path = page.sourcePath ?? "";
    const sourcePage = page.sourcePage ?? 1;
    const saved = resolveLabPageCrop(settings, {
      path, sourcePage, componente: component, sequencePage: page.sourceSequence,
    });
    const explicit = settings?.lab?.pages?.[pageCropKey(path, sourcePage)]
      || settings?.lab?.files?.[normalizeRelPath(path)] || settings?.lab?.all
      || saved.source === "lab-manual" || saved.top || saved.bottom || saved.left || saved.right;
    if (explicit && (page.visualCrop || !page.masterWidthPt || !page.masterHeightPt)) {
      projected.push({ ...page, crop: saved });
      continue;
    }
    const crop = explicit ? saved : automaticCut(page, format, cover);
    if (!crop) {
      projected.push({ ...page, crop: page.crop ?? saved });
      continue;
    }
    const { width, height } = mediaSize(page);
    let x = crop.left;
    let end = width - crop.right;
    if (cover?.layout === "spread") {
      const side = page.spreadSide ?? (["cover-back", "cover-front-inside"].includes(page.role) ? "left" : "right");
      if (side === "left") {
        x += cover.orelhaEsquerdaMm ?? 0;
        end = (width - cover.lombadaMm) / 2;
      } else {
        x = (width + cover.lombadaMm) / 2;
        end -= cover.orelhaDireitaMm ?? 0;
      }
    }
    const h = height - crop.top - crop.bottom;
    if (end - x < 5 || h < 5) {
      projected.push(page);
      continue;
    }
    projected.push({
      ...page, crop, masterWidthPt: page.masterWidthPt || page.widthPt,
      masterHeightPt: page.masterHeightPt || page.heightPt,
      widthPt: (end - x) * 72 / 25.4, heightPt: h * 72 / 25.4,
      visualCrop: [x / width, crop.top / height, (end - x) / width, h / height],
    });
  }
  return projected;
}
