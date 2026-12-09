import { useCallback, useEffect, useState } from "react";
import { Check, KeyRound, LoaderCircle, RefreshCw, ShieldOff } from "lucide-react";
import { api, ApiError, HtmlApiResponse, type DeviceList, type LetreiroDevice } from "./api";

const STATUS_LABEL: Record<string, string> = {
  pendente: "Aguardando aprovação",
  aprovado: "Aprovado",
  revogado: "Revogado",
};

function formatDate(value?: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString("pt-BR");
}

/** Aprovação dos tokens de computador usados pelos letreiros para acessar a API. */
export default function DevicesPanel({ onStatus, onError }: { onStatus: (text: string) => void; onError: (text: string) => void }) {
  const [data, setData] = useState<DeviceList | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<"pendente" | "aprovado" | "revogado" | "all">("pendente");

  const load = useCallback(async () => {
    setBusy(true);
    try {
      setData(await api.devices());
      setUnsupported(false);
    } catch (ex) {
      if (ex instanceof HtmlApiResponse || (ex instanceof ApiError && ex.status === 404)) setUnsupported(true);
      else onError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  }, [onError]);

  useEffect(() => {
    void load();
  }, [load]);

  async function decide(rows: LetreiroDevice[], approve: boolean) {
    if (!rows.length) return;
    if (!approve && !window.confirm(`Revogar ${rows.length} computador(es)? O letreiro deles deixa de acessar a API até um novo registro ser aprovado.`)) return;
    setBusy(true);
    try {
      const ids = rows.map(row => row.id);
      const res = approve ? await api.approveDevices(ids) : await api.revokeDevices(ids);
      onStatus(`${res?.updated ?? 0} computador(es) ${approve ? "aprovado(s)" : "revogado(s)"}.`);
      await load();
    } catch (ex) {
      onError(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  }

  if (unsupported) {
    return (
      <div className="settings-card">
        <div className="section-heading"><span className="section-icon"><KeyRound size={20} /></span><div><h2>Computadores autorizados</h2>
        <p>Disponível depois que a nova versão do SAGRA for publicada no servidor.</p></div></div>
      </div>
    );
  }

  const devices = data?.devices ?? [];
  const visible = filter === "all" ? devices : devices.filter(row => row.status === filter);
  const pending = devices.filter(row => row.status === "pendente");

  return (
    <div className="settings-card">
      <div className="section-heading"><span className="section-icon"><KeyRound size={20} /></span><div><h2>Computadores autorizados</h2>
      <p>Cada letreiro cria um token próprio. Só os computadores aprovados aqui acessam a API sem a conta de serviço.</p></div></div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-400">
        <span>Aprovação: <strong className="text-slate-200">{data?.approvalMode === "auto" ? "automática" : "manual"}</strong></span>
        <span>·</span>
        <span>Login de serviço legado: <strong className="text-slate-200">{data?.legacyLogin ? "ativo" : "desligado"}</strong></span>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <div className="status-filters">
          {([["pendente", "Pendentes"], ["aprovado", "Aprovados"], ["revogado", "Revogados"], ["all", "Todos"]] as const).map(([value, label]) => (
            <button type="button" key={value} aria-pressed={filter === value} className={filter === value ? "is-active" : ""} onClick={() => setFilter(value)}>{label}</button>
          ))}
        </div>
        <button type="button" className="icon-button" aria-label="Atualizar lista" disabled={busy} onClick={() => void load()}>
          {busy ? <LoaderCircle size={16} className="animate-spin" /> : <RefreshCw size={16} />}
        </button>
        <button type="button" className="ml-auto inline-flex items-center gap-1.5 rounded-lg bg-sky-400 px-3 py-2 text-sm font-semibold text-slate-950 disabled:opacity-50" disabled={busy || !pending.length} onClick={() => void decide(pending, true)}>
          <Check size={14} /> Aprovar pendentes ({pending.length})
        </button>
      </div>
      <div className="mt-3 max-h-96 overflow-auto rounded-xl border border-slate-800">
        {visible.length === 0 ? (
          <p className="px-3 py-4 text-sm text-slate-500">Nenhum computador nesta lista.</p>
        ) : (
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-slate-900 text-xs text-slate-400">
              <tr><th className="px-3 py-2">Computador</th><th className="px-3 py-2">Usuário</th><th className="px-3 py-2">Situação</th><th className="px-3 py-2">Último acesso</th><th className="px-3 py-2" /></tr>
            </thead>
            <tbody>
              {visible.map(row => (
                <tr key={row.id} className="border-t border-slate-800">
                  <td className="px-3 py-2"><div className="font-medium">{row.hostName}</div><div className="text-xs text-slate-500">v{row.version || "?"} · {row.createdIp || row.lastIp || "—"}</div></td>
                  <td className="px-3 py-2">{row.windowsUser}</td>
                  <td className="px-3 py-2">{STATUS_LABEL[row.status] ?? row.status}</td>
                  <td className="px-3 py-2 text-xs text-slate-400">{formatDate(row.lastSeen ?? row.createdAt)}</td>
                  <td className="px-3 py-2 text-right">
                    {row.status === "pendente" ? (
                      <button type="button" className="mr-2 rounded-lg bg-slate-800 px-2.5 py-1 text-xs" disabled={busy} onClick={() => void decide([row], true)}>Aprovar</button>
                    ) : null}
                    {row.status !== "revogado" ? (
                      <button type="button" className="inline-flex items-center gap-1 rounded-lg bg-rose-900 px-2.5 py-1 text-xs" disabled={busy} onClick={() => void decide([row], false)}><ShieldOff size={12} /> Revogar</button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
