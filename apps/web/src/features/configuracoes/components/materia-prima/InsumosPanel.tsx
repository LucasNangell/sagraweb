import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import { Loader2, Pencil, Plus, Search, ToggleLeft, ToggleRight, X } from "lucide-react";
import { useMemo, useState, type FormEvent, type ReactNode } from "react";

import {
  createMateriaPrimaInsumo,
  fetchMateriaPrimaInsumos,
  setMateriaPrimaInsumoAtivo,
  updateMateriaPrimaInsumo,
} from "@/api/materiaPrima";
import { toast } from "@/components/ui/toastStore";
import type { MateriaPrimaInsumo } from "@/features/configuracoes/materiaPrimaTypes";
import {
  categoriaLabel,
  EMPTY_INSUMO_FORM,
  formatBrl,
  formToInsumoPayload,
  insumoToForm,
  MATERIA_PRIMA_KEYS,
  MP_INPUT_CLASS,
  normalizarBusca,
  parseDecimalBr,
  precoCalculo,
  precoUnitario,
  regraPrecoUnitario,
  type InsumoFormState,
} from "@/features/configuracoes/materiaPrimaUtils";

import { ConfigErrorState, ConfigLoadingState, ConfigSubsection } from "../ConfigSectionLayout";

function reportError(error: unknown) {
  toast.error(error instanceof Error ? error.message : "Operação falhou.");
}

export function InsumosPanel() {
  const qc = useQueryClient();
  const [busca, setBusca] = useState("");
  const [categoria, setCategoria] = useState("todas");
  const [mostrarInativos, setMostrarInativos] = useState(false);
  const [form, setForm] = useState<InsumoFormState>(EMPTY_INSUMO_FORM);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [formAberto, setFormAberto] = useState(false);

  const query = useQuery({
    queryKey: MATERIA_PRIMA_KEYS.insumos,
    queryFn: () => fetchMateriaPrimaInsumos(true),
  });
  const items = query.data?.items ?? [];

  const categorias = useMemo(
    () => Array.from(new Set(items.map((i) => i.categoria))).sort(),
    [items],
  );

  const grupos = useMemo(() => {
    const termo = normalizarBusca(busca);
    const filtrados = items.filter((item) => {
      if (!mostrarInativos && !item.ativo) return false;
      if (categoria !== "todas" && item.categoria !== categoria) return false;
      if (!termo) return true;
      return [item.codigo, item.especificacao, ...(item.aliases ?? [])].some((t) =>
        normalizarBusca(t ?? "").includes(termo),
      );
    });
    const map = new Map<string, MateriaPrimaInsumo[]>();
    for (const item of filtrados) {
      const list = map.get(item.categoria) ?? [];
      list.push(item);
      map.set(item.categoria, list);
    }
    return Array.from(map.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [busca, categoria, items, mostrarInativos]);

  const invalidate = () => {
    void qc.invalidateQueries({ queryKey: MATERIA_PRIMA_KEYS.all });
    void qc.invalidateQueries({ queryKey: ["orcamento"] });
  };

  const fecharForm = () => {
    setForm(EMPTY_INSUMO_FORM);
    setEditingId(null);
    setFormAberto(false);
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      const payload = formToInsumoPayload(form);
      return editingId != null
        ? updateMateriaPrimaInsumo(editingId, payload)
        : createMateriaPrimaInsumo(payload);
    },
    onSuccess: ({ item }) => {
      toast.success(`Insumo ${item.codigo} salvo.`);
      fecharForm();
      invalidate();
    },
    onError: reportError,
  });

  const toggleMutation = useMutation({
    mutationFn: (item: MateriaPrimaInsumo) => setMateriaPrimaInsumoAtivo(item.id, !item.ativo),
    onSuccess: invalidate,
    onError: reportError,
  });

  const pending = saveMutation.isPending || toggleMutation.isPending;

  const preview = useMemo(() => {
    const qtd = parseDecimalBr(form.qtdEmbalagem) ?? 0;
    const bruto = parseDecimalBr(form.precoBruto);
    const brutoDig = form.precoBrutoDigital.trim() ? parseDecimalBr(form.precoBrutoDigital) : bruto;
    return {
      offset: bruto == null ? null : precoUnitario(form.categoria, bruto, qtd),
      digital: brutoDig == null ? null : precoUnitario(form.categoria, brutoDig, qtd),
    };
  }, [form.categoria, form.precoBruto, form.precoBrutoDigital, form.qtdEmbalagem]);

  const startEdit = (item: MateriaPrimaInsumo) => {
    setEditingId(item.id);
    setForm(insumoToForm(item));
    setFormAberto(true);
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    saveMutation.mutate();
  };

  const set = <K extends keyof InsumoFormState>(key: K, value: InsumoFormState[K]) =>
    setForm((f) => ({ ...f, [key]: value }));

  return (
    <ConfigSubsection
      title="Matéria-prima (preços)"
      description="Preço de cada insumo usado no orçamento. O cálculo usa o preço do cadastro; o custo médio do estoque aparece só como referência. Edições aqui não são desfeitas ao reiniciar o sistema."
    >
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-slate-400"
            aria-hidden
          />
          <input
            type="search"
            aria-label="Buscar insumo"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar por código, especificação ou apelido…"
            className={cn(MP_INPUT_CLASS, "pl-8")}
          />
        </div>
        <select
          aria-label="Filtrar categoria"
          value={categoria}
          onChange={(e) => setCategoria(e.target.value)}
          className={cn(MP_INPUT_CLASS, "sm:w-48")}
        >
          <option value="todas">Todas as categorias</option>
          {categorias.map((c) => (
            <option key={c} value={c}>
              {categoriaLabel(c)}
            </option>
          ))}
        </select>
        <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 text-xs text-slate-600">
          <input
            type="checkbox"
            checked={mostrarInativos}
            onChange={(e) => setMostrarInativos(e.target.checked)}
            className="accent-primary-green"
          />
          Mostrar inativos
        </label>
        {!formAberto ? (
          <button
            type="button"
            onClick={() => {
              setForm(EMPTY_INSUMO_FORM);
              setEditingId(null);
              setFormAberto(true);
            }}
            className="sagra-btn sagra-btn--primary sagra-btn--md shrink-0"
          >
            <Plus className="size-3.5" aria-hidden />
            Novo insumo
          </button>
        ) : null}
      </div>

      {formAberto ? (
        <form
          aria-label={editingId != null ? "Editar insumo" : "Novo insumo"}
          onSubmit={onSubmit}
          className="mt-3 grid gap-3 rounded-lg border border-secondary-blue/25 bg-secondary-blue/[0.04] p-3 sm:grid-cols-2 lg:grid-cols-4"
        >
          <Campo label="Código *">
            <input
              className={MP_INPUT_CLASS}
              value={form.codigo}
              maxLength={32}
              onChange={(e) => set("codigo", e.target.value)}
              placeholder="Ex.: p21"
              required
            />
          </Campo>
          <Campo label="Categoria *">
            <input
              className={MP_INPUT_CLASS}
              list="mp-categorias"
              value={form.categoria}
              maxLength={32}
              onChange={(e) => set("categoria", e.target.value)}
              required
            />
            <datalist id="mp-categorias">
              {Array.from(new Set(["papel", "bopp", "cola", "grampo", "espiral", "capa_pvc", ...categorias])).map(
                (c) => (
                  <option key={c} value={c}>
                    {categoriaLabel(c)}
                  </option>
                ),
              )}
            </datalist>
          </Campo>
          <Campo label="Especificação *" className="sm:col-span-2">
            <input
              className={MP_INPUT_CLASS}
              value={form.especificacao}
              maxLength={255}
              onChange={(e) => set("especificacao", e.target.value)}
              placeholder="Ex.: Papel Couchê fosco 115gr (66x96cm)"
              required
            />
          </Campo>
          <Campo label="Unidade">
            <input
              className={MP_INPUT_CLASS}
              value={form.unidade}
              maxLength={16}
              onChange={(e) => set("unidade", e.target.value)}
              placeholder="Rm, kg, un…"
            />
          </Campo>
          <Campo label="Qtd. na embalagem *">
            <input
              className={MP_INPUT_CLASS}
              inputMode="decimal"
              value={form.qtdEmbalagem}
              onChange={(e) => set("qtdEmbalagem", e.target.value)}
              required
            />
          </Campo>
          <Campo label="Preço da embalagem — Offset (R$) *">
            <input
              className={MP_INPUT_CLASS}
              inputMode="decimal"
              value={form.precoBruto}
              onChange={(e) => set("precoBruto", e.target.value)}
              placeholder="0,00"
              required
            />
          </Campo>
          <Campo label="Preço da embalagem — Digital (R$)">
            <input
              className={MP_INPUT_CLASS}
              inputMode="decimal"
              value={form.precoBrutoDigital}
              onChange={(e) => set("precoBrutoDigital", e.target.value)}
              placeholder="Igual ao Offset"
            />
          </Campo>
          <Campo label="Rendimento (A4 por folha)">
            <input
              className={MP_INPUT_CLASS}
              inputMode="decimal"
              value={form.rendimentoA4}
              onChange={(e) => set("rendimentoA4", e.target.value)}
              placeholder="Só papel"
            />
          </Campo>
          <Campo label="Formato da folha">
            <input
              className={MP_INPUT_CLASS}
              value={form.formatoFolha}
              maxLength={32}
              onChange={(e) => set("formatoFolha", e.target.value)}
              placeholder="Ex.: 66x96"
            />
          </Campo>
          <Campo label="Apelidos (separados por vírgula)" className="sm:col-span-2">
            <input
              className={MP_INPUT_CLASS}
              value={form.aliases}
              onChange={(e) => set("aliases", e.target.value)}
              placeholder="Ex.: cf 115, couchê fosco 115"
            />
          </Campo>
          <div className="text-xs sm:col-span-2 lg:col-span-4">
            <p className="font-semibold text-slate-700">Custo por unidade (calculado)</p>
            <p className="mt-1 text-slate-700">
              Offset: <strong>{formatBrl(preview.offset, 4)}</strong> · Digital:{" "}
              <strong>{formatBrl(preview.digital, 4)}</strong>
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {categoriaLabel(form.categoria || "—")}: {regraPrecoUnitario(form.categoria)}.
            </p>
          </div>
          <div className="flex flex-wrap gap-2 sm:col-span-2 lg:col-span-4">
            <button type="submit" disabled={pending} className="sagra-btn sagra-btn--primary sagra-btn--md">
              {saveMutation.isPending ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
              ) : editingId != null ? (
                <Pencil className="size-3.5" aria-hidden />
              ) : (
                <Plus className="size-3.5" aria-hidden />
              )}
              {editingId != null ? "Salvar insumo" : "Incluir insumo"}
            </button>
            <button
              type="button"
              disabled={pending}
              onClick={fecharForm}
              className="sagra-btn sagra-btn--outline sagra-btn--md"
            >
              <X className="size-3.5" aria-hidden />
              Cancelar
            </button>
          </div>
        </form>
      ) : null}

      {query.isPending ? (
        <ConfigLoadingState>
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Carregando insumos…
        </ConfigLoadingState>
      ) : query.isError ? (
        <ConfigErrorState>
          {query.error instanceof Error ? query.error.message : "Erro ao carregar insumos."}
        </ConfigErrorState>
      ) : grupos.length === 0 ? (
        <p className="mt-3 rounded-lg border border-dashed border-slate-200 px-4 py-6 text-center text-xs text-slate-500">
          Nenhum insumo encontrado.
        </p>
      ) : (
        <div className="mt-3 overflow-x-auto rounded-lg border border-slate-200">
          <table className="w-full min-w-[52rem] text-xs">
            <thead className="bg-slate-50 text-left text-[10px] font-bold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-3 py-2">Código</th>
                <th className="px-3 py-2">Especificação</th>
                <th className="px-3 py-2">Embalagem</th>
                <th className="px-3 py-2 text-right">Preço emb. Offset</th>
                <th className="px-3 py-2 text-right">Unit. Offset</th>
                <th className="px-3 py-2 text-right">Unit. Digital</th>
                <th className="px-3 py-2 text-right">Estoque (ref.)</th>
                <th className="px-3 py-2">Atualizado</th>
                <th className="px-3 py-2">
                  <span className="sr-only">Ações</span>
                </th>
              </tr>
            </thead>
            {grupos.map(([cat, list]) => (
              <tbody key={cat} className="divide-y divide-slate-100">
                <tr className="bg-slate-50/60">
                  <th colSpan={9} className="px-3 py-1.5 text-left text-[11px] font-semibold text-slate-600">
                    {categoriaLabel(cat)} <span className="font-normal text-slate-400">({list.length})</span>
                  </th>
                </tr>
                {list.map((item) => (
                  <tr
                    key={item.id}
                    data-testid={`mp-insumo-${item.codigo}`}
                    className={cn(!item.ativo && "bg-slate-50 text-slate-400", editingId === item.id && "bg-sky-50/60")}
                  >
                    <td className="px-3 py-2 font-mono">{item.codigo}</td>
                    <td className="px-3 py-2">
                      <span className={cn(!item.ativo && "line-through")}>{item.especificacao}</span>
                      {!item.ativo ? (
                        <span className="ml-2 rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-500">
                          Inativo
                        </span>
                      ) : null}
                    </td>
                    <td className="px-3 py-2 text-slate-600">
                      {item.qtd_embalagem.toLocaleString("pt-BR")} {item.unidade ?? ""}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{formatBrl(item.preco_bruto)}</td>
                    <td className="px-3 py-2 text-right tabular-nums font-medium">
                      {formatBrl(precoCalculo(item, "offset"), 4)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {formatBrl(precoCalculo(item, "digital"), 4)}
                    </td>
                    <td
                      className="px-3 py-2 text-right tabular-nums text-slate-500"
                      title={item.estoque_sku_codigo ? `SKU ${item.estoque_sku_codigo}` : undefined}
                    >
                      {item.custo_estoque != null ? formatBrl(item.custo_estoque, 4) : "—"}
                    </td>
                    <td className="px-3 py-2 text-slate-500">{item.atualizado_em ?? "—"}</td>
                    <td className="px-3 py-2">
                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          disabled={pending}
                          onClick={() => startEdit(item)}
                          title={`Editar ${item.codigo}`}
                          aria-label={`Editar ${item.codigo}`}
                          className="inline-flex size-8 sagra-btn sagra-btn--outline sagra-btn--sm"
                        >
                          <Pencil className="size-3.5" aria-hidden />
                        </button>
                        <button
                          type="button"
                          disabled={pending}
                          onClick={() => {
                            if (
                              item.ativo &&
                              !window.confirm(
                                `Desativar ${item.codigo}? Os vínculos de papel e acabamento que usam este insumo deixam de valer no orçamento até ele ser reativado.`,
                              )
                            ) {
                              return;
                            }
                            toggleMutation.mutate(item);
                          }}
                          title={item.ativo ? `Desativar ${item.codigo}` : `Ativar ${item.codigo}`}
                          aria-label={item.ativo ? `Desativar ${item.codigo}` : `Ativar ${item.codigo}`}
                          className="inline-flex size-8 sagra-btn sagra-btn--outline sagra-btn--sm"
                        >
                          {item.ativo ? (
                            <ToggleRight className="size-4 text-emerald-600" aria-hidden />
                          ) : (
                            <ToggleLeft className="size-4 text-slate-400" aria-hidden />
                          )}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </ConfigSubsection>
  );
}

function Campo({
  label,
  className,
  children,
}: {
  label: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={cn("block text-xs", className)}>
      <span className="mb-1 block font-semibold text-slate-700">{label}</span>
      {children}
    </label>
  );
}
