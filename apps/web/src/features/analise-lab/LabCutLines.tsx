import type { ProvaWebCapaCrop, ProvaWebPageMeta, ProvaWebBookExtraFoldLine } from "@/api/provaWeb";

export function LabCutLines({ width, height, crop, cover, folds = [] }: {
  width: number;
  height: number;
  crop: ProvaWebPageMeta["crop"];
  cover?: ProvaWebCapaCrop;
  folds?: ProvaWebBookExtraFoldLine[];
}) {
  if (!crop || !width || !height) return null;
  const x = crop.left ?? 0;
  const y = crop.top ?? 0;
  const end = width - (crop.right ?? 0);
  const bottom = height - (crop.bottom ?? 0);
  if (end <= x || bottom <= y) return null;
  const vertical = new Set<number>();
  const horizontal = new Set<number>();
  if (cover?.layout === "spread") {
    vertical.add((width - cover.lombadaMm) / 2);
    vertical.add((width + cover.lombadaMm) / 2);
    if (cover.orelhaEsquerdaMm) vertical.add(x + cover.orelhaEsquerdaMm);
    if (cover.orelhaDireitaMm) vertical.add(end - cover.orelhaDireitaMm);
  }
  for (const fold of folds) {
    if (fold.axis === "vertical") vertical.add(x + fold.positionMm);
    else horizontal.add(y + fold.positionMm);
  }
  return (
    <svg aria-hidden className="pointer-events-none absolute inset-0 z-10 h-full w-full overflow-visible"
      viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" fill="none">
      <rect x={x} y={y} width={end - x} height={bottom - y}
        stroke="#dc2626" strokeWidth="1" vectorEffect="non-scaling-stroke" />
      <g stroke="#2563eb" strokeWidth="1" strokeDasharray="6 4">
        {[...vertical].map((v) => v > x && v < end && (
          <line key={`x${v}`} x1={v} x2={v} y1={y} y2={bottom} vectorEffect="non-scaling-stroke" />
        ))}
        {[...horizontal].map((v) => v > y && v < bottom && (
          <line key={`y${v}`} x1={x} x2={end} y1={v} y2={v} vectorEffect="non-scaling-stroke" />
        ))}
      </g>
    </svg>
  );
}
