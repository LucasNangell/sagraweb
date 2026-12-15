import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import type { AnaliseLabMark } from "@/api/analiseLab";
import { AnaliseLabMarkCompactEditor } from "./AnaliseLabMarkCompactEditor";

it("preserva o escopo global ao abrir e editar uma marca", async () => {
  const onSave = vi.fn();
  const mark: AnaliseLabMark = { id: 1, sessaoId: 1, tipo: "ponto", pagina: 0, paginas: null, paginaOrigem: 1, geometria: { xMm: 10, yMm: 10 }, cor: "red", espelhar: false };
  render(<AnaliseLabMarkCompactEditor mark={mark} allPagesSpec="1-4" onSave={onSave} onDelete={() => {}} />);
  await new Promise((resolve) => setTimeout(resolve, 400));
  expect(onSave).not.toHaveBeenCalled();
  fireEvent.change(screen.getByPlaceholderText("Opcional"), { target: { value: "Teste" } });
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ pagina: 0, paginas: null, rotulo: "Teste" })));
});

it("troca a cor pelo seletor de amostras e grava o nome da cor", async () => {
  const onSave = vi.fn();
  const mark: AnaliseLabMark = { id: 2, sessaoId: 1, tipo: "retangulo", pagina: 1, paginas: "1", paginaOrigem: 1, geometria: { xMm: 1, yMm: 1, wMm: 5, hMm: 5 }, cor: "red", espelhar: false };
  render(<AnaliseLabMarkCompactEditor mark={mark} allPagesSpec="1-4" onSave={onSave} onDelete={() => {}} />);
  expect(screen.getByRole("radio", { name: "Vermelho neon" })).toBeChecked();
  expect(screen.queryByRole("radio", { name: "Preto" })).toBeNull();
  fireEvent.click(screen.getByRole("radio", { name: "Magenta" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ cor: "purple" })));
});
