import { cn } from "@sagra/ui";
import type { ReactNode } from "react";

import { hasPermission } from "@/features/auth/permissions";
import { useAuthStore } from "@/features/auth/authStore";
import { formatAcabamentoLabel, impressaoFromFlags } from "@/features/gerencia/techSpec";
import type {
  OrcamentoAcabamentoCusteado,
  OrcamentoComponente,
  OrcamentoComponenteResultado,
  OrcamentoPapelOpcao,
  OrcamentoResponse,
} from "@/features/orcamento/types";

/** Aba Custos em nova guia: o modal pode ter edições não salvas. */
export const CUSTOS_CONFIG_HREF = `${import.meta.env.BASE_URL}admin/configuracoes?aba=custos`;

const TECNOLOGIA_LABEL: Record<string, string> = {
  auto: "Automática (mais econômica)",
  digital: "Digital",
  offset: "Offset",
};

const FLAG_LABELS: { key: keyof OrcamentoComponente; label: string }[] = [
  { key: "laminacao", label: "Laminação" },
  { key: "grampo", label: "Grampo" },
  { key: "cola", label: "Cola" },
  { key: "espiral", label: "Espiral" },
  { key: "capa_pvc", label: "Capa PVC" },
];

function brl(n: number | null | undefined) {
  return (n ?? 0).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
}

function valorOuTraco(v: string | number | null | undefined): string {
  const s = v == null ? "" : String(v).trim();
  return s || "—";
}

function semAcento(text: string): string {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
}

/** Família do acabamento (mesmas palavras-chave da regra antiga de custo). */
export function acabamentoFlag(label: string): string | null {
  return acabamentoFlags(label)[0] ?? null;
}

/** Todas as famílias citadas num texto (um item livre pode citar várias). */
function acabamentoFlags(label: string): string[] {
  const text = semAcento(label);
  const out: string[] = [];
  if (/lamin/.test(text)) out.push("laminacao");
  if (/espiral|wire[\s-]?o/.test(text)) out.push("espiral");
  if (/gramp/.test(text)) out.push("grampo");
  if (/cola|hot\s*melt|lombada/.test(text)) out.push("cola");
  if (/pvc|capa\s*plast/.test(text)) out.push("capa_pvc");
  return out;
}

/** Rótulos que o servidor cria a partir das marcações antigas (sem item do catálogo). */
const ROTULOS_GENERICOS = new Set(FLAG_LABELS.map(({ label }) => semAcento(label)));

/** Texto livre do Access ("- A\n- B") vira um acabamento por linha. */
function linhasDoTexto(texto: string): string[] {
  return texto
    .split(/\r?\n/)
    .map((linha) => linha.replace(/^\s*[-•*]\s*/, "").trim())
    .filter(Boolean);
}

/** Acabamentos selecionados em Detalhes Técnicos, como texto. */
export function acabamentosTexto(comp: OrcamentoComponente): string[] {
  const lista = (comp.acabamentos ?? []).flatMap((item) => {
    const texto = formatAcabamentoLabel({
      ...item,
      catalog_id: item.catalog_id ?? undefined,
      variacao_id: item.variacao_id ?? undefined,
      variacao_label: item.variacao_label ?? undefined,
      obs: item.obs ?? undefined,
    }).trim();
    const generico = item.catalog_id == null && ROTULOS_GENERICOS.has(semAcento(item.label ?? ""));
    const partes = item.catalog_id == null ? linhasDoTexto(texto) : [texto];
    return partes.map((parte) => ({ texto: parte, generico, flags: acabamentoFlags(parte) }));
  });
  // "Laminação" genérico não repete "Laminação Fosca na capa"; idem Cola × Lombada.
  const especificas = new Set(lista.filter((i) => !i.generico).flatMap((i) => i.flags));
  const itens = lista
    .filter((i) => i.texto && !(i.generico && i.flags.some((f) => especificas.has(f))))
    .map((i) => i.texto);
  if (itens.length > 0) return Array.from(new Set(itens));
  // OS antiga sem lista de acabamentos: usa as marcações herdadas.
  return FLAG_LABELS.filter(({ key }) => Boolean(comp[key])).map(({ key, label }) =>
    key === "laminacao" && comp.laminacao_fv ? "Laminação (frente e verso)" : label,
  );
}

type PapelSituacao = {
  tom: "ok" | "aviso" | "erro" | "neutro";
  selo: string;
  insumo: string | null;
  precisaVinculo: boolean;
};

/** Situação do papel: o rótulo vem de Detalhes Técnicos; o insumo, do vínculo da aba Custos. */
export function papelSituacao(
  comp: OrcamentoComponente,
  resultado: OrcamentoComponenteResultado | undefined,
  papeis: OrcamentoPapelOpcao[],
): PapelSituacao {
  const vinculo = resultado?.papel_vinculo;
  const codigo = vinculo?.insumo_codigo ?? resultado?.papel_codigo ?? comp.papel_codigo ?? null;
  const especificacao =
    vinculo?.insumo_especificacao ??
    resultado?.papel_especificacao ??
    papeis.find((p) => p.codigo === codigo)?.especificacao ??
    null;
  const origem = vinculo?.origem ?? comp.papel_origem ?? (codigo ? "manual" : null);
  const insumo = codigo ? [codigo, especificacao].filter(Boolean).join(" — ") : null;
  const rotulo = (comp.papel_nome_os ?? "").trim();

  if (!codigo) {
    return rotulo
      ? { tom: "erro", selo: "Sem vínculo", insumo: null, precisaVinculo: true }
      : { tom: "aviso", selo: "Papel não informado", insumo: null, precisaVinculo: false };
  }
  if (origem === "vinculo") return { tom: "ok", selo: "Vinculado", insumo, precisaVinculo: false };
  if (origem === "aproximado") {
    return { tom: "aviso", selo: "Aproximado", insumo, precisaVinculo: true };
  }
  return { tom: "neutro", selo: "Definido no orçamento", insumo, precisaVinculo: false };
}

const SELO_CLASS: Record<PapelSituacao["tom"], string> = {
  ok: "bg-emerald-100 text-emerald-800",
  aviso: "bg-amber-100 text-amber-800",
  erro: "bg-red-100 text-red-800",
  neutro: "bg-slate-100 text-slate-700",
};

function Campo({
  label,
  children,
  className,
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="text-[0.65rem] font-semibold uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="break-words text-xs text-slate-800">{children}</dd>
    </div>
  );
}

function LinkCustos() {
  const permissions = useAuthStore((state) => state.permissions);
  const pode =
    hasPermission(permissions, "sb_admin_configuracoes") && hasPermission(permissions, "cfg_custos");
  if (!pode) return <span>vincule em Configurações › Custos</span>;
  return (
    <a
      href={CUSTOS_CONFIG_HREF}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-secondary-blue underline underline-offset-2"
    >
      vincular na aba Custos
    </a>
  );
}

function ComponenteResumo({
  comp,
  resultado,
  papeis,
  compact,
}: {
  comp: OrcamentoComponente;
  resultado: OrcamentoComponenteResultado | undefined;
  papeis: OrcamentoPapelOpcao[];
  compact: boolean;
}) {
  const impressao =
    comp.impressao?.trim() || impressaoFromFlags(comp.cor, comp.frente_verso, comp.verso_cor);
  const papel = papelSituacao(comp, resultado, papeis);
  const acabamentos = acabamentosTexto(comp);
  const custeados: OrcamentoAcabamentoCusteado[] = resultado?.acabamentos_custeados ?? [];
  const formato =
    comp.menor_mm > 0 && comp.maior_mm > 0 ? `${comp.menor_mm} × ${comp.maior_mm} mm` : "—";

  return (
    <section
      aria-label={`Componente ${comp.nome}`}
      className={cn("rounded border border-slate-100 bg-slate-50/80", compact ? "mt-2 p-1.5" : "mt-3 p-2")}
    >
      <p className="mb-1 text-[0.65rem] font-semibold uppercase text-slate-500">
        {comp.nome} ({comp.tipo})
      </p>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 sm:grid-cols-3">
        <Campo label="Formato">{formato}</Campo>
        <Campo label="Páginas">{comp.paginas}</Campo>
        <Campo label="Impressão">{valorOuTraco(impressao)}</Campo>
        <Campo label="Papel" className="col-span-2 sm:col-span-3">
          <span className="flex flex-wrap items-center gap-1.5">
            <span>{valorOuTraco(comp.papel_nome_os)}</span>
            <span
              className={cn(
                "inline-flex rounded-full px-2 py-0.5 text-[10px] font-medium",
                SELO_CLASS[papel.tom],
              )}
            >
              {papel.selo}
            </span>
          </span>
          {papel.insumo ? (
            <span className="block text-[11px] text-slate-500">Preço de: {papel.insumo}</span>
          ) : null}
          {papel.precisaVinculo ? (
            <span className="block text-[11px] text-slate-500">
              {papel.insumo
                ? "Papel sem vínculo: o insumo foi escolhido por semelhança — "
                : "Este papel não tem insumo com preço — "}
              <LinkCustos />
            </span>
          ) : null}
        </Campo>
        <Campo label="Acabamentos" className="col-span-2 sm:col-span-3">
          {acabamentos.length > 0 ? acabamentos.join(" · ") : "Nenhum"}
          {custeados.length > 0 ? (
            <ul className="mt-0.5 space-y-0.5 text-[11px] text-slate-500">
              {custeados.map((linha, i) => (
                <li key={`${linha.vinculo_id ?? i}-${linha.acabamento}`}>
                  {linha.acabamento} → {linha.insumo_codigo}
                  {linha.insumo_especificacao ? ` (${linha.insumo_especificacao})` : ""}
                  {linha.cobrado_em_outro_componente
                    ? " · já cobrado em outro componente"
                    : ` · ${brl(linha.valor)}`}
                </li>
              ))}
            </ul>
          ) : null}
        </Campo>
      </dl>
    </section>
  );
}

/** "Dados do serviço" somente leitura: resumo do que foi configurado em Detalhes Técnicos. */
export function OrcamentoResumoServico({
  computed,
  entrada,
  compact,
}: {
  computed: OrcamentoResponse;
  entrada: OrcamentoResponse["entrada"];
  compact: boolean;
}) {
  const r = computed.resultado;
  const papeis = computed.opcoes?.papeis ?? [];
  const componentesResultado = r.escolhido?.componentes ?? [];
  const tecnologia = TECNOLOGIA_LABEL[entrada.tecnologia] ?? valorOuTraco(entrada.tecnologia);
  const escolhida = TECNOLOGIA_LABEL[r.tecnologia_escolhida] ?? r.tecnologia_escolhida;

  return (
    <div className={cn("rounded-lg border border-slate-200 bg-white", compact ? "p-2" : "p-3")}>
      <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Dados do serviço</h2>
      <p className="mb-2 text-[11px] text-slate-500">
        Resumo de Detalhes Técnicos. Para alterar, edite a aba Detalhes Técnicos.
      </p>
      <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 sm:grid-cols-4">
        <Campo label="Título" className="col-span-2">
          {valorOuTraco(entrada.os.titulo)}
        </Campo>
        <Campo label="Tiragem">{entrada.tiragem.toLocaleString("pt-BR")}</Campo>
        <Campo label="Máquina">{valorOuTraco(entrada.os.maquina)}</Campo>
        <Campo label="Tecnologia" className="col-span-2 sm:col-span-4">
          {entrada.tecnologia === "auto" ? `${tecnologia} → ${escolhida}` : tecnologia}
        </Campo>
      </dl>
      {entrada.componentes.map((comp, idx) => (
        <ComponenteResumo
          key={`${comp.tipo}-${idx}`}
          comp={comp}
          resultado={componentesResultado[idx]}
          papeis={papeis}
          compact={compact}
        />
      ))}
    </div>
  );
}
