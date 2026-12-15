import { useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, Library } from "lucide-react";

import { fetchAnaliseLabBiblioteca, type AnaliseLabProblema } from "@/api/analiseLab";

import {
  ANALISE_LAB_BIBLIOTECA_QUERY_KEY,
  filterProblemas,
  groupByCategoria,
} from "./analiseLabBiblioteca";

import { AnaliseLabLibraryManageModal } from "./AnaliseLabLibraryManageModal";

interface AnaliseLabLibraryProps {
  busy?: boolean;
  onRegister: (problema: AnaliseLabProblema) => void;
  collapsed?: boolean;
  onToggleCollapsed?: () => void;
  headerAction?: ReactNode;
}

export function AnaliseLabLibrary({
  busy,
  onRegister,
  collapsed = false,
  onToggleCollapsed,
  headerAction,
}: AnaliseLabLibraryProps) {
  const [search, setSearch] = useState("");
  const [manageOpen, setManageOpen] = useState(false);
  const libraryQuery = useQuery({
    queryKey: ANALISE_LAB_BIBLIOTECA_QUERY_KEY,
    queryFn: fetchAnaliseLabBiblioteca,
    staleTime: 60_000,
  });

  const grupos = useMemo(
    () => groupByCategoria(filterProblemas(libraryQuery.data?.problemas ?? [], search)),
    [libraryQuery.data, search],
  );

  return (
    <div className={collapsed ? "flex flex-col" : "flex min-h-0 flex-1 flex-col gap-1.5"}>
      <div className="flex shrink-0 items-center justify-between gap-1">
        <h2 className="text-xs font-semibold uppercase text-neutral-600">
          {onToggleCollapsed ? (
            <button
              type="button"
              aria-expanded={!collapsed}
              onClick={onToggleCollapsed}
              className="inline-flex items-center gap-1 rounded py-0.5 pr-1 uppercase hover:text-neutral-900"
            >
              <ChevronDown
                className={collapsed ? "size-3.5 -rotate-90 transition-transform" : "size-3.5 transition-transform"}
                aria-hidden
              />
              Itens disponíveis
            </button>
          ) : (
            "Itens disponíveis"
          )}
        </h2>
        {headerAction}
      </div>
      {collapsed ? null : (
      <>
      <div className="flex shrink-0 items-center gap-1">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Buscar problema…"
          className="min-w-0 flex-1 rounded border border-sagra-border px-2 py-1 text-xs"
        />
        <button
          type="button"
          title="Gerenciar biblioteca"
          aria-label="Gerenciar biblioteca"
          disabled={busy}
          onClick={() => setManageOpen(true)}
          className="sagra-btn sagra-btn--outline sagra-btn--icon"
        >
          <Library className="size-4 shrink-0" aria-hidden />
        </button>
      </div>
      <ul className="min-h-0 flex-1 space-y-0.5 overflow-y-auto">
        {grupos.map(([categoria, problemas]) => (
          <li key={categoria}>
            <p className="sticky top-0 bg-white px-1.5 pb-0.5 pt-1.5 text-[10px] font-semibold uppercase text-neutral-500">
              {categoria}
            </p>
            <ul className="space-y-0.5">
              {problemas.map((p) => (
                <li key={p.ID}>
                  <button
                    type="button"
                    disabled={busy}
                    title={p.TituloPT}
                    onClick={() => onRegister(p)}
                    className="w-full truncate rounded px-1.5 py-1 text-left text-xs text-neutral-700 hover:bg-primary-green/10 disabled:opacity-50"
                  >
                    {p.TituloPT}
                  </button>
                </li>
              ))}
            </ul>
          </li>
        ))}
        {!grupos.length && !libraryQuery.isLoading ? (
          <li className="px-1 text-xs text-neutral-400">Nenhum resultado.</li>
        ) : null}
      </ul>
      </>
      )}
      <AnaliseLabLibraryManageModal
        open={manageOpen}
        onClose={() => setManageOpen(false)}
      />
    </div>
  );
}

