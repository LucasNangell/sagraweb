import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AnaliseLabMark } from "@/api/analiseLab";
import { AnaliseLabMarkCompactEditor } from "./AnaliseLabMarkCompactEditor";

it("preserva o escopo global ao abrir e editar uma marca", async () => {
  const onSave = vi.fn();
  const mark = { id: 1, tipo: "ponto", pagina: 0, paginas: null, paginaOrigem: 1, geometria: { xMm: 10, yMm: 10 }, cor: "red", espelhar: false } as AnaliseLabMark;
  render(<AnaliseLabMarkCompactEditor mark={mark} allPagesSpec="1-4" onSave={onSave} onDelete={() => {}} />);
  await new Promise((resolve) => setTimeout(resolve, 400));
  expect(onSave).not.toHaveBeenCalled();
  fireEvent.change(screen.getByPlaceholderText("Opcional"), { target: { value: "Teste" } });
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ pagina: 0, paginas: null, rotulo: "Teste" })));
});
