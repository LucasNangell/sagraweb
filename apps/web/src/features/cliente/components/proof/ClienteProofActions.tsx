import { CheckCircle2, Info, Loader2, MessageSquareWarning } from "lucide-react";

import { ClienteProofPontoInput } from "./ClienteProofPontoInput";

interface ClienteProofActionsProps {
  nomeCliente: string;
  ponto: string;
  observacao: string;
  onNomeChange: (value: string) => void;
  onPontoChange: (value: string) => void;
  onObservacaoChange: (value: string) => void;
  onApproveClick: () => void;
  onRejectClick: () => void;
  isPending: boolean;
  errorMsg: string | null;
  disabled?: boolean;
  /** Papelaria: alterações via campos — observação livre opcional no primeiro passo. */
  requireObsForReject?: boolean;
  /** Portal público /portal/aprovacao — layout e validação específicos. */
  publicPortal?: boolean;
  nomeLookupPending?: boolean;
  /** Bloqueia o nome enquanto o lookup GAL do ponto não terminou. */
  nomeLocked?: boolean;
  /** Observação do SEFOC ao cliente: box destacado acima do ponto. */
  obsCliente?: string;
}

export function ClienteProofActions({
  nomeCliente,
  ponto,
  observacao,
  onNomeChange,
  onPontoChange,
  onObservacaoChange,
  onApproveClick,
  onRejectClick,
  isPending,
  errorMsg,
  disabled = false,
  requireObsForReject = true,
  publicPortal = false,
  nomeLookupPending = false,
  nomeLocked = false,
  obsCliente,
}: ClienteProofActionsProps) {
  const nomeOk = nomeCliente.trim().length > 0;
  const pontoOk = ponto.replace(/\D/g, "").length > 0;
  const obsOk = observacao.trim().length > 0;
  const requireObs = requireObsForReject && !publicPortal;

  return (
    <section
      data-tour="proof-actions"
      className="min-w-0 rounded-2xl border border-sagra-border bg-white p-4 shadow-sm sm:p-5"
    >
      <h2 className="text-base font-bold text-secondary-blue">Sua resposta</h2>
      <p className="mt-1 text-sm text-neutral-600">
        Confira o arquivo enviado e registre sua aprovação ou solicitação de ajuste.
      </p>

      {obsCliente?.trim() ? (
        <div
          role="note"
          aria-label="Observações ao cliente"
          className="mt-4 rounded-xl border-2 border-amber-400 bg-amber-50 p-3 text-sm text-amber-950"
        >
          <p className="flex items-center gap-1.5 font-bold">
            <Info className="size-4 shrink-0" aria-hidden />
            Observações
          </p>
          <p className="mt-1 whitespace-pre-wrap break-words">{obsCliente.trim()}</p>
        </div>
      ) : null}

      <label className="mt-4 flex flex-col gap-1 text-sm" data-tour="proof-field-ponto">
        <span className="font-medium text-neutral-700">
          Número de ponto <span className="text-red-600">*</span>
        </span>
        <ClienteProofPontoInput
          value={ponto}
          onChange={onPontoChange}
          withPrefix={publicPortal}
          disabled={disabled || isPending}
        />
      </label>

      <label className="mt-3 flex flex-col gap-1 text-sm" data-tour="proof-field-nome">
        <span className="font-medium text-neutral-700">
          Nome <span className="text-red-600">*</span>
          {nomeLookupPending ? (
            <span className="ml-2 font-normal text-neutral-500">Buscando…</span>
          ) : null}
        </span>
        <input
          className="min-h-11 rounded-xl border border-sagra-border px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-secondary-blue disabled:bg-neutral-50 disabled:text-neutral-500"
          value={nomeCliente}
          onChange={(e) => onNomeChange(e.target.value)}
          placeholder="Nome completo"
          disabled={disabled || isPending || nomeLocked}
          required
          aria-required="true"
          aria-busy={nomeLookupPending || undefined}
        />
      </label>

      {!publicPortal ? (
        <label className="mt-3 flex flex-col gap-1 text-sm">
          <span className="font-medium text-neutral-700">
            Observações{" "}
            <span className="font-normal text-neutral-500">(obrigatório para solicitar alterações)</span>
          </span>
          <textarea
            className="min-h-28 rounded-xl border border-sagra-border px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-secondary-blue"
            value={observacao}
            onChange={(e) => onObservacaoChange(e.target.value)}
            placeholder="Informe ajustes necessários ou observações sobre a prova."
            disabled={disabled || isPending}
          />
        </label>
      ) : null}

      {errorMsg ? (
        <p className="mt-3 text-sm text-red-700" role="alert">
          {errorMsg}
        </p>
      ) : null}

      <div
        data-tour="proof-actions-buttons"
        className={
          publicPortal
            ? "mt-5 flex w-full min-w-0 flex-row items-stretch gap-2"
            : "mt-5 flex flex-col gap-2 sm:flex-row sm:flex-wrap"
        }
      >
        <button
          type="button"
          data-tour="proof-reject"
          disabled={
            disabled ||
            isPending ||
            !nomeOk ||
            !pontoOk ||
            (requireObs && !obsOk)
          }
          onClick={onRejectClick}
          className={
            publicPortal
              ? "min-h-11 min-w-0 flex-[1.35] whitespace-normal sagra-btn sagra-btn--warning sagra-btn--md"
              : "min-h-11 flex-1 sagra-btn sagra-btn--warning sagra-btn--md sm:flex-none"
          }
        >
          <MessageSquareWarning className="size-4 shrink-0" aria-hidden />
          {publicPortal ? (
            <span className="text-center leading-tight">
              Solicitar
              <br />
              alterações
            </span>
          ) : (
            "Solicitar alterações"
          )}
        </button>
        <button
          type="button"
          data-tour="proof-approve"
          disabled={disabled || isPending || !nomeOk || !pontoOk}
          onClick={onApproveClick}
          className={
            publicPortal
              ? "min-h-11 min-w-0 flex-1 sagra-btn sagra-btn--primary sagra-btn--md"
              : "min-h-11 flex-1 sagra-btn sagra-btn--primary sagra-btn--md sm:flex-none"
          }
        >
          {isPending ? (
            <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden />
          ) : (
            <CheckCircle2 className="size-4 shrink-0" aria-hidden />
          )}
          {publicPortal ? "Aprovar" : "Aprovar prova"}
        </button>
      </div>
    </section>
  );
}
