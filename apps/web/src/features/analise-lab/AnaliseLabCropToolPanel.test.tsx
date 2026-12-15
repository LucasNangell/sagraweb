import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { ProvaWebCropJson } from "@/api/provaWeb";

import { AnaliseLabCropToolPanel } from "./AnaliseLabCropToolPanel";

const cropPanelProps = vi.fn();
vi.mock("@/features/prova-web/ProvaWebCropPanel", () => ({
  ProvaWebCropPanel: (props: Record<string, unknown>) => {
    cropPanelProps(props);
    return null;
  },
}));

const base = {
  ano: 2026,
  osId: 1,
  sourcePath: "v1/arquivo.pdf",
  sourcePage: 1,
  modo: "unico",
  capaPath: null,
  mioloPath: null,
  formatoLarguraMm: 150,
  formatoAlturaMm: 210,
  onApply: () => {},
};

const spreadCropJson = {
  capa: {
    layout: "spread",
    lombadaMm: 12,
    orelhaEsquerdaMm: 80,
    orelhaDireitaMm: 70,
  },
} as unknown as ProvaWebCropJson;

describe("AnaliseLabCropToolPanel — alvo de «Centralizar no formato»", () => {
  it("capa aberta mira faces + lombada + orelhas", () => {
    cropPanelProps.mockClear();
    render(
      <AnaliseLabCropToolPanel
        {...base}
        componente="Capa"
        isSpreadHalf
        cropJson={spreadCropJson}
      />,
    );
    const props = cropPanelProps.mock.lastCall?.[0];
    expect(props.seedTargetWidthMm).toBe(80 + 150 + 12 + 150 + 70);
    expect(props.seedTargetHeightMm).toBe(210);
  });

  it("miolo continua mirando o formato do produto", () => {
    cropPanelProps.mockClear();
    render(
      <AnaliseLabCropToolPanel
        {...base}
        componente="Miolo"
        cropJson={spreadCropJson}
      />,
    );
    const props = cropPanelProps.mock.lastCall?.[0];
    expect(props.seedTargetWidthMm).toBeNull();
    expect(props.formatoLarguraMm).toBe(150);
  });
});
