import type { ActiveElement, Chart, ChartConfiguration, ChartEvent, Plugin, TooltipItem } from "chart.js";
import {
  AlertTriangle,
  ArrowLeft,
  Gauge,
  History,
  Landmark,
  Layers,
  Loader2,
  OctagonAlert,
  TrendingUp,
  Users,
} from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";

import type { CotasGrafDashboard, CotasGrafDashboardTipo } from "@/api/cotasGraf";
import type { CotasGrafOp, CotasGrafOpsFiltro } from "@/api/cotasGraf";
import { useCotasGrafDashboard, useCotasGrafOps } from "@/api/hooks/useCotasGraf";
import { OsGerenciaDetailModal } from "@/features/os/components/OsGerenciaDetailModal";

import { CHART_COLORS, CotasChart } from "./CotasChart";
import {
  formatCompacto,
  formatDataCurta,
  formatDeltaPp,
  formatInteiro,
  formatPct,
} from "./cotasDashboardFormat";

const TIPOS: { value: CotasGrafDashboardTipo; label: string }[] = [
  { value: "ambos", label: "OS + SP" },
  { value: "os", label: "OS" },
  { value: "sp", label: "SP" },
];

const axisBase = {
  grid: { color: CHART_COLORS.grid },
  border: { display: false },
  ticks: { color: CHART_COLORS.ticks },
} as const;

function Painel({
  titulo,
  subtitulo,
  children,
  className = "",
}: {
  titulo: string;
  subtitulo?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`flex min-w-0 flex-col rounded-lg border border-sagra-border bg-white p-4 shadow-sm ${className}`}
    >
      <h2 className="text-sm font-semibold text-secondary-blue">{titulo}</h2>
      {subtitulo ? <p className="mb-3 text-xs text-neutral-500">{subtitulo}</p> : <div className="mb-3" />}
      {children}
    </section>
  );
}

function Medidor({ pct }: { pct: number }) {
  return (
    <div
      className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-100"
      role="meter"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.min(100, pct)}
    >
      <div
        className="h-full rounded-full"
        style={{ width: `${Math.min(100, pct)}%`, background: CHART_COLORS.serie1 }}
      />
    </div>
  );
}

function Kpi({
  icone,
  rotulo,
  valor,
  detalhe,
  delta,
  medidor,
}: {
  icone: ReactNode;
  rotulo: string;
  valor: string;
  detalhe: ReactNode;
  delta?: string | null;
  medidor?: number;
}) {
  return (
    <div className="flex min-w-0 flex-col rounded-lg border border-sagra-border bg-white p-4 shadow-sm">
      <div className="flex items-center gap-2 text-xs font-medium text-neutral-500">
        {icone}
        {rotulo}
      </div>
      <div className="mt-1 text-2xl font-semibold tabular-nums text-secondary-blue">{valor}</div>
      {medidor != null ? <Medidor pct={medidor} /> : null}
      <div className="mt-2 text-xs text-neutral-600">{detalhe}</div>
      {delta ? <div className="mt-0.5 text-xs text-neutral-500">{delta}</div> : null}
    </div>
  );
}

function barrasHorizontais(
  rotulos: string[],
  valores: number[],
  formatar: (v: number) => string,
  tooltipExtra?: (index: number) => string[],
): ChartConfiguration {
  return {
    type: "bar",
    data: {
      labels: rotulos,
      datasets: [
        {
          data: valores,
          backgroundColor: CHART_COLORS.serie1,
          borderRadius: 4,
          borderSkipped: "start",
          barPercentage: 0.75,
          categoryPercentage: 0.9,
        },
      ],
    },
    options: {
      indexAxis: "y",
      maintainAspectRatio: false,
      layout: { padding: { right: 56 } },
      scales: {
        x: { ...axisBase, beginAtZero: true, ticks: { ...axisBase.ticks, callback: (v) => formatar(Number(v)) } },
        y: { ...axisBase, grid: { display: false }, ticks: { ...axisBase.ticks, autoSkip: false } },
      },
      plugins: {
        legend: { display: false },
        datalabels: {
          anchor: "end",
          align: "end",
          color: CHART_COLORS.texto,
          font: { size: 11 },
          formatter: (v: number) => formatar(v),
        },
        tooltip: {
          callbacks: {
            label: (item: TooltipItem<"bar">) => formatar(Number(item.raw)),
            afterLabel: (item: TooltipItem<"bar">) => tooltipExtra?.(item.dataIndex) ?? [],
          },
        },
      },
    },
  };
}

function useConfigs(data: CotasGrafDashboard | undefined, partidoModo: "total" | "media") {
  return useMemo(() => {
    if (!data) return null;
    const tipoCota = data.tipo === "sp" ? "sp" : "os";
    const rotuloCota = tipoCota === "sp" ? "SP" : "OS";
    const ev = data.evolucao;
    const atual = tipoCota === "sp" ? ev.atual_sp : ev.atual_os;
    const comparado = tipoCota === "sp" ? ev.comparado_sp : ev.comparado_os;

    const evolucao: ChartConfiguration = {
      type: "line",
      data: {
        labels: ev.semanas.map((s) => `S${s}`),
        datasets: [
          {
            label: data.semestre.rotulo,
            data: atual,
            borderColor: CHART_COLORS.serie1,
            backgroundColor: CHART_COLORS.serie1,
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 5,
            tension: 0.25,
          },
          ...(data.comparado
            ? [
                {
                  label: data.comparado.rotulo,
                  data: comparado,
                  borderColor: CHART_COLORS.serie2,
                  backgroundColor: CHART_COLORS.serie2,
                  borderWidth: 2,
                  pointRadius: 0,
                  pointHoverRadius: 5,
                  tension: 0.25,
                },
              ]
            : []),
          {
            label: "Ritmo linear (100% no fim)",
            data: ev.ritmo_linear,
            borderColor: CHART_COLORS.referencia,
            borderDash: [4, 4],
            borderWidth: 1.5,
            pointRadius: 0,
            pointHoverRadius: 0,
          },
        ],
      },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ...axisBase, grid: { display: false } },
          y: { ...axisBase, beginAtZero: true, ticks: { ...axisBase.ticks, callback: (v) => `${v}%` } },
        },
        plugins: {
          datalabels: { display: false },
          legend: { position: "bottom", labels: { boxWidth: 12, boxHeight: 2, color: CHART_COLORS.texto } },
          tooltip: {
            callbacks: {
              label: (item: TooltipItem<"line">) =>
                item.raw == null ? "" : `${item.dataset.label}: ${formatPct(Number(item.raw))}`,
            },
          },
        },
      },
    };

    const participacao: ChartConfiguration = {
      type: "doughnut",
      data: {
        labels: data.participacao.map((p) => p.categoria),
        datasets: [
          {
            data: data.participacao.map((p) => p.consumo),
            backgroundColor: [CHART_COLORS.serie1, CHART_COLORS.serie2, CHART_COLORS.serie3],
            borderColor: "#ffffff",
            borderWidth: 2,
          },
        ],
      },
      options: {
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: { position: "bottom", labels: { boxWidth: 12, color: CHART_COLORS.texto } },
          datalabels: { display: false },
          tooltip: {
            callbacks: {
              label: (item: TooltipItem<"doughnut">) => {
                const total = data.participacao.reduce((s, p) => s + p.consumo, 0) || 1;
                const v = Number(item.raw);
                return `${item.label}: ${formatInteiro(v)} (${formatPct((v * 100) / total)})`;
              },
            },
          },
        },
      },
    };

    const top = data.top_deputados;
    const topDeputados = barrasHorizontais(
      top.map((d) => (d.partido ? `${d.nome} (${d.partido}/${d.uf})` : d.nome)),
      top.map((d) => (tipoCota === "sp" ? d.pct_sp : d.pct_os)),
      formatPct,
      (i) => [
        `OS: ${formatInteiro(top[i]!.consumo_os)} (${formatPct(top[i]!.pct_os)})`,
        `SP: ${formatInteiro(top[i]!.consumo_sp)} (${formatPct(top[i]!.pct_sp)})`,
      ],
    );

    const faixas: ChartConfiguration = {
      type: "bar",
      data: {
        labels: data.faixas_uso.map((f) => f.faixa),
        datasets: [
          {
            data: data.faixas_uso.map((f) => f.deputados),
            backgroundColor: CHART_COLORS.serie1,
            borderRadius: 4,
            borderSkipped: "start",
          },
        ],
      },
      options: {
        maintainAspectRatio: false,
        layout: { padding: { top: 20 } },
        scales: {
          x: { ...axisBase, grid: { display: false } },
          y: { ...axisBase, beginAtZero: true },
        },
        plugins: {
          legend: { display: false },
          datalabels: { anchor: "end", align: "end", color: CHART_COLORS.texto, font: { size: 11 } },
          tooltip: {
            callbacks: {
              label: (item: TooltipItem<"bar">) =>
                `${formatInteiro(Number(item.raw))} deputado(s) · ${formatPct((Number(item.raw) * 100) / data.total_deputados)}`,
            },
          },
        },
      },
    };

    const produtos = barrasHorizontais(
      data.por_produto.map((p) => p.produto),
      data.por_produto.map((p) => p.consumo),
      formatCompacto,
      (i) => [`${formatInteiro(data.por_produto[i]!.consumo)} · ${formatInteiro(data.por_produto[i]!.quantidade)} pedido(s)`],
    );

    const orgaos = barrasHorizontais(
      data.por_orgao.map((o) => (o.nome.length > 42 ? `${o.nome.slice(0, 40)}…` : o.nome)),
      data.por_orgao.map((o) => o.consumo),
      formatCompacto,
      (i) => [data.por_orgao[i]!.nome, `${data.por_orgao[i]!.categoria}: ${formatInteiro(data.por_orgao[i]!.consumo)}`],
    );

    const grupo = (lista: CotasGrafDashboard["por_partido"], modo: "total" | "media"): ChartConfiguration => {
      const ordenada = [...lista].sort((a, b) => (modo === "media" ? b.media - a.media : b.consumo - a.consumo));
      return {
        type: "bar",
        data: {
          labels: ordenada.map((g) => g.sigla),
          datasets: [
            {
              data: ordenada.map((g) => (modo === "media" ? g.media : g.consumo)),
              backgroundColor: CHART_COLORS.serie1,
              borderRadius: 4,
              borderSkipped: "start",
            },
          ],
        },
        options: {
          maintainAspectRatio: false,
          scales: {
            x: { ...axisBase, grid: { display: false }, ticks: { ...axisBase.ticks, autoSkip: false, maxRotation: 60 } },
            y: { ...axisBase, beginAtZero: true, ticks: { ...axisBase.ticks, callback: (v) => formatCompacto(Number(v)) } },
          },
          plugins: {
            legend: { display: false },
            datalabels: { display: false },
            tooltip: {
              callbacks: {
                label: (item: TooltipItem<"bar">) => {
                  const g = ordenada[item.dataIndex]!;
                  return [
                    `Total: ${formatInteiro(g.consumo)}`,
                    `Média por deputado: ${formatInteiro(g.media)}`,
                    `Usam a gráfica: ${g.usuarios} de ${g.bancada}`,
                  ];
                },
              },
            },
          },
        },
      };
    };

    const comparativo: ChartConfiguration = {
      type: "bar",
      data: {
        labels: data.comparativo.map((c) => c.rotulo),
        datasets: [
          { label: "Cota OS usada", data: data.comparativo.map((c) => c.pct_os), backgroundColor: CHART_COLORS.serie1 },
          { label: "Cota SP usada", data: data.comparativo.map((c) => c.pct_sp), backgroundColor: CHART_COLORS.serie2 },
          { label: "Deputados que usam", data: data.comparativo.map((c) => c.pct_adesao), backgroundColor: CHART_COLORS.serie3 },
        ].map((ds) => ({ ...ds, borderRadius: 4, borderSkipped: "start" as const, borderColor: "#ffffff", borderWidth: { left: 1, right: 1 } })),
      },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: {
          x: { ...axisBase, grid: { display: false } },
          y: { ...axisBase, beginAtZero: true, ticks: { ...axisBase.ticks, callback: (v) => `${v}%` } },
        },
        plugins: {
          datalabels: { display: false },
          legend: { position: "bottom", labels: { boxWidth: 12, color: CHART_COLORS.texto } },
          tooltip: {
            callbacks: {
              label: (item: TooltipItem<"bar">) => `${item.dataset.label}: ${formatPct(Number(item.raw))}`,
            },
          },
        },
      },
    };

    return {
      rotuloCota,
      evolucao,
      participacao,
      topDeputados,
      faixas,
      produtos,
      orgaos,
      partido: grupo(data.por_partido, partidoModo),
      uf: grupo(data.por_uf, partidoModo),
      comparativo,
    };
  }, [data, partidoModo]);
}

/** Índice da barra clicada, na própria barra ou no rótulo do eixo Y (gráficos horizontais). */
function indiceClicado(e: ChartEvent, els: ActiveElement[], chart: Chart): number | null {
  if (els[0]) return els[0].index;
  const y = chart.scales["y"];
  if (!y || e.x == null || e.y == null || e.x > y.right || e.y < y.top || e.y > y.bottom) return null;
  const i = Math.round(Number(y.getValueForPixel(e.y)));
  return Number.isInteger(i) && i >= 0 && i < (chart.data.labels?.length ?? 0) ? i : null;
}

function comCliqueNaBarra(config: ChartConfiguration, onIndex: (index: number) => void): ChartConfiguration {
  // Plugin (e não options.onClick): o Chart.js só chama onClick dentro da área do gráfico, e os rótulos ficam fora.
  const plugin: Plugin = {
    id: "cliqueNaBarra",
    afterEvent: (chart, args) => {
      const e = args.event;
      if (e.type !== "click" && e.type !== "mousemove") return;
      const els = e.native ? chart.getElementsAtEventForMode(e.native, "nearest", { intersect: true }, false) : [];
      const i = indiceClicado(e, els, chart);
      if (e.type === "click") {
        if (i != null) onIndex(i);
      } else {
        chart.canvas.style.cursor = i != null ? "pointer" : "default";
      }
    },
  };
  return { ...config, plugins: [...(config.plugins ?? []), plugin] };
}

interface ItemDrillDown {
  rotulo: string;
  consumo: string;
  filtro: CotasGrafOpsFiltro;
}

/**
 * Gráfico com drill-down: clicar na barra (ou no rótulo) lista as OPs do item, da maior cota para a menor;
 * clicar numa OP abre a gerência da OS só para consulta.
 */
function DrillDownOps({
  itens,
  config,
  ariaLabel,
  dica,
  rolagem = false,
  semestreId,
  tipo,
}: {
  itens: ItemDrillDown[];
  config: ChartConfiguration;
  ariaLabel: string;
  dica: string;
  rolagem?: boolean;
  semestreId: number;
  tipo: CotasGrafDashboardTipo;
}) {
  const [selecionado, setSelecionado] = useState<number | null>(null);
  const [opAberta, setOpAberta] = useState<CotasGrafOp | null>(null);
  const item = selecionado != null ? itens[selecionado] : undefined;
  const opsQuery = useCotasGrafOps(item ? { ...item.filtro, semestreId, tipo } : null);
  const ops = opsQuery.data ?? [];

  const configClicavel = useMemo(() => comCliqueNaBarra(config, setSelecionado), [config]);

  const configOps = useMemo(
    () =>
      comCliqueNaBarra(
        barrasHorizontais(
          ops.map((op) => {
            const titulo = op.titulo.length > 34 ? `${op.titulo.slice(0, 32)}…` : op.titulo;
            return titulo ? `${op.nr}/${op.ano} · ${titulo}` : `${op.nr}/${op.ano}`;
          }),
          ops.map((op) => op.cota),
          formatCompacto,
          (i) =>
            [
              ops[i]!.titulo,
              ops[i]!.solicitante,
              [ops[i]!.produto, formatDataCurta(ops[i]!.data)].filter(Boolean).join(" · "),
              `Cota: ${formatInteiro(ops[i]!.cota)}`,
              "Clique para abrir a OP",
            ].filter(Boolean),
        ),
        (i) => setOpAberta(ops[i] ?? null),
      ),
    [ops],
  );

  if (!item) {
    const grafico = <CotasChart config={configClicavel} height={Math.max(220, itens.length * 26)} ariaLabel={ariaLabel} />;
    return (
      <>
        <p className="mb-2 text-xs text-neutral-500">{dica}</p>
        {rolagem ? <div className="max-h-[420px] overflow-y-auto">{grafico}</div> : grafico}
        {/* Alternativa ao clique no canvas para teclado e leitor de tela. */}
        <ul className="sr-only">
          {itens.map((it, i) => (
            <li key={`${i}-${it.rotulo}`}>
              <button type="button" onClick={() => setSelecionado(i)}>
                Ver OPs de {it.rotulo}
              </button>
            </li>
          ))}
        </ul>
      </>
    );
  }

  return (
    <>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <button type="button" onClick={() => setSelecionado(null)} className="sagra-btn sagra-btn--outline sagra-btn--sm">
          <ArrowLeft className="size-4" aria-hidden />
          Voltar
        </button>
        <span className="min-w-0 text-sm font-semibold text-neutral-700">
          {item.rotulo} · {item.consumo}
          {opsQuery.isSuccess ? ` · ${ops.length} OP(s)` : ""}
        </span>
      </div>
      {opsQuery.isLoading ? (
        <div className="flex items-center justify-center gap-2 p-8 text-sm text-neutral-500">
          <Loader2 className="size-4 animate-spin" aria-hidden />
          Carregando OPs…
        </div>
      ) : opsQuery.isError ? (
        <p className="p-8 text-center text-sm text-red-600">Não foi possível carregar as OPs.</p>
      ) : ops.length ? (
        <>
          <div className="max-h-[420px] overflow-y-auto">
            <CotasChart config={configOps} height={Math.max(220, ops.length * 26)} ariaLabel={`OPs de ${item.rotulo} por cota`} />
          </div>
          <ul className="sr-only">
            {ops.map((op) => (
              <li key={`${op.ano}-${op.nr}`}>
                <button type="button" onClick={() => setOpAberta(op)}>
                  Abrir OP {op.nr}/{op.ano}
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="p-8 text-center text-sm text-neutral-500">Sem OPs no período.</p>
      )}
      {opAberta ? (
        <OsGerenciaDetailModal
          row={{ nr_os: opAberta.nr, ano: opAberta.ano, solicitante: opAberta.solicitante }}
          open
          hideActions
          onClose={() => setOpAberta(null)}
        />
      ) : null}
    </>
  );
}

export function CotasGrafDashboard() {
  const [semestreId, setSemestreId] = useState<number | undefined>();
  const [compararCom, setCompararCom] = useState<number | undefined>();
  const [tipo, setTipo] = useState<CotasGrafDashboardTipo>("ambos");
  const [grupoModo, setGrupoModo] = useState<"total" | "media">("media");
  const query = useCotasGrafDashboard({ semestreId, compararCom, tipo });
  const data = query.data;
  const configs = useConfigs(data, grupoModo);

  if (query.isLoading) {
    return (
      <div className="flex items-center justify-center gap-2 p-12 text-neutral-500">
        <Loader2 className="size-5 animate-spin" />
        Carregando dashboard…
      </div>
    );
  }
  if (query.isError || !data || !configs) {
    return (
      <div className="rounded-lg border border-sagra-border bg-white p-12 text-center text-red-600">
        Não foi possível carregar o dashboard de cotas. Tente atualizar a página.
      </div>
    );
  }

  const { kpis, semestre, comparado } = data;
  const comp = kpis.comparado;
  const emAndamento = semestre.atual && semestre.dias_decorridos < semestre.dias_total;
  const selectClass =
    "rounded border border-slate-300 bg-white px-2 py-1.5 text-sm text-secondary-blue focus:outline-none focus:ring-2 focus:ring-primary-green/40";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-3 rounded-lg border border-sagra-border bg-white px-4 py-3 shadow-sm">
        <label className="flex flex-col gap-1 text-xs font-medium text-neutral-500">
          Semestre
          <select
            className={selectClass}
            value={semestre.id}
            onChange={(e) => {
              setSemestreId(Number(e.target.value));
              setCompararCom(undefined);
            }}
          >
            {data.semestres.map((s) => (
              <option key={s.id} value={s.id}>
                {s.rotulo}
                {s.atual ? " (atual)" : ""}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium text-neutral-500">
          Comparar com
          <select
            className={selectClass}
            value={comparado?.id ?? ""}
            onChange={(e) => setCompararCom(Number(e.target.value) || undefined)}
            disabled={data.semestres.length < 2}
          >
            {data.semestres
              .filter((s) => s.id !== semestre.id)
              .map((s) => (
                <option key={s.id} value={s.id}>
                  {s.rotulo}
                </option>
              ))}
          </select>
        </label>
        <div className="flex flex-col gap-1 text-xs font-medium text-neutral-500">
          Tipo
          <div className="inline-flex rounded border border-slate-300 p-0.5" role="group" aria-label="Tipo de cota">
            {TIPOS.map((t) => (
              <button
                key={t.value}
                type="button"
                aria-pressed={tipo === t.value}
                onClick={() => setTipo(t.value)}
                className={`rounded px-3 py-1 text-sm ${
                  tipo === t.value ? "bg-secondary-blue text-white" : "text-secondary-blue hover:bg-slate-100"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
        <p className="ml-auto text-xs text-neutral-500">
          {formatDataCurta(semestre.data_inicio)} a {formatDataCurta(semestre.data_fim)} ·{" "}
          {semestre.dias_decorridos} de {semestre.dias_total} dias
          {query.isFetching ? <Loader2 className="ml-2 inline size-3.5 animate-spin" /> : null}
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Kpi
          icone={<Gauge className="size-4" />}
          rotulo="Cota de OS usada"
          valor={formatPct(kpis.pct_os)}
          medidor={kpis.pct_os}
          detalhe={`${formatCompacto(kpis.consumo_dep_os)} de ${formatCompacto(kpis.cota_total_os)} (${data.total_deputados} × ${formatInteiro(semestre.limite_os)})`}
          delta={comp ? `${formatDeltaPp(kpis.pct_os, comp.pct_os)} vs ${comp.rotulo}` : null}
        />
        <Kpi
          icone={<Gauge className="size-4" />}
          rotulo="Cota de SP usada"
          valor={formatPct(kpis.pct_sp)}
          medidor={kpis.pct_sp}
          detalhe={`${formatCompacto(kpis.consumo_dep_sp)} de ${formatCompacto(kpis.cota_total_sp)} (${data.total_deputados} × ${formatInteiro(semestre.limite_sp)})`}
          delta={comp ? `${formatDeltaPp(kpis.pct_sp, comp.pct_sp)} vs ${comp.rotulo}` : null}
        />
        <Kpi
          icone={<Users className="size-4" />}
          rotulo="Deputados que usam a gráfica"
          valor={formatPct(kpis.pct_adesao)}
          medidor={kpis.pct_adesao}
          detalhe={`${kpis.deputados_usuarios} de ${data.total_deputados} deputados`}
          delta={comp ? `${formatDeltaPp(kpis.pct_adesao, comp.pct_adesao)} vs ${comp.rotulo}` : null}
        />
        <Kpi
          icone={<Layers className="size-4" />}
          rotulo="Consumo total (todas as categorias)"
          valor={formatCompacto(kpis.consumo_total_os + kpis.consumo_total_sp)}
          detalhe={`${formatInteiro(kpis.qtd_os)} OS · ${formatInteiro(kpis.qtd_sp)} SP debitadas dos solicitantes`}
          delta={
            comp
              ? `${comp.rotulo}: ${formatCompacto(comp.consumo_os + comp.consumo_sp)}`
              : null
          }
        />
        <Kpi
          icone={<Landmark className="size-4" />}
          rotulo="Consumo de cota CGRAF"
          valor={formatCompacto(kpis.consumo_cgraf_os + kpis.consumo_cgraf_sp)}
          detalhe={`${formatInteiro(kpis.qtd_cgraf)} OPs solicitadas pela Coord. de Serviços Gráficos - DEAPA`}
          delta={
            comp && kpis.consumo_cgraf_comparado != null
              ? `${comp.rotulo}: ${formatCompacto(kpis.consumo_cgraf_comparado)}`
              : null
          }
        />
        <Kpi
          icone={<TrendingUp className="size-4" />}
          rotulo={emAndamento ? "Projeção ao fim do semestre" : "Situação dos deputados"}
          valor={emAndamento ? formatPct(kpis.projecao_pct_os) : `${kpis.deputados_esgotados}`}
          detalhe={
            <span className="flex flex-col gap-0.5">
              {emAndamento ? (
                <>
                  <span>Cota OS no ritmo atual · SP {formatPct(kpis.projecao_pct_sp)}</span>
                  <span className="flex items-center gap-1 text-red-700">
                    <OctagonAlert className="size-3.5" aria-hidden />
                    {kpis.deputados_esgotados} esgotada(s) (≥ 100%)
                  </span>
                </>
              ) : (
                <span className="flex items-center gap-1 text-red-700">
                  <OctagonAlert className="size-3.5" aria-hidden />
                  deputados com a cota {configs.rotuloCota} esgotada (≥ 100%)
                </span>
              )}
              <span className="flex items-center gap-1 text-amber-700">
                <AlertTriangle className="size-3.5" aria-hidden />
                {kpis.deputados_alerta} em alerta (80–100%)
              </span>
              {kpis.deputados_saldo_acumulado ? (
                <span className="flex items-center gap-1 text-violet-700">
                  <History className="size-3.5" aria-hidden />
                  {kpis.deputados_saldo_acumulado} acima da cota por saldo acumulado (+
                  {formatCompacto(kpis.excedente_saldo_acumulado)})
                </span>
              ) : null}
            </span>
          }
        />
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Painel
          className="xl:col-span-2"
          titulo={`Evolução do consumo da cota de ${configs.rotuloCota} (deputados)`}
          subtitulo="Acumulado por semana do semestre, em % da cota total"
        >
          <CotasChart config={configs.evolucao} ariaLabel="Evolução semanal do consumo da cota" />
        </Painel>
        <Painel titulo="Participação no consumo" subtitulo="Deputados, órgãos e Mesa">
          <CotasChart config={configs.participacao} ariaLabel="Participação por categoria" />
        </Painel>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
        <Painel
          className="xl:col-span-2"
          titulo="Deputados que mais usaram"
          subtitulo={`% da cota individual de ${configs.rotuloCota} (${formatInteiro(
            configs.rotuloCota === "SP" ? semestre.limite_sp : semestre.limite_os,
          )})`}
        >
          {data.top_deputados.length ? (
            <DrillDownOps
              key={`${semestre.id}-${data.tipo}`}
              itens={data.top_deputados.map((d) => ({
                rotulo: d.partido ? `${d.nome} (${d.partido}/${d.uf})` : d.nome,
                consumo: [
                  data.tipo !== "sp" ? `OS ${formatInteiro(d.consumo_os)} (${formatPct(d.pct_os)})` : "",
                  data.tipo !== "os" ? `SP ${formatInteiro(d.consumo_sp)} (${formatPct(d.pct_sp)})` : "",
                ].filter(Boolean).join(" · "),
                filtro: { filtro: "deputado", cod: d.cod },
              }))}
              config={configs.topDeputados}
              ariaLabel="Ranking de deputados por uso da cota"
              dica="Clique em uma barra para ver as OPs do deputado."
              rolagem
              semestreId={semestre.id}
              tipo={data.tipo}
            />
          ) : (
            <p className="p-8 text-center text-sm text-neutral-500">Sem consumo de deputados no período.</p>
          )}
        </Painel>
        <Painel titulo="Distribuição do uso" subtitulo={`Deputados por faixa de uso da cota de ${configs.rotuloCota}`}>
          <CotasChart config={configs.faixas} ariaLabel="Deputados por faixa de uso da cota" />
        </Painel>
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        <Painel titulo="Produtos que mais consomem cota" subtitulo="Todas as categorias de solicitante">
          {data.por_produto.length ? (
            <DrillDownOps
              key={`${semestre.id}-${data.tipo}`}
              itens={data.por_produto.map((p) => ({
                rotulo: p.produto,
                consumo: formatInteiro(p.consumo),
                filtro: { filtro: "produto", produto: p.produto },
              }))}
              config={configs.produtos}
              ariaLabel="Produtos por consumo de cota"
              dica="Clique em uma barra para ver as OPs do produto."
              semestreId={semestre.id}
              tipo={data.tipo}
            />
          ) : (
            <p className="p-8 text-center text-sm text-neutral-500">Sem consumo de produtos no período.</p>
          )}
        </Painel>
        <Painel titulo="Consumo por órgão" subtitulo="Órgãos e Mesa (sem limite de cota)">
          {data.por_orgao.length ? (
            <DrillDownOps
              key={`${semestre.id}-${data.tipo}`}
              itens={data.por_orgao.map((o) => ({
                rotulo: o.nome,
                consumo: formatInteiro(o.consumo),
                filtro: { filtro: "orgao", cod: o.cod, nome: o.nome_usuario },
              }))}
              config={configs.orgaos}
              ariaLabel="Consumo por órgão"
              dica="Clique em uma barra para ver as OPs do órgão."
              semestreId={semestre.id}
              tipo={data.tipo}
            />
          ) : (
            <p className="p-8 text-center text-sm text-neutral-500">Sem consumo de órgãos no período.</p>
          )}
        </Painel>
      </div>

      <Painel
        titulo="Consumo por partido e por UF (deputados)"
        subtitulo="Partido e UF atuais, segundo a Câmara. A média divide o total pela bancada."
      >
        <div className="mb-3 inline-flex self-start rounded border border-slate-300 p-0.5" role="group" aria-label="Medida">
          {(["media", "total"] as const).map((modo) => (
            <button
              key={modo}
              type="button"
              aria-pressed={grupoModo === modo}
              onClick={() => setGrupoModo(modo)}
              className={`rounded px-3 py-1 text-sm ${
                grupoModo === modo ? "bg-secondary-blue text-white" : "text-secondary-blue hover:bg-slate-100"
              }`}
            >
              {modo === "media" ? "Média por deputado" : "Total"}
            </button>
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <div>
            <h3 className="mb-1 text-xs font-semibold text-neutral-600">Por partido</h3>
            <CotasChart config={configs.partido} ariaLabel="Consumo por partido" />
          </div>
          <div>
            <h3 className="mb-1 text-xs font-semibold text-neutral-600">Por UF</h3>
            <CotasChart config={configs.uf} ariaLabel="Consumo por UF" />
          </div>
        </div>
      </Painel>

      <Painel titulo="Comparativo entre semestres" subtitulo="% da cota total usada pelos deputados e % de deputados que usam a gráfica">
        <CotasChart config={configs.comparativo} ariaLabel="Comparativo entre semestres" />
      </Painel>

      <p className="text-xs text-neutral-500">
        Unidade: cota estimada (CotaRepro). A OS consome a cota do semestre em que foi aberta; acima de 100%
        só por exceção, com saldo acumulado de semestres anteriores. A cota total considera {data.total_deputados} deputados × limite do semestre;
        órgãos e Mesa não têm limite. Fonte: tabProtocolos, sem OSs canceladas; cada OP conta para o próprio solicitante; as da Coord. de Serviços Gráficos - DEAPA formam o KPI da CGRAF.
        {data.deputados_sem_vinculo
          ? ` ${data.deputados_sem_vinculo} deputado(s) com consumo não foram encontrados na base da Câmara (sem partido/UF).`
          : ""}
      </p>
    </div>
  );
}
