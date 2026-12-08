import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PapelariaSpPrimaryActions } from "./PapelariaSpPrimaryActions";

describe("Ações da SP na Papelaria", () => {
  const defaults = {
    produto: "Timbrado A4",
    corelEditMode: false,
    disabled: false,
    digitalPending: false,
    finalizarPending: false,
    onTimbradoDigital: () => {},
    onFinalizarCorel: () => {},
  };

  it("oferece um botão visível para gerar o Timbrado A4 Digital", () => {
    const onTimbradoDigital = vi.fn();
    const digital = { ...defaults, produto: "Timbrado A4 (Digital)", onTimbradoDigital };
    const { rerender } = render(<PapelariaSpPrimaryActions {...digital} />);
    const button = screen.getByRole("button", { name: "Timbrado Digital" });
    fireEvent.click(button);
    expect(onTimbradoDigital).toHaveBeenCalledOnce();
    rerender(<PapelariaSpPrimaryActions {...digital} digitalPending />);
    expect(button).toBeDisabled();
    rerender(<PapelariaSpPrimaryActions {...defaults} />);
    expect(screen.queryByRole("button", { name: "Timbrado Digital" })).toBeNull();
  });

  it("permite finalizar somente depois de abrir o arquivo para edição no Corel", () => {
    const onFinalizarCorel = vi.fn();
    const { rerender } = render(<PapelariaSpPrimaryActions {...defaults} />);
    expect(screen.queryByRole("button", { name: "Finalizar" })).toBeNull();
    rerender(<PapelariaSpPrimaryActions {...defaults} corelEditMode onFinalizarCorel={onFinalizarCorel} />);
    fireEvent.click(screen.getByRole("button", { name: "Finalizar" }));
    expect(onFinalizarCorel).toHaveBeenCalledOnce();
  });
});
