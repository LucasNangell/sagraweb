import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useReplyTemplates } from "@/api/hooks/useEmailQueries";
import { buildEmailEditSrcDoc, replySubject, serializeEmailDocument } from "../utils";
import { EmailReplyDialog } from "./EmailReplyDialog";

vi.mock("@/api/hooks/useEmailQueries", () => ({ useReplyTemplates: vi.fn() }));

vi.mock("./EmailHtmlEditor", () => ({
  EmailHtmlEditor: ({ html, onChange }: { html: string; onChange: (h: string) => void }) => (
    <textarea aria-label="Corpo" defaultValue={html} onChange={(e) => onChange(e.target.value)} />
  ),
}));

const onSend = vi.fn();

function setup(templates: unknown[]) {
  vi.mocked(useReplyTemplates).mockReturnValue({
    data: { templates },
    isPending: false,
    isError: false,
  } as never);
  render(
    <EmailReplyDialog
      os={100}
      ano={2026}
      to="cliente@x.br"
      defaultSubject="RE: Pedido"
      sending={false}
      onClose={vi.fn()}
      onSend={onSend}
    />,
  );
}

describe("EmailReplyDialog", () => {
  beforeEach(() => onSend.mockClear());

  it("só envia depois de escolher o modelo e confirmar", () => {
    setup([{ id: 7, nome: "Recebido", subject: "", html: "<p>Olá</p>" }]);
    const send = screen.getByRole("button", { name: "Enviar resposta" });
    expect(send).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Recebido" }));
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByText("RE: Pedido")).toBeInTheDocument();

    fireEvent.click(send);
    expect(onSend).toHaveBeenCalledWith(7, undefined);
  });

  it("envia o texto editado e confirma antes de descartá-lo", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
    setup([
      { id: 7, nome: "Recebido", subject: "", html: "<p>Olá</p>" },
      { id: 8, nome: "Outro", subject: "", html: "<p>Outro</p>" },
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Recebido" }));
    fireEvent.change(screen.getByLabelText("Corpo"), { target: { value: "<p>Editado</p>" } });

    fireEvent.click(screen.getByRole("button", { name: "Outro" }));
    expect(confirm).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Enviar resposta" }));
    expect(onSend).toHaveBeenLastCalledWith(7, "<p>Editado</p>");

    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByRole("button", { name: "Outro" }));
    fireEvent.click(screen.getByRole("button", { name: "Enviar resposta" }));
    expect(onSend).toHaveBeenLastCalledWith(8, undefined);
    confirm.mockRestore();
  });

  it("não envia no e-mail o que só serve para editar na tela", () => {
    const doc = new DOMParser().parseFromString(
      buildEmailEditSrcDoc("<html><head></head><body><p>Olá</p></body></html>"),
      "text/html",
    );
    const html = serializeEmailDocument(doc);
    expect(html).toContain("<p>Olá</p>");
    expect(html).not.toMatch(/contenteditable|<style>/);
  });

  it("orienta quando não há modelos", () => {
    setup([]);
    expect(screen.getByText(/Nenhum modelo cadastrado/)).toBeInTheDocument();
  });

  it("não duplica o prefixo de resposta", () => {
    expect(replySubject("Pedido")).toBe("RE: Pedido");
    expect(replySubject("Res: Pedido")).toBe("Res: Pedido");
  });
});
