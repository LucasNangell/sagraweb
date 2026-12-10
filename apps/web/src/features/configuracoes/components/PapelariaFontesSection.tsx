import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Trash2, Type, Upload } from "lucide-react";
import { useRef } from "react";

import { excluirPapelariaFonte, fetchPapelariaFontes, uploadPapelariaFonte } from "@/api/adminSystem";
import { toast } from "@/components/ui/toastStore";

import { InlineMessage } from "./PapelariaWorkspaceUi";

const QUERY_KEY = ["admin", "papelaria-fontes"] as const;

/**
 * Configurações → Papelaria → Fontes. PDFs do Corel trazem só as letras usadas
 * de cada fonte; ao editar a prova com letras novas, o sistema usa a fonte
 * inteira enviada aqui (achada pelo nome da fonte no PDF).
 */
export function PapelariaFontesSection() {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: QUERY_KEY, queryFn: fetchPapelariaFontes });
  const inputRef = useRef<HTMLInputElement>(null);

  const aplicar = (data: { fontes: unknown }) => {
    qc.setQueryData(QUERY_KEY, data);
    void qc.invalidateQueries({ queryKey: ["papelaria", "previa-pdf"] });
  };

  const enviar = useMutation({
    mutationFn: async (files: File[]) => {
      let ultimo: Awaited<ReturnType<typeof uploadPapelariaFonte>> | null = null;
      for (const f of files) ultimo = await uploadPapelariaFonte(f);
      return ultimo;
    },
    onSuccess: (data, files) => {
      if (data) aplicar(data);
      toast.success(files.length > 1 ? `${files.length} fontes enviadas.` : "Fonte enviada.");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const excluir = useMutation({
    mutationFn: excluirPapelariaFonte,
    onSuccess: (data) => {
      aplicar(data);
      toast.success("Fonte removida.");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const fontes = query.data?.fontes ?? [];
  const ocupado = enviar.isPending || excluir.isPending;

  return (
    <section className="pw-vars-section config-section mt-4" aria-labelledby="pw-fontes-title" data-testid="pw-fontes-section">
      <header className="pw-workspace__header">
        <div className="flex min-w-0 items-center gap-3">
          <span className="pw-modo__icon" aria-hidden>
            <Type className="size-4" />
          </span>
          <div className="min-w-0">
            <h2 id="pw-fontes-title" className="text-sm font-bold text-slate-800">
              Fontes
            </h2>
            <p className="text-xs text-slate-500">
              O PDF exportado do Corel traz só as letras usadas de cada fonte. Envie aqui a fonte inteira (TTF ou OTF):
              ao editar a prova com letras novas, o sistema usa esta fonte no lugar da do PDF.
            </p>
          </div>
        </div>
        <button
          type="button"
          className="sagra-btn sagra-btn--add sagra-btn--sm"
          disabled={ocupado}
          onClick={() => inputRef.current?.click()}
        >
          {enviar.isPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Upload className="size-3.5" aria-hidden />}
          Enviar fontes
        </button>
      </header>

      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".ttf,.otf,font/ttf,font/otf"
        className="hidden"
        data-testid="pw-fonte-input"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          e.target.value = "";
          if (files.length) enviar.mutate(files);
        }}
      />

      {query.isPending ? (
        <p className="flex items-center gap-2 p-4 text-xs text-slate-500">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Carregando fontes…
        </p>
      ) : query.isError ? (
        <InlineMessage tone="error" className="m-4">
          {(query.error as Error).message || "Erro ao carregar as fontes."}
        </InlineMessage>
      ) : fontes.length === 0 ? (
        <p className="p-4 text-xs text-slate-500">Nenhuma fonte enviada.</p>
      ) : (
        <ul className="divide-y divide-slate-100" aria-label="Fontes enviadas">
          {fontes.map((f) => (
            <li key={f.arquivo} className="flex items-center gap-3 px-4 py-2 text-xs">
              <span className="min-w-0 flex-1">
                <span className="block truncate font-semibold text-slate-800">{f.nome}</span>
                <span className="block truncate text-slate-500">
                  {f.nome_exibido} · {f.arquivo} · {f.tamanho_kb} KB
                </span>
              </span>
              <button
                type="button"
                className="pw-icon-btn"
                aria-label={`Remover fonte ${f.nome}`}
                disabled={ocupado}
                onClick={() => {
                  if (window.confirm(`Remover a fonte ${f.nome}?`)) excluir.mutate(f.arquivo);
                }}
              >
                <Trash2 className="size-3.5" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
