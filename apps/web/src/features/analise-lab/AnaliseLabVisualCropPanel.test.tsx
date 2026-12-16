import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { AnaliseLabVisualCropPanel } from "./AnaliseLabVisualCropPanel";

it("atualiza a prévia, valida a área útil e envia o ajuste escolhido", () => {
  const onApply = vi.fn();
  render(<AnaliseLabVisualCropPanel source="/imagem.png" page={2} widthMm={100} heightMm={200} saving={false} onApply={onApply} onCancel={vi.fn()} />);
  const left = screen.getByRole("spinbutton", { name: "Esquerda (mm)" });
  fireEvent.change(left, { target: { value: "10" } });
  const preview = screen.getByRole("img").parentElement!;
  expect(preview.querySelector("rect")).toHaveAttribute("x", "10");
  expect(preview.querySelector("rect")).toHaveAttribute("width", "90");
  fireEvent.click(screen.getByRole("button", { name: "Aplicar corte" }));
  expect(onApply).toHaveBeenCalledWith(expect.objectContaining({ left: 10 }), "page");
  fireEvent.change(left, { target: { value: "96" } });
  expect(screen.getByRole("button", { name: "Aplicar corte" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Sem corte nesta página" }));
  expect(onApply).toHaveBeenLastCalledWith(expect.objectContaining({ left: 0 }), "page");
});
