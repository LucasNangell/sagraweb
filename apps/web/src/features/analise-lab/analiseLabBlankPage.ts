/** Página inserida pelo sistema (ex.: 2ª/3ª capa ausentes): branca, com "EM BRANCO" na diagonal. */
export function blankPageDataUrl(widthPt?: number | null, heightPt?: number | null): string {
  const w = Math.max(1, Number(widthPt) || 595);
  const h = Math.max(1, Number(heightPt) || 842);
  const angle = (-Math.atan2(h, w) * 180) / Math.PI;
  // Texto ocupa ~70% da diagonal (10 caracteres ≈ 6,5 em de largura).
  const fontSize = (Math.hypot(w, h) * 0.7) / 6.5;
  const svg =
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}">` +
    `<rect width="100%" height="100%" fill="#fff"/>` +
    `<text x="50%" y="50%" text-anchor="middle" dominant-baseline="central" ` +
    `transform="rotate(${angle.toFixed(2)} ${w / 2} ${h / 2})" ` +
    `font-family="Arial, Helvetica, sans-serif" font-weight="700" font-size="${fontSize.toFixed(1)}" ` +
    `fill="#9ca3af" fill-opacity="0.45" letter-spacing="2">EM BRANCO</text></svg>`;
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
}
