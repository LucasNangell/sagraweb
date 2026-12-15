import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ProvaWebCropAssistant } from "./ProvaWebCropAssistant";
import { defaultCapaCrop } from "./ProvaWebCoverWizard";

vi.mock("pdfjs-dist", () => ({
  GlobalWorkerOptions: {},
  getDocument: () => ({ promise: new Promise(() => {}) }),
}));
vi.mock("./useProvaWebCropMeta", () => ({
  useProvaWebCropMeta: () => ({
    data: {
      widthMm: 185.4,
      heightMm: 245.4,
      pageCount: 1,
      pages: [{ pageIndex: 0, widthMm: 185.4, heightMm: 245.4 }],
      suggestedCrop: { top: 0, right: 17.7, bottom: 35.4, left: 17.7, source: "trimbox" },
      suggestionSource: "trimbox",
    },
    isLoading: false,
    isSuccess: true,
    isFetching: false,
  }),
}));
vi.mock("./ProvaWebBookExtrasPanel", () => ({ ProvaWebBookExtrasPanel: () => null }));

describe("assistente de crop", () => {
  it("preserva os cortes salvos do miolo e da capa ao reabrir e gerar", () => {
    const crop = { top: 17.7, right: 17.7, bottom: 17.7, left: 17.7, source: "manual" };
    const capa = { ...defaultCapaCrop("pages"), crop };
    const onConfirm = vi.fn();
    render(
      <ProvaWebCropAssistant
        ano={2026} osId={1976} modo="capa_miolo"
        arquivoUnico={null} arquivoCapa="capa.pdf" arquivoMiolo="miolo.pdf"
        formatoLarguraMm={150} formatoAlturaMm={210}
        initialCropJson={{ miolo: crop, capa }} onBack={() => {}} onConfirm={onConfirm}
      />,
    );
    expect(screen.getAllByLabelText("Superior").map((input) => (input as HTMLInputElement).value)).toEqual(["17.7", "17.7"]);
    expect(screen.getAllByLabelText("Inferior").map((input) => (input as HTMLInputElement).value)).toEqual(["17.7", "17.7"]);
    fireEvent.click(screen.getByRole("button", { name: "Gerar Prova WEB" }));
    expect(onConfirm).toHaveBeenCalledWith({ miolo: crop, capa });
  });

  it("arquivo de capa com 1 página e sem cortes salvos vira capa aberta", () => {
    const crop = { top: 17.7, right: 17.7, bottom: 17.7, left: 17.7, source: "manual" };
    const onConfirm = vi.fn();
    render(
      <ProvaWebCropAssistant
        ano={2026} osId={1976} modo="capa_miolo"
        arquivoUnico={null} arquivoCapa="capa.pdf" arquivoMiolo="miolo.pdf"
        formatoLarguraMm={150} formatoAlturaMm={210}
        initialCropJson={{ miolo: crop, capa: defaultCapaCrop("pages") }}
        onBack={() => {}} onConfirm={onConfirm}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Gerar Prova WEB" }));
    expect(onConfirm.mock.lastCall?.[0].capa.layout).toBe("spread");
  });
});
