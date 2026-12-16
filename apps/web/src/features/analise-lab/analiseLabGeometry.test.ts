import { describe, expect, it } from "vitest";

import {
  clamp,
  cropBoxInOriginalPx,
  cutBoundsMm,
  markCropFrame,
  distanceMm,
  faixaFromDrag,
  formatMm,
  mmPerPx,
  mirrorEdge,
  pageSizeMm,
  ptToMm,
  pxPerMm,
  resolveMarkGeometry,
  sangriaAllRects,
  sangriaFromDrag,
  shouldMirrorMark,
} from "./analiseLabGeometry";

describe("analiseLabGeometry", () => {
  it("mede o offset para dentro das quatro linhas de corte, mesmo com margens diferentes", () => {
    const crop = { left: 3, right: 8, top: 5, bottom: 2 };
    expect(cutBoundsMm(200, 300, crop, 7)).toEqual({ left: 10, right: 185, top: 12, bottom: 291 });
    expect(cutBoundsMm(200, 300, null, 7)).toEqual({ left: 7, right: 193, top: 7, bottom: 293 });
  });

  it("preserva a distância ao corte ao ajustar e espelhar a marca de offset", () => {
    const mark = {
      pagina: 1, tipo: "offset_corte", espelhar: true, paginaOrigem: 1,
      geometria: { edge: "left", offsetMm: 7, originLeftMm: 0, originRightMm: 0 },
    };
    const frame = { originLeftMm: 3, originTopMm: 5, originRightMm: 8, originBottomMm: 2 };
    expect(resolveMarkGeometry(mark, 1, 189, frame)).toMatchObject({ edge: "left", offsetMm: 7 });
    expect(resolveMarkGeometry(mark, 2, 189, frame)).toMatchObject({ edge: "right", offsetMm: 7 });
  });

  it("mantém a marca ancorada na mestra quando o crop muda", () => {
    const mark = {
      pagina: 1, tipo: "ponto",
      geometria: { xMm: 12, yMm: 20, originLeftMm: 5, originTopMm: 4 },
    };
    expect(resolveMarkGeometry(mark, 1, 180, {
      originLeftMm: 10, originTopMm: 0, originRightMm: 0, originBottomMm: 0,
    })).toMatchObject({ xMm: 7, yMm: 24 });
    expect(resolveMarkGeometry(mark, 1, 200, {
      originLeftMm: 0, originTopMm: 0, originRightMm: 0, originBottomMm: 0,
    })).toMatchObject({ xMm: 17, yMm: 24 });
  });

  it("sangriaAllRects forma moldura fechada nos cantos", () => {
    // 100 × 200 mm renderizados 1 px/mm, sangria de 5 mm.
    const rects = sangriaAllRects(5, 100, 200, 100, 200, 1, 1);
    expect(rects.map((r) => r.edge)).toEqual([
      "top",
      "right",
      "bottom",
      "left",
    ]);
    const [top, right, bottom, left] = rects;
    expect(top).toMatchObject({ x: -5, y: -5, width: 110, height: 5 });
    expect(right).toMatchObject({ x: 100, y: -5, width: 5, height: 210 });
    expect(bottom).toMatchObject({ x: -5, y: 200, width: 110, height: 5 });
    expect(left).toMatchObject({ x: -5, y: -5, width: 5, height: 210 });
    expect(sangriaAllRects(0, 100, 200, 100, 200, 1, 1)).toEqual([]);
  });

  it("converts pt to mm", () => {
    expect(ptToMm(72)).toBeCloseTo(25.4, 5);
  });

  it("derives page size in mm", () => {
    const size = pageSizeMm(210 * (72 / 25.4), 297 * (72 / 25.4));
    expect(size.widthMm).toBeCloseTo(210, 1);
    expect(size.heightMm).toBeCloseTo(297, 1);
  });

  it("computes pxPerMm and mmPerPx consistently", () => {
    const ratio = pxPerMm(420, 210);
    expect(ratio).toBeCloseTo(2, 5);
    expect(mmPerPx(420, 210)).toBeCloseTo(0.5, 5);
  });

  it("computes distance and clamps", () => {
    expect(distanceMm(0, 0, 3, 4)).toBeCloseTo(5, 5);
    expect(clamp(15, 0, 10)).toBe(10);
    expect(formatMm(7.25)).toBe("7.3 mm");
  });

  it("mirrors left/right edges and keeps all/top/bottom", () => {
    expect(mirrorEdge("left")).toBe("right");
    expect(mirrorEdge("right")).toBe("left");
    expect(mirrorEdge("top")).toBe("top");
    expect(mirrorEdge("all")).toBe("all");
  });

  it("mirrors faixa and retangulo when parity differs", () => {
    const faixa = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 3,
      tipo: "faixa",
      geometria: { edge: "right", fromMm: 0, toMm: 10 },
    };
    expect(shouldMirrorMark(faixa, 3)).toBe(false);
    expect(shouldMirrorMark(faixa, 4)).toBe(true);
    expect(resolveMarkGeometry(faixa, 4, 210).edge).toBe("left");

    const bySpec = {
      pagina: 1,
      espelhar: true,
      paginaOrigem: 1,
      tipo: "faixa",
      geometria: { edge: "left", fromMm: 0, toMm: 10 },
    };
    expect(shouldMirrorMark(bySpec, 2)).toBe(true);
    expect(resolveMarkGeometry(bySpec, 2, 210).edge).toBe("right");

    const rect = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 1,
      tipo: "retangulo",
      geometria: { xMm: 10, yMm: 5, wMm: 20, hMm: 8 },
    };
    expect(resolveMarkGeometry(rect, 2, 200).xMm).toBe(170);
    expect(resolveMarkGeometry(rect, 1, 200).xMm).toBe(10);

    const seta = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 1,
      tipo: "seta",
      geometria: { x1Mm: 10, y1Mm: 5, x2Mm: 40, y2Mm: 8 },
    };
    expect(resolveMarkGeometry(seta, 2, 200).x1Mm).toBe(190);
    expect(resolveMarkGeometry(seta, 2, 200).x2Mm).toBe(160);

    const livre = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 1,
      tipo: "livre",
      geometria: { points: [[10, 5], [40, 8]] },
    };
    expect(resolveMarkGeometry(livre, 2, 200).points).toEqual([
      [190, 5],
      [160, 8],
    ]);
  });

  it("does not mirror when paginaOrigem is missing or zero", () => {
    const legacy = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 0,
      tipo: "retangulo",
      geometria: { xMm: 10, yMm: 5, wMm: 20, hMm: 8 },
    };
    expect(shouldMirrorMark(legacy, 1)).toBe(false);
    expect(shouldMirrorMark(legacy, 2)).toBe(false);
    expect(resolveMarkGeometry(legacy, 2, 200).xMm).toBe(10);
  });

  it("keeps drawn-page geometry as reference for opposite-parity pages only", () => {
    const rect = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 4,
      tipo: "retangulo",
      geometria: { xMm: 10, yMm: 5, wMm: 20, hMm: 8 },
    };
    expect(shouldMirrorMark(rect, 4)).toBe(false);
    expect(shouldMirrorMark(rect, 3)).toBe(true);
    expect(resolveMarkGeometry(rect, 4, 200).xMm).toBe(10);
    expect(resolveMarkGeometry(rect, 3, 200).xMm).toBe(170);
  });

  it("converts drag interval to faixa De/Até by edge", () => {
    expect(faixaFromDrag("left", 5, 15, 210, 297)).toEqual({
      fromMm: 5,
      toMm: 15,
    });
    expect(faixaFromDrag("right", 200, 210, 210, 297)).toEqual({
      fromMm: 0,
      toMm: 10,
    });
    expect(faixaFromDrag("top", 0, 12, 210, 297)).toEqual({
      fromMm: 0,
      toMm: 12,
    });
    expect(faixaFromDrag("bottom", 287, 297, 210, 297)).toEqual({
      fromMm: 0,
      toMm: 10,
    });
    expect(faixaFromDrag("left", 10, 10.2, 210, 297)).toBeNull();
  });

  it("builds outside-only sangria from along-edge drag", () => {
    expect(sangriaFromDrag("left", 5, 40, 120, 210, 297)).toEqual({
      fromMm: -5,
      toMm: 0,
      alongFromMm: 40,
      alongToMm: 120,
    });
    expect(sangriaFromDrag("top", 3, 10, 80, 210, 297)?.fromMm).toBe(-3);
    expect(sangriaFromDrag("left", 5, 10, 10.2, 210, 297)).toBeNull();
  });

  it("mirrors sangria edge left/right keeping along span", () => {
    const mark = {
      pagina: 0,
      espelhar: true,
      paginaOrigem: 1,
      tipo: "sangria",
      geometria: {
        edge: "left",
        fromMm: -5,
        toMm: 0,
        alongFromMm: 40,
        alongToMm: 120,
      },
    };
    expect(shouldMirrorMark(mark, 1)).toBe(false);
    expect(shouldMirrorMark(mark, 2)).toBe(true);
    expect(resolveMarkGeometry(mark, 2, 210).edge).toBe("right");
    expect(resolveMarkGeometry(mark, 2, 210).alongFromMm).toBe(40);
  });
});

describe("marcas nos modos original e recortado", () => {
  // OS 1965/2026: mestra 665,62 × 912,24 pt, recorte trimbox de 12,41 mm por lado.
  const page = {
    masterWidthPt: 665.62,
    masterHeightPt: 912.24,
    crop: { top: 12.41, right: 12.41, bottom: 12.41, left: 12.41 },
  };

  it("usa os insets do recorte do arquivo quando não há recorte visual", () => {
    expect(markCropFrame(page)).toEqual({
      originLeftMm: 12.41,
      originTopMm: 12.41,
      originRightMm: 12.41,
      originBottomMm: 12.41,
    });
    expect(markCropFrame({ ...page, crop: { top: 0, right: 0, bottom: 0, left: 0 } })).toBeUndefined();
    expect(markCropFrame({ crop: page.crop })).toBeUndefined();
  });

  it("área do recorte na página original fica na escala da original", () => {
    const box = cropBoxInOriginalPx({
      cropWidthMm: 209.89,
      cropHeightMm: 296.89,
      originalWidthMm: 234.81,
      originalHeightMm: 321.82,
      displayWidth: 917,
      displayHeight: 1257,
      frame: markCropFrame(page),
    });
    const pxPerMm = 917 / 234.81;
    expect(box.width).toBeCloseTo(209.89 * pxPerMm, 6);
    expect(box.left).toBeCloseTo(12.41 * pxPerMm, 6);
    // Antes a área tinha a largura da página inteira (917 px): marcas 11,8% maiores.
    expect(box.width).toBeLessThan(917);
  });

  it("marca desenhada no modo original cai no mesmo lugar do recorte", () => {
    const frame = markCropFrame(page)!;
    const drawnInOriginal = {
      pagina: 62,
      tipo: "ponto",
      geometria: { xMm: 83.713, yMm: 143.542, originLeftMm: 0, originTopMm: 0, originRightMm: 0, originBottomMm: 0 },
    };
    const g = resolveMarkGeometry(drawnInOriginal, 62, 209.89, frame);
    expect(g.xMm).toBeCloseTo(71.303, 3);
    expect(g.yMm).toBeCloseTo(131.132, 3);
  });
});
