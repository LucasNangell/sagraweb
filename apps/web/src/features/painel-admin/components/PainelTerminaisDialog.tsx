import { KeyRound, Loader2, RefreshCw, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import {
  aprovarPainelTerminalPedido,
  fetchPainelTerminais,
  rejeitarPainelTerminalPedido,
  revogarPainelTerminal,
  type PainelTerminaisOverview,
  type PainelTerminalPedido,
} from "@/api/painelTerminal";

const POLL_MS = 10_000;

const EVENTO_LABELS: Record<string, string> = {
  pedido_aberto: "Pedido aberto",
  pedido_aprovado: "Pedido aprovado",
  pedido_rejeitado: "Pedido rejeitado",
  chave_emitida: "Chave emitida",
  ip_migrado: "IP atualizado",
  conflito_ip: "Conflito de IP",
  ip_externo: "IP fora da rede interna",
  ip_fora_do_padrao: "IP fora da faixa cadastrada",
  migracao_bloqueada: "Trocas de IP bloqueadas",
  clone_detectado: "Chave copiada — revogada",
  expirada: "Chave expirada",
  cadastro_ip_removido: "Cadastro de IP removido",
  revogada_admin: "Revogada pelo admin",
};

const ORIGEM_LABELS: Record<string, string> = {
  auto_ip: "Automática (IP cadastrado)",
  aprovacao: "Aprovação do admin",
};

function errorMessage(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback;
}

function shortAgent(ua: string): string {
  const match = /(Edg|Chrome|Firefox|Safari)\/[\d.]+/.exec(ua);
  return match ? match[0] : ua.slice(0, 40);
}

export function usePainelTerminaisPendingCount(): {
  count: number;
  refresh: () => void;
} {
  const [count, setCount] = useState(0);
  const refresh = useCallback(() => {
    void fetchPainelTerminais()
      .then((data) => setCount(data.pedidos.length))
      .catch(() => {
        /* badge é só um aviso */
      });
  }, []);
  useEffect(() => {
    refresh();
    const timer = window.setInterval(refresh, 30_000);
    return () => window.clearInterval(timer);
  }, [refresh]);
  return { count, refresh };
}

function PedidoRow({
  pedido,
  onDone,
}: {
  pedido: PainelTerminalPedido;
  onDone: () => void;
}) {
  const [codigo, setCodigo] = useState("");
  const [descricao, setDescricao] = useState("");
  const [liberarTablet, setLiberarTablet] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const aprovar = async () => {
    setBusy(true);
    setError(null);
    try {
      await aprovarPainelTerminalPedido(pedido.id, {
        codigo,
        descricao,
        liberarTablet,
      });
      onDone();
    } catch (err) {
      setError(errorMessage(err, "Falha ao aprovar."));
    } finally {
      setBusy(false);
    }
  };

  const rejeitar = async () => {
    setBusy(true);
    setError(null);
    try {
      await rejeitarPainelTerminalPedido(pedido.id);
      onDone();
    } catch (err) {
      setError(errorMessage(err, "Falha ao rejeitar."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="space-y-2 px-3 py-3">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm">
        <span className="font-semibold text-slate-800">{pedido.ip}</span>
        <span
          className={
            pedido.ipCadastrado
              ? "rounded bg-emerald-50 px-1.5 text-xs text-emerald-700"
              : "rounded bg-amber-50 px-1.5 text-xs text-amber-700"
          }
        >
          {pedido.ipCadastrado ? "IP já cadastrado" : "IP sem cadastro"}
        </span>
        <span className="text-xs text-slate-500">
          {shortAgent(pedido.userAgent)} · {pedido.criadoEm ?? ""}
        </span>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col text-xs text-slate-600">
          Código exibido no terminal
          <input
            className="mt-0.5 w-32 rounded border border-slate-300 px-2 py-1 font-mono text-sm uppercase"
            value={codigo}
            onChange={(e) => setCodigo(e.target.value)}
            placeholder="ABC-123"
            disabled={busy}
          />
        </label>
        {!pedido.ipCadastrado ? (
          <>
            <label className="flex flex-col text-xs text-slate-600">
              Nome do terminal
              <input
                className="mt-0.5 w-48 rounded border border-slate-300 px-2 py-1 text-sm"
                value={descricao}
                onChange={(e) => setDescricao(e.target.value)}
                placeholder="TV Acabamento"
                disabled={busy}
              />
            </label>
            <label className="flex items-center gap-1.5 pb-1 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={liberarTablet}
                onChange={(e) => setLiberarTablet(e.target.checked)}
                disabled={busy}
              />
              Conceder também a permissão de painel tablet
            </label>
          </>
        ) : null}
        <button
          type="button"
          className="inline-flex items-center gap-1 rounded bg-secondary-blue px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
          disabled={busy || codigo.trim().length < 6}
          onClick={() => void aprovar()}
        >
          {busy ? <Loader2 className="size-3.5 animate-spin" /> : <ShieldCheck className="size-3.5" />}
          Aprovar
        </button>
        <button
          type="button"
          className="rounded px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 disabled:opacity-50"
          disabled={busy}
          onClick={() => void rejeitar()}
        >
          Rejeitar
        </button>
      </div>
      {!pedido.ipCadastrado ? (
        <p className="text-xs text-slate-500">
          Aprovar cria o cadastro deste IP só com o painel setor liberado.
        </p>
      ) : null}
      {error ? <p className="text-xs text-red-600">{error}</p> : null}
    </li>
  );
}

export function PainelTerminaisDialog({ onClose }: { onClose: () => void }) {
  const [data, setData] = useState<PainelTerminaisOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [revoking, setRevoking] = useState<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      setData(await fetchPainelTerminais());
      setError(null);
    } catch (err) {
      setError(errorMessage(err, "Falha ao carregar os terminais."));
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const revogar = async (id: number) => {
    if (!window.confirm("Revogar a chave deste terminal?")) return;
    setRevoking(id);
    try {
      await revogarPainelTerminal(id);
      await refresh();
    } catch (err) {
      setError(errorMessage(err, "Falha ao revogar."));
    } finally {
      setRevoking(null);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="painel-terminais-title"
    >
      <div className="flex max-h-[90vh] w-full max-w-4xl flex-col overflow-hidden rounded-lg bg-white shadow-xl">
        <header className="flex shrink-0 items-center justify-between border-b border-slate-200 px-4 py-3">
          <h2
            id="painel-terminais-title"
            className="flex items-center gap-2 text-base font-semibold text-slate-800"
          >
            <KeyRound className="size-4 text-secondary-blue" />
            Terminais de painel sem login
          </h2>
          <div className="flex items-center gap-1">
            <button
              type="button"
              className="inline-flex items-center gap-1 rounded px-2 py-1 text-xs text-slate-600 hover:bg-slate-100"
              onClick={() => void refresh()}
            >
              <RefreshCw className="size-3.5" />
              Atualizar
            </button>
            <button
              type="button"
              className="rounded p-1.5 text-slate-500 hover:bg-slate-100"
              onClick={onClose}
              aria-label="Fechar"
            >
              <X className="size-4" />
            </button>
          </div>
        </header>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4">
          {error ? (
            <p className="rounded border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </p>
          ) : null}
          {data ? (
            <p className="text-xs text-slate-600">
              Emissão automática para IP cadastrado:{" "}
              <strong>{data.autoEmissao ? "ligada" : "desligada"}</strong>
              {data.autoEmissao
                ? ""
                : " — todos os terminais passam pela aprovação abaixo."}
            </p>
          ) : null}

          <section>
            <h3 className="mb-1 text-sm font-semibold text-slate-800">
              Pedidos pendentes ({data?.pedidos.length ?? 0})
            </h3>
            {data && data.pedidos.length === 0 ? (
              <p className="text-sm text-slate-500">Nenhum pedido pendente.</p>
            ) : (
              <ul className="divide-y divide-slate-100 rounded border border-slate-200">
                {data?.pedidos.map((pedido) => (
                  <PedidoRow
                    key={pedido.id}
                    pedido={pedido}
                    onDone={() => void refresh()}
                  />
                ))}
              </ul>
            )}
          </section>

          <section>
            <h3 className="mb-1 text-sm font-semibold text-slate-800">
              Terminais com chave ativa ({data?.terminais.length ?? 0})
            </h3>
            {data && data.terminais.length === 0 ? (
              <p className="text-sm text-slate-500">Nenhum terminal com chave.</p>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="text-slate-500">
                  <tr>
                    <th className="py-1 pr-2 font-medium">IP</th>
                    <th className="py-1 pr-2 font-medium">Terminal</th>
                    <th className="py-1 pr-2 font-medium">Origem</th>
                    <th className="py-1 pr-2 font-medium">Último uso</th>
                    <th className="py-1" />
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 text-slate-700">
                  {data?.terminais.map((row) => (
                    <tr key={row.id}>
                      <td className="py-1.5 pr-2 font-mono">
                        {row.ip}
                        {row.ipAtual && row.ipAtual !== row.ip ? (
                          <span className="ml-1 text-amber-700">
                            (visto em {row.ipAtual})
                          </span>
                        ) : null}
                      </td>
                      <td className="py-1.5 pr-2">
                        {row.descricao || row.clientId.slice(0, 12)}
                        <span className="ml-1 text-slate-400">
                          {shortAgent(row.userAgent)}
                        </span>
                      </td>
                      <td className="py-1.5 pr-2">
                        {ORIGEM_LABELS[row.origem] ?? row.origem}
                      </td>
                      <td className="py-1.5 pr-2">{row.ultimoUsoEm ?? ""}</td>
                      <td className="py-1.5 text-right">
                        <button
                          type="button"
                          className="rounded px-2 py-1 text-red-600 hover:bg-red-50 disabled:opacity-50"
                          disabled={revoking === row.id}
                          onClick={() => void revogar(row.id)}
                        >
                          Revogar
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section>
            <h3 className="mb-1 text-sm font-semibold text-slate-800">
              Eventos recentes
            </h3>
            <ul className="space-y-0.5 text-xs text-slate-600">
              {data?.eventos.map((ev) => (
                <li key={ev.id}>
                  <span className="text-slate-400">{ev.criadoEm ?? ""}</span>{" "}
                  <strong>{EVENTO_LABELS[ev.tipo] ?? ev.tipo}</strong>
                  {ev.ipAnterior || ev.ipNovo ? (
                    <span className="font-mono">
                      {" "}
                      {ev.ipAnterior ? `${ev.ipAnterior} → ` : ""}
                      {ev.ipNovo}
                    </span>
                  ) : null}
                  {ev.detalhe ? <span> · {ev.detalhe}</span> : null}
                  {ev.por ? <span className="text-slate-400"> · por {ev.por}</span> : null}
                </li>
              ))}
            </ul>
          </section>

          <p className="text-xs text-slate-500">
            Revogar remove a chave do navegador. Se o IP continuar cadastrado e a
            emissão automática estiver ligada, o terminal recebe outra chave; para
            bloquear de vez, desative o IP em Controle de Acesso.
          </p>
        </div>
      </div>
    </div>
  );
}
