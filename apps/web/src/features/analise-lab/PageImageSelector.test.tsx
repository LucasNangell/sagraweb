import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { PageImageSelector } from "./PageImageSelector";

it("permite escolher a imagem diretamente e mantém a opção já selecionada", () => {
  const onChange = vi.fn();
  const { rerender } = render(<PageImageSelector value="cropped" onChange={onChange} />);
  expect(screen.getByRole("radio", { name: "Recortada", checked: true })).toBeTruthy();
  fireEvent.click(screen.getByText("Recortada"));
  expect(onChange).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText("Original"));
  expect(onChange).toHaveBeenCalledWith("original");
  rerender(<PageImageSelector value="original" onChange={onChange} />);
  expect(screen.getByRole("radio", { name: "Original", checked: true })).toBeTruthy();
  fireEvent.click(screen.getByText("Recortada"));
  expect(onChange).toHaveBeenLastCalledWith("cropped");
});
