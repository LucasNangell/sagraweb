import { createFileRoute, Link } from "@tanstack/react-router";
import { CheckCircle2, Loader2 } from "lucide-react";
import { type FormEvent, useState } from "react";

import { lookupPasswordEmail, requestPasswordReset, type PasswordEmailPreview } from "@/features/auth/api";
import { forgotPasswordSchema } from "@/features/auth/passwordLoginSchema";

export const Route = createFileRoute("/login/forgot")({
  validateSearch: (search: Record<string, unknown>): { ponto?: string; primeiro?: boolean } => {
    const point = search["ponto"];
    return {
      ponto: typeof point === "string" || typeof point === "number" ? String(point) : undefined,
      primeiro: search["primeiro"] === true ? true : undefined,
    };
  },
  component: ForgotPasswordPage,
});

function ForgotPasswordPage() {
  const { ponto, primeiro } = Route.useSearch();
  const [point, setPoint] = useState(ponto ?? "");
  const [recipient, setRecipient] = useState<(PasswordEmailPreview & { ponto: number }) | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState("");
  const lookup = async (event: FormEvent) => {
    event.preventDefault();
    const values = forgotPasswordSchema.safeParse({ ponto: point.trim() });
    if (!values.success) {
      setError(values.error.issues[0]?.message ?? "Informe um ponto válido.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const pointNumber = Number(values.data.ponto);
      setRecipient({ ...await lookupPasswordEmail(pointNumber), ponto: pointNumber });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível consultar o ponto.");
    } finally {
      setSubmitting(false);
    }
  };

  const confirm = async () => {
    if (!recipient) return;
    setSubmitting(true);
    setError(null);
    try {
      const result = await requestPasswordReset(recipient.ponto, recipient.confirmation);
      setSuccessMessage(result.message);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível enviar o link.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-secondary-blue/95 p-4">
      <div className="w-full max-w-sm rounded-lg border-t-4 border-secondary-blue bg-white p-8 shadow-xl">
        <div className="mb-6 text-center">
          {successMessage && <CheckCircle2 className="mx-auto mb-3 size-10 text-primary-green" aria-hidden />}
          <h1 className="text-xl font-semibold text-secondary-blue">
            {successMessage ? "Verifique seu e-mail" : primeiro ? "Primeiro acesso" : "Recuperar senha"}
          </h1>
          {successMessage && <p className="mt-2 text-sm text-neutral-600" role="status">{successMessage}</p>}
        </div>

        {!successMessage && (recipient ? (
          <div className="space-y-4">
            <p className="text-sm text-sagra-text">
              Confirme o envio do link para o e-mail vinculado ao seu ponto.
            </p>
            <p className="break-all rounded-md bg-neutral-50 px-3 py-2 text-sm font-medium text-sagra-text">
              {recipient.email}
            </p>
            <button type="button" disabled={submitting} onClick={() => void confirm()} className="sagra-btn sagra-btn--primary sagra-btn--md w-full">
              {submitting && <Loader2 className="size-4 animate-spin" aria-hidden />}
              Confirmar envio
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={() => { setRecipient(null); setError(null); }}
              className="text-sm text-secondary-blue hover:underline"
            >
              Consultar ponto novamente
            </button>
          </div>
        ) : (
          <form onSubmit={(event) => void lookup(event)} className="space-y-4">
            <div>
              <label htmlFor="recovery-ponto" className="mb-1 block text-sm font-medium text-sagra-text">
                Ponto (apenas números)
              </label>
              <input
                id="recovery-ponto"
                type="text"
                inputMode="numeric"
                autoComplete="username"
                disabled={submitting}
                value={point}
                onChange={(event) => setPoint(event.target.value)}
                className="w-full rounded-md border border-sagra-border px-3 py-2 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green"
              />
            </div>
            <button type="submit" disabled={submitting} className="sagra-btn sagra-btn--primary sagra-btn--md w-full">
              {submitting && <Loader2 className="size-4 animate-spin" aria-hidden />}
              Localizar e-mail
            </button>
          </form>
        ))}

        {error && (
          <p role="alert" className="mt-4 rounded-md border border-sagra-danger/30 bg-red-50 px-3 py-2 text-sm text-sagra-danger">
            {error}
          </p>
        )}
        <p className="mt-4 text-center text-sm">
          <Link to="/login" search={{ redirect: undefined }} className="text-secondary-blue hover:underline">Voltar ao login</Link>
        </p>
      </div>
    </div>
  );
}
