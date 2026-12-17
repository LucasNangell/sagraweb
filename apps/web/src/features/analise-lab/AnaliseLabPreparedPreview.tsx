import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { activatePreparedAnaliseLab, fetchAnaliseLabPreparation, preparedAnaliseLabImage } from "@/api/analiseLab";

export function AnaliseLabPreparedPreview({ ano, osId, onActivate }: { ano: number; osId: number; onActivate?: () => void }) {
  const [selection, setSelection] = useState({ key: "", page: 1 });
  const [activating, setActivating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const preparation = useQuery({
    queryKey: ["analise-lab-preparacao", ano, osId],
    queryFn: () => fetchAnaliseLabPreparation(ano, osId),
    retry: false,
    refetchInterval: (query) => query.state.data?.revisoes[0]?.Estado === "ready" ? false : 15_000,
  });
  const newest = preparation.data?.revisoes[0];
  if (!newest) return null;
  const catalog = newest.Estado === "ready" || newest.Estado === "pending" ? newest.Catalogo : null;
  if (!catalog) {
    return <p role="status" className="rounded border p-2 text-sm">
      {newest.Estado === "error" ? "A preparação automática encontrou um PDF incompatível." : "Preparando as imagens dos originais."}
    </p>;
  }
  const source = catalog.files.find(({ path }) => path === selection.key) ?? catalog.files[0];
  if (!source) return null;
  const page = source.path === selection.key ? Math.min(selection.page, source.pages.length) : 1;
  return (
    <section aria-label="Prévia preparada" className="grid min-w-0 gap-2 rounded border p-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">{newest.Estado === "ready" ? "Prévia pronta" : "Prévia parcial"} · v{catalog.revision}</span>
        {catalog.files.length > 1 ? (
          <select aria-label="Arquivo da prévia" value={source.path} onChange={(event) => setSelection({ key: event.target.value, page: 1 })}>
            {catalog.files.map((file) => <option key={file.path} value={file.path}>{file.path}</option>)}
          </select>
        ) : null}
        <button type="button" className="sagra-btn" disabled={page <= 1} onClick={() => setSelection({ key: source.path, page: page - 1 })}>Anterior</button>
        <span className="text-sm">{page} de {source.pages.length}</span>
        <button type="button" className="sagra-btn" disabled={page >= source.pages.length} onClick={() => setSelection({ key: source.path, page: page + 1 })}>Próxima</button>
        {onActivate && newest.Estado === "ready" && catalog.files.length === 1 ? (
          <button type="button" disabled={activating} className="sagra-btn sagra-btn--primary" onClick={async () => {
            setActivating(true);
            setError(null);
            try {
              await activatePreparedAnaliseLab(ano, osId, newest.Evento, source.path);
              onActivate();
            } catch (err) {
              setError(err instanceof Error ? err.message : "Não foi possível abrir o arquivo preparado.");
            } finally {
              setActivating(false);
            }
          }}>{activating ? "Abrindo…" : "Abrir arquivo preparado"}</button>
        ) : null}
      </div>
      {error ? <p role="alert" className="text-sagra-danger">{error}</p> : null}
      <img className="mx-auto max-h-[44vh] max-w-full object-contain" src={preparedAnaliseLabImage(ano, osId, source.key, page)} alt={`Página ${page} de ${source.path}`} />
    </section>
  );
}
