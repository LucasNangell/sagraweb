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

it("mostra o estado do salvamento e não apaga o que está sendo digitado quando a resposta chega", async () => {
  const onSave = vi.fn();
  const mark: AnaliseLabMark = { id: 3, sessaoId: 1, tipo: "ponto", pagina: 1, paginas: "1", paginaOrigem: 1, geometria: { xMm: 1, yMm: 1 }, cor: "red", rotulo: "A", espelhar: false };
  const { rerender } = render(<AnaliseLabMarkCompactEditor mark={mark} allPagesSpec="1-4" saveState="saving" onSave={onSave} onDelete={() => {}} />);
  expect(screen.getByRole("status")).toHaveTextContent("Salvando…");
  const input = screen.getByPlaceholderText("Opcional");
  fireEvent.change(input, { target: { value: "AB" } });
  // Resposta de um salvamento anterior chega enquanto "AB" ainda não foi gravado.
  rerender(<AnaliseLabMarkCompactEditor mark={{ ...mark, rotulo: "A" }} allPagesSpec="1-4" saveState="saved" onSave={onSave} onDelete={() => {}} />);
  expect(input).toHaveValue("AB");
  expect(screen.getByRole("status")).toHaveTextContent("Salvo");
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ rotulo: "AB" })));
});

it("grava a edição pendente ao fechar o editor", () => {
  const onSave = vi.fn();
  const mark: AnaliseLabMark = { id: 4, sessaoId: 1, tipo: "ponto", pagina: 1, paginas: "1", paginaOrigem: 1, geometria: { xMm: 1, yMm: 1 }, cor: "red", espelhar: false };
  const { unmount } = render(<AnaliseLabMarkCompactEditor mark={mark} allPagesSpec="1-4" onSave={onSave} onDelete={() => {}} />);
  fireEvent.change(screen.getByPlaceholderText("Opcional"), { target: { value: "Fim" } });
  unmount();
  expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ rotulo: "Fim" }));
});
