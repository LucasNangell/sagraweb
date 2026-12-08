import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, Loader2, Printer } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { addOsHistory, addSubOsHistory } from "@/api/os";
import { queryKeys } from "@/api/query-keys";
import { toast } from "@/components/ui/toastStore";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { useOsEditLock } from "../hooks/useOsEditLock";
import { MAQUINA_OBRIGATORIA_OBS, type MaquinaObrigatoriaWarning } from "../maquinaObrigatoria";
import { refreshAllSubOsQueries, silentRefreshOsSearch } from "../osRealtimeSync";
import { OsGerenciaDetailModal } from "./OsGerenciaDetailModal";

export function OsMaquinaObrigatoriaModal({ warning, beforeAction, onClose, onRedirected }: {
  warning: MaquinaObrigatoriaWarning;
  beforeAction?: () => Promise<void>;
  onClose: () => void;
  onRedirected?: () => void;
}) {
  const { row, usuario, subOsId } = warning;
  const qc = useQueryClient();
  const { can } = useAccessControl();
  const canEdit = can("ctx_editar_os");
  const [defining, setDefining] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const actionPending = useRef(false);
  const lock = useOsEditLock({ ano: row.ano, id: row.nr_os, origem: "andamento" });

  useEffect(() => {
    if (defining) return;
    const previous = document.activeElement;
    dialogRef.current?.querySelector<HTMLButtonElement>("button:not(:disabled)")?.focus();
    return () => {
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, [defining]);

  const defineMachine = async () => {
    if (actionPending.current) return;
    actionPending.current = true;
    setBusy(true);
    try {
      await beforeAction?.();
      setDefining(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível abrir os detalhes técnicos.");
    } finally {
      actionPending.current = false;
      setBusy(false);
    }
  };

  const sendToSegep = async () => {
    if (actionPending.current) return;
    actionPending.current = true;
    setBusy(true);
    setError(null);
    try {
      await beforeAction?.();
      if (!await lock.acquire()) return;
      const payload = {
        situacao: "Saída p/",
        setor: "SEGEP",
        obs: MAQUINA_OBRIGATORIA_OBS,
        usuario,
        confirm_main_os_target: true,
      };
      if (subOsId != null) await addSubOsHistory(row.ano, row.nr_os, subOsId, payload);
      else await addOsHistory(row.ano, row.nr_os, payload);
      // A escrita já terminou: falha de atualização da tela não deve permitir um segundo lançamento.
      void Promise.all([
        qc.invalidateQueries({ queryKey: queryKeys.os.history(row.ano, row.nr_os) }),
        refreshAllSubOsQueries(qc, row.ano, row.nr_os),
        silentRefreshOsSearch(qc, undefined, { skipCrossTabLock: true }),
      ]).catch(() => undefined);
      toast.success(`Saída para o SEGEP lançada na OS ${row.nr_os}/${row.ano}.`);
      onRedirected?.();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Não foi possível lançar a saída para o SEGEP.");
    } finally {
      await lock.release();
      actionPending.current = false;
      setBusy(false);
    }
  };

  if (defining) {
    return createPortal(
      <OsGerenciaDetailModal row={row} open initialSection="tecnicos" highlightMaquinas startEditing onClose={onClose} />,
      document.body,
    );
  }

  return createPortal(
    <div className="fixed inset-0 z-[10010] flex items-center justify-center bg-black/70 p-4">
      <div
        ref={dialogRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="maquina-obrigatoria-title"
        aria-describedby="maquina-obrigatoria-description"
        className="w-full max-w-xl rounded-xl border-t-8 border-amber-500 bg-white p-6 shadow-2xl"
        onKeyDown={(event) => {
          if (event.key === "Escape") { event.stopPropagation(); if (!busy) onClose(); }
          if (event.key !== "Tab") return;
          const buttons = dialogRef.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)");
          const first = buttons?.[0];
          const last = buttons?.[buttons.length - 1];
          if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
          else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
        }}
      >
        <div className="flex items-center gap-3 text-amber-800">
          <AlertTriangle className="size-10 shrink-0" aria-hidden />
          <h2 id="maquina-obrigatoria-title" className="text-xl font-bold">Defina a máquina antes de enviar ao SEFOC</h2>
        </div>
        <p className="mt-4 text-base font-semibold text-slate-800">OS {row.nr_os}/{row.ano}{subOsId != null ? " · Componente" : ""}</p>
        <p id="maquina-obrigatoria-description" className="mt-2 text-sm leading-relaxed text-slate-700">{warning.message}</p>
        <p className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">O andamento para o SEFOC não foi lançado. Defina a máquina de impressão nos Detalhes Técnicos ou encaminhe esta OS ao SEGEP.</p>
        {!canEdit ? <p className="mt-3 text-sm text-slate-600">Seu acesso não permite editar a OS. Encaminhe ao SEGEP para definir a máquina.</p> : null}
        {error ? <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">{error}</p> : null}
        <div className="mt-6 flex flex-wrap gap-3">
          <button type="button" disabled={busy || !canEdit} onClick={() => void defineMachine()} className="sagra-btn sagra-btn--primary sagra-btn--md">
            <Printer className="size-4" aria-hidden /> Definir máquina
          </button>
          <button type="button" disabled={busy} onClick={() => void sendToSegep()} className="sagra-btn sagra-btn--secondary sagra-btn--md">
            {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <ArrowRight className="size-4" aria-hidden />} Saída p/ SEGEP
          </button>
          <button type="button" disabled={busy} onClick={onClose} className="sagra-btn sagra-btn--outline sagra-btn--md">Voltar</button>
        </div>
      </div>
    </div>, document.body,
  );
}
