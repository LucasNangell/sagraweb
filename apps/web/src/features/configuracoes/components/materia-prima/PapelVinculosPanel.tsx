import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import { CheckCheck, History, Loader2, Search, Unlink } from "lucide-react";
import { useMemo, useState } from "react";

import {
  excluirVinculoPapel,
  fetchMateriaPrimaInsumos,
  fetchPapeisEmUso,
  fetchPapeisStatus,
  salvarVinculoPapel,
  salvarVinculosPapelLote,
} from "@/api/materiaPrima";
import { toast } from "@/components/ui/toastStore";
import type {
  MateriaPrimaInsumo,
  PapelStatus,
  PapelStatusKind,
} from "@/features/configuracoes/materiaPrimaTypes";
import {
  contarStatusPapeis,
  formatBrl,
  MATERIA_PRIMA_KEYS,
  MP_INPUT_CLASS,
  normalizarBusca,
  precoCalculo,
} from "@/features/configuracoes/materiaPrimaUtils";

import { ConfigErrorState, ConfigLoadingState, ConfigSubsection } from "../ConfigSectionLayout";

type Filtro = "todos" | PapelStatusKind;

const STATUS_UI: Record<PapelStatusKind, { label: string; cls: string }> = {
  vinculado: { label: "Vinculado", cls: "bg-emerald-50 text-emerald-700 ring-emerald-200" },
  sugerido: { label: "Sugestão", cls: "bg-sky-50 text-sky-700 ring-sky-200" },
  sem_vinculo: { label: "Sem vínculo", cls: "bg-amber-50 text-amber-800 ring-amber-200" },
};

function reportError(error: unknown) {
  toast.error(error instanceof Error ? error.message : "Operação falhou.");
}

export function PapelVinculosPanel() {
  const qc = useQueryClient();
  const [busca, setBusca] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("todos");
  const [selecionados, setSelecionados] = useState<Set<string>>(() => new Set());
  const [salvando, setSalvando] = useState<string | null>(null);
  const anoEmUso = new Date().getFullYear() - 1;
  const [verEmUso, setVerEmUso] = useState(false);

  const papeisQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.papeis,
    queryFn: fetchPapeisStatus,
  });
  const insumosQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.insumos,
    queryFn: () => fetchMateriaPrimaInsumos(true),
  });
  const emUsoQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.papeisEmUso(anoEmUso),
    queryFn: () => fetchPapeisEmUso(anoEmUso),
    enabled: verEmUso,
    staleTime: 5 * 60_000,
  });

  const papeisInsumo = useMemo(
    () =>
      (insumosQuery.data?.items ?? [])
        .filter((i) => i.categoria === "papel" && i.ativo)
        .sort((a, b) => a.especificacao.localeCompare(b.especificacao, "pt-BR")),
    [insumosQuery.data?.items],
  );

  const items = useMemo(() => papeisQuery.data?.items ?? [], [papeisQuery.data?.items]);
  const contagem = useMemo(() => contarStatusPapeis(items), [items]);

  const visiveis = useMemo(() => {
    const termo = normalizarBusca(busca);
    return items.filter((p) => {
      if (filtro !== "todos" && p.status !== filtro) return false;
      if (!termo) return true;
      return [p.papel_rotulo, p.vinculo?.insumo_codigo, p.vinculo?.insumo_especificacao].some((t) =>
        normalizarBusca(t ?? "").includes(termo),
      );
    });
  }, [busca, filtro, items]);

  const emUsoSemVinculo = useMemo(() => {
    const conhecidos = new Set(items.map((p) => p.papel_chave));
    return (emUsoQuery.data?.items ?? []).filter((p) => !p.vinculo && !conhecidos.has(p.papel_chave));
  }, [emUsoQuery.data?.items, items]);

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: MATERIA_PRIMA_KEYS.all });
    void qc.invalidateQueries({ queryKey: ["orcamento"] });
  };

  const salvarMutation = useMutation({
    mutationFn: (vars: { rotulo: string; chave: string; insumoId: number; codPapel: number | null }) =>
      salvarVinculoPapel({
        papel_rotulo: vars.rotulo,
        insumo_id: vars.insumoId,
        cod_papel: vars.codPapel,
        origem: "manual",
      }),
    onMutate: (vars) => setSalvando(vars.chave),
    onSuccess: ({ item }) => {
      toast.success(`${item.papel_rotulo} → ${item.insumo_codigo}`);
      invalidate();
    },
    onError: reportError,
    onSettled: () => setSalvando(null),
  });

  const excluirMutation = useMutation({
    mutationFn: (vars: { id: number; chave: string }) => excluirVinculoPapel(vars.id),
    onMutate: (vars) => setSalvando(vars.chave),
    onSuccess: invalidate,
    onError: reportError,
    onSettled: () => setSalvando(null),
  });

  const loteMutation = useMutation({
    mutationFn: (lista: PapelStatus[]) =>
      salvarVinculosPapelLote(
        lista.map((p) => ({
          papel_rotulo: p.papel_rotulo,
          insumo_id: p.sugestao!.insumo_id,
          cod_papel: p.cod_papel,
          origem: "sugerido" as const,
        })),
      ),
    onSuccess: (_data, lista) => {
      toast.success(`${lista.length} sugestão(ões) aceita(s).`);
      setSelecionados(new Set());
      invalidate();
    },
    onError: reportError,
  });

  const pending = salvarMutation.isPending || excluirMutation.isPending || loteMutation.isPending;
  const sugeridosVisiveis = visiveis.filter((p) => p.status === "sugerido" && p.sugestao);
  const selecionadosLista = items.filter((p) => selecionados.has(p.papel_chave) && p.sugestao);

  const alterarVinculo = (
    rotulo: string,
    chave: string,
    codPapel: number | null,
    vinculoId: number | null,
    value: string,
  ) => {
    if (!value) {
      if (vinculoId == null) return;
      if (!window.confirm(`Remover o vínculo de "${rotulo}"? O orçamento volta a buscar o papel por aproximação.`)) {
        return;
      }
      excluirMutation.mutate({ id: vinculoId, chave });
      return;
    }
    salvarMutation.mutate({ rotulo, chave, insumoId: Number(value), codPapel });
  };

  const toggleSelecionado = (chave: string) =>
    setSelecionados((prev) => {
      const next = new Set(prev);
      if (next.has(chave)) next.delete(chave);
      else next.add(chave);
      return next;
    });

  return (
    <ConfigSubsection
      title="Vínculos de papel"
      description="Liga cada papel da lista de Detalhes Técnicos ao insumo com preço. Só o vínculo é gravado aqui (no MySQL); o cadastro de papéis do Access não é alterado."
    >
      <div className="flex flex-wrap gap-2 text-[10px] font-semibold uppercase tracking-wide">
        {(
          [
            ["todos", `${contagem.total} papéis`, "bg-white text-slate-600 ring-slate-200"],
            ["vinculado", `${contagem.vinculado} vinculados`, STATUS_UI.vinculado.cls],
            ["sugerido", `${contagem.sugerido} com sugestão`, STATUS_UI.sugerido.cls],
            ["sem_vinculo", `${contagem.sem_vinculo} sem vínculo`, STATUS_UI.sem_vinculo.cls],
          ] as const
        ).map(([key, label, cls]) => (
          <button
            key={key}
            type="button"
            aria-pressed={filtro === key}
            onClick={() => setFiltro(key)}
            className={cn(
              "rounded-full px-2 py-1 ring-1",
              cls,
              filtro === key && "outline outline-2 outline-offset-1 outline-secondary-blue/50",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-slate-400"
            aria-hidden
          />
          <input
            type="search"
            aria-label="Buscar papel"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar papel ou insumo…"
            className={cn(MP_INPUT_CLASS, "pl-8")}
          />
        </div>
        {sugeridosVisiveis.length > 0 ? (
          <button
            type="button"
            disabled={pending}
            onClick={() => setSelecionados(new Set(sugeridosVisiveis.map((p) => p.papel_chave)))}
            className="sagra-btn sagra-btn--outline sagra-btn--md shrink-0"
          >
            Selecionar {sugeridosVisiveis.length} sugestão(ões)
          </button>
        ) : null}
        <button
          type="button"
          disabled={pending || selecionadosLista.length === 0}
          onClick={() => loteMutation.mutate(selecionadosLista)}
          className="sagra-btn sagra-btn--primary sagra-btn--md shrink-0"
        >
          {loteMutation.isPending ? (
            <Loader2 className="size-3.5 animate-spin" aria-hidden />
          ) : (
            <CheckCheck className="size-3.5" aria-hidden />
          )}
          Aceitar selecionadas ({selecionadosLista.length})
        </button>
      </div>

      {papeisQuery.isPending ? (
        <ConfigLoadingState>
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Carregando papéis…
        </ConfigLoadingState>
      ) : papeisQuery.isError ? (
        <ConfigErrorState>
          {papeisQuery.error instanceof Error ? papeisQuery.error.message : "Erro ao carregar papéis."}
        </ConfigErrorState>
      ) : visiveis.length === 0 ? (
        <p className="mt-3 rounded-lg border border-dashed border-slate-200 px-4 py-6 text-center text-xs text-slate-500">
          Nenhum papel neste filtro.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-slate-100 rounded-lg border border-slate-200">
          {visiveis.map((p) => (
            <PapelRow
              key={p.papel_chave}
              papel={p}
              insumos={papeisInsumo}
              disabled={pending}
              salvando={salvando === p.papel_chave}
              selecionado={selecionados.has(p.papel_chave)}
              onToggleSelecionado={() => toggleSelecionado(p.papel_chave)}
              onAceitarSugestao={() =>
                p.sugestao &&
                salvarMutation.mutate({
                  rotulo: p.papel_rotulo,
                  chave: p.papel_chave,
                  insumoId: p.sugestao.insumo_id,
                  codPapel: p.cod_papel,
                })
              }
              onChange={(value) =>
                alterarVinculo(p.papel_rotulo, p.papel_chave, p.cod_papel, p.vinculo?.id ?? null, value)
              }
            />
          ))}
        </ul>
      )}

      <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-slate-600">
            Papéis digitados direto nas OS (fora da lista) também podem ser vinculados.
          </p>
          <button
            type="button"
            onClick={() => (verEmUso ? void emUsoQuery.refetch() : setVerEmUso(true))}
            disabled={emUsoQuery.isFetching}
            className="sagra-btn sagra-btn--outline sagra-btn--sm"
          >
            {emUsoQuery.isFetching ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden />
            ) : (
              <History className="size-3.5" aria-hidden />
            )}
            Ver papéis usados em OS desde {anoEmUso}
          </button>
        </div>
        {verEmUso && emUsoQuery.isError ? (
          <p className="mt-2 text-xs text-red-700">
            {emUsoQuery.error instanceof Error ? emUsoQuery.error.message : "Erro ao consultar as OS."}
          </p>
        ) : null}
        {verEmUso && emUsoQuery.isSuccess ? (
          emUsoSemVinculo.length === 0 ? (
            <p className="mt-2 text-xs text-slate-500">Todos os papéis usados nas OS já estão na lista acima.</p>
          ) : (
            <ul className="mt-2 divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
              {emUsoSemVinculo.map((p) => (
                <PapelRow
                  key={p.papel_chave}
                  papel={{
                    papel_rotulo: p.papel_rotulo,
                    papel_chave: p.papel_chave,
                    cod_papel: null,
                    no_cadastro: false,
                    status: "sem_vinculo",
                    vinculo: null,
                    sugestao: null,
                  }}
                  extra={`${p.qtd_os} OS`}
                  insumos={papeisInsumo}
                  disabled={pending}
                  salvando={salvando === p.papel_chave}
                  onChange={(value) => alterarVinculo(p.papel_rotulo, p.papel_chave, null, null, value)}
                />
              ))}
            </ul>
          )
        ) : null}
      </div>
    </ConfigSubsection>
  );
}

function PapelRow({
  papel,
  insumos,
  disabled,
  salvando,
  selecionado,
  extra,
  onToggleSelecionado,
  onAceitarSugestao,
  onChange,
}: {
  papel: PapelStatus;
  insumos: MateriaPrimaInsumo[];
  disabled: boolean;
  salvando: boolean;
  selecionado?: boolean;
  extra?: string;
  onToggleSelecionado?: () => void;
  onAceitarSugestao?: () => void;
  onChange: (value: string) => void;
}) {
  const ui = STATUS_UI[papel.status];
  const vinculado = papel.vinculo;
  const atual = vinculado ? insumos.find((i) => i.id === vinculado.insumo_id) : undefined;
  const vinculoInativo = Boolean(vinculado && !atual);
  return (
    <li
      data-testid={`mp-papel-${papel.papel_chave}`}
      className="grid gap-2 px-3 py-2.5 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)] sm:items-center"
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          {papel.status === "sugerido" && onToggleSelecionado ? (
            <input
              type="checkbox"
              aria-label={`Selecionar sugestão de ${papel.papel_rotulo}`}
              checked={Boolean(selecionado)}
              onChange={onToggleSelecionado}
              className="accent-primary-green"
            />
          ) : null}
          <span className="text-sm font-medium text-slate-800">{papel.papel_rotulo}</span>
          <span className={cn("rounded-full px-1.5 py-0.5 text-[10px] font-semibold uppercase ring-1", ui.cls)}>
            {ui.label}
          </span>
          {vinculado?.origem === "sugerido" ? (
            <span className="text-[10px] text-slate-400">(sugestão aceita)</span>
          ) : null}
          {!papel.no_cadastro && papel.status === "vinculado" ? (
            <span
              className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500"
              title="O papel não está mais na lista; o vínculo continua valendo para OS que usam esse nome."
            >
              fora da lista
            </span>
          ) : null}
          {extra ? <span className="text-[10px] text-slate-500">{extra}</span> : null}
        </div>
        {papel.status === "sugerido" && papel.sugestao ? (
          <p className="mt-0.5 text-[11px] text-sky-700">
            Sugestão: {papel.sugestao.insumo_codigo} — {papel.sugestao.insumo_especificacao}{" "}
            {onAceitarSugestao ? (
              <button
                type="button"
                disabled={disabled}
                onClick={onAceitarSugestao}
                className="ml-1 font-semibold underline underline-offset-2 disabled:opacity-50"
              >
                Aceitar
              </button>
            ) : null}
          </p>
        ) : null}
        {vinculoInativo ? (
          <p className="mt-0.5 text-[11px] text-red-700">
            O insumo vinculado ({vinculado?.insumo_codigo}) está inativo: o vínculo não vale até ser reativado ou trocado.
          </p>
        ) : null}
      </div>
      <div className="flex items-center gap-2">
        <select
          aria-label={`Insumo de ${papel.papel_rotulo}`}
          value={vinculado ? String(vinculado.insumo_id) : ""}
          disabled={disabled}
          onChange={(e) => onChange(e.target.value)}
          className={MP_INPUT_CLASS}
        >
          <option value="">{vinculado ? "— Remover vínculo —" : "Sem vínculo"}</option>
          {vinculoInativo && vinculado ? (
            <option value={String(vinculado.insumo_id)}>
              {vinculado.insumo_codigo} — {vinculado.insumo_especificacao} (inativo)
            </option>
          ) : null}
          {insumos.map((i) => (
            <option key={i.id} value={String(i.id)}>
              {i.codigo} — {i.especificacao} ({formatBrl(precoCalculo(i, "offset"), 4)}/folha)
            </option>
          ))}
        </select>
        {salvando ? (
          <Loader2 className="size-4 shrink-0 animate-spin text-slate-400" aria-label="Salvando" />
        ) : vinculado ? (
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange("")}
            title="Remover vínculo"
            aria-label={`Remover vínculo de ${papel.papel_rotulo}`}
            className="inline-flex size-8 shrink-0 sagra-btn sagra-btn--outline sagra-btn--sm"
          >
            <Unlink className="size-3.5" aria-hidden />
          </button>
        ) : null}
      </div>
    </li>
  );
}
