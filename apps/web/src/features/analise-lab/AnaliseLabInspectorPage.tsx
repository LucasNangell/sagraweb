import { LabCutLines } from "./LabCutLines";
import { useEffect, useRef, useState } from "react";

import type {
  AnaliseLabEdge,
  AnaliseLabMark,
  AnaliseLabMarkCor,
} from "@/api/analiseLab";
import type { ProvaWebCropJson, ProvaWebPageMeta } from "@/api/provaWeb";

import { MARK_HALO, MARK_HALO_FILTER, markCorToHex } from "./analiseLabMarkColor";
import { AnaliseLabMarksLayer } from "./AnaliseLabMarksLayer";
import type { AnaliseLabTool } from "./AnaliseLabMarkTools";
import { hitTestMarkAt } from "./analiseLabHitTest";
import {
  cropBoxInOriginalPx,
  markCropFrame,
  distanceMm,
  faixaFromDrag,
  formatMm,
  pageSizeMm,
  sangriaFromDrag,
  sangriaSvgRect,
} from "./analiseLabGeometry";
import {
  type AreaMeasure,
  type InspectMeasureMode,
  type MmPoint,
  constrainMeasureEndpoint,
  distanceMm as measureDistanceMm,
  rectFromPoints,
  rulerFromPoints,
  type RulerMeasure,
} from "./analiseLabInspectMeasure";
import { gridLinesMm, type GuideLine } from "./analiseLabViewPrefs";
import { pageDisplaySize } from "./analiseLabFit";

type RulerDrag = {
  axis: "x" | "y";
  startMm: number;
  currentMm: number;
  mode: "faixa" | "guide";
};

type TextDraft = {
  xMm: number;
  yMm: number;
  value: string;
};

type GuideDrag = {
  axis: "x" | "y";
  guideId: string;
  originMm: number;
  currentMm: number;
  outside: boolean;
};

interface AnaliseLabInspectorPageProps {
  page: ProvaWebPageMeta;
  zoom: number;
  loadSrc: boolean;
  resolveUrl: (page: number) => string;
  marks: AnaliseLabMark[];
  tool: AnaliseLabTool;
  edge: AnaliseLabEdge;
  cor: AnaliseLabMarkCor;
  espessura: number;
  showCutLines?: boolean;
  cutSettings?: ProvaWebCropJson | null;
  pageImageMode?: "cropped" | "original";
  /** Profundidade da sangria (mm) — usada só com tool=sangria. */
  sangriaMm?: number;
  selectedMarkId?: number | null;
  showLeftRuler: boolean;
  showRulers?: boolean;
  grid?: boolean;
  gridStepMm?: number;
  guides?: boolean;
  guidesX?: GuideLine[];
  guidesY?: GuideLine[];
  gridColor?: string;
  /** Cor de pintura para prévia de guia nova. */
  guideColor?: string;
  selectedGuideIds?: string[];
  onSelectGuides?: (ids: string[], opts?: { additive?: boolean }) => void;
  measureMode?: InspectMeasureMode;
  measureArea?: AreaMeasure | null;
  measureRuler?: RulerMeasure | null;
  onMeasureCommit?: (
    next:
      | { mode: "area"; value: AreaMeasure }
      | { mode: "ruler"; value: RulerMeasure }
      | null,
  ) => void;
  offset?: boolean;
  offsetMm?: number;
  offsetColor?: string;
  pagePickActive?: boolean;
  pagePicked?: boolean;
  onTogglePickPage?: (page: number) => void;
  onSelectMark?: (markId: number) => void;
  /** Lado colado ao par na vista dupla — zera margem de sangria nesse lado. */
  innerEdge?: "left" | "right";
  tightActiveRing?: boolean;
  interactive: boolean;
  active?: boolean;
  onActivate?: () => void;
  onAddGuide?: (axis: "x" | "y", mm: number) => void;
  onRemoveGuide?: (axis: "x" | "y", mm: number) => void;
  onRemoveGuideById?: (id: string) => void;
  onMoveGuide?: (axis: "x" | "y", fromMm: number, toMm: number) => void;
  onMoveGuideById?: (id: string, toMm: number) => void;
  onCreateGeometryMark: (args: {
    tipo:
      | "ponto"
      | "retangulo"
      | "medida"
      | "seta"
      | "circulo"
      | "texto"
      | "livre";
    geometria: Record<string, number | string | number[][]>;
    pagina: number;
  }) => void;
  onCreateFaixaDrag: (args: {
    fromMm: number;
    toMm: number;
    pagina: number;
  }) => void;
  onCreateSangriaDrag?: (args: {
    fromMm: number;
    toMm: number;
    alongFromMm: number;
    alongToMm: number;
    pagina: number;
  }) => void;
}

export function AnaliseLabInspectorPage({
  page,
  zoom,
  loadSrc,
  resolveUrl,
  marks,
  tool,
  edge,
  cor,
  espessura,
  showCutLines = true,
  cutSettings,
  pageImageMode = "cropped",
  sangriaMm = 5,
  selectedMarkId = null,
  showLeftRuler,
  showRulers = true,
  grid = false,
  gridStepMm = 10,
  guides = true,
  guidesX = [],
  guidesY = [],
  gridColor = "#94a3b8",
  guideColor = "#2563eb",
  selectedGuideIds = [],
  onSelectGuides,
  measureMode = "off",
  measureArea = null,
  measureRuler = null,
  onMeasureCommit,
  offset = false,
  offsetMm = 7,
  offsetColor = "#dc2626",
  pagePickActive = false,
  pagePicked = false,
  onTogglePickPage,
  onSelectMark,
  innerEdge,
  tightActiveRing = false,
  interactive,
  active = false,
  onActivate,
  onAddGuide,
  onRemoveGuide,
  onRemoveGuideById,
  onMoveGuide,
  onMoveGuideById,
  onCreateGeometryMark,
  onCreateFaixaDrag,
  onCreateSangriaDrag,
}: AnaliseLabInspectorPageProps) {
  const imgRef = useRef<HTMLImageElement>(null);
  const [draft, setDraft] = useState<{ xMm: number; yMm: number } | null>(null);
  const [hoverMm, setHoverMm] = useState<{
    x: number;
    y: number;
    constrain: boolean;
  } | null>(null);
  const [rulerDrag, setRulerDrag] = useState<RulerDrag | null>(null);
  const [guideDrag, setGuideDrag] = useState<GuideDrag | null>(null);
  const [textDraft, setTextDraft] = useState<TextDraft | null>(null);
  const [freePoints, setFreePoints] = useState<[number, number][] | null>(null);
  const [measureDraft, setMeasureDraft] = useState<MmPoint | null>(null);

  useEffect(() => {
    setMeasureDraft(null);
  }, [measureMode, page.page]);

  // Trocar de ferramenta (ou Esc) descarta o desenho começado.
  useEffect(() => {
    setDraft(null);
    setTextDraft(null);
    setFreePoints(null);
  }, [tool]);

  useEffect(() => {
    if (measureMode !== "ruler" || !measureDraft) return;
    const syncConstrain = (e: KeyboardEvent) => {
      setHoverMm((prev) =>
        prev
          ? { ...prev, constrain: e.ctrlKey || e.shiftKey }
          : prev,
      );
    };
    window.addEventListener("keydown", syncConstrain);
    window.addEventListener("keyup", syncConstrain);
    return () => {
      window.removeEventListener("keydown", syncConstrain);
      window.removeEventListener("keyup", syncConstrain);
    };
  }, [measureMode, measureDraft]);

  const cropSize = pageSizeMm(page.widthPt || 0, page.heightPt || 0);
  const cropFrame = markCropFrame(page);
  const showOriginal =
    pageImageMode === "original" &&
    Number(page.masterWidthPt || 0) > 0 &&
    Number(page.masterHeightPt || 0) > 0;
  const masterSize = pageSizeMm(
    Number(page.masterWidthPt || 0),
    Number(page.masterHeightPt || 0),
  );
  const widthMm = showOriginal ? masterSize.widthMm : cropSize.widthMm;
  const heightMm = showOriginal ? masterSize.heightMm : cropSize.heightMm;
  const displayMeta = showOriginal
    ? {
        width: page.width,
        height: page.height,
        widthPt: Number(page.masterWidthPt),
        heightPt: Number(page.masterHeightPt),
      }
    : page;
  const { width: displayW, height: displayH } = pageDisplaySize(displayMeta, zoom);
  // A imagem original ocupa a mesma largura em px que a recortada; as marcas vão
  // numa área com a escala da original (antes usava o tamanho do recorte e ampliava/deslocava).
  const cropBox = showOriginal
    ? cropBoxInOriginalPx({
        cropWidthMm: cropSize.widthMm,
        cropHeightMm: cropSize.heightMm,
        originalWidthMm: widthMm,
        originalHeightMm: heightMm,
        displayWidth: displayW,
        displayHeight: displayH,
        frame: cropFrame,
      })
    : { left: 0, top: 0, width: displayW, height: displayH };

  const sangriaEdge = edge === "all" ? "left" : edge;
  const bleedPadMm = tool === "sangria" ? Math.abs(sangriaMm || 5) + 2 : 0;
  const sx = displayW / Math.max(1e-6, widthMm);
  const sy = displayH / Math.max(1e-6, heightMm);
  const bleedPadX = Math.ceil(bleedPadMm * sx);
  const bleedPadY = Math.ceil(bleedPadMm * sy);

  const topFaixaActive =
    interactive &&
    !pagePickActive &&
    tool === "faixa" &&
    (edge === "left" || edge === "right" || edge === "all");
  const leftFaixaActive =
    interactive &&
    !pagePickActive &&
    showLeftRuler &&
    tool === "faixa" &&
    (edge === "top" || edge === "bottom" || edge === "all");
  const topGuideActive =
    interactive &&
    !pagePickActive &&
    showRulers &&
    tool !== "faixa" &&
    Boolean(onAddGuide);
  const leftGuideActive =
    interactive &&
    !pagePickActive &&
    showRulers &&
    showLeftRuler &&
    tool !== "faixa" &&
    Boolean(onAddGuide);
  const topRulerActive = topFaixaActive || topGuideActive;
  const leftRulerActive = leftFaixaActive || leftGuideActive;
  const guidesSelectable =
    interactive &&
    !pagePickActive &&
    guides &&
    measureMode === "off" &&
    (tool === "select" || Boolean(onSelectGuides));

  const toMm = (clientX: number, clientY: number) => {
    const el = imgRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    const xPx = clientX - rect.left;
    const yPx = clientY - rect.top;
    const xMm = (xPx / Math.max(1, rect.width)) * widthMm;
    const yMm = (yPx / Math.max(1, rect.height)) * heightMm;
    if (tool === "sangria") {
      const margin = Math.abs(sangriaMm || 5) + 10;
      return {
        xMm: Math.max(-margin, Math.min(widthMm + margin, xMm)),
        yMm: Math.max(-margin, Math.min(heightMm + margin, yMm)),
      };
    }
    return {
      xMm: Math.max(0, Math.min(widthMm, xMm)),
      yMm: Math.max(0, Math.min(heightMm, yMm)),
    };
  };

  const markAt = (xMm: number, yMm: number): number | null =>
    hitTestMarkAt({
      marks,
      pageNumber: page.page,
      pageWidthMm: showOriginal && cropFrame ? cropSize.widthMm : widthMm,
      pageHeightMm: showOriginal && cropFrame ? cropSize.heightMm : heightMm,
      xMm: xMm - (showOriginal && cropFrame ? cropFrame.originLeftMm : 0),
      yMm: yMm - (showOriginal && cropFrame ? cropFrame.originTopMm : 0),
      tolMm: 6 / Math.max(sx, 1e-6),
      cropFrame,
    });

  const handleClick = (e: React.MouseEvent) => {
    if (!interactive || rulerDrag || guideDrag || freePoints) return;
    if (pagePickActive) {
      onTogglePickPage?.(page.page);
      return;
    }

    if (measureMode === "area" || measureMode === "ruler") {
      const pt = toMm(e.clientX, e.clientY);
      if (!pt) return;
      if (!measureDraft) {
        setMeasureDraft(pt);
        onMeasureCommit?.(null);
        return;
      }
      if (measureMode === "area") {
        onMeasureCommit?.({
          mode: "area",
          value: rectFromPoints(measureDraft, pt),
        });
      } else {
        const end = constrainMeasureEndpoint(
          measureDraft,
          pt,
          e.ctrlKey || e.shiftKey,
        );
        onMeasureCommit?.({
          mode: "ruler",
          value: rulerFromPoints(measureDraft, end),
        });
      }
      setMeasureDraft(null);
      return;
    }

    if (tool === "select") {
      const pt = toMm(e.clientX, e.clientY);
      if (!pt || !onSelectMark) return;
      const hit = markAt(pt.xMm, pt.yMm);
      if (hit != null) {
        onSelectMark(hit);
        onSelectGuides?.([]);
      }
      return;
    }
    if (
      tool === "offset_corte" ||
      tool === "faixa" ||
      tool === "livre" ||
      (tool === "sangria" && edge === "all")
    ) {
      return;
    }
    const pt = toMm(e.clientX, e.clientY);
    if (!pt) return;

    if (tool === "ponto") {
      onCreateGeometryMark({
        tipo: "ponto",
        geometria: { xMm: pt.xMm, yMm: pt.yMm },
        pagina: page.page,
      });
      return;
    }

    if (tool === "texto") {
      setTextDraft({ xMm: pt.xMm, yMm: pt.yMm, value: "" });
      return;
    }

    if (!draft) {
      setDraft(pt);
      return;
    }

    if (tool === "sangria") {
      const vertical = sangriaEdge === "left" || sangriaEdge === "right";
      const converted = sangriaFromDrag(
        sangriaEdge,
        sangriaMm,
        vertical ? draft.yMm : draft.xMm,
        vertical ? pt.yMm : pt.xMm,
        widthMm,
        heightMm,
      );
      if (converted && onCreateSangriaDrag) {
        onCreateSangriaDrag({ ...converted, pagina: page.page });
      }
      setDraft(null);
      return;
    }

    if (tool === "medida") {
      onCreateGeometryMark({
        tipo: "medida",
        geometria: {
          x1Mm: draft.xMm,
          y1Mm: draft.yMm,
          x2Mm: pt.xMm,
          y2Mm: pt.yMm,
        },
        pagina: page.page,
      });
      setDraft(null);
      return;
    }

    if (tool === "seta") {
      onCreateGeometryMark({
        tipo: "seta",
        geometria: {
          x1Mm: draft.xMm,
          y1Mm: draft.yMm,
          x2Mm: pt.xMm,
          y2Mm: pt.yMm,
          espessura,
        },
        pagina: page.page,
      });
      setDraft(null);
      return;
    }

    if (tool === "retangulo" || tool === "circulo") {
      const xMm = Math.min(draft.xMm, pt.xMm);
      const yMm = Math.min(draft.yMm, pt.yMm);
      const wMm = Math.abs(pt.xMm - draft.xMm);
      const hMm = Math.abs(pt.yMm - draft.yMm);
      if (wMm > 0.2 && hMm > 0.2) {
        onCreateGeometryMark({
          tipo: tool,
          geometria: {
            xMm,
            yMm,
            wMm,
            hMm,
            ...(tool === "circulo" ? { espessura } : {}),
          },
          pagina: page.page,
        });
      }
      setDraft(null);
    }
  };

  const readRulerMm = (
    clientX: number,
    clientY: number,
    axis: "x" | "y",
  ): number | null => {
    const el = imgRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    if (axis === "x") {
      return Math.max(
        0,
        Math.min(
          widthMm,
          ((clientX - rect.left) / Math.max(1, rect.width)) * widthMm,
        ),
      );
    }
    return Math.max(
      0,
      Math.min(
        heightMm,
        ((clientY - rect.top) / Math.max(1, rect.height)) * heightMm,
      ),
    );
  };

  const startRulerDrag = (e: React.PointerEvent, axis: "x" | "y") => {
    if (!interactive) return;
    const mode: "faixa" | "guide" =
      tool === "faixa" ? "faixa" : onAddGuide ? "guide" : "faixa";
    if (mode === "faixa" && tool !== "faixa") return;
    if (mode === "guide" && !onAddGuide) return;
    e.preventDefault();
    e.stopPropagation();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const startMm = readRulerMm(e.clientX, e.clientY, axis);
    if (startMm == null) return;
    setRulerDrag({ axis, startMm, currentMm: startMm, mode });
  };

  const moveRulerDrag = (e: React.PointerEvent, axis: "x" | "y") => {
    if (!rulerDrag || rulerDrag.axis !== axis) return;
    const currentMm = readRulerMm(e.clientX, e.clientY, axis);
    if (currentMm == null) return;
    setRulerDrag({ ...rulerDrag, currentMm });
  };

  const endRulerDrag = (e: React.PointerEvent) => {
    if (!rulerDrag) return;
    try {
      (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    const drag = rulerDrag;
    setRulerDrag(null);
    if (drag.mode === "guide") {
      onAddGuide?.(drag.axis, drag.currentMm);
      return;
    }
    const dragEdge =
      drag.axis === "x"
        ? edge === "all"
          ? "left"
          : edge
        : edge === "all"
          ? "top"
          : edge;
    const converted = faixaFromDrag(
      dragEdge,
      drag.startMm,
      drag.currentMm,
      widthMm,
      heightMm,
    );
    if (!converted || converted.toMm <= converted.fromMm) return;
    onCreateFaixaDrag({ ...converted, pagina: page.page });
  };

  const startGuideDrag = (
    e: React.PointerEvent,
    axis: "x" | "y",
    guide: GuideLine,
  ) => {
    if (!guidesSelectable || (!onMoveGuide && !onMoveGuideById)) return;
    e.preventDefault();
    e.stopPropagation();
    const additive = e.ctrlKey || e.metaKey;
    onSelectGuides?.([guide.id], { additive });
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    setGuideDrag({
      axis,
      guideId: guide.id,
      originMm: guide.posMm,
      currentMm: guide.posMm,
      outside: false,
    });
  };

  const moveGuideDrag = (e: React.PointerEvent) => {
    if (!guideDrag) return;
    const el = imgRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const raw =
      guideDrag.axis === "x"
        ? ((e.clientX - rect.left) / Math.max(1, rect.width)) * widthMm
        : ((e.clientY - rect.top) / Math.max(1, rect.height)) * heightMm;
    const limit = guideDrag.axis === "x" ? widthMm : heightMm;
    setGuideDrag({
      ...guideDrag,
      currentMm: Math.max(0, Math.min(limit, raw)),
      outside: raw < -2 || raw > limit + 2,
    });
  };

  const endGuideDrag = (e: React.PointerEvent) => {
    if (!guideDrag) return;
    try {
      (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    const drag = guideDrag;
    setGuideDrag(null);
    if (drag.outside) {
      onRemoveGuideById?.(drag.guideId);
      onRemoveGuide?.(drag.axis, drag.originMm);
      return;
    }
    if (Math.abs(drag.currentMm - drag.originMm) < 0.05) return;
    onMoveGuideById?.(drag.guideId, drag.currentMm);
    onMoveGuide?.(drag.axis, drag.originMm, drag.currentMm);
  };

  const startFree = (e: React.PointerEvent) => {
    if (!interactive || pagePickActive || tool !== "livre") return;
    e.preventDefault();
    (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    const pt = toMm(e.clientX, e.clientY);
    if (!pt) return;
    setFreePoints([[pt.xMm, pt.yMm]]);
  };

  const moveFree = (e: React.PointerEvent) => {
    if (!freePoints) return;
    const pt = toMm(e.clientX, e.clientY);
    if (!pt) return;
    setFreePoints((prev) => {
      if (!prev?.length) return [[pt.xMm, pt.yMm]];
      const last = prev[prev.length - 1];
      if (!last) return [[pt.xMm, pt.yMm]];
      const dx = pt.xMm - last[0];
      const dy = pt.yMm - last[1];
      if (Math.hypot(dx, dy) < 0.5) return prev;
      if (prev.length >= 2000) return prev;
      return [...prev, [pt.xMm, pt.yMm]];
    });
  };

  const endFree = (e: React.PointerEvent) => {
    if (!freePoints) return;
    try {
      (e.currentTarget as HTMLElement).releasePointerCapture(e.pointerId);
    } catch {
      /* ignore */
    }
    if (freePoints.length >= 2) {
      onCreateGeometryMark({
        tipo: "livre",
        geometria: { points: freePoints, espessura },
        pagina: page.page,
      });
    }
    setFreePoints(null);
  };

  const faixaPreview =
    rulerDrag?.mode === "faixa"
      ? faixaFromDrag(
          rulerDrag.axis === "x"
            ? edge === "all"
              ? "left"
              : edge
            : edge === "all"
              ? "top"
              : edge,
          rulerDrag.startMm,
          rulerDrag.currentMm,
          widthMm,
          heightMm,
        )
      : null;

  const bleedMargin =
    tool === "sangria"
      ? {
          marginTop: bleedPadY,
          marginBottom: bleedPadY,
          marginLeft: innerEdge === "left" ? 0 : bleedPadX,
          marginRight: innerEdge === "right" ? 0 : bleedPadX,
        }
      : undefined;

  const gridX = grid ? gridLinesMm(widthMm, gridStepMm) : [];
  const gridY = grid ? gridLinesMm(heightMm, gridStepMm) : [];
  const showGuidesOverlay =
    (guides && (guidesX.length > 0 || guidesY.length > 0)) ||
    rulerDrag?.mode === "guide" ||
    offset ||
    measureMode !== "off" ||
    Boolean(measureArea || measureRuler || measureDraft);
  const guideHitPointer =
    guidesSelectable && Boolean(onMoveGuide || onMoveGuideById);

  const previewColor = markCorToHex(cor);

  const twoClickPreview =
    draft &&
    hoverMm &&
    (tool === "medida" ||
      tool === "retangulo" ||
      tool === "seta" ||
      tool === "circulo" ||
      tool === "sangria");

  const sangriaPreview =
    tool === "sangria" && draft && hoverMm
      ? (() => {
          const vertical = sangriaEdge === "left" || sangriaEdge === "right";
          return sangriaFromDrag(
            sangriaEdge,
            sangriaMm,
            vertical ? draft.yMm : draft.xMm,
            vertical ? hoverMm.y : hoverMm.x,
            widthMm,
            heightMm,
          );
        })()
      : null;

  const hoverOnMark =
    interactive && tool === "select" && hoverMm && onSelectMark
      ? markAt(hoverMm.x, hoverMm.y) != null
      : false;
  const pageCursor =
    pagePickActive || hoverOnMark
      ? " cursor-pointer"
      : interactive && tool !== "select" && measureMode === "off"
        ? " cursor-crosshair"
        : "";

  const ringClass = pagePickActive
    ? pagePicked
      ? "ring-2 ring-sky-500"
      : "ring-1 ring-dashed ring-sky-300"
    : active
      ? tightActiveRing
        ? "ring-2 ring-primary-green"
        : "ring-2 ring-primary-green ring-offset-2"
      : "";

  return (
    <div
      className={`relative bg-white shadow ${ringClass}${pageCursor}`}
      style={{
        width: displayW,
        height: displayH,
        overflow: "visible",
        ...bleedMargin,
      }}
      data-lab-page={page.page}
      data-page={page.page}
      onPointerDownCapture={() => onActivate?.()}
      onClick={handleClick}
      onMouseMove={(e) => {
        const pt = toMm(e.clientX, e.clientY);
        if (pt)
          setHoverMm({
            x: pt.xMm,
            y: pt.yMm,
            constrain: e.ctrlKey || e.shiftKey,
          });
      }}
      onMouseLeave={() => setHoverMm(null)}
      onPointerDown={tool === "livre" ? startFree : undefined}
      onPointerMove={tool === "livre" ? moveFree : undefined}
      onPointerUp={tool === "livre" ? endFree : undefined}
    >
      {pagePickActive ? (
        <span
          className={
            pagePicked
              ? "pointer-events-none absolute right-1 top-1 z-20 rounded bg-sky-600 px-1.5 py-0.5 text-[10px] font-semibold text-white"
              : "pointer-events-none absolute right-1 top-1 z-20 rounded bg-white/85 px-1.5 py-0.5 text-[10px] font-semibold text-sky-700 ring-1 ring-sky-300"
          }
        >
          {pagePicked ? `Pág. ${page.page} ✓` : `Pág. ${page.page}`}
        </span>
      ) : null}
      {showRulers && showLeftRuler ? (
        <div
          className={
            leftRulerActive
              ? "absolute -left-6 top-0 z-10 h-full w-6 cursor-row-resize border-r border-sky-400 bg-sky-50 text-[9px] text-neutral-500"
              : "pointer-events-none absolute -left-6 top-0 h-full w-6 border-r border-neutral-300 bg-neutral-100 text-[9px] text-neutral-500"
          }
          onPointerDown={
            leftRulerActive ? (e) => startRulerDrag(e, "y") : undefined
          }
          onPointerMove={
            leftRulerActive ? (e) => moveRulerDrag(e, "y") : undefined
          }
          onPointerUp={leftRulerActive ? endRulerDrag : undefined}
          aria-hidden
        >
          {Array.from({ length: Math.floor(heightMm / 10) + 1 }).map((_, i) => (
            <div
              key={`ry-${page.page}-${i}`}
              className="absolute right-0 border-t border-neutral-400 pr-0.5"
              style={{ top: `${(i * 10 * 100) / heightMm}%` }}
            >
              {i * 10}
            </div>
          ))}
        </div>
      ) : null}
      {showRulers ? (
        <div
          className={
            topRulerActive
              ? "absolute -top-5 left-0 z-10 h-5 w-full cursor-col-resize border-b border-sky-400 bg-sky-50 text-[9px] text-neutral-500"
              : "pointer-events-none absolute -top-5 left-0 h-5 w-full border-b border-neutral-300 bg-neutral-100 text-[9px] text-neutral-500"
          }
          onPointerDown={
            topRulerActive ? (e) => startRulerDrag(e, "x") : undefined
          }
          onPointerMove={
            topRulerActive ? (e) => moveRulerDrag(e, "x") : undefined
          }
          onPointerUp={topRulerActive ? endRulerDrag : undefined}
          aria-hidden
        >
          {Array.from({ length: Math.floor(widthMm / 10) + 1 }).map((_, i) => (
            <div
              key={`rx-${page.page}-${i}`}
              className="absolute bottom-0 border-l border-neutral-400 pl-0.5"
              style={{ left: `${(i * 10 * 100) / widthMm}%` }}
            >
              {i * 10}
            </div>
          ))}
        </div>
      ) : null}

      {loadSrc ? (
        <img
          ref={imgRef}
          src={resolveUrl(page.page)}
          alt={`Página ${page.page}`}
          className="block h-full w-full select-none object-contain"
          draggable={false}
        />
      ) : (
        <div className="flex h-full w-full items-center justify-center bg-neutral-100 text-xs text-neutral-400">
          Página {page.page}
        </div>
      )}

      <div
        className="pointer-events-none absolute"
        style={
          cropBox
        }
      >
        <AnaliseLabMarksLayer
          marks={marks}
          pageNumber={page.page}
          pageWidthMm={cropSize.widthMm}
          pageHeightMm={cropSize.heightMm}
          displayWidth={cropBox.width}
          displayHeight={cropBox.height}
          includeMedidas
          selectedMarkId={selectedMarkId}
          cropFrame={cropFrame}
        />
      </div>

      {showCutLines && pageImageMode === "original" && !page.blank && (
        <LabCutLines width={widthMm} height={heightMm} crop={page.crop}
          cover={page.componente === "Capa" || page.role.startsWith("cover") ? cutSettings?.capa : undefined}
          folds={page.specialTreatment?.foldLines ?? cutSettings?.folheto?.creases}
        />
      )}

      {grid || showGuidesOverlay ? (
        <svg
          className={
            guidesSelectable
              ? "absolute inset-0 h-full w-full"
              : "pointer-events-none absolute inset-0 h-full w-full"
          }
          viewBox={`0 0 ${displayW} ${displayH}`}
          aria-hidden
        >
          {gridX.map((x) => (
            <line
              key={`gx-${page.page}-${x}`}
              x1={(x / widthMm) * displayW}
              y1={0}
              x2={(x / widthMm) * displayW}
              y2={displayH}
              stroke={gridColor}
              strokeWidth={0.5}
              opacity={0.55}
              pointerEvents="none"
            />
          ))}
          {gridY.map((y) => (
            <line
              key={`gy-${page.page}-${y}`}
              x1={0}
              y1={(y / heightMm) * displayH}
              x2={displayW}
              y2={(y / heightMm) * displayH}
              stroke={gridColor}
              strokeWidth={0.5}
              opacity={0.55}
              pointerEvents="none"
            />
          ))}
          {offset && offsetMm > 0
            ? (
                [
                  {
                    x1: 0,
                    y1: (offsetMm / heightMm) * displayH,
                    x2: displayW,
                    y2: (offsetMm / heightMm) * displayH,
                  },
                  {
                    x1: 0,
                    y1: displayH - (offsetMm / heightMm) * displayH,
                    x2: displayW,
                    y2: displayH - (offsetMm / heightMm) * displayH,
                  },
                  {
                    x1: (offsetMm / widthMm) * displayW,
                    y1: 0,
                    x2: (offsetMm / widthMm) * displayW,
                    y2: displayH,
                  },
                  {
                    x1: displayW - (offsetMm / widthMm) * displayW,
                    y1: 0,
                    x2: displayW - (offsetMm / widthMm) * displayW,
                    y2: displayH,
                  },
                ] as const
              ).map((line, i) => (
                <line
                  key={`off-${page.page}-${i}`}
                  {...line}
                  stroke={offsetColor}
                  strokeWidth={1.25}
                  strokeDasharray="6 4"
                  pointerEvents="none"
                />
              ))
            : null}
          {guides
            ? guidesX.map((guide) => {
                const dragging =
                  guideDrag?.guideId === guide.id && guideDrag.axis === "x";
                const valueMm = dragging ? guideDrag.currentMm : guide.posMm;
                const xPx = (valueMm / widthMm) * displayW;
                const selected = selectedGuideIds.includes(guide.id);
                return (
                  <g key={`gux-${page.page}-${guide.id}`}>
                    {guideHitPointer ? (
                      <line
                        x1={xPx}
                        y1={0}
                        x2={xPx}
                        y2={displayH}
                        stroke={guide.color}
                        strokeWidth={8}
                        strokeOpacity={0.01}
                        className="cursor-col-resize"
                        onPointerDown={(e) => startGuideDrag(e, "x", guide)}
                        onPointerMove={moveGuideDrag}
                        onPointerUp={endGuideDrag}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          onRemoveGuideById?.(guide.id);
                          onRemoveGuide?.("x", guide.posMm);
                        }}
                      />
                    ) : null}
                    <line
                      x1={xPx}
                      y1={0}
                      x2={xPx}
                      y2={displayH}
                      stroke={guide.color}
                      strokeWidth={selected || dragging ? 2 : 1}
                      strokeDasharray="5 4"
                      strokeOpacity={dragging && guideDrag.outside ? 0.35 : 1}
                      pointerEvents="none"
                    />
                    <text
                      x={Math.min(displayW - 4, xPx + 4)}
                      y={14}
                      fill={guide.color}
                      fontSize={11}
                      fontWeight={selected || dragging ? 600 : 500}
                      pointerEvents="none"
                      style={{
                        paintOrder: "stroke",
                        stroke: "#fff",
                        strokeWidth: 3,
                        strokeLinejoin: "round",
                      }}
                    >
                      {valueMm.toFixed(1)} mm
                    </text>
                  </g>
                );
              })
            : null}
          {guides
            ? guidesY.map((guide) => {
                const dragging =
                  guideDrag?.guideId === guide.id && guideDrag.axis === "y";
                const valueMm = dragging ? guideDrag.currentMm : guide.posMm;
                const yPx = (valueMm / heightMm) * displayH;
                const selected = selectedGuideIds.includes(guide.id);
                return (
                  <g key={`guy-${page.page}-${guide.id}`}>
                    {guideHitPointer ? (
                      <line
                        x1={0}
                        y1={yPx}
                        x2={displayW}
                        y2={yPx}
                        stroke={guide.color}
                        strokeWidth={8}
                        strokeOpacity={0.01}
                        className="cursor-row-resize"
                        onPointerDown={(e) => startGuideDrag(e, "y", guide)}
                        onPointerMove={moveGuideDrag}
                        onPointerUp={endGuideDrag}
                        onDoubleClick={(e) => {
                          e.stopPropagation();
                          onRemoveGuideById?.(guide.id);
                          onRemoveGuide?.("y", guide.posMm);
                        }}
                      />
                    ) : null}
                    <line
                      x1={0}
                      y1={yPx}
                      x2={displayW}
                      y2={yPx}
                      stroke={guide.color}
                      strokeWidth={selected || dragging ? 2 : 1}
                      strokeDasharray="5 4"
                      strokeOpacity={dragging && guideDrag.outside ? 0.35 : 1}
                      pointerEvents="none"
                    />
                    <text
                      x={6}
                      y={Math.max(12, yPx - 4)}
                      fill={guide.color}
                      fontSize={11}
                      fontWeight={selected || dragging ? 600 : 500}
                      pointerEvents="none"
                      style={{
                        paintOrder: "stroke",
                        stroke: "#fff",
                        strokeWidth: 3,
                        strokeLinejoin: "round",
                      }}
                    >
                      {valueMm.toFixed(1)} mm
                    </text>
                  </g>
                );
              })
            : null}
          {rulerDrag?.mode === "guide" ? (
            rulerDrag.axis === "x" ? (
              <g pointerEvents="none">
                <line
                  x1={(rulerDrag.currentMm / widthMm) * displayW}
                  y1={0}
                  x2={(rulerDrag.currentMm / widthMm) * displayW}
                  y2={displayH}
                  stroke={guideColor}
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
                <text
                  x={Math.min(
                    displayW - 4,
                    (rulerDrag.currentMm / widthMm) * displayW + 4,
                  )}
                  y={14}
                  fill={guideColor}
                  fontSize={11}
                  fontWeight={600}
                  style={{
                    paintOrder: "stroke",
                    stroke: "#fff",
                    strokeWidth: 3,
                    strokeLinejoin: "round",
                  }}
                >
                  {rulerDrag.currentMm.toFixed(1)} mm
                </text>
              </g>
            ) : (
              <g pointerEvents="none">
                <line
                  x1={0}
                  y1={(rulerDrag.currentMm / heightMm) * displayH}
                  x2={displayW}
                  y2={(rulerDrag.currentMm / heightMm) * displayH}
                  stroke={guideColor}
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
                <text
                  x={6}
                  y={Math.max(
                    12,
                    (rulerDrag.currentMm / heightMm) * displayH - 4,
                  )}
                  fill={guideColor}
                  fontSize={11}
                  fontWeight={600}
                  style={{
                    paintOrder: "stroke",
                    stroke: "#fff",
                    strokeWidth: 3,
                    strokeLinejoin: "round",
                  }}
                >
                  {rulerDrag.currentMm.toFixed(1)} mm
                </text>
              </g>
            )
          ) : null}
        </svg>
      ) : null}

      {rulerDrag && faixaPreview ? (
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full"
          viewBox={`0 0 ${displayW} ${displayH}`}
          aria-hidden
        >
          {rulerDrag.axis === "x" ? (
            <rect
              x={
                (Math.min(rulerDrag.startMm, rulerDrag.currentMm) / widthMm) *
                displayW
              }
              y={0}
              width={
                (Math.abs(rulerDrag.currentMm - rulerDrag.startMm) / widthMm) *
                displayW
              }
              height={displayH}
              fill="rgba(245,158,11,0.2)"
              stroke="#d97706"
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          ) : (
            <rect
              x={0}
              y={
                (Math.min(rulerDrag.startMm, rulerDrag.currentMm) / heightMm) *
                displayH
              }
              width={displayW}
              height={
                (Math.abs(rulerDrag.currentMm - rulerDrag.startMm) / heightMm) *
                displayH
              }
              fill="rgba(245,158,11,0.2)"
              stroke="#d97706"
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          )}
        </svg>
      ) : null}

      {twoClickPreview && draft && hoverMm ? (
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
          style={{ filter: MARK_HALO_FILTER }}
          viewBox={`0 0 ${displayW} ${displayH}`}
          aria-hidden
        >
          {tool === "sangria" && sangriaPreview ? (
            <rect
              {...sangriaSvgRect(
                sangriaEdge,
                sangriaPreview.fromMm,
                sangriaPreview.toMm,
                sangriaPreview.alongFromMm,
                sangriaPreview.alongToMm,
                displayW,
                displayH,
                sx,
                sy,
              )}
              fill={previewColor}
              fillOpacity={0.25}
              stroke={previewColor}
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          ) : tool === "medida" || tool === "seta" ? (
            <>
              <line
                x1={(draft.xMm / widthMm) * displayW}
                y1={(draft.yMm / heightMm) * displayH}
                x2={(hoverMm.x / widthMm) * displayW}
                y2={(hoverMm.y / heightMm) * displayH}
                stroke={previewColor}
                strokeWidth={1.5}
                strokeDasharray="4 3"
              />
              {tool === "medida" ? (
                <text
                  x={
                    (((draft.xMm + hoverMm.x) / 2) / widthMm) * displayW + 4
                  }
                  y={
                    (((draft.yMm + hoverMm.y) / 2) / heightMm) * displayH - 4
                  }
                  fill={previewColor}
                  fontSize={12}
                  fontWeight={600}
                  stroke={MARK_HALO}
                  strokeWidth={3}
                  strokeLinejoin="round"
                  paintOrder="stroke"
                >
                  {formatMm(
                    distanceMm(draft.xMm, draft.yMm, hoverMm.x, hoverMm.y),
                  )}
                </text>
              ) : null}
            </>
          ) : tool === "circulo" ? (
            <ellipse
              cx={
                ((Math.min(draft.xMm, hoverMm.x) +
                  Math.abs(hoverMm.x - draft.xMm) / 2) /
                  widthMm) *
                displayW
              }
              cy={
                ((Math.min(draft.yMm, hoverMm.y) +
                  Math.abs(hoverMm.y - draft.yMm) / 2) /
                  heightMm) *
                displayH
              }
              rx={(Math.abs(hoverMm.x - draft.xMm) / 2 / widthMm) * displayW}
              ry={(Math.abs(hoverMm.y - draft.yMm) / 2 / heightMm) * displayH}
              fill={previewColor}
              fillOpacity={0.12}
              stroke={previewColor}
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          ) : (
            <rect
              x={(Math.min(draft.xMm, hoverMm.x) / widthMm) * displayW}
              y={(Math.min(draft.yMm, hoverMm.y) / heightMm) * displayH}
              width={(Math.abs(hoverMm.x - draft.xMm) / widthMm) * displayW}
              height={(Math.abs(hoverMm.y - draft.yMm) / heightMm) * displayH}
              fill={previewColor}
              fillOpacity={0.15}
              stroke={previewColor}
              strokeWidth={1.5}
              strokeDasharray="4 3"
            />
          )}
        </svg>
      ) : null}

      {(() => {
        const liveHover =
          measureDraft && hoverMm
            ? constrainMeasureEndpoint(
                measureDraft,
                { xMm: hoverMm.x, yMm: hoverMm.y },
                measureMode === "ruler" && hoverMm.constrain,
              )
            : null;
        const area =
          measureMode === "area"
            ? measureArea ??
              (measureDraft && liveHover
                ? rectFromPoints(measureDraft, liveHover)
                : null)
            : measureArea;
        const ruler =
          measureMode === "ruler"
            ? measureRuler ??
              (measureDraft && liveHover
                ? rulerFromPoints(measureDraft, liveHover)
                : null)
            : measureRuler;
        if (!area && !ruler && !measureDraft) return null;
        return (
          <svg
            className="pointer-events-none absolute inset-0 h-full w-full overflow-visible"
            viewBox={`0 0 ${displayW} ${displayH}`}
            aria-hidden
          >
            {area ? (
              <>
                <rect
                  x={(area.xMm / widthMm) * displayW}
                  y={(area.yMm / heightMm) * displayH}
                  width={(area.wMm / widthMm) * displayW}
                  height={(area.hMm / heightMm) * displayH}
                  fill="rgba(14,165,233,0.12)"
                  stroke="#0ea5e9"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
                <text
                  x={((area.xMm + area.wMm / 2) / widthMm) * displayW}
                  y={((area.yMm + area.hMm / 2) / heightMm) * displayH}
                  fill="#0369a1"
                  fontSize={12}
                  fontWeight={600}
                  textAnchor="middle"
                >
                  {formatMm(area.wMm)} × {formatMm(area.hMm)}
                </text>
              </>
            ) : null}
            {ruler ? (
              <>
                <line
                  x1={(ruler.x1Mm / widthMm) * displayW}
                  y1={(ruler.y1Mm / heightMm) * displayH}
                  x2={(ruler.x2Mm / widthMm) * displayW}
                  y2={(ruler.y2Mm / heightMm) * displayH}
                  stroke="#0ea5e9"
                  strokeWidth={1.5}
                  strokeDasharray="4 3"
                />
                <text
                  x={
                    (((ruler.x1Mm + ruler.x2Mm) / 2) / widthMm) * displayW + 4
                  }
                  y={
                    (((ruler.y1Mm + ruler.y2Mm) / 2) / heightMm) * displayH - 4
                  }
                  fill="#0369a1"
                  fontSize={12}
                  fontWeight={600}
                >
                  {formatMm(
                    measureDistanceMm(
                      { xMm: ruler.x1Mm, yMm: ruler.y1Mm },
                      { xMm: ruler.x2Mm, yMm: ruler.y2Mm },
                    ),
                  )}
                </text>
              </>
            ) : null}
            {measureDraft && !area && !ruler ? (
              <circle
                cx={(measureDraft.xMm / widthMm) * displayW}
                cy={(measureDraft.yMm / heightMm) * displayH}
                r={4}
                fill="#0ea5e9"
              />
            ) : null}
          </svg>
        );
      })()}

      {freePoints && freePoints.length > 1 ? (
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full"
          style={{ filter: MARK_HALO_FILTER }}
          viewBox={`0 0 ${displayW} ${displayH}`}
          aria-hidden
        >
          <path
            d={freePoints
              .map((pt, i) => {
                const x = (pt[0] / widthMm) * displayW;
                const y = (pt[1] / heightMm) * displayH;
                return `${i === 0 ? "M" : "L"}${x},${y}`;
              })
              .join(" ")}
            fill="none"
            stroke={previewColor}
            strokeWidth={espessura}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ) : null}

      {draft ? (
        <div
          className="pointer-events-none absolute size-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-sky-500"
          style={{
            left: `${(draft.xMm / widthMm) * 100}%`,
            top: `${(draft.yMm / heightMm) * 100}%`,
          }}
        />
      ) : null}

      {textDraft ? (
        <input
          autoFocus
          value={textDraft.value}
          onChange={(e) =>
            setTextDraft({ ...textDraft, value: e.target.value })
          }
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              const value = textDraft.value.trim();
              if (value) {
                onCreateGeometryMark({
                  tipo: "texto",
                  geometria: {
                    xMm: textDraft.xMm,
                    yMm: textDraft.yMm,
                    texto: value,
                    tamanhoPt: 12,
                  },
                  pagina: page.page,
                });
              }
              setTextDraft(null);
            } else if (e.key === "Escape") {
              setTextDraft(null);
            }
          }}
          onBlur={() => {
            const value = textDraft.value.trim();
            if (value) {
              onCreateGeometryMark({
                tipo: "texto",
                geometria: {
                  xMm: textDraft.xMm,
                  yMm: textDraft.yMm,
                  texto: value,
                  tamanhoPt: 12,
                },
                pagina: page.page,
              });
            }
            setTextDraft(null);
          }}
          className="absolute z-20 min-w-[8rem] rounded border border-sky-400 bg-white px-1 py-0.5 text-xs shadow"
          style={{
            left: `${(textDraft.xMm / widthMm) * 100}%`,
            top: `${(textDraft.yMm / heightMm) * 100}%`,
          }}
          placeholder="Texto…"
        />
      ) : null}
    </div>
  );
}
