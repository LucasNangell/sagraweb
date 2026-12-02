import { AlertTriangle, X } from "lucide-react";

import type { EspecificacaoAviso } from "../types";

const CAMPO_LABELS: Record<string, string> = {
  PapelLink: "papel",
  PapelDescricao: "descrição do papel",
  Cores: "cores",
  CoresDescricao: "descrição das cores",
  DescAcabamento: "acabamentos",
  FrenteVerso: "frente/verso",
  Pags: "páginas",
};

export function describeDiferencas(diferencas: string[]): string {
  const nomes = diferencas.map((c) => CAMPO_LABELS[c] ?? c);
  if (nomes.length <= 1) return nomes[0] ?? "";
  return `${nomes.slice(0, -1).join(", ")} e ${nomes[nomes.length - 1]}`;
}

/** Aviso de que a OS foi alterada no Access depois do último save na Web. */
export function EspecificacaoAccessBanner({
  aviso,
  onDismiss,
}: {
  aviso?: EspecificacaoAviso | null;
  onDismiss?: () => void;
}) {
  if (!aviso || aviso.origem !== "access") return null;
  const campos = describeDiferencas(aviso.diferencas);
  return (
    <div
      role="status"
      className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
      data-testid="especificacao-access-banner"
    >
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
      <p className="flex-1">
        <strong>OS alterada no Access — revise.</strong>{" "}
        Os componentes abaixo foram atualizados com os dados gravados pelo sistema antigo
        {campos ? ` (${campos})` : ""}. Confira papel, cores e acabamentos antes de salvar.
      </p>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          className="rounded p-0.5 text-amber-800 hover:bg-amber-100"
          aria-label="Fechar aviso"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      ) : null}
    </div>
  );
}
