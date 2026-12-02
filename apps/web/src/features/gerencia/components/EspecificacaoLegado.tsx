import { useEffect, useState } from "react";
import { AlertTriangle, Eye, X } from "lucide-react";

import {
  fetchLegadoPreview,
  type LegadoPreviewCampos,
  type LegadoPreviewRequest,
} from "@/api/os";

import type { TechSpec } from "../techSpec";
import type { EspecificacaoAviso, GerenciaFormState } from "../types";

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

function useDebounced<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(t);
  }, [value, delay]);
  return debounced;
}

function PreviewLinha({ label, valor }: { label: string; valor?: string | null }) {
  const texto = (valor ?? "").replace(/\r\n?/g, "\n").trim();
  return (
    <div className="grid grid-cols-[9.5rem_1fr] gap-2">
      <dt className="font-medium text-slate-500">{label}</dt>
      <dd className="whitespace-pre-wrap break-words font-mono text-slate-800">
        {texto || <span className="text-slate-400">—</span>}
      </dd>
    </div>
  );
}

/**
 * Painel somente leitura com os campos de tabDetalhesServico exatamente como o
 * Access verá (o backend usa o mesmo formatador da gravação).
 */
export function LegadoPreviewPanel({
  techSpec,
  form,
}: {
  techSpec: TechSpec;
  form: Pick<GerenciaFormState, "op_os" | "op_ano" | "txt_papel_desc" | "txt_cores_desc" | "txt_acabamento">;
}) {
  const [open, setOpen] = useState(false);
  const [campos, setCampos] = useState<LegadoPreviewCampos | null>(null);
  const [ativo, setAtivo] = useState(true);
  const [erro, setErro] = useState<string | null>(null);

  // Chave serializada (string): estável entre renders sem mudança real, e só
  // calculada com o painel aberto. Debounce sobre objeto novo a cada render
  // reagendaria o timer para sempre.
  const requestKey = open && techSpec.componentes.length
    ? JSON.stringify({
        techspec: techSpec,
        nro: parseInt(form.op_os, 10) || null,
        ano: parseInt(form.op_ano, 10) || null,
        PapelDescricao: form.txt_papel_desc ?? null,
        CoresDescricao: form.txt_cores_desc ?? null,
        DescAcabamento: form.txt_acabamento ?? null,
      })
    : "";
  const debouncedKey = useDebounced(requestKey, 600);

  useEffect(() => {
    if (!debouncedKey) return;
    const ctrl = new AbortController();
    fetchLegadoPreview(JSON.parse(debouncedKey) as LegadoPreviewRequest, ctrl.signal)
      .then((res) => {
        setCampos(res.campos);
        setAtivo(res.ativo !== false);
        setErro(null);
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) return;
        setErro(e instanceof Error ? e.message : "Falha ao montar a prévia.");
      });
    return () => ctrl.abort();
  }, [debouncedKey]);

  return (
    <details
      className="rounded border border-slate-200 bg-slate-50/60 text-xs"
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
      data-testid="legado-preview-panel"
    >
      <summary className="flex cursor-pointer select-none items-center gap-1.5 px-3 py-1.5 font-medium text-slate-600">
        <Eye className="h-3.5 w-3.5" aria-hidden />
        Como o Access verá
      </summary>
      <div className="space-y-2 border-t border-slate-200 px-3 py-2">
        {!ativo ? (
          <p className="text-amber-800">
            Geração no formato do Access desligada neste servidor: a gravação ainda usa os campos como
            aparecem na tela.
          </p>
        ) : null}
        {erro ? <p className="text-red-700">{erro}</p> : null}
        {!campos && !erro ? <p className="text-slate-500">Carregando…</p> : null}
        {campos ? (
          <dl className="space-y-1.5">
            <PreviewLinha label="Papel" valor={campos.PapelLink} />
            <PreviewLinha label="Descrição do papel" valor={campos.PapelDescricao} />
            <PreviewLinha label="Cores" valor={campos.Cores} />
            <PreviewLinha label="Descrição das cores" valor={campos.CoresDescricao} />
            <PreviewLinha label="Acabamentos" valor={campos.DescAcabamento} />
            <PreviewLinha
              label="Frente/verso"
              valor={campos.FrenteVerso == null ? null : campos.FrenteVerso ? "Sim" : "Não"}
            />
          </dl>
        ) : null}
      </div>
    </details>
  );
}
