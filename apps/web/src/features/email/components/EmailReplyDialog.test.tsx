import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useReplyTemplates } from "@/api/hooks/useEmailQueries";
import { replySubject } from "../utils";
import { EmailReplyDialog } from "./EmailReplyDialog";

vi.mock("@/api/hooks/useEmailQueries", () => ({ useReplyTemplates: vi.fn() }));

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
    expect(onSend).toHaveBeenCalledWith(7);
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
