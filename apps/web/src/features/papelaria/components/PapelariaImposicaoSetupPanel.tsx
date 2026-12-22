import { cn } from "@sagra/ui";
import { AlertTriangle, Loader2, Printer, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import { fetchPreviaJuntada } from "@/api/imposicaoPerfil";
import type {
  ImposicaoVariante,
  ImposicaoVariantesResponse,
  JuntadaCandidata,
  PreviaJuntada,
  SlotOsRef,
} from "@/features/papelaria/imposicao/perfil/types";

const VARIANTES: Array<{ id: ImposicaoVariante; label: string }> = [
  { id: "offset", label: "Offset" },
  { id: "digital", label: "Digital" },
];

function osKey(ano: number, nro: number): string {
  return `${ano}-${nro}`;
}

function padNro(nro: number): string {
  return String(nro).padStart(5, "0");
}

/** Espalha âncora + sugestão conforme slots_sugeridos na ordem da folha. */
export function expandirSlotsSugestao(args: {
  ancora: { ano: number; nro: number };
  sugestao: Array<{ ano: number; nro: number }>;
  slotsSugeridos: number[];
  capacidade: number;
}): SlotOsRef[] {
  const membros = [args.ancora, ...args.sugestao];
  const out: SlotOsRef[] = [];
  let slot = 0;
  for (let i = 0; i < membros.length; i++) {
    const copies = Math.max(0, intOr(args.slotsSugeridos[i], i === 0 ? args.capacidade : 0));
    for (let c = 0; c < copies && slot < args.capacidade; c++) {
      out.push({ slot, ano: membros[i].ano, nro: membros[i].nro });
      slot += 1;
    }
  }
  while (slot < args.capacidade) {
    out.push({ slot, ano: args.ancora.ano, nro: args.ancora.nro });
    slot += 1;
  }
  return out;
}

function rotuloVariante(v: ImposicaoVariante): string {
  return VARIANTES.find((x) => x.id === v)?.label ?? v;
}

/** Máquina da OS manda (se a variante estiver configurada); senão Offset, senão a primeira. */
export function varianteInicial(opcoes: ImposicaoVariantesResponse): ImposicaoVariante | null {
  const avail = opcoes.variantes_disponiveis ?? [];
  const daMaquina = opcoes.variante_maquina;
  if (daMaquina && avail.includes(daMaquina)) return daMaquina;
  return avail.includes("offset") ? "offset" : (avail[0] ?? null);
}

function intOr(v: unknown, fallback: number): number {
  const n = Number(v);
  return Number.isFinite(n) ? Math.trunc(n) : fallback;
}

type Props = {
  ano: number;
  nro: number;
  modeloId: number | null;
  opcoes: ImposicaoVariantesResponse | null;
  loading?: boolean;
  submitting?: boolean;
  error?: string | null;
  onGenerate: (payload: {
    variante: ImposicaoVariante;
    juntada_os: Array<{ ano: number; nro: number }>;
    slot_os: SlotOsRef[];
  }) => void;
};

export function PapelariaImposicaoSetupPanel({
  ano,
  nro,
  modeloId,
  opcoes,
  loading,
  submitting,
  error,
  onGenerate,
}: Props) {
  const disponiveis = opcoes?.variantes_disponiveis ?? [];
  const [variante, setVariante] = useState<ImposicaoVariante | null>(null);
  const [slotMap, setSlotMap] = useState<Record<number, { ano: number; nro: number } | null>>({});
  const [cellFocus, setCellFocus] = useState<number | null>(null);
  const [previa, setPrevia] = useState<PreviaJuntada | null>(null);
  const [previaLoading, setPreviaLoading] = useState(false);

  const maquina = opcoes?.maquina?.trim() || null;
  const varianteMaquina = opcoes?.variante_maquina ?? null;

  useEffect(() => {
    if (!opcoes) return;
    setVariante(varianteInicial(opcoes));
    // Só quando a máquina ou as variantes mudam: outra atualização da OS não desfaz a escolha.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [Boolean(opcoes), opcoes?.maquina, varianteMaquina, disponiveis.join()]);

  const avisoMaquina =
    variante && maquina && varianteMaquina && variante !== varianteMaquina
      ? `Atenção: esta SP está definida para a máquina ${maquina}, que é ${rotuloVariante(varianteMaquina)}. ` +
        (disponiveis.includes(varianteMaquina)
          ? `Você selecionou a imposição ${rotuloVariante(variante)}.`
          : `Não há imposição ${rotuloVariante(varianteMaquina)} configurada para este produto; ` +
            `usando ${rotuloVariante(variante)}.`)
      : null;

  /** Digital não admite juntada: grade só de prévia. */
  const soPrevia = variante === "digital";
  const juntada = variante && !soPrevia ? opcoes?.juntada?.[variante] : undefined;
  const layout =
    juntada?.layout ?? (variante ? opcoes?.variantes?.[variante]?.layout : undefined);
  const capacidade = layout?.capacidade ?? juntada?.max_slots ?? 1;
  const cols = Math.max(1, layout?.colunas ?? 1);
  const rows = Math.max(1, layout?.linhas ?? Math.ceil(capacidade / cols));

  const ancora = useMemo(
    () => ({
      ano: juntada?.ancora?.ano ?? ano,
      nro: juntada?.ancora?.nro ?? nro,
      tiragem: juntada?.ancora?.tiragem,
      label: juntada?.ancora?.label ?? padNro(nro),
      produto: juntada?.ancora?.produto ?? opcoes?.produto ?? "",
    }),
    [juntada, ano, nro, opcoes?.produto],
  );

  const candidatas: JuntadaCandidata[] = soPrevia ? [] : (juntada?.candidatas ?? []);

  const opcoesOs = useMemo(() => {
    const list: Array<{ ano: number; nro: number; label: string; tiragem?: number }> = [
      {
        ano: ancora.ano,
        nro: ancora.nro,
        label: `Âncora ${padNro(ancora.nro)}${ancora.tiragem != null ? ` · ${ancora.tiragem}` : ""}`,
        tiragem: ancora.tiragem,
      },
    ];
    for (const c of candidatas) {
      list.push({
        ano: c.ano,
        nro: c.nro,
        label: `${padNro(c.nro)} — ${c.label || c.produto} · ${c.tiragem}`,
        tiragem: c.tiragem,
      });
    }
    return list;
  }, [ancora, candidatas]);

  /** Montagem feita à mão para esta variante/grade: atualização da OS não a desfaz. */
  const montagemManualRef = useRef<string | null>(null);
  const gradeAtual = `${modeloId}:${variante}:${capacidade}`;

  const aplicarSugestao = () => {
    montagemManualRef.current = null;
    if (soPrevia) {
      const next: Record<number, { ano: number; nro: number } | null> = {};
      for (let i = 0; i < capacidade; i++) {
        next[i] = { ano: ancora.ano, nro: ancora.nro };
      }
      setSlotMap(next);
      setCellFocus(null);
      return;
    }
    const slotsSugeridos =
      juntada?.slots_sugeridos && juntada.slots_sugeridos.length
        ? juntada.slots_sugeridos
        : [capacidade];
    const expanded = expandirSlotsSugestao({
      ancora: { ano: ancora.ano, nro: ancora.nro },
      sugestao: juntada?.sugestao ?? [],
      slotsSugeridos,
      capacidade,
    });
    const next: Record<number, { ano: number; nro: number } | null> = {};
    for (let i = 0; i < capacidade; i++) next[i] = null;
    for (const s of expanded) next[s.slot] = { ano: s.ano, nro: s.nro };
    setSlotMap(next);
    setCellFocus(null);
  };

  useEffect(() => {
    if (!variante || !layout || montagemManualRef.current === gradeAtual) return;
    aplicarSugestao();
    // Só ao trocar variante / opções.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [variante, opcoes, capacidade, soPrevia]);

  const slotOsPayload: SlotOsRef[] = useMemo(() => {
    const out: SlotOsRef[] = [];
    for (let i = 0; i < capacidade; i++) {
      const v = slotMap[i];
      if (v) out.push({ slot: i, ano: v.ano, nro: v.nro });
    }
    return out;
  }, [slotMap, capacidade]);

  const membrosUnicos = useMemo(() => {
    if (soPrevia) return [];
    const seen = new Set<string>();
    const out: Array<{ ano: number; nro: number }> = [];
    for (const s of slotOsPayload) {
      const k = osKey(s.ano, s.nro);
      if (k === osKey(ancora.ano, ancora.nro) || seen.has(k)) continue;
      seen.add(k);
      out.push({ ano: s.ano, nro: s.nro });
    }
    return out;
  }, [soPrevia, slotOsPayload, ancora.ano, ancora.nro]);

  useEffect(() => {
    if (soPrevia) {
      setPrevia(null);
      setPreviaLoading(false);
      return;
    }
    if (!variante || modeloId == null || slotOsPayload.length === 0) {
      setPrevia(null);
      return;
    }
    let cancel = false;
    setPreviaLoading(true);
    fetchPreviaJuntada(ano, nro, {
      modelo_id: modeloId,
      variante,
      juntada_os: membrosUnicos,
      slot_os: slotOsPayload,
    })
      .then((res) => {
        if (!cancel) setPrevia(res);
      })
      .catch((e: unknown) => {
        if (!cancel) {
          setPrevia({
            ok: false,
            mensagem: e instanceof Error ? e.message : "Falha ao calcular.",
          });
        }
      })
      .finally(() => {
        if (!cancel) setPreviaLoading(false);
      });
    return () => {
      cancel = true;
    };
  }, [soPrevia, ano, nro, modeloId, variante, slotOsPayload, membrosUnicos]);

  const gradeCompleta = soPrevia || slotOsPayload.length === capacidade;
  const podeGerar =
    Boolean(variante) &&
    gradeCompleta &&
    !submitting &&
    !previaLoading &&
    (soPrevia || previa == null || previa.ok);

  const confirmar = () => {
    if (!variante) return;
    if (soPrevia) {
      onGenerate({ variante, juntada_os: [], slot_os: [] });
      return;
    }
    onGenerate({
      variante,
      juntada_os: membrosUnicos,
      slot_os: slotOsPayload,
    });
  };

  if (loading) {
    return (
      <div className="flex flex-1 items-center justify-center gap-2 p-8 text-sm text-slate-600">
        <Loader2 className="size-4 animate-spin" /> Carregando imposição…
      </div>
    );
  }

  if (!opcoes || !disponiveis.length) {
    return (
      <div className="flex flex-1 items-center justify-center p-8 text-center text-sm text-neutral-400">
        Nenhuma imposição Digital/Offset configurada para este produto/modelo.
      </div>
    );
  }

  return (
    <div
      className="relative flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3 pb-16"
      data-testid="papelaria-imposicao-setup"
      data-modo={soPrevia ? "digital-previa" : "offset-juntada"}
    >
      <div className="flex flex-wrap gap-2">
        {VARIANTES.map((v) => {
          const info = opcoes.variantes[v.id];
          const disabled = !info?.disponivel || Boolean(submitting);
          const active = variante === v.id;
          return (
            <button
              key={v.id}
              type="button"
              disabled={disabled}
              onClick={() => setVariante(v.id)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition",
                active
                  ? "border-secondary-blue bg-secondary-blue/10 text-secondary-blue"
                  : "border-slate-200 text-slate-700 hover:border-slate-300",
                disabled && "cursor-not-allowed opacity-50",
              )}
              data-testid={`imposicao-setup-variante-${v.id}`}
            >
              <Printer className="size-3.5" />
              {v.label}
            </button>
          );
        })}
        {maquina ? (
          <span
            className="self-center text-xs text-slate-500"
            data-testid="imposicao-setup-maquina"
          >
            Máquina da SP: <strong className="text-slate-700">{maquina}</strong>
            {varianteMaquina ? ` (${rotuloVariante(varianteMaquina)})` : ""}
          </span>
        ) : null}
      </div>

      {avisoMaquina ? (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-800"
          data-testid="imposicao-setup-aviso-maquina"
        >
          <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
          <span>{avisoMaquina}</span>
        </div>
      ) : null}

      {variante && opcoes.variantes[variante]?.resumo ? (
        <p className="text-xs text-slate-500">{opcoes.variantes[variante]?.resumo}</p>
      ) : null}

      {soPrevia ? (
        <p className="text-xs text-slate-500">
          Prévia da grade Digital · {capacidade} slot{capacidade === 1 ? "" : "s"} · sem juntada
        </p>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-slate-500">
            Grade {cols}×{rows} · {capacidade} slot{capacidade === 1 ? "" : "s"}
            {juntada?.situacao ? ` · ${juntada.situacao}` : ""}
          </p>
          <button
            type="button"
            className="sagra-btn sagra-btn--outline sagra-btn--sm"
            onClick={aplicarSugestao}
            disabled={submitting}
            data-testid="imposicao-setup-auto-preencher"
          >
            <Sparkles className="size-3.5" />
            Preencher automaticamente
          </button>
        </div>
      )}

      <div
        className="mx-auto grid w-full max-w-md gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3"
        style={{ gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))` }}
        data-testid="imposicao-setup-grade"
      >
        {Array.from({ length: capacidade }, (_, index) => {
          const assigned = slotMap[index] ?? (soPrevia ? { ano: ancora.ano, nro: ancora.nro } : null);
          const focused = !soPrevia && cellFocus === index;
          const cellClass = cn(
            "flex min-h-[4.5rem] flex-col items-center justify-center rounded-md border-2 bg-white px-2 py-3 text-center",
            assigned
              ? "border-secondary-blue/40 text-slate-800"
              : "border-dashed border-slate-300 text-slate-400",
            focused && "ring-2 ring-secondary-blue ring-offset-1",
            soPrevia ? "cursor-default" : "transition",
          );
          if (soPrevia) {
            return (
              <div
                key={index}
                className={cellClass}
                data-testid={`imposicao-setup-slot-${index}`}
              >
                <span className="text-xs uppercase tracking-wide text-slate-400">
                  Slot {index + 1}
                </span>
                <span className="text-sm font-bold">{padNro(ancora.nro)}</span>
              </div>
            );
          }
          return (
            <button
              key={index}
              type="button"
              disabled={submitting}
              onClick={() => setCellFocus(focused ? null : index)}
              className={cellClass}
              data-testid={`imposicao-setup-slot-${index}`}
            >
              <span className="text-xs uppercase tracking-wide text-slate-400">
                Slot {index + 1}
              </span>
              <span className="text-sm font-bold">
                {assigned ? padNro(assigned.nro) : "—"}
              </span>
            </button>
          );
        })}
      </div>

      {!soPrevia && cellFocus != null ? (
        <div
          className="rounded-lg border border-slate-200 bg-white p-2"
          data-testid="imposicao-setup-seletor"
        >
          <p className="mb-1 px-1 text-xs font-semibold text-slate-600">
            SP no slot {cellFocus + 1}
          </p>
          <ul className="max-h-40 space-y-0.5 overflow-y-auto">
            <li>
              <button
                type="button"
                className="w-full rounded px-2 py-1.5 text-left text-xs text-slate-500 hover:bg-slate-50"
                onClick={() => {
                  montagemManualRef.current = gradeAtual;
                  setSlotMap((prev) => ({ ...prev, [cellFocus]: null }));
                  setCellFocus(null);
                }}
              >
                Limpar slot
              </button>
            </li>
            {opcoesOs.map((o) => (
              <li key={osKey(o.ano, o.nro)}>
                <button
                  type="button"
                  className={cn(
                    "w-full rounded px-2 py-1.5 text-left text-xs hover:bg-slate-50",
                    slotMap[cellFocus]?.ano === o.ano &&
                      slotMap[cellFocus]?.nro === o.nro &&
                      "bg-secondary-blue/10 font-semibold text-secondary-blue",
                  )}
                  onClick={() => {
                    montagemManualRef.current = gradeAtual;
                    setSlotMap((prev) => ({
                      ...prev,
                      [cellFocus]: { ano: o.ano, nro: o.nro },
                    }));
                    setCellFocus(null);
                  }}
                >
                  {o.label}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {!soPrevia ? (
        <p
          className={cn(
            "min-h-4 text-xs",
            previa && !previa.ok ? "text-amber-700" : "text-slate-600",
          )}
          aria-live="polite"
        >
          {previaLoading
            ? "Calculando slots…"
            : previa
              ? previa.ok
                ? `Slots: ${previa.slots.join(" + ")} = ${previa.total_slots} de ${previa.max_slots} · ${previa.folhas} folhas`
                : previa.mensagem
              : gradeCompleta
                ? null
                : `Preencha os ${capacidade} slots da folha.`}
        </p>
      ) : null}

      {error ? <p className="text-xs text-red-600">{error}</p> : null}

      {soPrevia ? (
        <div className="mt-auto flex justify-end pt-2">
          <button
            type="button"
            className="sagra-btn sagra-btn--primary sagra-btn--sm"
            disabled={!podeGerar}
            data-testid="imposicao-setup-confirmar-digital"
            onClick={confirmar}
          >
            {submitting ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : null}
            Confirmar
          </button>
        </div>
      ) : (
        <div className="mt-auto flex justify-end pt-2">
          <button
            type="button"
            className="sagra-btn sagra-btn--primary sagra-btn--sm"
            disabled={!podeGerar}
            data-testid="imposicao-setup-gerar"
            onClick={confirmar}
          >
            {submitting ? <Loader2 className="size-3.5 animate-spin" /> : null}
            Gerar imposição
            {membrosUnicos.length ? ` (${membrosUnicos.length + 1} OSs)` : ""}
          </button>
        </div>
      )}
    </div>
  );
}
