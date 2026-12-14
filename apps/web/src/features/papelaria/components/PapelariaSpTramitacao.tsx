import { cn } from "@sagra/ui";
import { useEffect, useMemo, useRef, useState } from "react";
import { Send } from "lucide-react";

import { useOsHistory, useOsHistoryMutations } from "@/api/hooks/useOsHistory";
import { fetchOsHistory } from "@/api/os";
import { toast } from "@/components/ui/toastStore";
import { useAuthStore } from "@/features/auth/authStore";
import { OsAndamentoEditor } from "@/features/os/components/OsAndamentoEditor";
import { dedupeOsHistoryRows } from "@/features/os/osHistoryUtils";
import type { OsHistoryRow, OsSearchRow } from "@/features/os/types";
import { formatDateBr } from "@/lib/format";

type Props = {
  row: OsSearchRow | null;
  className?: string;
  imposicaoPdfUrl?: string | null;
  imposicaoOffsetPdfUrl?: string | null;
  /** Outro usuário está com a SP aberta na Papelaria: só visualização. */
  bloqueado?: boolean;
};

async function formatoPdf(url: string): Promise<string> {
  const [pdfjs, worker] = await Promise.all([
    import("pdfjs-dist"),
    import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
  ]);
  if (!pdfjs.GlobalWorkerOptions.workerSrc) pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  const task = pdfjs.getDocument({ url, withCredentials: true });
  try {
    const document = await task.promise;
    const page = await document.getPage(1);
    const viewport = page.getViewport({ scale: 1 });
    const largura = Math.round(viewport.width * 25.4 / 72);
    const altura = Math.round(viewport.height * 25.4 / 72);
    const lados = [largura, altura].sort((a, b) => a - b);
    for (const [nome, a, b] of [["A5", 148, 210], ["A4", 210, 297], ["A3", 297, 420]] as const) {
      if (Math.abs(lados[0] - a) <= 1 && Math.abs(lados[1] - b) <= 1) return nome;
    }
    return `${largura}x${altura}mm`;
  } finally {
    void task.destroy();
  }
}

export function PapelariaSpTramitacao({ row, className, imposicaoPdfUrl, imposicaoOffsetPdfUrl, bloqueado = false }: Props) {
  const historyQuery = useOsHistory(row?.ano ?? null, row?.nr_os ?? null);
  const { addMutation } = useOsHistoryMutations(row?.ano ?? null, row?.nr_os ?? null);
  const ponto = useAuthStore((state) => state.user?.ponto);
  const [sending, setSending] = useState(false);
  const sendingRef = useRef(false);
  const rows = useMemo(
    () => historyQuery.data ?? [],
    [historyQuery.data],
  );
  const [selectedHistory, setSelectedHistory] = useState<OsHistoryRow | null>(null);
  const [editing, setEditing] = useState(false);
  const lastAutoKeyRef = useRef<string | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  // Como o histórico da home: ao carregar/ganhar andamento, rola até o último.
  useEffect(() => {
    const list = listRef.current;
    if (!row || !list || historyQuery.isPending || historyQuery.isFetching || rows.length === 0) {
      return;
    }
    const frame = requestAnimationFrame(() => {
      list.scrollTop = list.scrollHeight;
    });
    return () => cancelAnimationFrame(frame);
  }, [row, historyQuery.isPending, historyQuery.isFetching, rows.length]);

  useEffect(() => {
    setSelectedHistory(null);
    setEditing(false);
    lastAutoKeyRef.current = null;
  }, [row?.ano, row?.nr_os]);

  useEffect(() => {
    if (!row || editing || rows.length === 0) {
      return;
    }
    const last = rows[rows.length - 1];
    if (!last) {
      return;
    }
    const key = `${row.ano}-${row.nr_os}-${last.CodStatus}`;
    if (selectedHistory && lastAutoKeyRef.current === key) {
      return;
    }
    lastAutoKeyRef.current = key;
    setSelectedHistory(last);
  }, [editing, rows, row, selectedHistory]);

  useEffect(() => {
    if (!selectedHistory) {
      return;
    }
    const fresh = rows.find((item) => item.CodStatus === selectedHistory.CodStatus);
    if (!fresh || fresh === selectedHistory) {
      return;
    }
    const same =
      fresh.Observaçao === selectedHistory.Observaçao &&
      fresh.SituacaoLink === selectedHistory.SituacaoLink &&
      fresh.SetorLink === selectedHistory.SetorLink &&
      fresh.Data === selectedHistory.Data &&
      fresh.Ponto === selectedHistory.Ponto &&
      fresh.usuario_nome === selectedHistory.usuario_nome;
    if (same) {
      return;
    }
    setSelectedHistory(fresh);
  }, [rows, selectedHistory]);

  const loading = Boolean(row) && historyQuery.isPending && rows.length === 0;
  const situacaoAtual = rows[rows.length - 1]?.SituacaoLink?.trim().toLocaleLowerCase("pt-BR");
  const setorDestino = situacaoAtual === "em execução" ? "SIELT" : situacaoAtual === "aguard. juntada" ? "Gravação" : null;
  const pdfDestino = setorDestino === "Gravação" ? imposicaoOffsetPdfUrl : imposicaoPdfUrl;
  const enviar = async () => {
    if (!row || !setorDestino || !pdfDestino || sendingRef.current || !ponto || bloqueado) return;
    sendingRef.current = true;
    setSending(true);
    try {
      // A trava é a da página (usePapelariaSpLock); o servidor recusa (409) se outro a detém.
      const historico = dedupeOsHistoryRows(await fetchOsHistory(row.ano, row.nr_os));
      if (historico[historico.length - 1]?.SituacaoLink?.trim().toLocaleLowerCase("pt-BR") !== situacaoAtual) {
        await historyQuery.refetch();
        throw new Error("A situação da SP mudou. Atualize o andamento antes de enviar.");
      }
      const formato = await formatoPdf(pdfDestino);
      await addMutation.mutateAsync({ situacao: "Saída p/", setor: setorDestino, obs: formato, usuario: String(ponto), confirm_main_os_target: true, papelaria_juntada_gravacao: setorDestino === "Gravação" });
      toast.success(`SP enviada para ${setorDestino}.`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Falha ao enviar a SP.");
    } finally {
      sendingRef.current = false;
      setSending(false);
    }
  };
  const testId = row
    ? `papelaria-sp-tramitacao-${row.nr_os}`
    : "papelaria-sp-tramitacao-empty";

  return (
    <section
      className={cn(
        "@container flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-sagra-border bg-white shadow-sm",
        className,
      )}
      aria-label="Andamentos da SP"
      data-testid={testId}
    >
      <div className="shrink-0 border-b border-sagra-border bg-slate-50/80 px-3 py-2">
        <h3 className="text-sm font-bold text-secondary-blue">
          Andamentos
        </h3>
      </div>

      {!row ? (
        <p className="flex flex-1 items-center justify-center p-4 text-sm text-neutral-500">
          Selecione uma SP na lista para ver o histórico.
        </p>
      ) : (
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto @lg:flex-row @lg:overflow-hidden">
          <div
            ref={listRef}
            className={cn(
              "relative max-h-40 min-h-[96px] min-w-0 shrink-0 overflow-x-hidden overflow-y-auto overscroll-contain border-b border-sagra-border @lg:max-h-none @lg:h-auto @lg:w-[44%] @lg:border-r @lg:border-b-0",
              editing && "cursor-not-allowed",
            )}
          >
            {editing ? (
              <div
                className="absolute inset-0 z-10 cursor-not-allowed bg-white/40"
                aria-hidden
              />
            ) : null}
            <table
              className={cn(
                "w-full min-w-0 table-fixed border-collapse text-[13px]",
                editing && "pointer-events-none opacity-60",
              )}
            >
              <thead className="sticky top-0 bg-slate-100">
                <tr>
                  <th className="min-w-0 overflow-hidden px-2 py-1.5 text-left font-semibold">
                    Situação
                  </th>
                  <th
                    className="overflow-hidden px-1.5 py-1.5 text-left font-semibold"
                    style={{ width: "5.5rem" }}
                  >
                    Setor
                  </th>
                  <th
                    className="overflow-hidden px-1.5 py-1.5 text-left font-semibold"
                    style={{ width: "5.25rem" }}
                  >
                    Data
                  </th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr>
                    <td
                      colSpan={3}
                      className="px-2 py-4 text-center text-neutral-500"
                    >
                      Carregando andamentos…
                    </td>
                  </tr>
                ) : rows.length === 0 ? (
                  <tr>
                    <td
                      colSpan={3}
                      className="px-2 py-4 text-center text-neutral-500"
                    >
                      Nenhum andamento.
                    </td>
                  </tr>
                ) : (
                  rows.map((item) => {
                    const active =
                      selectedHistory?.CodStatus === item.CodStatus;
                    return (
                      <tr
                        key={item.CodStatus}
                        data-testid={`papelaria-sp-andamento-${row.nr_os}-${item.CodStatus}`}
                        onClick={() => {
                          if (!editing) {
                            setSelectedHistory(item);
                          }
                        }}
                        tabIndex={editing ? -1 : 0}
                        aria-selected={active}
                        onKeyDown={(e) => {
                          if (editing) return;
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelectedHistory(item);
                          } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                            const alvo = (e.key === "ArrowDown"
                              ? e.currentTarget.nextElementSibling
                              : e.currentTarget.previousElementSibling) as HTMLElement | null;
                            if (alvo) {
                              e.preventDefault();
                              alvo.focus();
                            }
                          }
                        }}
                        className={cn(
                          "cursor-pointer border-b border-sagra-border/50 outline-none hover:bg-slate-50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-secondary-blue",
                          active && "bg-[var(--highlight-yellow)]",
                        )}
                      >
                        <td className="min-w-0 overflow-hidden px-2 py-1">
                          <span
                            className="block truncate"
                            title={item.SituacaoLink ?? undefined}
                          >
                            {item.SituacaoLink ?? "—"}
                          </span>
                        </td>
                        <td
                          className="overflow-hidden px-1.5 py-1"
                          style={{ width: "5.5rem" }}
                        >
                          <span
                            className="block truncate"
                            title={item.SetorLink ?? undefined}
                          >
                            {item.SetorLink ?? "—"}
                          </span>
                        </td>
                        <td
                          className="overflow-hidden whitespace-nowrap px-1.5 py-1 tabular-nums text-neutral-600"
                          style={{ width: "5.25rem" }}
                          data-testid={`papelaria-sp-andamento-data-${item.CodStatus}`}
                        >
                          {formatDateBr(item.Data) || "—"}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          {/* SP em uso por outro: o formulário de andamento fica só para leitura. */}
          <fieldset disabled={bloqueado} className="contents" data-testid="papelaria-andamento-fieldset">
          <OsAndamentoEditor
            selected={row}
            historyRow={selectedHistory}
            onHistoryRowChange={setSelectedHistory}
            onEditingChange={setEditing}
            extraActions={setorDestino && pdfDestino ? (
              <button type="button" onClick={() => void enviar()} disabled={sending || bloqueado || !ponto} className="sagra-btn sagra-btn--update sagra-btn--sm">
                <Send className="size-3.5" aria-hidden />
                {sending ? "Enviando…" : `Enviar p/ ${setorDestino}`}
              </button>
            ) : null}
            compact
            ocultarDataPonto
            presentation="panel"
          />
          </fieldset>
        </div>
      )}
    </section>
  );
}
