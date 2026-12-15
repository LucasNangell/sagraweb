import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Archive, Copy, Plus, Save, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  ANALISE_LAB_PROBLEMA_TIPOS,
  deactivateAnaliseLabProblema,
  fetchAnaliseLabBiblioteca,
  saveAnaliseLabProblema,
  type AnaliseLabProblema,
  type AnaliseLabProblemaPayload,
} from "@/api/analiseLab";
import { AnaliseHtmlEditor } from "@/features/analise/components/AnaliseHtmlEditor";

import {
  ANALISE_LAB_BIBLIOTECA_QUERY_KEY,
  filterProblemas,
  groupByCategoria,
} from "./analiseLabBiblioteca";
import { confirmDiscardUnsavedChanges } from "./analiseLabItemPanelDirty";

interface AnaliseLabLibraryManageModalProps {
  open: boolean;
  onClose: () => void;
}

type ProvidenciaEditor = { key: string; texto: string; tipo: string; selecionadaPadrao: boolean };

type EditorState = {
  id: number | null;
  titulo: string;
  categoriaId: number | null;
  descricao: string;
  observacoes: string;
  notaInterna: string;
  resolucaoObrigatoriaPadrao: boolean;
  providencias: ProvidenciaEditor[];
};

let keySeq = 0;
const nextKey = () => `p-${++keySeq}`;

function emptyEditor(): EditorState {
  return {
    id: null,
    titulo: "",
    categoriaId: null,
    descricao: "",
    observacoes: "",
    notaInterna: "",
    resolucaoObrigatoriaPadrao: false,
    providencias: [],
  };
}

function fromProblema(p: AnaliseLabProblema): EditorState {
  return {
    id: p.ID,
    titulo: p.TituloPT || "",
    categoriaId: p.categoriaId,
    descricao: p.descricao || "",
    observacoes: p.observacoes || "",
    notaInterna: p.notaInterna || "",
    resolucaoObrigatoriaPadrao: Boolean(p.resolucaoObrigatoriaPadrao),
    providencias: p.providencias.map((x) => ({
      key: nextKey(),
      texto: x.texto,
      tipo: x.tipo,
      selecionadaPadrao: x.selecionadaPadrao,
    })),
  };
}

export function toPayload(state: EditorState): AnaliseLabProblemaPayload {
  return {
    titulo: state.titulo.trim(),
    categoria_id: state.categoriaId,
    descricao: state.descricao,
    observacoes: state.observacoes,
    nota_interna: state.notaInterna.trim(),
    resolucao_obrigatoria_padrao: state.resolucaoObrigatoriaPadrao,
    providencias: state.providencias
      .filter((p) => p.texto.trim())
      .map((p) => ({ texto: p.texto.trim(), tipo: p.tipo, selecionada_padrao: p.selecionadaPadrao })),
  };
}

function fingerprint(state: EditorState): string {
  return JSON.stringify({ id: state.id, ...toPayload(state) });
}

export function AnaliseLabLibraryManageModal({ open, onClose }: AnaliseLabLibraryManageModalProps) {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [editor, setEditor] = useState<EditorState>(emptyEditor);
  const [baseline, setBaseline] = useState(() => fingerprint(emptyEditor()));
  const [error, setError] = useState<string | null>(null);

  const libraryQuery = useQuery({
    queryKey: ANALISE_LAB_BIBLIOTECA_QUERY_KEY,
    queryFn: fetchAnaliseLabBiblioteca,
    enabled: open,
    staleTime: 60_000,
  });
  const categorias = libraryQuery.data?.categorias ?? [];
  const grupos = useMemo(
    () => groupByCategoria(filterProblemas(libraryQuery.data?.problemas ?? [], search)),
    [libraryQuery.data, search],
  );
  const dirty = fingerprint(editor) !== baseline;

  useEffect(() => {
    if (!open) {
      setSearch("");
      setEditor(emptyEditor());
      setBaseline(fingerprint(emptyEditor()));
      setError(null);
    }
  }, [open]);

  const load = (next: EditorState) => {
    setEditor(next);
    setBaseline(fingerprint(next));
    setError(null);
  };
  const loadIfClean = (next: () => EditorState) => {
    if (dirty && !confirmDiscardUnsavedChanges()) return;
    load(next());
  };
  const requestClose = () => {
    if (dirty && !confirmDiscardUnsavedChanges()) return;
    onClose();
  };
  const patch = (changes: Partial<EditorState>) => setEditor((prev) => ({ ...prev, ...changes }));
  const patchProv = (key: string, changes: Partial<ProvidenciaEditor>) =>
    setEditor((prev) => ({
      ...prev,
      providencias: prev.providencias.map((p) => (p.key === key ? { ...p, ...changes } : p)),
    }));
  const moveProv = (index: number, delta: number) =>
    setEditor((prev) => {
      const list = [...prev.providencias];
      const target = index + delta;
      if (target < 0 || target >= list.length) return prev;
      const [moved] = list.splice(index, 1);
      if (moved) list.splice(target, 0, moved);
      return { ...prev, providencias: list };
    });

  const onSaved = async (problema: AnaliseLabProblema) => {
    await qc.invalidateQueries({ queryKey: ANALISE_LAB_BIBLIOTECA_QUERY_KEY });
    load(fromProblema(problema));
  };
  const onFail = (fallback: string) => (e: unknown) =>
    setError(e instanceof Error ? e.message : fallback);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!editor.titulo.trim()) throw new Error("Informe o título do problema.");
      return saveAnaliseLabProblema(editor.id, toPayload(editor));
    },
    onSuccess: (data) => onSaved(data.problema),
    onError: onFail("Erro ao salvar."),
  });
  const duplicateMutation = useMutation({
    mutationFn: async () =>
      saveAnaliseLabProblema(null, {
        ...toPayload(editor),
        titulo: `${editor.titulo.trim() || "Problema técnico"} (cópia)`,
      }),
    onSuccess: (data) => onSaved(data.problema),
    onError: onFail("Erro ao duplicar."),
  });
  const deactivateMutation = useMutation({
    mutationFn: async () => {
      if (editor.id == null) throw new Error("Nada para desativar.");
      return deactivateAnaliseLabProblema(editor.id);
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: ANALISE_LAB_BIBLIOTECA_QUERY_KEY });
      load(emptyEditor());
    },
    onError: onFail("Erro ao desativar."),
  });

  if (!open) return null;

  const saving = saveMutation.isPending || duplicateMutation.isPending || deactivateMutation.isPending;

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center bg-black/40 p-3"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) requestClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Gerenciar biblioteca de problemas"
        className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-xl"
      >
        <header className="flex items-center justify-between gap-2 border-b border-sagra-border px-3 py-2">
          <h2 className="text-sm font-semibold text-sagra-text">Biblioteca de problemas técnicos (Lab)</h2>
          <button
            type="button"
            className="rounded p-1 text-neutral-500 hover:bg-neutral-100"
            title="Fechar"
            aria-label="Fechar"
            onClick={requestClose}
          >
            <X className="size-4" aria-hidden />
          </button>
        </header>

        <div className="flex min-h-0 flex-1 flex-row">
          <aside className="flex w-64 shrink-0 flex-col border-r border-sagra-border">
            <div className="flex gap-1 border-b border-sagra-border p-2">
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filtrar…"
                aria-label="Filtrar problemas"
                className="min-w-0 flex-1 rounded border border-sagra-border px-2 py-1 text-xs"
              />
              <button
                type="button"
                title="Novo problema"
                aria-label="Novo problema"
                className="inline-flex size-8 items-center justify-center rounded border border-sagra-border text-neutral-700 hover:bg-neutral-50"
                onClick={() => loadIfClean(emptyEditor)}
              >
                <Plus className="size-4" aria-hidden />
              </button>
            </div>
            <ul className="min-h-0 flex-1 overflow-y-auto p-1.5">
              {grupos.map(([categoria, problemas]) => (
                <li key={categoria}>
                  <p className="px-1.5 pb-0.5 pt-1.5 text-[10px] font-semibold uppercase text-neutral-500">
                    {categoria}
                  </p>
                  <ul className="space-y-0.5">
                    {problemas.map((p) => (
                      <li key={p.ID}>
                        <button
                          type="button"
                          onClick={() => loadIfClean(() => fromProblema(p))}
                          title={p.TituloPT}
                          className={
                            editor.id === p.ID
                              ? "w-full truncate rounded bg-primary-green/15 px-1.5 py-1 text-left text-xs font-medium text-neutral-800"
                              : "w-full truncate rounded px-1.5 py-1 text-left text-xs text-neutral-700 hover:bg-neutral-50"
                          }
                        >
                          {p.TituloPT}
                        </button>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
              {!grupos.length && !libraryQuery.isLoading ? (
                <li className="px-1 text-[11px] text-neutral-400">Nenhum resultado.</li>
              ) : null}
            </ul>
          </aside>

          <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-3 text-sm">
            <div className="grid grid-cols-[1fr_14rem] gap-2">
              <label className="flex flex-col gap-1 text-xs text-neutral-600">
                Título
                <input
                  value={editor.titulo}
                  onChange={(e) => patch({ titulo: e.target.value })}
                  className="rounded border border-sagra-border px-2 py-1.5 text-sm"
                  disabled={saving}
                />
              </label>
              <label className="flex flex-col gap-1 text-xs text-neutral-600">
                Categoria
                <select
                  value={editor.categoriaId ?? ""}
                  onChange={(e) => patch({ categoriaId: e.target.value ? Number(e.target.value) : null })}
                  className="rounded border border-sagra-border px-2 py-1.5 text-sm"
                  disabled={saving}
                >
                  <option value="">Sem categoria</option>
                  {categorias.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.nome}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="flex flex-col gap-1 text-xs text-neutral-600">
              Descrição do problema (vai ao cliente)
              <AnaliseHtmlEditor
                html={editor.descricao}
                itemTitulo={editor.titulo}
                onChange={(descricao) => patch({ descricao })}
                className="min-h-[120px]"
                readOnly={saving}
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-neutral-700">
              <input
                type="checkbox"
                checked={editor.resolucaoObrigatoriaPadrao}
                disabled={saving}
                onChange={(e) => patch({ resolucaoObrigatoriaPadrao: e.target.checked })}
              />
              Resolução obrigatória por padrão (vem marcada ao registrar; pode ser desmarcada no registro)
            </label>

            <section className="space-y-2 rounded border border-sagra-border bg-neutral-50 p-2 text-xs">
              <div>
                <h3 className="text-[11px] font-semibold uppercase text-neutral-600">Providências</h3>
                <p className="text-[11px] text-neutral-500">
                  Cada providência é uma opção para o cliente; o «ou» entre elas é incluído automaticamente.
                  Quebras de linha são passos da mesma opção.
                </p>
              </div>
              <ol className="space-y-1.5">
                {editor.providencias.map((row, index) => (
                  <li key={row.key} className="flex items-start gap-1.5 rounded border border-sagra-border bg-white p-1.5">
                    <span className="mt-1 w-4 shrink-0 text-right text-[11px] text-neutral-400">{index + 1}.</span>
                    <div className="flex min-w-0 flex-1 flex-col gap-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <select
                          value={row.tipo}
                          aria-label={`Tipo da providência ${index + 1}`}
                          onChange={(e) => patchProv(row.key, { tipo: e.target.value })}
                          disabled={saving}
                          className="rounded border border-sagra-border px-1 py-0.5 text-[11px]"
                        >
                          {ANALISE_LAB_PROBLEMA_TIPOS.map((t) => (
                            <option key={t.value} value={t.value}>
                              {t.label}
                            </option>
                          ))}
                        </select>
                        <label className="flex items-center gap-1 text-[11px] text-neutral-600">
                          <input
                            type="checkbox"
                            checked={row.selecionadaPadrao}
                            disabled={saving}
                            onChange={(e) => patchProv(row.key, { selecionadaPadrao: e.target.checked })}
                          />
                          Marcada ao registrar
                        </label>
                      </div>
                      <textarea
                        value={row.texto}
                        aria-label={`Texto da providência ${index + 1}`}
                        disabled={saving}
                        rows={Math.min(8, Math.max(2, row.texto.split("\n").length))}
                        onChange={(e) => patchProv(row.key, { texto: e.target.value })}
                        className="min-w-0 resize-y rounded border border-sagra-border px-1.5 py-1 text-xs leading-snug"
                      />
                    </div>
                    <div className="flex shrink-0 flex-col">
                      <button
                        type="button"
                        title="Subir"
                        aria-label={`Subir providência ${index + 1}`}
                        disabled={saving || index === 0}
                        onClick={() => moveProv(index, -1)}
                        className="rounded p-0.5 text-neutral-500 hover:bg-neutral-100 disabled:opacity-30"
                      >
                        <ArrowUp className="size-3.5" aria-hidden />
                      </button>
                      <button
                        type="button"
                        title="Descer"
                        aria-label={`Descer providência ${index + 1}`}
                        disabled={saving || index === editor.providencias.length - 1}
                        onClick={() => moveProv(index, 1)}
                        className="rounded p-0.5 text-neutral-500 hover:bg-neutral-100 disabled:opacity-30"
                      >
                        <ArrowDown className="size-3.5" aria-hidden />
                      </button>
                      <button
                        type="button"
                        title="Remover"
                        aria-label={`Remover providência ${index + 1}`}
                        disabled={saving}
                        onClick={() =>
                          setEditor((prev) => ({
                            ...prev,
                            providencias: prev.providencias.filter((p) => p.key !== row.key),
                          }))
                        }
                        className="rounded p-0.5 text-sagra-danger hover:bg-red-50"
                      >
                        <X className="size-3.5" aria-hidden />
                      </button>
                    </div>
                  </li>
                ))}
              </ol>
              <button
                type="button"
                disabled={saving}
                className="rounded border border-sagra-border bg-white px-2 py-1 text-[11px] hover:bg-neutral-50 disabled:opacity-50"
                onClick={() =>
                  patch({
                    providencias: [
                      ...editor.providencias,
                      { key: nextKey(), texto: "", tipo: "cliente_corrige", selecionadaPadrao: true },
                    ],
                  })
                }
              >
                + Providência
              </button>
            </section>

            <div className="flex flex-col gap-1 text-xs text-neutral-600">
              Observações e dicas (vão ao cliente, depois das providências)
              <AnaliseHtmlEditor
                html={editor.observacoes}
                itemTitulo={editor.titulo}
                onChange={(observacoes) => patch({ observacoes })}
                className="min-h-[80px]"
                readOnly={saving}
              />
            </div>

            <label className="flex flex-col gap-1 text-xs text-sagra-danger">
              Nota interna (SEFOC) — nunca vai ao cliente
              <textarea
                value={editor.notaInterna}
                onChange={(e) => patch({ notaInterna: e.target.value })}
                rows={2}
                disabled={saving}
                className="rounded border border-sagra-danger/40 px-2 py-1.5 text-xs text-neutral-800"
              />
            </label>

            {error ? (
              <p className="text-xs text-sagra-danger" role="alert">
                {error}
              </p>
            ) : null}
          </div>
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-sagra-border px-3 py-2">
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              disabled={saving}
              className="inline-flex items-center gap-1 rounded border border-sagra-border px-2 py-1.5 text-xs hover:bg-neutral-50 disabled:opacity-50"
              onClick={() => loadIfClean(emptyEditor)}
            >
              <Plus className="size-3.5" aria-hidden />
              Novo
            </button>
            <button
              type="button"
              disabled={saving || !editor.titulo.trim()}
              className="inline-flex items-center gap-1 rounded border border-sagra-border px-2 py-1.5 text-xs hover:bg-neutral-50 disabled:opacity-50"
              onClick={() => duplicateMutation.mutate()}
            >
              <Copy className="size-3.5" aria-hidden />
              Duplicar
            </button>
            <button
              type="button"
              disabled={saving || editor.id == null}
              className="inline-flex items-center gap-1 rounded border border-sagra-danger/40 px-2 py-1.5 text-xs text-sagra-danger hover:bg-red-50 disabled:opacity-50"
              onClick={() => {
                if (
                  !window.confirm(
                    "Desativar este problema? Ele sai da biblioteca do Lab; problemas já registrados nas OS continuam como estão.",
                  )
                ) {
                  return;
                }
                deactivateMutation.mutate();
              }}
            >
              <Archive className="size-3.5" aria-hidden />
              Desativar
            </button>
          </div>
          <div className="flex gap-1">
            <button
              type="button"
              className="sagra-btn sagra-btn--outline sagra-btn--sm"
              onClick={requestClose}
              disabled={saving}
            >
              Fechar
            </button>
            <button
              type="button"
              disabled={saving || !editor.titulo.trim() || !dirty}
              className="sagra-btn sagra-btn--secondary sagra-btn--md"
              onClick={() => saveMutation.mutate()}
            >
              <Save className="size-3.5" aria-hidden />
              Salvar
            </button>
          </div>
        </footer>
      </div>
    </div>
  );
}
