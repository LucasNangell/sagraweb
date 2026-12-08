import { useQueryClient } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { useSetoresLookup, useSituacoesLookup } from "@/api/hooks/useAuxLookups";
import { addOsHistory } from "@/api/os";
import { queryKeys } from "@/api/query-keys";
import { toast } from "@/components/ui/toastStore";
import { useAuthStore } from "@/features/auth/authStore";
import { sanitizePontoDigits } from "@/lib/format";
import { homeTestIds } from "@/lib/testId";
import {
  lancarAndamentoEmLote,
  motivoBloqueioLote,
  resumoFalhasLote,
} from "../osAndamentoLote";
import { describeOsList } from "../osListMultiselect";
import { silentRefreshOsSearch } from "../osRealtimeSync";
import type { OsSearchRow } from "../types";
import { formatUsuarioPontoLabel } from "./OsAndamentoEditor";
import { maquinaObrigatoriaWarning, type MaquinaObrigatoriaWarning } from "../maquinaObrigatoria";
import { OsMaquinaObrigatoriaModal } from "./OsMaquinaObrigatoriaModal";

interface FormLote {
  situacao: string;
  setor: string;
  obs: string;
  usuario: string;
}

const vazio = (): FormLote => ({ situacao: "", setor: "", obs: "", usuario: "" });

interface OsAndamentoLotePanelProps {
  rows: OsSearchRow[];
  compact?: boolean;
  onEditingChange?: (editing: boolean) => void;
}

/**
 * Histórico com várias OS selecionadas: a lista fica em branco e só é possível
 * lançar um andamento novo em todas (editar e excluir ficam bloqueados).
 */
export function OsAndamentoLotePanel({
  rows,
  compact = false,
  onEditingChange,
}: OsAndamentoLotePanelProps) {
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const situacoesQuery = useSituacoesLookup();
  const setoresQuery = useSetoresLookup();
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [progresso, setProgresso] = useState<string | null>(null);
  const [form, setForm] = useState<FormLote>(vazio);
  const [maquinaWarnings, setMaquinaWarnings] = useState<MaquinaObrigatoriaWarning[]>([]);

  const setEditingState = useCallback(
    (next: boolean) => {
      setEditing(next);
      onEditingChange?.(next);
    },
    [onEditingChange],
  );

  useEffect(() => () => onEditingChange?.(false), [onEditingChange]);

  const startNew = useCallback(() => {
    setForm({
      ...vazio(),
      usuario: user ? formatUsuarioPontoLabel(user.ponto, user.nome) : "",
    });
    setEditingState(true);
  }, [setEditingState, user]);

  useEffect(() => {
    const onPedido = () => {
      if (!editing) startNew();
    };
    window.addEventListener("sagra:os-andamento-lote", onPedido);
    return () => window.removeEventListener("sagra:os-andamento-lote", onPedido);
  }, [editing, startNew]);

  const cancel = () => {
    setForm(vazio());
    setEditingState(false);
  };

  const salvar = async () => {
    if (!form.situacao || !form.setor) {
      toast.warning("Preencha Situação e Setor.");
      return;
    }
    const bloqueio = motivoBloqueioLote(form.situacao);
    if (bloqueio) {
      toast.warning(bloqueio);
      return;
    }
    const usuario = sanitizePontoDigits(form.usuario.split("(", 1)[0] ?? form.usuario);
    const alvos = rows.map((r) => ({ ano: r.ano, nro: r.nr_os }));
    setSaving(true);
    const warnings: MaquinaObrigatoriaWarning[] = [];
    setProgresso(`0/${alvos.length}`);
    try {
      const resultado = await lancarAndamentoEmLote(
        alvos,
        { situacao: form.situacao, setor: form.setor, obs: form.obs, usuario },
        async (ano, nro, payload) => {
          try {
            return await addOsHistory(ano, nro, payload);
          } catch (error) {
            const row = rows.find((r) => r.ano === ano && r.nr_os === nro);
            const warning = row ? maquinaObrigatoriaWarning(error, { row, usuario }) : null;
            if (warning) warnings.push(warning);
            throw error;
          }
        },
        (feitos, total) => setProgresso(`${feitos}/${total}`),
      );
      setMaquinaWarnings(warnings);
      for (const alvo of alvos) {
        void queryClient.invalidateQueries({
          queryKey: queryKeys.os.history(alvo.ano, alvo.nro),
        });
      }
      await silentRefreshOsSearch(queryClient, undefined, { skipCrossTabLock: true });
      if (resultado.falhas.length === 0) {
        toast.success(`Andamento lançado em ${resultado.ok.length} OS.`);
        setForm(vazio());
        setEditingState(false);
      } else if (resultado.ok.length === 0) {
        toast.error(`Nenhum andamento lançado.\n${resumoFalhasLote(resultado.falhas)}`);
      } else {
        toast.warning(
          `Lançado em ${resultado.ok.length} de ${alvos.length} OS. Falharam:\n${resumoFalhasLote(resultado.falhas)}`,
        );
        setForm(vazio());
        setEditingState(false);
      }
    } finally {
      setSaving(false);
      setProgresso(null);
    }
  };

  const selectCls =
    "mt-0.5 h-8 w-full rounded border border-sagra-border bg-white px-1 text-xs disabled:bg-slate-50";

  return (
    <div
      className="flex min-h-0 flex-1 flex-col overflow-hidden sm:flex-row"
      data-testid={homeTestIds.osAndamentoLoteRoot}
    >
      {maquinaWarnings[0] ? (
        <OsMaquinaObrigatoriaModal
          key={`${maquinaWarnings[0].row.ano}-${maquinaWarnings[0].row.nr_os}`}
          warning={maquinaWarnings[0]}
          onClose={() => setMaquinaWarnings((current) => current.slice(1))}
        />
      ) : null}
      <div className="relative max-h-[min(40vh,280px)] min-h-[140px] min-w-0 shrink-0 overflow-hidden border-b border-sagra-border sm:max-h-none sm:h-auto sm:w-[45.6%] sm:border-r sm:border-b-0 portrait:sm:w-[54%]">
        <table className="w-full min-w-0 table-fixed border-collapse text-xs">
          <thead className="bg-slate-100">
            <tr>
              <th className="min-w-0 overflow-hidden truncate px-2 py-1.5 text-left font-semibold">
                Situação
              </th>
              <th
                className="overflow-hidden truncate px-1.5 py-1.5 text-left font-semibold"
                style={{ width: compact ? "5.5rem" : "6.5rem" }}
              >
                Setor
              </th>
              {!compact ? (
                <th
                  className="overflow-hidden truncate px-1.5 py-1.5 text-left font-semibold"
                  style={{ width: "5.75rem" }}
                >
                  Data
                </th>
              ) : null}
            </tr>
          </thead>
        </table>
      </div>

      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden p-2">
        <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto">
          <p
            className="shrink-0 text-xs font-semibold text-secondary-blue"
            title={describeOsList(rows, rows.length)}
          >
            {rows.length} OS selecionadas — o andamento será lançado em todas
            {progresso ? ` (${progresso})` : ""}.
          </p>
          <div className={compact ? "grid grid-cols-2 gap-1.5" : "grid grid-cols-1 gap-1.5 sm:grid-cols-3 portrait:sm:grid-cols-2"}>
            <label className="min-w-0 text-xs">
              <span className="font-semibold text-neutral-600">Andamento</span>
              <select
                value={form.situacao}
                disabled={!editing || saving}
                onChange={(e) => setForm((f) => ({ ...f, situacao: e.target.value }))}
                className={selectCls}
                aria-label="Andamento"
              >
                <option value="">Selecione...</option>
                {(situacoesQuery.data ?? []).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            <label className="min-w-0 text-xs">
              <span className="font-semibold text-neutral-600">Setor</span>
              <select
                value={form.setor}
                disabled={!editing || saving}
                onChange={(e) => setForm((f) => ({ ...f, setor: e.target.value }))}
                className={selectCls}
                aria-label="Setor"
              >
                <option value="">Selecione...</option>
                {(setoresQuery.data ?? []).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </label>
            <label className="min-w-0 text-xs">
              <span className="font-semibold text-neutral-600">Ponto</span>
              <input
                type="text"
                value={form.usuario}
                disabled={!editing || saving}
                onChange={(e) => setForm((f) => ({ ...f, usuario: e.target.value }))}
                className="mt-0.5 h-8 w-full rounded border border-sagra-border bg-white px-2 text-xs disabled:bg-slate-50"
                aria-label="Ponto"
              />
            </label>
          </div>
          <label className="flex min-h-[5rem] min-w-0 flex-1 flex-col text-xs">
            <span className="font-semibold text-neutral-600">Observação</span>
            <textarea
              value={form.obs}
              disabled={!editing || saving}
              onChange={(e) => setForm((f) => ({ ...f, obs: e.target.value }))}
              className="mt-0.5 min-h-[5rem] w-full flex-1 resize-none rounded border border-sagra-border bg-white px-2 py-1.5 text-xs disabled:bg-slate-50"
              aria-label="Observação"
            />
          </label>
        </div>

        <div className="flex w-full shrink-0 flex-wrap items-center justify-between gap-2 border-t border-sagra-border/60 pt-2">
          <button
            type="button"
            disabled
            title="Excluir não está disponível com várias OS selecionadas"
            className="sagra-btn sagra-btn--delete sagra-btn--icon"
          >
            <Trash2 className="size-4" />
          </button>
          <div className="flex flex-wrap justify-end gap-2">
            {!editing ? (
              <>
                <button
                  type="button"
                  onClick={startNew}
                  className="sagra-btn sagra-btn--add sagra-btn--sm"
                  data-testid={homeTestIds.osAndamentoLoteNovo}
                >
                  Novo
                </button>
                <button
                  type="button"
                  disabled
                  title="Editar não está disponível com várias OS selecionadas"
                  className="sagra-btn sagra-btn--edit sagra-btn--sm"
                >
                  Editar
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void salvar()}
                  className="sagra-btn sagra-btn--save sagra-btn--sm"
                  data-testid={homeTestIds.osAndamentoLoteSalvar}
                >
                  {saving ? "Lançando…" : `Salvar em ${rows.length} OS`}
                </button>
                <button
                  type="button"
                  disabled={saving}
                  onClick={cancel}
                  className="sagra-btn sagra-btn--cancel sagra-btn--sm"
                  data-testid={homeTestIds.osAndamentoLoteCancelar}
                >
                  Cancelar
                </button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
