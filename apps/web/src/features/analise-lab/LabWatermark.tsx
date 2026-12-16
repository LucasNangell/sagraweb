export function LabWatermark({ text }: { text?: string }) {
  if (!text) return null;
  return (
    <svg className="pointer-events-none absolute inset-0 z-10 h-full w-full select-none"
      role="img" aria-label={text} viewBox="0 0 400 300">
      <text x="200" y="150" textAnchor="middle" dominantBaseline="middle"
        transform="rotate(-28 200 150)" fontSize={text.length > 16 ? 22 : 32} fontWeight="800"
        fill={text === "JÁ ANALISADO" ? "#166534" : "#991b1b"} stroke="white"
        strokeWidth="2" paintOrder="stroke" opacity="0.42">
        {text}
      </text>
    </svg>
  );
}
