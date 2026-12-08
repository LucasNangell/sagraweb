import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from "@tanstack/react-router";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Route as ForgotPasswordRoute } from "@/routes/login.forgot";
import { lookupPasswordEmail, requestPasswordReset } from "./api";

vi.mock("./api", () => ({
  lookupPasswordEmail: vi.fn(),
  requestPasswordReset: vi.fn(),
}));

function renderRecovery(url: string) {
  const root = createRootRoute();
  const forgot = createRoute({
    getParentRoute: () => root,
    path: "/login/forgot",
    validateSearch: ForgotPasswordRoute.options.validateSearch,
    component: ForgotPasswordRoute.options.component,
  });
  const login = createRoute({ getParentRoute: () => root, path: "/login" });
  const router = createRouter({
    routeTree: root.addChildren([forgot, login]),
    history: createMemoryHistory({ initialEntries: [url] }),
  });
  return render(<RouterProvider router={router} />);
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => vi.restoreAllMocks());

it("mostra o e-mail encontrado no primeiro acesso e só envia após confirmação", async () => {
  vi.mocked(lookupPasswordEmail).mockResolvedValue({ email: "pessoa@example.test", confirmation: "recibo" });
  vi.mocked(requestPasswordReset).mockResolvedValue({ message: "Confira seu e-mail." });
  renderRecovery("/login/forgot?ponto=12345&primeiro=true");

  expect(await screen.findByRole("heading", { name: "Primeiro acesso" })).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: /Ponto/ })).toHaveValue("12345");
  fireEvent.click(screen.getByRole("button", { name: "Localizar e-mail" }));
  expect(await screen.findByText("pessoa@example.test")).toBeInTheDocument();
  expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  expect(requestPasswordReset).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Confirmar envio" }));
  expect(await screen.findByText("Confira seu e-mail.")).toBeInTheDocument();
  expect(requestPasswordReset).toHaveBeenCalledWith(12345, "recibo");
});

it("mostra o contato do administrador quando a consulta não localiza e-mail", async () => {
  vi.mocked(lookupPasswordEmail).mockRejectedValue(new Error("Entre em contato com João Lucas, na Sefoc, pelo ramal 6-2734."));
  renderRecovery("/login/forgot");

  fireEvent.change(await screen.findByRole("textbox", { name: /Ponto/ }), { target: { value: "12345" } });
  fireEvent.click(screen.getByRole("button", { name: "Localizar e-mail" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("João Lucas, na Sefoc, pelo ramal 6-2734");
  expect(requestPasswordReset).not.toHaveBeenCalled();
});
