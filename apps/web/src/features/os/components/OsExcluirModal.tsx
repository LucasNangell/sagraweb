import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Trash2 } from "lucide-react";
import { useId, useState } from "react";

import { excluirOs, fetchOsExclusaoPreview } from "@/api/os";
import { queryKeys } from "@/api/query-keys";
import { toast } from "@/components/ui/toastStore";
import { homeTestIds } from "@/lib/testId";

export interface OsExcluirModalProps {
  ano: number;
  id: number;
  onClose: () => void;
  onDeleted: () => void;
}

function normalizarConfirmacao(texto: string): string {
  return texto.trim().split(/\s+/).join(" ").toUpperCase();
}

function formatarData(valor: string | null): string {
  if (!valor) return "—";
  const d = new Date(valor);
  return Number.isNaN(d.getTime()) ? valor : d.toLocaleDateString("pt-BR");
}

/** Confirmação do "Excluir OP": lista os andamentos e exige digitar "EXCLUIR <nro>". */
export function OsExcluirModal({ ano, id, onClose, onDeleted }: OsExcluirModalProps) {
  const titleId = useId();
  const inputId = useId();
  const queryClient = useQueryClient();
  const [texto, setTexto] = useState("");

  const previewQuery = useQuery({
    queryKey: ["os", "exclusao-preview", ano, id],
    queryFn: () => fetchOsExclusaoPreview(ano, id),
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });
  const preview = previewQuery.data;
  const esperado = preview?.confirmacao_esperada ?? `EXCLUIR ${id}`;

  const mutation = useMutation({
    mutationFn: () => excluirOs(ano, id, texto),
    onSuccess: (r) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.os.searchPrefix });
      toast.success(
        `OS ${r.nro}/${r.ano} excluída (${r.andamentos} andamento(s)` +
          (r.mdb === "excluido" ? ", também no MDB)." : ")."),
      );
      onDeleted();
    },
    onError: (e) => {
      toast.error(e instanceof Error ? e.message : "Não foi possível excluir a OS.");
      void previewQuery.refetch();
    },
  });

  const textoOk = normalizarConfirmacao(texto) === esperado;
  const podeConfirmar =
    Boolean(preview?.pode_excluir) && textoOk && !mutation.isPending;

  return (
    <div
      className="fixed inset-0 z-[10050] flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      data-testid={homeTestIds.osExcluirRoot}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !mutation.isPending) onClose();
      }}
    >
      <div className="flex max-h-[85vh] w-full max-w-2xl flex-col rounded-lg border-t-4 border-red-600 bg-white shadow-xl">
        <div className="border-b border-sagra-border px-5 py-3">
          <h3 id={titleId} className="flex items-center gap-2 text-lg font-semibold text-red-700">
            <Trash2 className="size-5" aria-hidden />
            Excluir OS {id}/{ano}
          </h3>
          {preview ? (
            <p className="mt-0.5 truncate text-sm text-neutral-600">
              {preview.titulo || "—"}
              {preview.solicitante ? ` · ${preview.solicitante}` : ""}
            </p>
          ) : null}
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto px-5 py-3 text-sm">
          {previewQuery.isLoading ? (
            <p className="flex items-center gap-2 text-neutral-600">
              <Loader2 className="size-4 animate-spin" aria-hidden /> Verificando…
            </p>
          ) : previewQuery.isError ? (
            <p className="text-red-700" role="alert">
              {previewQuery.error instanceof Error
                ? previewQuery.error.message
                : "Não foi possível verificar a OS."}
            </p>
          ) : preview ? (
            <>
              {preview.motivos.length > 0 ? (
                <div
                  className="mb-3 rounded border border-amber-300 bg-amber-50 p-3 text-amber-900"
                  role="alert"
                >
                  <p className="flex items-center gap-1.5 font-semibold">
                    <AlertTriangle className="size-4" aria-hidden />
                    Esta OS não pode ser excluída
                  </p>
                  <ul className="mt-1 list-disc pl-5">
                    {preview.motivos.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                </div>
              ) : (
                <p className="mb-3 rounded border border-red-200 bg-red-50 p-3 text-red-800">
                  A OS será apagada por completo (protocolo, detalhes, mídia e os{" "}
                  {preview.andamentos.length} andamento(s) abaixo)
                  {preview.mdb_status === "ok" ? ", no SAGRA Web e no MDB" : ""}. Não
                  há como desfazer.
                </p>
              )}

              <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-neutral-600">
                Andamentos ({preview.andamentos.length})
              </h4>
              {preview.andamentos.length === 0 ? (
                <p className="text-neutral-500">Nenhum andamento.</p>
              ) : (
                <div className="overflow-x-auto rounded border border-sagra-border">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-neutral-600">
                      <tr>
                        <th className="px-2 py-1">Data</th>
                        <th className="px-2 py-1">Situação</th>
                        <th className="px-2 py-1">Setor</th>
                        <th className="px-2 py-1">Ponto</th>
                        <th className="px-2 py-1">Observação</th>
                      </tr>
                    </thead>
                    <tbody>
                      {preview.andamentos.map((a, i) => (
                        <tr key={a.cod_status ?? i} className="border-t border-sagra-border">
                          <td className="whitespace-nowrap px-2 py-1">{formatarData(a.data)}</td>
                          <td className="px-2 py-1">{a.situacao ?? "—"}</td>
                          <td className="px-2 py-1">{a.setor ?? "—"}</td>
                          <td className="whitespace-nowrap px-2 py-1">{a.ponto ?? "—"}</td>
                          <td className="max-w-[16rem] truncate px-2 py-1" title={a.observacao ?? ""}>
                            {a.observacao ?? ""}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {preview.pode_excluir ? (
                <label htmlFor={inputId} className="mt-4 block text-xs">
                  <span className="font-semibold text-neutral-700">
                    Para confirmar, digite <span className="font-mono text-red-700">{esperado}</span>
                  </span>
                  <input
                    id={inputId}
                    value={texto}
                    autoComplete="off"
                    autoFocus
                    disabled={mutation.isPending}
                    onChange={(e) => setTexto(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && podeConfirmar) mutation.mutate();
                    }}
                    className="mt-1 h-9 w-full rounded border border-sagra-border px-2 font-mono text-sm uppercase"
                    data-testid={homeTestIds.osExcluirInput}
                  />
                </label>
              ) : null}
            </>
          ) : null}
        </div>

        <div className="flex justify-end gap-2 border-t border-sagra-border px-5 py-3">
          <button
            type="button"
            disabled={mutation.isPending}
            onClick={onClose}
            className="rounded border border-sagra-border px-4 py-2 text-sm disabled:opacity-60"
            data-testid={homeTestIds.osExcluirCancel}
          >
            Cancelar
          </button>
          <button
            type="button"
            disabled={!podeConfirmar}
            onClick={() => mutation.mutate()}
            className="sagra-btn sagra-btn--danger sagra-btn--md inline-flex items-center gap-1.5 disabled:opacity-60"
            data-testid={homeTestIds.osExcluirConfirm}
          >
            {mutation.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden />
            ) : (
              <Trash2 className="size-4" aria-hidden />
            )}
            Excluir OS
          </button>
        </div>
      </div>
    </div>
  );
}
