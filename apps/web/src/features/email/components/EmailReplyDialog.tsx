import { cn } from "@sagra/ui";
import { Loader2, Send } from "lucide-react";
import { useEffect, useState } from "react";

import { useReplyTemplates } from "@/api/hooks/useEmailQueries";
import { EmailHtmlViewer } from "./EmailHtmlViewer";

interface EmailReplyDialogProps {
  os: number;
  ano: number;
  to: string;
  defaultSubject: string;
  sending: boolean;
  onClose: () => void;
  onSend: (templateId: number) => void;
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
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const templates = query.data?.templates ?? [];
  const selected = templates.find((t) => t.id === selectedId) ?? null;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !sending) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, sending]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      role="dialog"
      aria-modal
      aria-label="Responder e-mail"
      onClick={sending ? undefined : onClose}
    >
      <div
        className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-xl border border-slate-200 bg-white p-4 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-sm font-semibold text-slate-900">
          Responder — OS {os}/{ano}
        </h2>
        <p className="mt-1 text-xs text-slate-500">
          Escolha o modelo e confira a prévia. O envio registra o andamento «Pendência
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
                    aria-pressed={t.id === selectedId}
                    disabled={sending}
                    onClick={() => setSelectedId(t.id)}
                    className={cn(
                      "w-full rounded-md px-2 py-2 text-left text-sm",
                      t.id === selectedId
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
                  <EmailHtmlViewer html={selected.html} />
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
            onClick={onClose}
            disabled={sending}
          >
            Cancelar
          </button>
          <button
            type="button"
            className="sagra-btn sagra-btn--secondary sagra-btn--md"
            disabled={sending || !selected}
            onClick={() => selected && onSend(selected.id)}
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
