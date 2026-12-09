import { cn } from "@sagra/ui";
import { ChevronDown, MessageSquareWarning } from "lucide-react";
import { useState } from "react";

import type {
  PapelariaClienteAlteracao,
  PapelariaClienteCampoAlterado,
  PapelariaClienteRedeAlterada,
  PapelariaClienteTextoAlterado,
} from "../types";

/** Texto com `**negrito**` (marcação do PDF) mostrado como negrito de verdade. */
function Valor({ texto, vazio }: { texto: string; vazio: string }) {
  if (!texto) return <em className="text-amber-700/70">{vazio}</em>;
  const partes = texto.split("**");
  return (
    <span className="whitespace-pre-wrap break-words">
      {partes.map((parte, i) =>
        i % 2 === 1 && i < partes.length - 1 ? (
          <b key={i} className="font-extrabold">
            {parte}
          </b>
        ) : (
          <span key={i}>{i % 2 === 1 ? `**${parte}` : parte}</span>
        ),
      )}
    </span>
  );
}

type Rodada = {
  versao: string;
  observacao: string;
  campos: PapelariaClienteCampoAlterado[];
  textos: PapelariaClienteTextoAlterado[];
  redes: PapelariaClienteRedeAlterada[];
};

function ListaAlteracoes({ rodada, rotulos }: { rodada: Rodada; rotulos: Record<string, string> }) {
  const { campos, textos, redes } = rodada;
  const observacao = rodada.observacao.trim();
  const total = campos.length + textos.length + redes.length;
  return (
    <div className="space-y-1.5">
      {total ? (
        <ul className="space-y-1">
          {campos.map((c) => (
            <li key={`c-${c.key}`} data-testid="papelaria-alteracao-campo">
              <span className="font-semibold">{rotulos[c.key] ?? c.key}:</span>{" "}
              <Valor texto={c.antes} vazio="vazio" /> <span aria-hidden>→</span>{" "}
              <strong>
                <Valor texto={c.depois} vazio="vazio" />
              </strong>
            </li>
          ))}
          {textos.map((t) => (
            <li key={`t-${t.chave}`} data-testid="papelaria-alteracao-texto">
              <span className="font-semibold">Texto da prévia:</span>{" "}
              <Valor texto={t.antes} vazio={t.marcador} /> <span aria-hidden>→</span>{" "}
              <strong>
                <Valor texto={t.depois} vazio="removido" />
              </strong>
            </li>
          ))}
          {redes.map((r) => (
            <li key={`r-${r.chave}`} data-testid="papelaria-alteracao-rede">
              <span className="font-semibold">{r.rede}:</span>{" "}
              {!r.antes ? (
                <>
                  incluída <strong>{r.depois}</strong>
                </>
              ) : !r.depois ? (
                <>
                  retirada (<span className="line-through">{r.antes}</span>)
                </>
              ) : (
                <>
                  {r.antes} <span aria-hidden>→</span> <strong>{r.depois}</strong>
                </>
              )}
            </li>
          ))}
        </ul>
      ) : null}
      {observacao ? (
        <p className="rounded border border-amber-200 bg-white/70 px-2 py-1.5 whitespace-pre-wrap">
          <span className="font-semibold">Observação do cliente: </span>
          {observacao}
        </p>
      ) : null}
      {!total && !observacao ? <p>O cliente pediu alteração sem detalhar campos.</p> : null}
    </div>
  );
}

function rodadasDa(alteracao: PapelariaClienteAlteracao): Rodada[] {
  if (alteracao.rodadas?.length) {
    return alteracao.rodadas.map((r) => ({
      versao: r.versao,
      observacao: r.observacao ?? "",
      campos: r.campos_alterados ?? [],
      textos: r.textos_alterados ?? [],
      redes: r.redes_alteradas ?? [],
    }));
  }
  return [
    {
      versao: alteracao.versao,
      observacao: alteracao.observacao ?? "",
      campos: alteracao.campos_alterados ?? [],
      textos: alteracao.textos_alterados ?? [],
      redes: alteracao.redes_alteradas ?? [],
    },
  ];
}

/**
 * Pedidos de alteração do cliente desde a última aprovação, por prova (a mais
 * recente aberta). As alterações continuam aplicadas até a prova ser aprovada.
 */
export function PapelariaAlteracoesCliente({
  alteracao,
  pendente = true,
  rotulos = {},
  className,
}: {
  alteracao: PapelariaClienteAlteracao;
  /** Nova prova ainda não gerada para o último pedido. */
  pendente?: boolean;
  /** Rótulo de cada campo do formulário (chave → rótulo). */
  rotulos?: Record<string, string>;
  className?: string;
}) {
  const [aberto, setAberto] = useState(true);
  const rodadas = rodadasDa(alteracao);
  const recentes = [...rodadas].reverse();
  const total =
    (alteracao.campos_alterados?.length ?? 0) +
    (alteracao.textos_alterados?.length ?? 0) +
    (alteracao.redes_alteradas?.length ?? 0);

  return (
    <section
      className={cn("shrink-0 border-amber-200 bg-amber-50 text-xs text-amber-950", className)}
      data-testid="papelaria-alteracoes-cliente"
    >
      <button
        type="button"
        className="flex w-full items-center gap-2 px-2.5 py-1.5 text-left"
        onClick={() => setAberto((v) => !v)}
        aria-expanded={aberto}
      >
        <MessageSquareWarning className="size-3.5 shrink-0 text-amber-700" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">
            Alterações solicitadas pelo cliente
            {pendente && alteracao.versao ? ` — prova ${alteracao.versao}` : ""}
          </span>
          <span className="block text-[10px] font-normal text-amber-800">
            {pendente ? "Pedido em aberto. " : ""}
            {total ? `${total} ${total === 1 ? "alteração mantida" : "alterações mantidas"} até a aprovação` : ""}
          </span>
        </span>
        <ChevronDown className={cn("size-3.5 shrink-0 transition-transform", aberto && "rotate-180")} aria-hidden />
      </button>
      {aberto ? (
        <div className="max-h-56 space-y-1.5 overflow-y-auto px-2.5 pb-2">
          {recentes.map((rodada, i) =>
            recentes.length === 1 ? (
              <ListaAlteracoes key={rodada.versao || i} rodada={rodada} rotulos={rotulos} />
            ) : (
              <details
                key={`${rodada.versao}-${i}`}
                open={i === 0}
                className="rounded border border-amber-200 bg-white/50 px-2 py-1"
                data-testid="papelaria-alteracao-rodada"
              >
                <summary className="cursor-pointer font-semibold text-amber-900">
                  Pedido na prova {rodada.versao || "?"}
                </summary>
                <div className="pt-1">
                  <ListaAlteracoes rodada={rodada} rotulos={rotulos} />
                </div>
              </details>
            ),
          )}
        </div>
      ) : null}
    </section>
  );
}
