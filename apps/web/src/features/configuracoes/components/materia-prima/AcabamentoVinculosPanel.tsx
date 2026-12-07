import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import { Loader2, Pencil, Plus, Search, ToggleLeft, ToggleRight, Trash2, X } from "lucide-react";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import {
  atualizarVinculoAcabamento,
  criarVinculoAcabamento,
  excluirVinculoAcabamento,
  fetchAcabamentosStatus,
  fetchMateriaPrimaInsumos,
  fetchMateriaPrimaMeta,
  setVinculoAcabamentoAtivo,
} from "@/api/materiaPrima";
import { toast } from "@/components/ui/toastStore";
import type {
  AcabamentoVinculoStatus,
  MateriaPrimaInsumo,
  RegraAcabamento,
  TecnologiaVinculo,
  VinculoAcabamento,
} from "@/features/configuracoes/materiaPrimaTypes";
import {
  categoriaLabel,
  formatBrl,
  MATERIA_PRIMA_KEYS,
  MP_INPUT_CLASS,
  normalizarBusca,
  parseDecimalBr,
  precoCalculo,
  toInputBr,
} from "@/features/configuracoes/materiaPrimaUtils";

import { ConfigErrorState, ConfigLoadingState, ConfigSubsection } from "../ConfigSectionLayout";

export const REGRA_AJUDA: Record<RegraAcabamento, string> = {
  laminacao_bopp: "Fórmula da laminação (A4 ÷ rendimento ÷ metros da bobina; F/V dobra). Cobrada por componente.",
  cola_lombada: "Fórmula da cola de lombada (acima do mínimo de páginas). Cobrada por componente.",
  grampo: "Grampos por exemplar × tiragem (até o máximo de páginas). Cobrado uma vez por OS.",
  espiral: "1 por exemplar × tiragem. Cobrado uma vez por OS.",
  capa_pvc: "1 por exemplar × tiragem. Cobrado uma vez por OS.",
  por_exemplar: "Fator × tiragem × preço. Cobrado uma vez por OS.",
  por_folha_matriz: "Fator × folhas matriz do componente × preço. Cobrado por componente.",
  por_a4: "Fator × A4 equivalentes do componente × preço. Cobrado por componente.",
  fixo_por_os: "Fator × preço, uma vez por OS.",
};

const REGRA_POR_CATEGORIA: Record<string, RegraAcabamento> = {
  bopp: "laminacao_bopp",
  cola: "cola_lombada",
  grampo: "grampo",
  espiral: "espiral",
  capa_pvc: "capa_pvc",
};

const TECNOLOGIA_LABEL: Record<string, string> = {
  qualquer: "Digital e Offset",
  digital: "Só Digital",
  offset: "Só Offset",
};

interface EditorState {
  catalogId: number;
  vinculoId: number | null;
  variacaoId: string;
  insumoId: string;
  regra: RegraAcabamento;
  fator: string;
  tecnologia: TecnologiaVinculo;
  ativo: boolean;
}

function reportError(error: unknown) {
  toast.error(error instanceof Error ? error.message : "Operação falhou.");
}

export function AcabamentoVinculosPanel() {
  const qc = useQueryClient();
  const [busca, setBusca] = useState("");
  const [soComVinculo, setSoComVinculo] = useState(false);
  const [editor, setEditor] = useState<EditorState | null>(null);

  const acabQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.acabamentos,
    queryFn: fetchAcabamentosStatus,
  });
  const insumosQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.insumos,
    queryFn: () => fetchMateriaPrimaInsumos(true),
  });
  const metaQuery = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.meta,
    queryFn: fetchMateriaPrimaMeta,
    staleTime: Infinity,
  });

  const insumosAtivos = useMemo(
    () => (insumosQuery.data?.items ?? []).filter((i) => i.ativo),
    [insumosQuery.data?.items],
  );
  const insumosPorCategoria = useMemo(() => {
    const map = new Map<string, MateriaPrimaInsumo[]>();
    for (const item of insumosAtivos) {
      const list = map.get(item.categoria) ?? [];
      list.push(item);
      map.set(item.categoria, list);
    }
    return Array.from(map.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [insumosAtivos]);
  const regras = metaQuery.data?.regras ?? [];

  const itens = useMemo(() => {
    const termo = normalizarBusca(busca);
    return (acabQuery.data?.items ?? []).filter((item) => {
      if (soComVinculo && item.vinculos.length === 0) return false;
      if (!termo) return true;
      return [item.label, ...item.variacoes.map((v) => v.label)].some((t) =>
        normalizarBusca(t).includes(termo),
      );
    });
  }, [acabQuery.data?.items, busca, soComVinculo]);

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: MATERIA_PRIMA_KEYS.acabamentos });
    void qc.invalidateQueries({ queryKey: ["orcamento"] });
  };

  const salvarMutation = useMutation({
    mutationFn: (state: EditorState) => {
      const insumoId = Number(state.insumoId);
      if (!insumoId) throw new Error("Escolha o insumo.");
      const fator = parseDecimalBr(state.fator);
      if (fator == null) throw new Error("Fator inválido (use um número ≥ 0).");
      const payload = {
        catalog_id: state.catalogId,
        variacao_id: state.variacaoId ? Number(state.variacaoId) : null,
        insumo_id: insumoId,
        regra: state.regra,
        fator,
        tecnologia: state.tecnologia,
        ativo: state.ativo,
      };
      return state.vinculoId != null
        ? atualizarVinculoAcabamento(state.vinculoId, payload)
        : criarVinculoAcabamento(payload);
    },
    onSuccess: ({ item }) => {
      toast.success(`Vínculo salvo: ${item.acabamento_rotulo ?? ""} → ${item.insumo_codigo ?? ""}`);
      setEditor(null);
      invalidate();
    },
    onError: reportError,
  });

  const toggleMutation = useMutation({
    mutationFn: (v: VinculoAcabamento) => setVinculoAcabamentoAtivo(v.id, !v.ativo),
    onSuccess: invalidate,
    onError: reportError,
  });

  const excluirMutation = useMutation({
    mutationFn: (v: VinculoAcabamento) => excluirVinculoAcabamento(v.id),
    onSuccess: invalidate,
    onError: reportError,
  });

  const pending = salvarMutation.isPending || toggleMutation.isPending || excluirMutation.isPending;

  const novo = (catalogId: number) =>
    setEditor({
      catalogId,
      vinculoId: null,
      variacaoId: "",
      insumoId: "",
      regra: "por_exemplar",
      fator: "1",
      tecnologia: "qualquer",
      ativo: true,
    });

  const editar = (v: VinculoAcabamento) =>
    setEditor({
      catalogId: v.catalog_id,
      vinculoId: v.id,
      variacaoId: v.variacao_id ? String(v.variacao_id) : "",
      insumoId: String(v.insumo_id),
      regra: v.regra as RegraAcabamento,
      fator: toInputBr(v.fator),
      tecnologia: (v.tecnologia as TecnologiaVinculo) || "qualquer",
      ativo: v.ativo,
    });

  const excluir = (v: VinculoAcabamento) => {
    const nome = `${v.acabamento_rotulo ?? "acabamento"} → ${v.insumo_codigo ?? "insumo"}`;
    if (!window.confirm(`Excluir o vínculo ${nome}? Esta ação não pode ser desfeita.`)) return;
    excluirMutation.mutate(v);
  };

  return (
    <ConfigSubsection
      title="Vínculos de acabamento"
      description="Liga cada acabamento (ou variação) escolhido em Detalhes Técnicos aos insumos que ele consome. Com vínculo, o custo antigo por palavra-chave da mesma categoria deixa de ser cobrado; sem vínculo, nada muda."
    >
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-slate-400"
            aria-hidden
          />
          <input
            type="search"
            aria-label="Buscar acabamento"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar acabamento ou variação…"
            className={cn(MP_INPUT_CLASS, "pl-8")}
          />
        </div>
        <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={soComVinculo}
            onChange={(e) => setSoComVinculo(e.target.checked)}
            className="accent-primary-green"
          />
          Só com vínculo
        </label>
      </div>

      {acabQuery.isPending ? (
        <ConfigLoadingState>
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Carregando acabamentos…
        </ConfigLoadingState>
      ) : acabQuery.isError ? (
        <ConfigErrorState>
          {acabQuery.error instanceof Error ? acabQuery.error.message : "Erro ao carregar acabamentos."}
        </ConfigErrorState>
      ) : itens.length === 0 ? (
        <p className="mt-3 rounded-lg border border-dashed border-slate-200 px-4 py-6 text-center text-xs text-slate-500">
          Nenhum acabamento encontrado. Os acabamentos vêm de Configurações › Sistema › Acabamento.
        </p>
      ) : (
        <ul className="mt-3 space-y-2">
          {itens.map((item) => (
            <AcabamentoCard
              key={item.id ?? "orfaos"}
              item={item}
              disabled={pending}
              onNovo={item.id != null ? () => novo(item.id!) : undefined}
              onEditar={editar}
              onToggle={(v) => toggleMutation.mutate(v)}
              onExcluir={excluir}
            >
              {editor && item.id != null && editor.catalogId === item.id ? (
                <VinculoForm
                  item={item}
                  state={editor}
                  regras={regras}
                  insumosPorCategoria={insumosPorCategoria}
                  insumosAtivos={insumosAtivos}
                  pending={salvarMutation.isPending}
                  onChange={setEditor}
                  onCancel={() => setEditor(null)}
                  onSubmit={() => salvarMutation.mutate(editor)}
                />
              ) : null}
            </AcabamentoCard>
          ))}
        </ul>
      )}
    </ConfigSubsection>
  );
}

function AcabamentoCard({
  item,
  disabled,
  onNovo,
  onEditar,
  onToggle,
  onExcluir,
  children,
}: {
  item: AcabamentoVinculoStatus;
  disabled: boolean;
  onNovo?: () => void;
  onEditar: (v: VinculoAcabamento) => void;
  onToggle: (v: VinculoAcabamento) => void;
  onExcluir: (v: VinculoAcabamento) => void;
  children?: ReactNode;
}) {
  const orfaos = item.id == null;
  return (
    <li
      data-testid={`mp-acabamento-${item.id ?? "orfaos"}`}
      className={cn("rounded-lg border bg-white p-3", orfaos ? "border-amber-200" : "border-slate-200")}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <p className="text-sm font-medium text-slate-800">{item.label}</p>
          {item.variacoes.length > 0 ? (
            <p className="text-[11px] text-slate-500">
              Variações: {item.variacoes.map((v) => v.label).join(" · ")}
            </p>
          ) : null}
          {orfaos ? (
            <p className="text-[11px] text-amber-800">
              Estes vínculos não são usados: o acabamento ou a variação foi desativado ou removido.
            </p>
          ) : null}
        </div>
        {onNovo ? (
          <button
            type="button"
            disabled={disabled}
            onClick={onNovo}
            aria-label={`Vincular insumo a ${item.label}`}
            className="sagra-btn sagra-btn--outline sagra-btn--sm"
          >
            <Plus className="size-3.5" aria-hidden />
            Vincular insumo
          </button>
        ) : null}
      </div>

      {item.vinculos.length === 0 ? (
        <p className="mt-2 text-[11px] text-slate-500">
          Sem vínculo: o orçamento usa a regra antiga (palavra-chave e parâmetros da aba Orçamento).
        </p>
      ) : (
        <ul className="mt-2 divide-y divide-slate-100 rounded border border-slate-100">
          {item.vinculos.map((v) => (
            <li
              key={v.id}
              data-testid={`mp-vinculo-acab-${v.id}`}
              className={cn(
                "grid gap-1 px-2 py-1.5 text-xs sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1.4fr)_minmax(0,1.2fr)_auto] sm:items-center",
                (!v.ativo || !v.insumo_ativo || v.orfao) && "text-slate-400",
              )}
            >
              <span>{v.variacao_rotulo ?? (v.variacao_id ? `Variação #${v.variacao_id}` : "Todas as variações")}</span>
              <span>
                <span className="font-mono">{v.insumo_codigo}</span> — {v.insumo_especificacao}
                {!v.insumo_ativo ? <span className="ml-1 text-red-700">(insumo inativo)</span> : null}
              </span>
              <span title={REGRA_AJUDA[v.regra as RegraAcabamento] ?? undefined}>
                {v.regra_label} · fator {v.fator.toLocaleString("pt-BR")} · {TECNOLOGIA_LABEL[v.tecnologia] ?? v.tecnologia}
                {!v.ativo ? " · desativado" : ""}
              </span>
              <span className="flex justify-end gap-1">
                {!orfaos ? (
                  <>
                    <button
                      type="button"
                      disabled={disabled}
                      onClick={() => onEditar(v)}
                      aria-label={`Editar vínculo ${v.insumo_codigo ?? ""}`}
                      className="inline-flex size-7 sagra-btn sagra-btn--outline sagra-btn--sm"
                    >
                      <Pencil className="size-3.5" aria-hidden />
                    </button>
                    <button
                      type="button"
                      disabled={disabled}
                      onClick={() => onToggle(v)}
                      aria-label={`${v.ativo ? "Desativar" : "Ativar"} vínculo ${v.insumo_codigo ?? ""}`}
                      className="inline-flex size-7 sagra-btn sagra-btn--outline sagra-btn--sm"
                    >
                      {v.ativo ? (
                        <ToggleRight className="size-4 text-emerald-600" aria-hidden />
                      ) : (
                        <ToggleLeft className="size-4 text-slate-400" aria-hidden />
                      )}
                    </button>
                  </>
                ) : null}
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onExcluir(v)}
                  aria-label={`Excluir vínculo ${v.insumo_codigo ?? ""}`}
                  className="inline-flex size-7 sagra-btn sagra-btn--outline sagra-btn--sm"
                >
                  <Trash2 className="size-3.5 text-red-600" aria-hidden />
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {children}
    </li>
  );
}

function VinculoForm({
  item,
  state,
  regras,
  insumosPorCategoria,
  insumosAtivos,
  pending,
  onChange,
  onCancel,
  onSubmit,
}: {
  item: AcabamentoVinculoStatus;
  state: EditorState;
  regras: { id: RegraAcabamento; label: string }[];
  insumosPorCategoria: [string, MateriaPrimaInsumo[]][];
  insumosAtivos: MateriaPrimaInsumo[];
  pending: boolean;
  onChange: (next: EditorState) => void;
  onCancel: () => void;
  onSubmit: () => void;
}) {
  const insumo = insumosAtivos.find((i) => String(i.id) === state.insumoId);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit();
  };
  return (
    <form
      aria-label={`Vínculo de ${item.label}`}
      onSubmit={submit}
      className="mt-2 grid gap-2 rounded-lg border border-secondary-blue/25 bg-secondary-blue/[0.04] p-2 sm:grid-cols-2 lg:grid-cols-5"
    >
      <label className="block text-xs">
        <span className="mb-1 block font-semibold text-slate-700">Variação</span>
        <select
          className={MP_INPUT_CLASS}
          value={state.variacaoId}
          onChange={(e) => onChange({ ...state, variacaoId: e.target.value })}
        >
          <option value="">Todas as variações</option>
          {item.variacoes.map((v) => (
            <option key={v.id} value={String(v.id)}>
              {v.label}
            </option>
          ))}
        </select>
      </label>
      <label className="block text-xs lg:col-span-2">
        <span className="mb-1 block font-semibold text-slate-700">Insumo *</span>
        <select
          className={MP_INPUT_CLASS}
          value={state.insumoId}
          required
          onChange={(e) => {
            const escolhido = insumosAtivos.find((i) => String(i.id) === e.target.value);
            const sugerida = escolhido ? REGRA_POR_CATEGORIA[escolhido.categoria] : undefined;
            onChange({
              ...state,
              insumoId: e.target.value,
              regra: state.vinculoId == null && sugerida ? sugerida : state.regra,
            });
          }}
        >
          <option value="">Escolha…</option>
          {insumosPorCategoria.map(([cat, list]) => (
            <optgroup key={cat} label={categoriaLabel(cat)}>
              {list.map((i) => (
                <option key={i.id} value={String(i.id)}>
                  {i.codigo} — {i.especificacao}
                </option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>
      <label className="block text-xs">
        <span className="mb-1 block font-semibold text-slate-700">Regra de consumo *</span>
        <select
          className={MP_INPUT_CLASS}
          value={state.regra}
          onChange={(e) => onChange({ ...state, regra: e.target.value as RegraAcabamento })}
        >
          {regras.map((r) => (
            <option key={r.id} value={r.id}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      <label className="block text-xs">
        <span className="mb-1 block font-semibold text-slate-700">Fator</span>
        <input
          className={MP_INPUT_CLASS}
          inputMode="decimal"
          value={state.fator}
          onChange={(e) => onChange({ ...state, fator: e.target.value })}
        />
      </label>
      <label className="block text-xs">
        <span className="mb-1 block font-semibold text-slate-700">Tecnologia</span>
        <select
          className={MP_INPUT_CLASS}
          value={state.tecnologia}
          onChange={(e) => onChange({ ...state, tecnologia: e.target.value as TecnologiaVinculo })}
        >
          {(["qualquer", "digital", "offset"] as const).map((t) => (
            <option key={t} value={t}>
              {TECNOLOGIA_LABEL[t]}
            </option>
          ))}
        </select>
      </label>
      <p className="text-[11px] leading-relaxed text-slate-600 sm:col-span-2 lg:col-span-4">
        {REGRA_AJUDA[state.regra]}
        {insumo ? (
          <>
            {" "}Preço unitário: <strong>{formatBrl(precoCalculo(insumo, "offset"), 4)}</strong> (Offset) ·{" "}
            <strong>{formatBrl(precoCalculo(insumo, "digital"), 4)}</strong> (Digital).
          </>
        ) : null}
      </p>
      <div className="flex flex-wrap items-center gap-2 sm:col-span-2 lg:col-span-5">
        <button type="submit" disabled={pending} className="sagra-btn sagra-btn--primary sagra-btn--sm">
          {pending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
          {state.vinculoId != null ? "Salvar vínculo" : "Incluir vínculo"}
        </button>
        <button type="button" disabled={pending} onClick={onCancel} className="sagra-btn sagra-btn--outline sagra-btn--sm">
          <X className="size-3.5" aria-hidden />
          Cancelar
        </button>
      </div>
    </form>
  );
}
