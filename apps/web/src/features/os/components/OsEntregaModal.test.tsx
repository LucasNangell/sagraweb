import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { OsEntregaModal } from "./OsEntregaModal";

describe("OsEntregaModal", () => {
  it("preserva o preenchimento em atualizações e reinicializa ao reabrir", () => {
    const onConfirm = vi.fn();
    const onClose = vi.fn();
    const defaults = { nr_ponto: "123", entregue_por: "123", setor: "SEFOC" };
    const { rerender } = render(
      <OsEntregaModal open defaults={defaults} onClose={onClose} onConfirm={onConfirm} />,
    );

    fireEvent.change(screen.getByLabelText("Armazenado em"), { target: { value: "Arquivo" } });
    fireEvent.change(screen.getByLabelText("Entregue para"), { target: { value: "Maria" } });
    fireEvent.change(screen.getByLabelText("Setor"), { target: { value: "Outro" } });
    rerender(<OsEntregaModal open defaults={{ ...defaults }} onClose={onClose} onConfirm={onConfirm} />);

    expect(screen.getByLabelText("Armazenado em")).toHaveValue("Arquivo");
    expect(screen.getByLabelText("Entregue para")).toHaveValue("Maria");
    expect(screen.getByLabelText("Setor")).toHaveValue("Outro");
    fireEvent.click(screen.getByRole("button", { name: "Confirmar entrega" }));
    expect(onConfirm).toHaveBeenCalledWith(expect.objectContaining({
      armazenado_em: "Arquivo", entregue_para: "Maria", setor: "Outro", nr_ponto: "123",
    }));

    rerender(<OsEntregaModal open={false} defaults={defaults} onClose={onClose} onConfirm={onConfirm} />);
    rerender(<OsEntregaModal open defaults={{ ...defaults, setor: "NOVO" }} onClose={onClose} onConfirm={onConfirm} />);
    expect(screen.getByLabelText("Armazenado em")).toHaveValue("");
    expect(screen.getByLabelText("Entregue para")).toHaveValue("");
    expect(screen.getByLabelText("Setor")).toHaveValue("NOVO");
  });
});
