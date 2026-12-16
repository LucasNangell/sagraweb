import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { ProvaWebPageMeta } from "@/api/provaWeb";
import { automaticCut, looksLikeSpread, projectLabPages } from "./analiseLabCut";
import { LabCoverCut } from "./LabCoverCut";
import { identityLabCropJson } from "./analiseLabFontes";

const format = { width: 150, height: 210 };
const page: ProvaWebPageMeta = {
  page: 1, role: "page", file: "", url: "", width: 600, height: 800,
  widthPt: 156 * 72 / 25.4, heightPt: 216 * 72 / 25.4, sourcePage: 1, sourcePath: "a.pdf",
};
const cover = { ...page, componente: "Capa", role: "cover-front" as const, widthPt: 416 * 72 / 25.4 };

it("centraliza o formato da OS, mantendo a mestra inteira para inspeção", () => {
  const [result] = projectLabPages([page], identityLabCropJson("unico"), "unico", format);
  expect(result?.crop).toMatchObject({ top: 3, bottom: 3, left: 3, right: 3 });
  expect(result?.masterWidthPt).toBe(page.widthPt);
  expect(result?.widthPt).toBeCloseTo(150 * 72 / 25.4);
  expect(result?.visualCrop?.[0]).toBeCloseTo(3 / 156);
  expect(automaticCut(page, { width: 210, height: 150 })).toEqual(result?.crop);
  expect(automaticCut(page, { width: 500, height: 300 })).toBeNull();
});

it("prioriza o TrimBox e preserva o ajuste explícito sem corte", () => {
  const trim = { top: 2, left: 1, right: 5, bottom: 4 };
  const pdf = { ...page, trim };
  expect(automaticCut(pdf, format)).toMatchObject(trim);
  const zero = { top: 0, bottom: 0, left: 0, right: 0 };
  const [result] = projectLabPages([pdf], { lab: { pages: { "a.pdf#1": zero } } }, "unico", format);
  expect(result?.crop).toMatchObject(zero);
  expect(result?.widthPt).toBe(page.widthPt);
});

it("calcula as duas faces e as quatro dobras com lombada e orelhas", () => {
  expect(looksLikeSpread(cover, format)).toBe(true);
  expect(looksLikeSpread(page, format)).toBe(false);
  const onConfirm = vi.fn();
  const { container } = render(<LabCoverCut page={cover} format={format} source="/capa.png"
    saving={false} onCancel={vi.fn()} onConfirm={onConfirm} />);
  const submit = screen.getByRole("button", { name: "Confirmar medidas" });
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Lombada (mm)"), { target: { value: "10" } });
  fireEvent.click(screen.getByLabelText("Tem orelhas"));
  expect(submit).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Cada orelha (mm)"), { target: { value: "50" } });
  expect([...container.querySelectorAll("line")].map((line) => Number(line.getAttribute("x1"))))
    .toEqual([203, 213, 53, 363].map((n) => expect.closeTo(n)));
  fireEvent.click(submit);
  const capa = onConfirm.mock.calls[0]![0];
  expect(capa.crop).toMatchObject({ left: 3, top: 3, right: 3, bottom: 3 });
  const master = { ...cover, masterWidthPt: cover.widthPt, masterHeightPt: cover.heightPt };
  const [face, back] = projectLabPages([master, { ...master, page: 2, role: "cover-back" }], { capa }, "capa_miolo", format);
  expect(back?.visualCrop?.[0]).toBeCloseTo(53 / 416);
  expect(back?.widthPt).toBeCloseTo(150 * 72 / 25.4);
  expect(face?.widthPt).toBeCloseTo(150 * 72 / 25.4);
  expect(face?.visualCrop?.[0]).toBeCloseTo(213 / 416);
});
