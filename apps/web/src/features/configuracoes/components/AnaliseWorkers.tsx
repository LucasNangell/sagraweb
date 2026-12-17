import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";

type Machine = {
  Nome: string; Estado: string; Perfil: string; Versao: string | null;
  Cpu: number; Ram: number; Atraso: number | null; Atualizar: boolean; Inicio: number; Fim: number;
};
type Job = {
  Id: number; Ano: number; Os: number; Inicio: number; Fim: number;
  Estado: string; Maquina: string; Tentativas: number; Erro: string;
};
type Snapshot = {
  enabled: boolean; workers: Machine[]; jobs: Job[];
  control: { Pausa: boolean; Limite: number }; volume: { Livre: number; Total: number }[];
};
const path = "/admin/system/analise-workers";
const labels: Record<string, string> = {
  running: "Em processamento", done: "Entregue", published: "Publicado", pending: "Aguardando",
  error: "Erro", cancelled: "Cancelado", replaced: "Substituído",
};
const btn = "rounded-lg border border-neutral-300 px-3 py-1.5 text-sm hover:bg-neutral-100 disabled:opacity-50";

export function AnaliseWorkers() {
  const [data, setData] = useState<Snapshot>();
  const [name, setName] = useState("");
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState("");
  const refresh = async () => setData(await apiFetch<Snapshot>(path));
  useEffect(() => {
    const load = () => refresh().catch(() => setError("Não foi possível consultar a fila."));
    void load();
    const timer = window.setInterval(() => { if (!document.hidden) void load(); }, 15000);
    return () => window.clearInterval(timer);
  }, []);
  async function send(action: string, params: Record<string, unknown> = {}) {
    if (busy) return;
    if (["cancel", "revoke", "regenerate"].includes(action) &&
      !window.confirm(`Confirmar a operação em ${params["name"] ?? "lote " + params["job"]}?`)) return;
    setBusy(true);
    setError("");
    try {
      const res = await apiFetch<{ key?: string }>(path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, ...params }),
      });
      if (res.key) setSecret(res.key);
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha ao alterar a fila.");
    } finally { setBusy(false); }
  }
  if (!data?.enabled) return error ? <p role="alert">{error}</p> : null;
  return <section className="mt-6 space-y-4 rounded-xl border border-neutral-200 bg-white p-5">
    <h2 className="text-lg font-semibold">Workers de análise</h2>
    {error && <p role="alert" className="text-sagra-danger">{error}</p>}
    <fieldset disabled={busy} className="flex flex-wrap items-center gap-3">
      <button className={btn} onClick={() => send(data.control.Pausa ? "resumeAll" : "pauseAll")}>
        {data.control.Pausa ? "Retomar fila" : "Pausar fila"}
      </button>
      <label>Limite simultâneo <input className="w-16 rounded border p-1" type="number" min={1} max={128}
        defaultValue={data.control.Limite} onBlur={e => {
          if (+e.target.value !== data.control.Limite) void send("limit", { limit: +e.target.value });
        }}/></label>
      {data.volume.map((v,i) => <span key={i}>{(v.Livre / 2**30).toFixed(1)} GB livres de {(v.Total / 2**30).toFixed(1)} GB</span>)}
    </fieldset>
    <div className="flex flex-wrap gap-2">
      <input aria-label="Nome da máquina" className="rounded border p-2" placeholder="Nome da máquina" value={name}
        onChange={e => setName(e.target.value)} />
      <button disabled={busy || !name || !!secret} className={btn} onClick={() => send("register", { name })}>Cadastrar máquina</button>
    </div>
    {secret && <div role="status">Guarde a chave agora. Ela só aparece uma vez. <code className="break-all">{secret}</code>{" "}
      <button className={btn} onClick={() => setSecret("")}>Ocultar</button></div>}
    {!data.workers.length && <p>Nenhuma máquina cadastrada.</p>}
    {data.workers.map(w => <fieldset key={w.Nome} disabled={busy || w.Estado === "revoked"}
      className="flex flex-wrap items-center gap-2 border-t pt-3 text-sm">
      <strong>{w.Nome}</strong>
      <span>{w.Estado === "revoked" ? "Revogada" : w.Estado === "paused" ? "Pausada" :
        w.Atraso == null || w.Atraso > 60 ? "Desconectada" : "Conectada"} · {w.Versao ?? "—"} · CPU {w.Cpu ?? "—"}% · RAM {w.Ram ?? "—"}%</span>
      <form className="flex items-center gap-2" onSubmit={e => {
        e.preventDefault();
        const values = new FormData(e.currentTarget);
        void send("profile", { name: w.Nome, profile: values.get("profile"), start: Number(values.get("start")), end: Number(values.get("end")) });
      }}>
        <select name="profile" aria-label="Perfil" defaultValue={w.Perfil}>
          <option value="eco">Econômico</option><option value="balanced">Equilibrado</option><option value="dedicated">Dedicado</option>
        </select>
        <input name="start" aria-label="Hora inicial" className="w-12 border" type="number" min={0} max={23} defaultValue={w.Inicio}/> às
        <input name="end" aria-label="Hora final" className="w-12 border" type="number" min={1} max={24} defaultValue={w.Fim}/>
        <button className={btn}>Aplicar</button>
      </form>
      <button className={btn} onClick={() => send(w.Estado === "paused" ? "resume" : "pause", { name: w.Nome })}>{w.Estado === "paused" ? "Retomar" : "Pausar"}</button>
      <button className={btn} onClick={() => send(w.Atualizar ? "stopUpdate" : "update", { name: w.Nome })}>{w.Atualizar ? "Suspender atualizações" : "Ativar atualizações"}</button>
      <button className={btn} onClick={() => send("revoke", { name: w.Nome })}>Revogar</button>
    </fieldset>)}
    <h3 className="font-semibold">Fila e histórico de lotes</h3>
    <input className="rounded border p-2" placeholder="Filtrar por OS" aria-label="Filtrar por OS" value={filter} onChange={e => setFilter(e.target.value)}/>
    <div className="max-h-96 overflow-auto">
      <table className="w-full text-left text-sm"><thead><tr>
        {["OS","Páginas","Máquina","Estado","Tentativas","Ações"].map(h => <th key={h}>{h}</th>)}
      </tr></thead><tbody>
        {data.jobs.filter(j => String(j.Os).includes(filter)).map(j => <tr key={j.Id} className="border-t">
          <td>{j.Os}/{j.Ano}</td><td>{j.Inicio ? j.Inicio+"–"+j.Fim : "Índice"}</td><td>{j.Maquina || "—"}</td>
          <td>{labels[j.Estado]} {j.Erro}</td><td>{j.Tentativas}</td>
          <td className="space-x-1 py-1">{(j.Estado === "running" || j.Estado === "pending" ?
            [["urgent","Priorizar"],["cancel","Cancelar revisão"]] : ["error","cancelled"].includes(j.Estado) ?
            [["retry","Tentar novamente"]] : [["regenerate","Regenerar revisão"]]).map(([action,label]) =>
            <button className={btn} disabled={busy} key={action} onClick={() => send(action!, { job: j.Id })}>{label}</button>)}</td>
        </tr>)}
      </tbody></table>
      {!data.jobs.length && <p className="py-3">Fila vazia.</p>}
    </div>
  </section>;
}
