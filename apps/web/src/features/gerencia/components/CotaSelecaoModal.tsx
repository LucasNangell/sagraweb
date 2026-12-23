import { Coins, X } from "lucide-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import {
  fetchGerenciaCotaSemestres,
  type GerenciaCotaClienteParams,
  type GerenciaCotaSemestre,
  type GerenciaCotaSemestres,
  salvarGerenciaCotaSelecao,
} from "@/api/os";

import { formatCotaEstimada } from "../utils";
import { FLOATING_ATTR } from "./variacoes/FloatingPanel";

const MESES = [
  "Janeiro",
  "Fevereiro",
  "Março",
  "Abril",
  "Maio",
  "Junho",
  "Julho",
  "Agosto",
  "Setembro",
  "Outubro",
  "Novembro",
  "Dezembro",
];

const PERIODO_ROTULO: Record<GerenciaCotaSemestre["periodo"], string> = {
  anterior: "Anterior",
  atual: "Atual",
  proximo: "Futuro",
};

/** Mesmo arredondamento do servidor: uma vez por semestre, para 6 meses darem o valor exato. */
function parteMeses(disponivel: number, meses: number): number {
  return Math.floor((disponivel * meses + 3) / 6);
}

/** Escolha dos semestres/meses de onde vem a cota do solicitante. */
export function CotaSelecaoModal({
  cliente,
  onCancel,
  onSaved,
}: {
  cliente: GerenciaCotaClienteParams;
  onCancel: () => void;
  onSaved: (saldo: number) => void;
}) {
  // O modal cobre a tela: o cliente não muda enquanto ele está aberto.
  const [clienteInicial] = useState(cliente);
  const [cotas, setCotas] = useState<GerenciaCotaSemestres | null>(null);
  const [selecionados, setSelecionados] = useState<ReadonlySet<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [erro, setErro] = useState("");

  useEffect(() => {
    let cancelled = false;
    fetchGerenciaCotaSemestres(clienteInicial)
      .then((res) => {
        if (cancelled) return;
        setCotas(res.cotas);
        setSelecionados(new Set(res.cotas?.selecionados));
      })
      .catch((e: unknown) => {
        if (!cancelled) setErro(e instanceof Error ? e.message : "Falha ao consultar as cotas.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [clienteInicial]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (!saving) onCancel();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onCancel, saving]);

  const marcar = (meses: string[], marcado: boolean) =>
    setSelecionados((prev) => {
      const next = new Set(prev);
      for (const mes of meses) {
        if (marcado) next.add(mes);
        else next.delete(mes);
      }
      return next;
    });

  const contar = (s: GerenciaCotaSemestre) => s.meses.filter((m) => selecionados.has(m)).length;
  const total = cotas
    ? Math.max(
        0,
        cotas.semestres.reduce((soma, s) => soma + parteMeses(s.disponivel, contar(s)), 0) -
          cotas.excedente,
      )
    : 0;

  const confirmar = async () => {
    setSaving(true);
    setErro("");
    try {
      const res = await salvarGerenciaCotaSelecao(clienteInicial, [...selecionados].sort());
      onSaved(res.cotas.saldo_atual);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Falha ao salvar a seleção de cota.");
      setSaving(false);
    }
  };

  return createPortal(
    <div
      {...{ [FLOATING_ATTR]: "" }}
      className="fixed inset-0 z-[10040] flex items-center justify-center bg-black/50 p-4"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !saving) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="cota-selecao-title"
        className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl"
      >
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div className="flex items-center gap-2">
            <span className="flex size-8 items-center justify-center rounded-lg bg-slate-100 text-secondary-blue">
              <Coins className="size-4" aria-hidden />
            </span>
            <div>
              <h2 id="cota-selecao-title" className="text-sm font-bold text-slate-800">
                De onde vem a cota{cotas ? ` (${cotas.tipo.toUpperCase()})` : ""}
              </h2>
              <p className="text-[0.65rem] text-slate-500">
                {clienteInicial.nome_usuario} — vale para todas as OPs do solicitante no semestre atual
              </p>
            </div>
          </div>
          <button
            type="button"
            autoFocus
            disabled={saving}
            onClick={onCancel}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
            aria-label="Fechar"
          >
            <X className="size-4" />
          </button>
        </header>

        <div className="min-h-0 flex-1 overflow-y-auto p-4 text-xs text-slate-700">
          {loading ? <p>Consultando as cotas…</p> : null}
          {erro ? (
            <p role="alert" className="mb-2 text-red-700">
              {erro}
            </p>
          ) : null}
          {!loading && !erro && !cotas ? <p>Só deputados têm cota para selecionar.</p> : null}
          {cotas ? (
            <div className="grid gap-3 sm:grid-cols-3">
              {cotas.semestres.map((s) => {
                const marcados = contar(s);
                return (
                  <fieldset
                    key={s.semestre}
                    disabled={saving}
                    className="min-w-0 rounded-lg border border-slate-200"
                  >
                    <label className="flex cursor-pointer items-center gap-2 rounded-t-lg bg-slate-50 px-3 py-2">
                      <input
                        type="checkbox"
                        ref={(el) => {
                          if (el) el.indeterminate = marcados > 0 && marcados < s.meses.length;
                        }}
                        checked={marcados === s.meses.length}
                        onChange={(e) => marcar(s.meses, e.target.checked)}
                        aria-label={`Semestre ${s.semestre}`}
                      />
                      <span className="flex-1 font-bold text-slate-800">
                        {s.semestre}{" "}
                        <span className="font-normal text-slate-500">
                          {PERIODO_ROTULO[s.periodo]}
                        </span>
                      </span>
                      <strong className="tabular-nums">{formatCotaEstimada(s.disponivel)}</strong>
                    </label>
                    <p className="px-3 pt-1.5 text-[0.65rem] text-slate-500">
                      Limite {formatCotaEstimada(s.limite)} · Consumo{" "}
                      {formatCotaEstimada(s.consumo)}
                    </p>
                    <ul className="p-1.5">
                      {s.meses.map((mes) => {
                        const nome = MESES[Number(mes.slice(5)) - 1];
                        return (
                          <li key={mes}>
                            <label className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 hover:bg-slate-50">
                              <input
                                type="checkbox"
                                checked={selecionados.has(mes)}
                                onChange={(e) => marcar([mes], e.target.checked)}
                                aria-label={`${nome} de ${mes.slice(0, 4)}`}
                              />
                              <span className="flex-1">{nome}</span>
                              <span className="tabular-nums">
                                {formatCotaEstimada(parteMeses(s.disponivel, 1))}
                              </span>
                            </label>
                          </li>
                        );
                      })}
                    </ul>
                  </fieldset>
                );
              })}
            </div>
          ) : null}
          {cotas?.excedente ? (
            <p className="mt-2 text-amber-700">
              Consumo acima da cota do semestre atual: −{formatCotaEstimada(cotas.excedente)},
              abatido do total.
            </p>
          ) : null}
        </div>

        <footer className="flex items-center justify-end gap-2 border-t border-slate-100 bg-slate-50/80 px-4 py-3">
          {cotas ? (
            <p className="mr-auto text-xs text-slate-600" aria-live="polite">
              Total selecionado:{" "}
              <strong
                className="text-sm tabular-nums text-primary-green"
                data-testid="cota-selecao-total"
              >
                {formatCotaEstimada(total)}
              </strong>
            </p>
          ) : null}
          <button
            type="button"
            disabled={saving}
            onClick={onCancel}
            className="sagra-btn sagra-btn--outline sagra-btn--sm"
          >
            Cancelar
          </button>
          <button
            type="button"
            disabled={!cotas || selecionados.size === 0 || saving}
            onClick={() => void confirmar()}
            className="sagra-btn sagra-btn--secondary sagra-btn--md"
          >
            {saving ? "Salvando…" : "Confirmar"}
          </button>
        </footer>
      </div>
    </div>,
    document.body,
  );
}
