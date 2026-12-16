import { useEffect, useMemo, useRef, useState } from "react";
import { Loader2, Search, Settings2, X } from "lucide-react";
import { cn } from "@sagra/ui";

import { useQuery } from "@tanstack/react-query";
import { fetchPapelariaCorelModelos } from "@/api/papelaria";
import { useOsSearch } from "@/api/hooks/useOsSearch";
import { useSituacoesLookup } from "@/api/hooks/useAuxLookups";
import { MultiSelect } from "@/components/ui/multi-select";
import { useOsRealtimeSync } from "@/features/os/hooks/useOsRealtimeSync";
import { defaultOsFilters } from "@/features/os/osFiltersStore";
import type { OsSearchFilters, OsSearchRow } from "@/features/os/types";
import { sameOsRow } from "../papelariaSelection";
import {
  clearPapelariaSpSituacoes,
  loadExibirOs,
  saveExibirOs,
  loadPapelariaSpSituacoes,
  PAPELARIA_SP_SITUACOES_EXCLUIDAS_PADRAO,
  savePapelariaSpSituacoes,
  situacoesPadraoPapelaria,
} from "../papelariaSpSituacoesPrefs";
import { PapelariaSpContextMenu } from "./PapelariaSpContextMenu";

type Props = {
  selected: OsSearchRow | null;
  onSelect: (row: OsSearchRow) => void;
  /** A SP selecionada saiu da lista (ex.: enviada para a SELT). */
  onSelectedGone?: () => void;
  className?: string;
};

function matchesBusca(row: OsSearchRow, termo: string): boolean {
  if (!termo) return true;
  const alvo = `${row.nr_os}/${row.ano} ${row.produto ?? ""} ${row.solicitante ?? ""} ${row.situacao ?? ""}`;
  return alvo.toLocaleLowerCase("pt-BR").includes(termo);
}

// Mesmo critério de normalizar_texto_produto na validação dos jobs.
function produtoNormalizado(produto?: string | null): string {
  return (produto ?? "").normalize("NFKD").replace(/\p{M}/gu, "")
    .replace(/[^a-zA-Z0-9]+/g, " ").trim().toLowerCase();
}

export function buildPapelariaSpFilters(situacoes: string[], exibirOs = false): OsSearchFilters {
  return {
    ...defaultOsFilters(),
    anos: [],
    situacao: situacoes,
    setor: ["SEFOC"],
    includeFinished: false,
    includeOs: exibirOs,
    includeSp: true,
    page: 1,
    limit: 500,
    fetchAll: true,
    includeTotal: false,
    sortBy: "nr_os",
    sortDir: "asc",
    sorts: [{ column: "nr_os", dir: "asc" }],
  };
}

function formatTiragem(value: string | number | null | undefined): string {
  if (value == null || String(value).trim() === "") return "—";
  if (typeof value === "number" && Number.isFinite(value)) {
    return new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 }).format(
      value,
    );
  }
  return String(value).trim();
}

export function PapelariaSpList({
  selected,
  onSelect,
  onSelectedGone,
  className,
}: Props) {
  const [busca, setBusca] = useState("");
  const scrollRef = useRef<HTMLDivElement>(null);
  /** Escolha pessoal salva; vazia = lista padrão do SEFOC. */
  const [situacoesSalvas, setSituacoesSalvas] = useState<string[]>(() =>
    loadPapelariaSpSituacoes(),
  );
  const [exibirOs, setExibirOs] = useState(loadExibirOs);
  const [draftExibirOs, setDraftExibirOs] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [draftSituacoes, setDraftSituacoes] = useState<string[]>([]);

  const situacoesQuery = useSituacoesLookup();
  const usandoPadrao = situacoesSalvas.length === 0;
  const situacoesPadrao = useMemo(
    () => situacoesPadraoPapelaria(situacoesQuery.data ?? []),
    [situacoesQuery.data],
  );
  const situacoes = usandoPadrao ? situacoesPadrao : situacoesSalvas;
  const filters = useMemo(
    () => buildPapelariaSpFilters(situacoes, exibirOs),
    [situacoes, exibirOs],
  );
  const searchEnabled = situacoes.length > 0;
  const searchQuery = useOsSearch(filters, searchEnabled);
  const produtosQuery = useQuery({
    queryKey: ["papelaria", "produtos-ativos"],
    enabled: exibirOs,
    queryFn: async () => {
      const modelos = await fetchPapelariaCorelModelos();
      return modelos.map((modelo) => produtoNormalizado(modelo.produto)).filter(Boolean);
    },
  });
  const allRows = useMemo(() => {
    const produtos = new Set(produtosQuery.data);
    return (searchQuery.data?.data ?? []).filter((row) =>
      row.nr_os >= 5000 || (exibirOs && produtos.has(produtoNormalizado(row.produto))),
    );
  }, [searchQuery.data, exibirOs, produtosQuery.data]);
  const tipos = exibirOs ? "SPs e OSs" : "SPs";
  const unidade = exibirOs ? allRows.length === 1 ? "item" : "itens" : "SP(s)";
  const carregando = (usandoPadrao && situacoesQuery.isLoading) || searchQuery.isLoading || produtosQuery.isLoading;
  const termo = busca.trim().toLocaleLowerCase("pt-BR");
  const rows = termo ? allRows.filter((row) => matchesBusca(row, termo)) : allRows;
  const selectedKey = selected ? `${selected.nr_os}-${selected.ano}` : null;
  const selectedVisible = rows.some((row) => sameOsRow(selected, row));

  // Ao entrar no modo job (ou trocar de SP) a linha ativa continua à vista no trilho.
  useEffect(() => {
    if (!selectedKey) return;
    scrollRef.current
      ?.querySelector(`[data-testid="papelaria-sp-row-${selectedKey}"]`)
      ?.scrollIntoView?.({ block: "nearest" });
  }, [selectedKey]);
  // Só limpa a SP que já esteve na lista: seleção vinda de fora dela (ex.:
  // impressão da ficha) não some antes de aparecer.
  const vistaNaListaRef = useRef<string | null>(null);
  useEffect(() => {
    if (!selectedKey || !searchQuery.data || searchQuery.isPlaceholderData) return;
    if (allRows.some((row) => sameOsRow(selected, row))) {
      vistaNaListaRef.current = selectedKey;
    } else if (vistaNaListaRef.current === selectedKey) {
      vistaNaListaRef.current = null;
      onSelectedGone?.();
    }
  }, [selectedKey, selected, allRows, searchQuery.data, searchQuery.isPlaceholderData, onSelectedGone]);
  // Mesmo comportamento da home: WS reaplica os filtros e atualiza a lista.
  useOsRealtimeSync({
    filters,
    selected,
    onSelectedRowPatched: onSelect,
  });

  const openSettings = () => {
    setDraftSituacoes(situacoes);
    setDraftExibirOs(exibirOs);
    setSettingsOpen(true);
  };

  useEffect(() => {
    if (!settingsOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSettingsOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [settingsOpen]);

  const restaurarPadrao = () => {
    saveExibirOs(false);
    setExibirOs(false);
    clearPapelariaSpSituacoes();
    setSituacoesSalvas([]);
    setSettingsOpen(false);
  };

  const saveSettings = () => {
    saveExibirOs(draftExibirOs);
    setExibirOs(draftExibirOs);
    if (!draftSituacoes.length) {
      clearPapelariaSpSituacoes();
      setSituacoesSalvas([]);
    } else if (!usandoPadrao || draftSituacoes.length !== situacoes.length ||
      draftSituacoes.some((s) => !situacoes.includes(s))) {
      savePapelariaSpSituacoes(draftSituacoes);
      setSituacoesSalvas(loadPapelariaSpSituacoes());
    }
    setSettingsOpen(false);
  };

  return (
    <section
      className={cn(
        "flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm",
        className,
      )}
      aria-label={`Lista de ${tipos} no SEFOC`}
      data-testid="papelaria-sp-list"
    >
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-sagra-border bg-slate-50/80 px-3 py-2">
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-secondary-blue">{tipos} — SEFOC</h2>
          <p className="truncate text-xs text-neutral-500">
            {carregando
                ? "Carregando…"
                : situacoes.length === 0
                  ? "Nenhuma situação disponível"
                : termo
                  ? `${rows.length} de ${allRows.length} ${unidade}`
                  : `${allRows.length} ${unidade}`}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          className="inline-flex size-8 items-center justify-center rounded-md border border-sagra-border bg-white text-secondary-blue transition hover:bg-slate-50"
          title="Configurar situações da lista"
          aria-label="Configurar situações da lista"
          data-testid="papelaria-sp-list-settings"
          onClick={openSettings}
        >
          <Settings2 className="size-4" aria-hidden />
        </button>
        </div>
      </div>

      {situacoes.length > 0 ? (
        <div className="shrink-0 border-b border-sagra-border px-2 py-1.5">
          <label className="relative block">
            <span className="sr-only">Buscar {exibirOs ? "SP ou OS" : "SP"}</span>
            <Search
              className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-neutral-400"
              aria-hidden
            />
            <input
              type="search"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              placeholder="Nº, produto ou solicitante"
              className="w-full rounded-md border border-sagra-border bg-white py-1 pl-7 pr-2 text-xs text-neutral-800 placeholder:text-neutral-500 focus:border-secondary-blue focus:outline-none focus:ring-1 focus:ring-secondary-blue"
              data-testid="papelaria-sp-busca"
            />
          </label>
        </div>
      ) : null}

      {exibirOs && produtosQuery.isError ? (
        <p role="alert" className="p-2 text-xs text-sagra-danger">
          Erro ao carregar produtos de papelaria.{" "}
          <button type="button" className="underline" onClick={() => void produtosQuery.refetch()}>
            Tentar novamente
          </button>
        </p>
      ) : null}
      <div
        ref={scrollRef}
        className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto"
        data-papelaria-sp-scroll=""
      >
        {usandoPadrao && situacoesQuery.isError ? (
          <div className="space-y-2 p-4 text-center text-xs text-sagra-danger">
            <p>Erro ao carregar as situações da lista.</p>
            <button
              type="button"
              className="rounded border border-red-300 px-2 py-1 text-red-800 hover:bg-red-50"
              onClick={() => void situacoesQuery.refetch()}
            >
              Tentar novamente
            </button>
          </div>
        ) : situacoes.length === 0 && !carregando ? (
          <p className="p-4 text-center text-xs text-neutral-500">
            Nenhuma situação disponível para a lista.
          </p>
        ) : carregando && rows.length === 0 ? (
          <p className="flex items-center justify-center gap-2 p-6 text-xs text-neutral-500">
            <Loader2 className="size-4 animate-spin" aria-hidden />
            Carregando {tipos}…
          </p>
        ) : searchQuery.isError ? (
          <div className="space-y-2 p-4 text-center text-xs text-sagra-danger">
            <p>Erro ao carregar a lista de {tipos}.</p>
            <button
              type="button"
              className="rounded border border-red-300 px-2 py-1 text-red-800 hover:bg-red-50"
              onClick={() => void searchQuery.refetch()}
            >
              Tentar novamente
            </button>
          </div>
        ) : rows.length === 0 ? (
          <p className="p-4 text-center text-xs text-neutral-500">
            Nenhuma {exibirOs ? "SP ou OS" : "SP"} {termo
              ? "corresponde à busca."
              : "no SEFOC com as situações configuradas."}
          </p>
        ) : (
          <div
            role="listbox"
            aria-label={tipos + " no SEFOC"}
            className="text-[13px] leading-snug"
            onKeyDown={(e) => {
              // ↑/↓ movem o foco entre as SPs; Enter/Espaço abre a SP focada.
              if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
              const opcoes = Array.from(
                e.currentTarget.querySelectorAll<HTMLElement>('[role="option"]'),
              );
              const atual = opcoes.indexOf(document.activeElement as HTMLElement);
              const proximo = opcoes[atual + (e.key === "ArrowDown" ? 1 : -1)];
              if (proximo) {
                e.preventDefault();
                proximo.focus();
              }
            }}
          >
            {rows.map((row) => {
              const isSelected = sameOsRow(selected, row);
              const maquina = row.maquina?.trim();
              return (
                <PapelariaSpContextMenu
                  key={`${row.ano}-${row.nr_os}`}
                  row={row}
                  onSelect={onSelect}
                >
                  <div
                    className={cn(
                      "grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] gap-x-3 border-b border-neutral-100 px-3 py-1.5 outline-none transition focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-secondary-blue",
                      isSelected ? "bg-secondary-blue/10" : "hover:bg-slate-50",
                    )}
                    role="option"
                    aria-selected={isSelected}
                    tabIndex={isSelected || (!selectedVisible && row === rows[0]) ? 0 : -1}
                    onClick={() => onSelect(row)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        onSelect(row);
                      }
                    }}
                    data-testid={`papelaria-sp-row-${row.nr_os}-${row.ano}`}
                  >
                    <p className="flex min-w-0 items-baseline gap-2">
                      <span className="shrink-0 font-mono font-semibold tabular-nums text-secondary-blue">
                        {exibirOs && (row.nr_os < 5000 ? "OS " : "SP ")}{row.nr_os}/{row.ano}
                      </span>
                      <span className="truncate text-neutral-800" title={row.produto ?? undefined}>
                        {row.produto ?? "—"}
                      </span>
                    </p>
                    <span
                      className="text-right font-mono tabular-nums text-neutral-700"
                      title="Tiragem"
                      data-testid={`papelaria-sp-tiragem-${row.nr_os}`}
                    >
                      {formatTiragem(row.tiragem)}
                    </span>
                    <p className="flex min-w-0 items-baseline gap-1.5 text-neutral-500">
                      <span className="truncate" title={row.solicitante ?? undefined}>
                        {row.solicitante ?? "—"}
                      </span>
                      <span aria-hidden>·</span>
                      <span
                        className="shrink-0 font-medium text-neutral-600"
                        title={row.situacao ?? undefined}
                        data-testid={`papelaria-sp-situacao-${row.nr_os}`}
                      >
                        {row.situacao?.trim() || "—"}
                      </span>
                    </p>
                    <span
                      className="max-w-[9rem] truncate text-right text-neutral-500"
                      title={maquina ? `Máquina: ${maquina}` : "Máquina não informada"}
                      data-testid={`papelaria-sp-maquina-${row.nr_os}`}
                    >
                      {maquina || "—"}
                    </span>
                  </div>
                </PapelariaSpContextMenu>
              );
            })}
          </div>
        )}
      </div>

      {settingsOpen ? (
        <div className="fixed inset-0 z-[150] flex items-center justify-center bg-black/50 p-4">
          <div
            className="w-full max-w-md rounded-lg bg-white p-4 shadow-xl"
            role="dialog"
            aria-modal="true"
            aria-labelledby="papelaria-sp-situacoes-title"
            data-testid="papelaria-sp-situacoes-modal"
          >
            <div className="mb-3 flex items-start justify-between gap-2">
              <div>
                <h3
                  id="papelaria-sp-situacoes-title"
                  className="text-sm font-bold text-secondary-blue"
                >
                  Situações da lista
                </h3>
                <p className="mt-1 text-xs text-neutral-500">
                  {usandoPadrao
                    ? `Padrão: SPs no setor SEFOC em qualquer andamento, exceto ${PAPELARIA_SP_SITUACOES_EXCLUIDAS_PADRAO.join(", ")}.`
                    : "Escolha pessoal: SPs no setor SEFOC cujo andamento atual esteja entre as situações marcadas."}
                </p>
              </div>
              <button
                type="button"
                className="rounded p-1 text-neutral-500 hover:bg-neutral-100"
                aria-label="Fechar"
                onClick={() => setSettingsOpen(false)}
              >
                <X className="size-4" aria-hidden />
              </button>
            </div>

            <MultiSelect
              label="Situações"
              options={situacoesQuery.data ?? []}
              value={draftSituacoes}
              onChange={setDraftSituacoes}
              isLoading={situacoesQuery.isLoading}
              placeholder="Selecione as situações…"
              testId="papelaria-sp-situacoes-select"
            />

            <label className="mt-3 flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={draftExibirOs}
                onChange={(event) => setDraftExibirOs(event.target.checked)}
              />
              Exibir OSs
            </label>
            <p className="ml-5 text-xs text-neutral-500">
              Inclui OSs do SEFOC com produto de papelaria cadastrado e nas situações selecionadas.
            </p>

            <div className="mt-4 flex flex-wrap justify-end gap-2">
              {usandoPadrao && !exibirOs ? null : (
                <button
                  type="button"
                  className="sagra-btn sagra-btn--outline sagra-btn--sm mr-auto"
                  onClick={restaurarPadrao}
                  data-testid="papelaria-sp-situacoes-padrao"
                >
                  Restaurar padrão
                </button>
              )}
              <button
                type="button"
                className="sagra-btn sagra-btn--outline sagra-btn--sm"
                onClick={() => setSettingsOpen(false)}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="sagra-btn sagra-btn--primary sagra-btn--sm"
                onClick={saveSettings}
              >
                Salvar
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
