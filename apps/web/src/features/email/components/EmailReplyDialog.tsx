import { cn } from "@sagra/ui";
import { Loader2, Send } from "lucide-react";
import { useEffect, useState } from "react";

import { useReplyTemplates } from "@/api/hooks/useEmailQueries";
import type { ReplyTemplate } from "../types";
import { EmailHtmlEditor } from "./EmailHtmlEditor";

interface EmailReplyDialogProps {
  os: number;
  ano: number;
  to: string;
  defaultSubject: string;
  sending: boolean;
  onClose: () => void;
  /** `html` só vem quando o texto do modelo foi editado. */
  onSend: (templateId: number, html?: string) => void;
}

export function EmailReplyDialog({
  os,
  ano,
  to,
  defaultSubject,
  sending,
  onClose,
  onSend,
}: EmailReplyDialogProps) {
  const query = useReplyTemplates(ano, os);
  const [selected, setSelected] = useState<ReplyTemplate | null>(null);
  const [editedHtml, setEditedHtml] = useState<string>();
  const templates = query.data?.templates ?? [];

  const confirmDiscard = () =>
    editedHtml === undefined || window.confirm("Descartar o texto editado?");
  const close = () => {
    if (!sending && confirmDiscard()) onClose();
  };
  const select = (template: ReplyTemplate) => {
    if (template.id === selected?.id || !confirmDiscard()) return;
    setSelected(template);
    setEditedHtml(undefined);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal
      aria-label="Responder e-mail"
      onClick={close}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-sm font-semibold text-slate-900">
          Responder — OS {os}/{ano}
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Escolha o modelo e, se precisar, edite o texto: a mudança vale só para este envio. O envio registra o andamento «Pendência
          Usuário» na OS.
        </p>

        {query.isPending ? (
          <p className="flex items-center gap-2 py-8 text-sm text-slate-500">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            Carregando modelos…
          </p>
        ) : query.isError ? (
          <p role="alert" className="py-8 text-sm text-red-600">
            {query.error.message}
          </p>
        ) : templates.length === 0 ? (
          <p className="py-8 text-sm text-slate-500">
            Nenhum modelo cadastrado. O administrador pode criá-los em Configurações › E-mail ›
            E-mails de resposta.
          </p>
        ) : (
          <div className="mt-3 flex min-h-0 flex-1 flex-col gap-3 md:flex-row">
            <ul className="max-h-40 shrink-0 space-y-1 overflow-y-auto md:max-h-none md:w-60">
              {templates.map((t) => (
                <li key={t.id}>
                  <button
                    type="button"
                    autoFocus={t === templates[0]}
                    aria-pressed={t.id === selected?.id}
                    disabled={sending}
                    onClick={() => select(t)}
                    className={cn(
                      "w-full rounded-md px-2 py-2 text-left text-sm",
                      t.id === selected?.id
                        ? "bg-secondary-blue/10 font-semibold text-secondary-blue"
                        : "text-slate-700 hover:bg-slate-100",
                    )}
                  >
                    {t.nome}
                  </button>
                </li>
              ))}
            </ul>
            <div className="min-h-48 min-w-0 flex-1 overflow-y-auto rounded-lg border border-slate-200 p-3">
              {selected ? (
                <>
                  <p className="text-xs text-slate-600">
                    <strong>Para:</strong> {to}
                  </p>
                  <p className="mb-3 text-xs text-slate-600">
                    <strong>Assunto:</strong> {selected.subject || defaultSubject}
                  </p>
                  <EmailHtmlEditor key={selected.id} html={selected.html} onChange={setEditedHtml} />
                </>
              ) : (
                <p className="text-sm text-slate-500">Selecione um modelo para ver a prévia.</p>
              )}
            </div>
          </div>
        )}

        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            className="sagra-btn sagra-btn--outline sagra-btn--md"
            onClick={close}
            disabled={sending}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="sagra-btn sagra-btn--secondary sagra-btn--md"
            disabled={sending || !selected}
            onClick={() => selected && onSend(selected.id, editedHtml)}
          >
            {sending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <Send className="size-4" aria-hidden />
            )}
            Enviar resposta
          </button>
        </div>
      </div>
    </div>
  );
}
