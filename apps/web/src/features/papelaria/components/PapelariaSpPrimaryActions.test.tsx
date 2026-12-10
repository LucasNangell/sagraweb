import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { PapelariaSpPrimaryActions } from "./PapelariaSpPrimaryActions";

describe("Ações da SP na Papelaria", () => {
  const defaults = {
    corelEditMode: false,
    disabled: false,
    finalizarPending: false,
    onFinalizarCorel: () => {},
  };

  it("permite finalizar somente depois de abrir o arquivo para edição no Corel", () => {
    const onFinalizarCorel = vi.fn();
    const { rerender } = render(<PapelariaSpPrimaryActions {...defaults} />);
    expect(screen.queryByRole("button", { name: "Finalizar" })).toBeNull();
    rerender(<PapelariaSpPrimaryActions {...defaults} corelEditMode onFinalizarCorel={onFinalizarCorel} />);
    fireEvent.click(screen.getByRole("button", { name: "Finalizar" }));
    expect(onFinalizarCorel).toHaveBeenCalledOnce();
  });
});
