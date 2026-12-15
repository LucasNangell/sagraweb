import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { AnaliseLabConcluir } from "./AnaliseLabConcluir";

const fetchReport = vi.fn();
vi.mock("@/api/analiseLab", () => ({ fetchAnaliseLabRelatorio: (...args: unknown[]) => fetchReport(...args), concluirAnaliseLab: vi.fn() }));
vi.mock("@/features/analise/components/AnaliseHtmlViewer", () => ({ AnaliseHtmlViewer: ({ html }: { html: string }) => <div>{html}</div> }));

it("descarta prévia anterior quando a próxima consulta falha", async () => {
  fetchReport.mockResolvedValueOnce({ html: "Relatório anterior" }).mockRejectedValueOnce(new Error("Falha na consulta"));
  const props = { ano: 2026, osId: 1, onClose: vi.fn() };
  const view = render(<AnaliseLabConcluir {...props} open />);
  expect(await screen.findByText("Relatório anterior")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Concluir" })).toBeEnabled();
  view.rerender(<AnaliseLabConcluir {...props} open={false} />);
  view.rerender(<AnaliseLabConcluir {...props} open />);
  await waitFor(() => expect(screen.getByText("Falha na consulta")).toBeInTheDocument());
  expect(screen.queryByText("Relatório anterior")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Concluir" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Fechar" }));
  expect(props.onClose).toHaveBeenCalled();
});
