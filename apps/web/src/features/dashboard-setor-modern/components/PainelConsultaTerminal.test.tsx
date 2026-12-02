import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ConsultaOsDetails, PainelConsultaTerminal } from "./PainelConsultaTerminal";
import { searchOs } from "@/api/os";
import { fetchUserNameByPonto } from "@/features/auth/api";
import { apiFetch } from "@/lib/api";

vi.mock("@/api/os", () => ({
  searchOs: vi.fn(async () => ({ data: [
    { nr_os: 1, ano: 2026, titulo: "Primeira", solicitante: "Ana" },
    { nr_os: 2, ano: 2026, titulo: "Segunda", solicitante: "Bia" },
  ], meta: {} })),
  fetchOsDetails: vi.fn(async () => ({ Titulo: "Segunda", Observ: "Detalhes" })),
}));
vi.mock("@/api/painelTerminal", () => ({ fetchTerminalOsConsulta: vi.fn() }));
vi.mock("@/features/auth/api", () => ({ fetchUserNameByPonto: vi.fn(async () => ({ nome: "Maria", requiresPassword: false })) }));
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn() }));

const config = { enabled: true, titulo: "F4", solicitante: "F5", numero: "F6" };
afterEach(() => { cleanup(); vi.useRealTimers(); vi.clearAllMocks(); });

it("consulta, navega e retorna aos filtros pelas teclas configuradas", async () => {
  render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  expect(screen.getByLabelText(/F6 Número da OS/)).toHaveFocus();
  const inputs = screen.getAllByRole("textbox");
  expect(inputs.map((input) => input.getAttribute("placeholder"))).toEqual(["Ex.: 1234/2026", "Digite título", "Digite solicitante"]);
  fireEvent.keyDown(document, { key: "ArrowRight" });
  expect(screen.getByLabelText(/F4 Título/)).toHaveFocus();
  fireEvent.keyDown(document, { key: "ArrowRight" });
  expect(screen.getByLabelText(/F5 Solicitante/)).toHaveFocus();
  fireEvent.keyDown(document, { key: "ArrowLeft" });
  expect(screen.getByLabelText(/F4 Título/)).toHaveFocus();
  fireEvent.change(screen.getByLabelText(/F4 Título/), { target: { value: "seg" } });
  await screen.findByText("Segunda");
  expect(screen.getByText("0001/26")).toBeVisible();
  expect(screen.getByText("0002/26")).toBeVisible();
  fireEvent.keyDown(document, { key: "ArrowDown" });
  fireEvent.keyDown(document, { key: "Enter" });
  expect(await screen.findByText("Título:")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "OS 0002/26" })).toBeVisible();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(await screen.findByText("Segunda")).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "ArrowDown" });
  fireEvent.keyDown(document, { key: "Enter" });
  expect(await screen.findByText("Título:")).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "F5" });
  await waitFor(() => expect(screen.getByLabelText(/F5 Solicitante/)).toHaveFocus());
  const backspace = new KeyboardEvent("keydown", { key: "Backspace", bubbles: true, cancelable: true });
  fireEvent(screen.getByLabelText(/F5 Solicitante/), backspace);
  expect(backspace.defaultPrevented).toBe(false);
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it.each([
  ["Prometido p/", "prometido"],
  ["Solicitado p/", "solicitado"],
  ["Normal", undefined],
])("mostra apenas os campos solicitados na ordem e destaca %s", (prazo, prioridade) => {
  const { container } = render(<ConsultaOsDetails row={{
    nr_os: 321, ano: 2026, situacao: "Em Execução", setor: "SEIMP",
    last_update: "2026-11-28T10:45:00", andamento_ponto: "123", andamento_usuario: "Maria",
  }} data={{
    TipoPublicacaoLink: "Cartaz", Titulo: "Campanha", NomeUsuario: "Ana", Tiragem: 500,
    DescAcabamento: "Dobra", EntregPrazoLink: prazo, EntregData: "2026-12-12", EntregaFormaLink: "Retirada", Observ: "Não exibir",
  }} />);
  const labels = Array.from(container.querySelectorAll(".consulta-detail-label"), (node) => node.textContent);
  expect(labels).toEqual(["NROS/ANO:", "Produto:", "Título:", "Solicitante:", "Tiragem:", "Acabamento:", "Prazo:", "Data Entrega:", "Forma de entrega:", "Situação:", "Setor:", "Data:", "Ponto (Usuário):"]);
  expect(screen.getByText("0321/26")).toBeInTheDocument();
  expect(screen.getByText("12/12/2026")).toBeInTheDocument();
  expect(screen.getByText("28/11/2026")).toBeInTheDocument();
  expect(screen.getByText("123 (Maria)")).toBeInTheDocument();
  expect(screen.queryByText("Não exibir")).not.toBeInTheDocument();
  expect(container.querySelector(".consulta-detail-deadline")?.getAttribute("data-priority") ?? undefined).toBe(prioridade);
});

it("obtém o nome do autor do andamento e mantém o ponto", async () => {
  vi.mocked(searchOs).mockResolvedValueOnce({ data: [{ nr_os: 9, ano: 2026, titulo: "Teste", andamento_ponto: "123" }], meta: { page: 1, limit: 50 } });
  render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  fireEvent.keyDown(document, { key: "ArrowRight" });
  fireEvent.change(screen.getByLabelText(/F4 Título/), { target: { value: "teste" } });
  await screen.findByText("Teste");
  fireEvent.keyDown(document, { key: "Enter" });
  expect(await within(screen.getByRole("dialog")).findByText("123 (Maria)")).toBeInTheDocument();
  expect(fetchUserNameByPonto).toHaveBeenCalledWith(123);
});

it("obtém o usuário pelo painel quando a consulta local não está disponível", async () => {
  vi.mocked(fetchUserNameByPonto).mockResolvedValueOnce({ nome: null, requiresPassword: false });
  vi.mocked(apiFetch).mockResolvedValueOnce({ data: [{ nr_os: 9, ano: 2026, andamento_ponto: "123", andamento_usuario: "Maria" }] });
  vi.mocked(searchOs).mockResolvedValueOnce({ data: [{ nr_os: 9, ano: 2026, titulo: "Teste", andamento_ponto: "123" }], meta: { page: 1, limit: 50 } });
  render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  fireEvent.keyDown(document, { key: "ArrowRight" });
  fireEvent.change(screen.getByLabelText(/F4 Título/), { target: { value: "teste" } });
  await screen.findByText("Teste");
  fireEvent.keyDown(document, { key: "Enter" });
  expect(await screen.findByText("123 (Maria)")).toBeInTheDocument();
  expect(apiFetch).toHaveBeenCalledWith(expect.stringContaining("painel=true"));
});

it("fecha após um minuto sem interação e não abre quando desativado", () => {
  vi.useFakeTimers();
  const { rerender } = render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  act(() => vi.advanceTimersByTime(59_000));
  fireEvent.keyDown(document, { key: "F6" });
  act(() => vi.advanceTimersByTime(59_000));
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  act(() => vi.advanceTimersByTime(1_000));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  rerender(<PainelConsultaTerminal config={{ ...config, enabled: false }} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("limpa os demais filtros ao trocar de campo por seta, tecla configurada ou clique", async () => {
  render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  const numero = screen.getByLabelText(/F6 Número da OS/);
  const titulo = screen.getByLabelText(/F4 Título/);
  const solicitante = screen.getByLabelText(/F5 Solicitante/);
  fireEvent.change(numero, { target: { value: "123" } });
  fireEvent.keyDown(document, { key: "ArrowRight" });
  expect(numero).toHaveValue("");
  fireEvent.change(titulo, { target: { value: "Cartaz" } });
  fireEvent.keyDown(document, { key: "F5" });
  await waitFor(() => expect(solicitante).toHaveFocus());
  expect(titulo).toHaveValue("");
  fireEvent.change(solicitante, { target: { value: "Maria" } });
  fireEvent.focus(numero);
  expect(solicitante).toHaveValue("");
});

it("carrega a próxima página ao navegar além do último resultado", async () => {
  vi.mocked(searchOs)
    .mockResolvedValueOnce({ data: [{ nr_os: 1, ano: 2026, titulo: "Primeira" }], meta: { page: 1, limit: 50, has_next: true } })
    .mockResolvedValueOnce({ data: [{ nr_os: 2, ano: 2026, titulo: "Segunda" }], meta: { page: 2, limit: 50, has_next: false } });
  render(<PainelConsultaTerminal config={config} blocked={false} authenticated />);
  fireEvent.keyDown(document, { key: " " });
  fireEvent.keyDown(document, { key: "ArrowRight" });
  fireEvent.change(screen.getByLabelText(/F4 Título/), { target: { value: "busca" } });
  await screen.findByText("Primeira");
  fireEvent.keyDown(document, { key: "ArrowDown" });
  expect(await screen.findByText("Segunda")).toBeInTheDocument();
  expect(vi.mocked(searchOs).mock.calls[1]?.[0].page).toBe(2);
});
