import { zodResolver } from "@hookform/resolvers/zod";
import { createFileRoute } from "@tanstack/react-router";
import { Loader2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";

import { fetchUserNameByPonto } from "@/features/auth/api";
import { loginSchema, type LoginFormValues } from "@/features/auth/loginSchema";
import { PasswordHelpLinks } from "@/features/auth/PasswordHelpLinks";
import {
  passwordLoginSchema,
  type PasswordLoginFormValues,
} from "@/features/auth/passwordLoginSchema";
import { resolveDefaultAppRoute } from "@/components/layout/nav-config";
import { PainelOsPwaHead } from "@/components/pwa/PainelOsPwaHead";
import { getPainelOsInstallVariant } from "@/components/pwa/usePainelOsManifest";
import { useAuthStore } from "@/features/auth/authStore";
import { apiUrl } from "@/lib/api";
import { sanitizePontoDigits } from "@/lib/format";
import { isPublicWebHostname } from "@/lib/publicHost";
import { normalizeAppRedirect } from "@/lib/normalizeRedirect";

const PONTO_HINT = "Informe somente números do ponto, sem letras, pontos ou traços.";
const LOGIN_HINT = "Use o e-mail cadastrado ou o ponto numérico.";

export const Route = createFileRoute("/login/")({
  validateSearch: (search: Record<string, unknown>): { redirect?: string } => ({
    redirect: normalizeAppRedirect(
      typeof search["redirect"] === "string" ? search["redirect"] : undefined,
    ),
  }),
  component: LoginPage,
});

function useAuthMode(): "ponto" | "password" | null {
  const [mode, setMode] = useState<"ponto" | "password" | null>(null);

  useEffect(() => {
    const preferPassword = isPublicWebHostname();

    void fetch(apiUrl("/config/public"), { credentials: "include" })
      .then(async (r) => {
        if (!r.ok) {
          return { authMode: preferPassword ? "password" : "ponto" };
        }
        const text = await r.text();
        if (!text.trim()) {
          return { authMode: preferPassword ? "password" : "ponto" };
        }
        try {
          return JSON.parse(text) as { authMode?: string };
        } catch {
          return { authMode: preferPassword ? "password" : "ponto" };
        }
      })
      .then((data) => {
        const apiPassword = data?.authMode === "password";
        setMode(apiPassword || preferPassword ? "password" : "ponto");
      })
      .catch(() => setMode(preferPassword ? "password" : "ponto"));
  }, []);

  return mode;
}

function LoginPage() {
  const login = useAuthStore((s) => s.login);
  const loginPassword = useAuthStore((s) => s.loginPassword);
  const hydrate = useAuthStore((s) => s.hydrate);
  const isSubmitting = useAuthStore((s) => s.isSubmitting);
  const error = useAuthStore((s) => s.error);
  const clearError = useAuthStore((s) => s.clearError);
  const navigate = Route.useNavigate();
  const { redirect: redirectTo } = Route.useSearch();
  const authMode = useAuthMode();
  const painelPwaVariant = getPainelOsInstallVariant("/login", redirectTo);

  useEffect(() => {
    void hydrate().then(() => {
      const state = useAuthStore.getState();
      if (state.isAuthenticated) {
        void navigate({ to: resolveDefaultAppRoute(state.permissions, redirectTo) });
      }
    });
  }, [hydrate, navigate, redirectTo]);

  const pontoForm = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { ponto: "", nome: "", password: "" },
  });

  const passwordForm = useForm<PasswordLoginFormValues>({
    resolver: zodResolver(passwordLoginSchema),
    defaultValues: { login: "", password: "" },
  });

  const pontoValue = pontoForm.watch("ponto");
  const publicLoginId = passwordForm.watch("login").trim();
  const [passwordlessPonto, setPasswordlessPonto] = useState<string | null>(null);
  const requiresPassword = pontoValue !== passwordlessPonto;

  useEffect(() => {
    const digits = pontoValue.replace(/\D/g, "");
    setPasswordlessPonto(null);
    pontoForm.setValue("nome", "");
    if (!digits) {
      return;
    }
    const pontoNum = Number.parseInt(digits, 10);
    if (!Number.isFinite(pontoNum) || pontoNum <= 0) {
      return;
    }

    let cancelled = false;
    const timer = window.setTimeout(() => {
      void fetchUserNameByPonto(pontoNum)
        .then(({ nome, requiresPassword: needsPwd }) => {
          if (cancelled || pontoForm.getValues("ponto") !== digits || needsPwd) return;
          pontoForm.setValue("nome", nome ?? "");
          pontoForm.setValue("password", "");
          setPasswordlessPonto(digits);
        })
        .catch(() => {
          // Sem confirmação do vínculo, mantenha o formulário com senha.
        });
    }, 300);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [pontoValue, pontoForm]);

  const onPontoSubmit = pontoForm.handleSubmit(async (values) => {
    clearError();
    const ponto = Number.parseInt(values.ponto, 10);
    await login(ponto, values.nome, requiresPassword ? values.password : undefined);
    const state = useAuthStore.getState();
    if (state.isAuthenticated) {
      await navigate({ to: resolveDefaultAppRoute(state.permissions, redirectTo) });
    } else if (!requiresPassword) {
      setPasswordlessPonto(null);
    }
  });

  const onPasswordSubmit = passwordForm.handleSubmit(async (values) => {
    clearError();
    const raw = values.login.trim();
    const loginId = raw.includes("@") ? raw : sanitizePontoDigits(raw);
    await loginPassword(loginId, values.password);
    const state = useAuthStore.getState();
    if (state.isAuthenticated) {
      await navigate({ to: resolveDefaultAppRoute(state.permissions, redirectTo) });
    }
  });

  if (authMode === null) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-secondary-blue/95">
        <Loader2 className="size-8 animate-spin text-white" aria-hidden />
      </div>
    );
  }

  const isPasswordMode = authMode === "password";

  return (
    <div className="flex min-h-screen items-center justify-center bg-secondary-blue/95 p-4">
      {painelPwaVariant ? <PainelOsPwaHead variant={painelPwaVariant} /> : null}
      <div className="w-full max-w-sm rounded-lg border-t-4 border-secondary-blue bg-white p-8 shadow-xl">
        <div className="mb-6 text-center">
          <h1 className="text-xl font-semibold text-secondary-blue">SAGRA Web</h1>
          <p className="mt-1 text-sm text-neutral-600">
          {isPasswordMode ? "Acesso via internet" : "Acesso pela rede interna"}
          </p>
        </div>

        {isPasswordMode ? (
          <form onSubmit={(e) => void onPasswordSubmit(e)} className="space-y-4">
            <div>
              <label htmlFor="login" className="mb-1 block text-sm font-medium text-sagra-text">
                E-mail ou ponto
              </label>
              <input
                id="login"
                type="text"
                autoComplete="username"
                className="w-full rounded-md border border-sagra-border px-3 py-2 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green"
                placeholder="E-mail ou ponto numérico (ex.: 918713)"
                {...passwordForm.register("login")}
              />
              <p className="mt-1 text-xs text-neutral-500">{LOGIN_HINT}</p>
              {passwordForm.formState.errors.login && (
                <p className="mt-1 text-xs text-sagra-danger">
                  {passwordForm.formState.errors.login.message}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="password" className="mb-1 block text-sm font-medium text-sagra-text">
                Senha
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                className="w-full rounded-md border border-sagra-border px-3 py-2 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green"
                {...passwordForm.register("password")}
              />
              {passwordForm.formState.errors.password && (
                <p className="mt-1 text-xs text-sagra-danger">
                  {passwordForm.formState.errors.password.message}
                </p>
              )}
              <PasswordHelpLinks ponto={publicLoginId.includes("@") ? undefined : sanitizePontoDigits(publicLoginId)} />
            </div>

            {error && (
              <div
                role="alert"
                className="rounded-md border border-sagra-danger/30 bg-red-50 px-3 py-2 text-sm text-sagra-danger"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="sagra-btn sagra-btn--primary sagra-btn--md"
            >
              {isSubmitting && <Loader2 className="size-4 animate-spin" />}
              Entrar
            </button>
          </form>
        ) : (
          <form onSubmit={(e) => void onPontoSubmit(e)} className="space-y-4">
            <div>
              <label htmlFor="ponto" className="mb-1 block text-sm font-medium text-sagra-text">
                Ponto (apenas números)
              </label>
              <div className="relative">
                <span
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm font-medium text-neutral-600"
                  aria-hidden
                >
                  P_
                </span>
                <input
                  id="ponto"
                  type="text"
                  inputMode="numeric"
                  pattern="[0-9]*"
                  autoComplete="username"
                  className="w-full rounded-md border border-sagra-border py-2 pl-9 pr-3 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green"
                  placeholder="918713"
                  value={pontoValue}
                  onChange={(e) => {
                    pontoForm.setValue("ponto", sanitizePontoDigits(e.target.value), {
                      shouldValidate: true,
                    });
                  }}
                  onBlur={() => {
                    void pontoForm.trigger("ponto");
                  }}
                />
              </div>
              <p className="mt-1 text-xs text-neutral-500">{PONTO_HINT}</p>
              {pontoForm.formState.errors.ponto && (
                <p className="mt-1 text-xs text-sagra-danger">
                  {pontoForm.formState.errors.ponto.message}
                </p>
              )}
            </div>

            {!requiresPassword && pontoForm.watch("nome") ? (
              <p className="text-sm text-neutral-600">{pontoForm.watch("nome")}</p>
            ) : null}

            {requiresPassword ? (
              <div>
                <label
                  htmlFor="local-password"
                  className="mb-1 block text-sm font-medium text-sagra-text"
                >
                  Senha
                </label>
                <input
                  id="local-password"
                  type="password"
                  autoComplete="current-password"
                  className="w-full rounded-md border border-sagra-border px-3 py-2 text-sm outline-none focus:border-primary-green focus:ring-1 focus:ring-primary-green"
                  {...pontoForm.register("password")}
                />
                {pontoForm.formState.errors.password && (
                  <p className="mt-1 text-xs text-sagra-danger">
                    {pontoForm.formState.errors.password.message}
                  </p>
                )}
                <PasswordHelpLinks ponto={pontoValue} />
              </div>
            ) : null}

            {error && (
              <div
                role="alert"
                className="rounded-md border border-sagra-danger/30 bg-red-50 px-3 py-2 text-sm text-sagra-danger"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting}
              className="sagra-btn sagra-btn--primary sagra-btn--md"
            >
              {isSubmitting && <Loader2 className="size-4 animate-spin" />}
              Entrar
            </button>
          </form>
        )}

        <p className="mt-4 text-center text-xs text-neutral-500">
          {isPasswordMode
            ? "Use o e-mail cadastrado ou o ponto numérico (somente dígitos)."
            : "A senha só é dispensada quando o IP do computador está vinculado ao seu usuário."}
        </p>
      </div>
    </div>
  );
}
