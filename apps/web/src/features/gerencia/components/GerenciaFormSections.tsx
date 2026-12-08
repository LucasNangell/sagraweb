import { cn } from "@sagra/ui";
import { Calculator, User } from "lucide-react";
import {
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

import { textareaRows } from "../fieldSizing";
import { useSyncedTextareaHeight } from "../hooks/useSyncedTextareaHeight";
import {
  MIDIA_TIPOS_PADRAO,
  PRIORIDADE_GERENCIA,
  TURNO_GERENCIA,
} from "../constants";
import {
  midiaCheckboxId,
  ordenarMidiaTipos,
  toggleMidiaTipo,
} from "../midiaDigital";
import type { EspecificacaoAviso, GerenciaFormState, GerenciaFormUpdater } from "../types";
import type { FormatoLookupItem } from "../formatoDimensions";
import {
  type TechSpec,
  type TechSpecAcabamento,
  type TechSpecChangeMeta,
} from "../techSpec";
import type { AcabamentoCatalogItem } from "@/api/auxLookups";
import {
  applyUsarTodaCota,
  computeTiragemMaximaFromForm,
  isEntregaDataRequired,
  patchFormatoDimensions,
  patchFormatoFromDimensions,
  patchTiragemMaximaFromCota,
  recalculateGerenciaCalcs,
} from "../utils";
import {
  Field,
  GerenciaPanel,
  Row,
  gerenciaInputClass,
  gerenciaInputCompactClass,
  gerenciaLabelClass,
} from "./gerenciaFormUi";
import { CalculosCustosPanel } from "./CalculosCustosPanel";
import { FormatoCombobox } from "./FormatoCombobox";
import { TrabalhoComponentes } from "./TrabalhoComponentes";
import { AcabamentosCell } from "./variacoes/AcabamentosCell";
import { componentesPadraoParaProduto } from "../componentesTabs";
import { EspecificacaoAccessBanner } from "./EspecificacaoLegado";
import { PermissionGate } from "@/components/auth/PermissionGate";
import { OrcamentoCamposEmbed } from "@/features/orcamento/components/OrcamentoCamposPanel";
import { OrcamentoCotaHeaderButton } from "./OrcamentoCotaHeaderButton";
import { OsOriginalFilesPanel } from "@/features/os/components/OsOriginalFilesPanel";
import { homeTestIds } from "@/lib/testId";

export type GerenciaSectionId =
  | "solicitante"
  | "ordem"
  | "entrega"
  | "tecnicos"
  | "material"
  | "elementos"
  | "custos";

export const GERENCIA_SECTIONS: { id: GerenciaSectionId; label: string }[] = [
  { id: "solicitante", label: "Solicitante" },
  { id: "ordem", label: "Ordem de Produção" },
  { id: "material", label: "Material" },
  { id: "elementos", label: "Elementos Gráficos" },
  { id: "entrega", label: "Entrega" },
  { id: "tecnicos", label: "Detalhes Técnicos" },
  { id: "custos", label: "Cota e Orçamento" },
];

/** Nav do modal: Elementos Gráficos entra na aba Material. */
export const GERENCIA_MODAL_SECTIONS = GERENCIA_SECTIONS.filter(
  (item) => item.id !== "elementos",
);

/** page = layout original da gerência; modal = grade 12 densa */
export type GerenciaSectionLayout = "page" | "modal";

export interface GerenciaSectionProps {
  form: GerenciaFormState;
  update: GerenciaFormUpdater;
  readOnly: boolean;
  layout?: GerenciaSectionLayout;
  categorias: string[];
  produtos: string[];
  maquinas: string[];
  papeis: string[];
  cores: string[];
  formatos: FormatoLookupItem[];
  formasEntrega: string[];
  responsaveisGrafica: string[];
  acabamentos: AcabamentoCatalogItem[];
  techSpec: TechSpec;
  onTechSpecChange: (spec: TechSpec, meta?: TechSpecChangeMeta) => void;
  deputyPhoto?: string | null;
  onSolicitanteBlur?: () => void;
  onChangePhoto?: (file: File) => void;
  photoUploading?: boolean;
  /** Tipos de mídia exibidos (padrão + legados gravados na OS). */
  midiaTiposDisponiveis?: readonly string[];
  /** false quando a leitura das mídias falhou (campos bloqueados). */
  midiaCarregada?: boolean;
  /** A OS já foi salva e pode ter pastas próprias na rede. */
  osPersistida?: boolean;
  /** Aviso "OS alterada no Access" (componentes atualizados com os dados do Access). */
  especificacaoAviso?: EspecificacaoAviso | null;
  onDismissEspecificacaoAviso?: () => void;
}

function set<K extends keyof GerenciaFormState>(
  update: GerenciaFormUpdater,
  key: K,
  value: GerenciaFormState[K],
) {
  update({ [key]: value } as Partial<GerenciaFormState>);
}

function setModelos(
  update: GerenciaFormUpdater,
  value: string,
  techSpec: TechSpec,
) {
  update((prev) => {
    const merged = { ...prev, val_modelos: value };
    const opts = { techSpec };
    const withCalcs = { ...merged, ...recalculateGerenciaCalcs(merged, opts) };
    return { ...withCalcs, ...patchTiragemMaximaFromCota(withCalcs, opts) };
  });
}

function setFormato(
  update: GerenciaFormUpdater,
  formato: string,
  formatosLookup: FormatoLookupItem[],
) {
  update((prev) => {
    const merged = {
      ...prev,
      ...patchFormatoDimensions(prev, formato, formatosLookup),
    };
    const withCalcs = { ...merged, ...recalculateGerenciaCalcs(merged, { refreshCoef: true }) };
    return { ...withCalcs, ...patchTiragemMaximaFromCota(withCalcs) };
  });
}

function setDimensoes(
  update: GerenciaFormUpdater,
  patch: { calc_altura?: string; calc_largura?: string },
  formatosLookup: FormatoLookupItem[],
) {
  update((prev) => {
    const merged = {
      ...prev,
      ...patchFormatoFromDimensions(prev, patch, formatosLookup),
    };
    const withCalcs = { ...merged, ...recalculateGerenciaCalcs(merged, { refreshCoef: true }) };
    return { ...withCalcs, ...patchTiragemMaximaFromCota(withCalcs) };
  });
}

function optionsWithCurrent(items: string[], current: string): string[] {
  const value = current.trim();
  if (!value || items.includes(value)) return items;
  return [value, ...items];
}

function SelectOptions({
  items,
  placeholder = "Selecione...",
  current = "",
}: {
  items: string[];
  placeholder?: string;
  current?: string;
}) {
  const list = optionsWithCurrent(items, current);
  return (
    <>
      <option value="">{placeholder}</option>
      {list.map((item) => (
        <option key={item} value={item}>
          {item}
        </option>
      ))}
    </>
  );
}

function SuggestInput({
  listId,
  value,
  items,
  readOnly,
  onChange,
  ariaLabel,
}: {
  listId: string;
  value: string;
  items: string[];
  readOnly: boolean;
  onChange: (value: string) => void;
  ariaLabel: string;
}) {
  const options = optionsWithCurrent(items, value);
  return (
    <>
      <input
        readOnly={readOnly}
        list={listId}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="Selecione ou digite..."
        className={gerenciaInputClass}
        aria-label={ariaLabel}
        data-testid={homeTestIds.gerenciaField(ariaLabel)}
      />
      <datalist id={listId}>
        {options.map((item) => (
          <option key={item} value={item} />
        ))}
      </datalist>
    </>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  if (parts.length === 1) return parts[0].charAt(0).toUpperCase();
  return `${parts[0].charAt(0)}${parts[parts.length - 1].charAt(0)}`.toUpperCase();
}

/** Grade 12 do modal — filhos usam col-span-*. */
function ModalGrid({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("grid grid-cols-12 gap-x-3 gap-y-2.5", className)}>
      {children}
    </div>
  );
}

function PhotoBox({
  deputyPhoto,
  name,
  className,
  /** No modal: só o frame (slot pai já tem aspect 3:4 + altura). */
  fillHeight = false,
  onChangePhoto,
  photoUploading = false,
}: {
  deputyPhoto?: string | null;
  name: string;
  className?: string;
  fillHeight?: boolean;
  onChangePhoto?: (file: File) => void;
  photoUploading?: boolean;
}) {
  const fileRef = useRef<HTMLInputElement>(null);
  const canChange = Boolean(onChangePhoto);

  const frame = (
    <div
      className={cn(
        "relative flex items-center justify-center overflow-hidden rounded-md border border-slate-200 bg-slate-100 font-bold text-secondary-blue",
        fillHeight
          ? cn("min-h-0 w-full flex-1 text-2xl", canChange ? "" : "size-full")
          : "aspect-[3/4] w-full max-w-[7.5rem] text-lg",
      )}
    >
      {deputyPhoto ? (
        <img
          src={deputyPhoto}
          alt=""
          className="size-full object-cover object-top"
        />
      ) : name ? (
        initials(name)
      ) : (
        <User
          className={cn("text-slate-400", fillHeight ? "size-14" : "size-10")}
          aria-hidden
        />
      )}
      {fillHeight && !canChange ? (
        <span className="absolute inset-x-0 bottom-0 bg-black/45 py-0.5 text-center text-[0.6rem] font-semibold uppercase tracking-wide text-white">
          Foto
        </span>
      ) : null}
    </div>
  );

  const changeControl = canChange ? (
    <>
      <input
        ref={fileRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        aria-hidden
        tabIndex={-1}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) onChangePhoto?.(file);
        }}
      />
      <button
        type="button"
        disabled={photoUploading}
        onClick={() => fileRef.current?.click()}
        className="mt-1 w-full shrink-0 rounded border border-slate-200 bg-white px-1 py-0.5 text-[0.6rem] font-semibold uppercase tracking-wide text-slate-600 hover:bg-slate-50 disabled:opacity-60"
      >
        {photoUploading ? "Salvando…" : "Alterar"}
      </button>
    </>
  ) : null;

  if (fillHeight) {
    return (
      <div className={cn("flex size-full flex-col", className)}>
        {frame}
        {changeControl}
      </div>
    );
  }

  return (
    <div className={cn("flex flex-col items-center", className)}>
      {frame}
      {changeControl ?? (
        <span className="mt-1 text-center text-[0.6rem] font-semibold uppercase tracking-wide text-slate-400">
          Foto
        </span>
      )}
    </div>
  );
}

export function GerenciaSolicitanteSection({
  form,
  update,
  readOnly,
  layout = "page",
  categorias,
  deputyPhoto,
  onSolicitanteBlur,
  onChangePhoto,
  photoUploading,
}: Pick<
  GerenciaSectionProps,
  | "form"
  | "update"
  | "readOnly"
  | "layout"
  | "categorias"
  | "deputyPhoto"
  | "onSolicitanteBlur"
  | "onChangePhoto"
  | "photoUploading"
>) {
  const ro = readOnly;
  const fieldsRef = useRef<HTMLDivElement>(null);
  const [photoBox, setPhotoBox] = useState<{ h: number; w: number }>({
    h: 0,
    w: 0,
  });

  useLayoutEffect(() => {
    if (layout !== "modal") return;
    const el = fieldsRef.current;
    if (!el) return;

    const sync = () => {
      const h = el.getBoundingClientRect().height;
      if (h <= 0) return;
      setPhotoBox({ h, w: h * (3 / 4) });
    };

    sync();
    const roObs = new ResizeObserver(sync);
    roObs.observe(el);
    return () => roObs.disconnect();
  }, [layout]);

  if (layout === "modal") {
    return (
      <div className="space-y-3">
        <div className="flex items-start gap-4">
          <div ref={fieldsRef} className="min-w-0 flex-1">
            <ModalGrid>
              <Field label="Categoria" className="col-span-7">
                <select
                  disabled={ro}
                  value={form.req_categoria}
                  onChange={(e) =>
                    update((prev) => {
                      const merged = { ...prev, req_categoria: e.target.value };
                      const withCalcs = {
                        ...merged,
                        ...recalculateGerenciaCalcs(merged),
                      };
                      return {
                        ...withCalcs,
                        ...patchTiragemMaximaFromCota(withCalcs),
                      };
                    })
                  }
                  className={gerenciaInputClass}
                >
                  <SelectOptions items={categorias} />
                </select>
              </Field>
              <Field label="Cód. Req." className="col-span-5">
                <input
                  readOnly={ro}
                  value={form.req_codigo}
                  onChange={(e) => set(update, "req_codigo", e.target.value)}
                  className={gerenciaInputClass}
                />
              </Field>

              <Field label="Solicitante" className="col-span-12">
                <input
                  readOnly={ro}
                  value={form.req_solicitante}
                  onChange={(e) =>
                    set(update, "req_solicitante", e.target.value)
                  }
                  onBlur={onSolicitanteBlur}
                  className={gerenciaInputClass}
                />
              </Field>

              <Field label="Órgão Interessado" className="col-span-12">
                <input
                  readOnly={ro}
                  value={form.req_orgao_interessado}
                  onChange={(e) =>
                    set(update, "req_orgao_interessado", e.target.value)
                  }
                  className={gerenciaInputClass}
                />
              </Field>

              <Field label="Titular" className="col-span-6">
                <input
                  readOnly={ro}
                  value={form.req_titular}
                  onChange={(e) => set(update, "req_titular", e.target.value)}
                  className={gerenciaInputClass}
                />
              </Field>
              <Field label="Sigla" className="col-span-3">
                <input
                  readOnly={ro}
                  value={form.req_sigla}
                  onChange={(e) => set(update, "req_sigla", e.target.value)}
                  className={gerenciaInputClass}
                />
              </Field>
              <Field label="Gabinete" className="col-span-3">
                <input
                  readOnly={ro}
                  value={form.req_gabinete}
                  onChange={(e) => set(update, "req_gabinete", e.target.value)}
                  className={gerenciaInputClass}
                />
              </Field>
            </ModalGrid>
          </div>

          <div
            className="shrink-0 overflow-hidden"
            style={
              photoBox.h > 0
                ? { height: photoBox.h, width: photoBox.w }
                : { width: "7.5rem", alignSelf: "stretch", minHeight: "10rem" }
            }
          >
            <PhotoBox
              deputyPhoto={deputyPhoto}
              name={form.req_solicitante}
              fillHeight
              onChangePhoto={onChangePhoto}
              photoUploading={photoUploading}
            />
          </div>
        </div>

        <div className="border-t border-dashed border-slate-200 pt-2.5">
          <p className="mb-2 text-xs font-semibold text-primary-green">
            Endereço / Contato
          </p>
          <ModalGrid>
            <Field label="Andar" className="col-span-2">
              <input
                readOnly={ro}
                value={form.req_andar}
                onChange={(e) => set(update, "req_andar", e.target.value)}
                className={gerenciaInputClass}
              />
            </Field>
            <Field label="Local" className="col-span-6">
              <input
                readOnly={ro}
                value={form.req_local}
                onChange={(e) => set(update, "req_local", e.target.value)}
                className={gerenciaInputClass}
              />
            </Field>
            <Field label="Ramal" className="col-span-4">
              <input
                readOnly={ro}
                value={form.req_ramal}
                onChange={(e) => set(update, "req_ramal", e.target.value)}
                className={gerenciaInputClass}
              />
            </Field>
          </ModalGrid>
        </div>
      </div>
    );
  }

  const compact = true;
  const inputCls = gerenciaInputCompactClass;
  return (
    <GerenciaPanel title="Informações do Solicitante" bodyClassName="p-2.5">
      <div className="flex items-center gap-2.5">
        <div className="min-w-0 flex-1 space-y-1.5">
          <Row compact className="grid-cols-1 sm:grid-cols-2">
            <Field label="Categoria" compact>
              <select
                disabled={ro}
                value={form.req_categoria}
                onChange={(e) =>
                  update((prev) => {
                    const merged = { ...prev, req_categoria: e.target.value };
                    const withCalcs = {
                      ...merged,
                      ...recalculateGerenciaCalcs(merged),
                    };
                    return {
                      ...withCalcs,
                      ...patchTiragemMaximaFromCota(withCalcs),
                    };
                  })
                }
                className={inputCls}
              >
                <SelectOptions items={categorias} />
              </select>
            </Field>
            <Field label="Cód. Req." compact>
              <input
                readOnly={ro}
                value={form.req_codigo}
                onChange={(e) => set(update, "req_codigo", e.target.value)}
                className={inputCls}
              />
            </Field>
          </Row>
          <Field label="Solicitante" compact>
            <input
              readOnly={ro}
              value={form.req_solicitante}
              onChange={(e) => set(update, "req_solicitante", e.target.value)}
              onBlur={onSolicitanteBlur}
              className={inputCls}
            />
          </Field>
          <Field label="Órgão Interessado" compact>
            <input
              readOnly={ro}
              value={form.req_orgao_interessado}
              onChange={(e) =>
                set(update, "req_orgao_interessado", e.target.value)
              }
              className={inputCls}
            />
          </Field>
          <Row compact className="grid-cols-1 sm:grid-cols-[2fr_1fr]">
            <Field label="Titular" compact>
              <input
                readOnly={ro}
                value={form.req_titular}
                onChange={(e) => set(update, "req_titular", e.target.value)}
                className={inputCls}
              />
            </Field>
            <Field label="Sigla" compact>
              <input
                readOnly={ro}
                value={form.req_sigla}
                onChange={(e) => set(update, "req_sigla", e.target.value)}
                className={inputCls}
              />
            </Field>
          </Row>
          <Field label="Gabinete" compact>
            <input
              readOnly={ro}
              value={form.req_gabinete}
              onChange={(e) => set(update, "req_gabinete", e.target.value)}
              className={inputCls}
            />
          </Field>
          <div className="border-t border-dashed border-slate-200 pt-1.5">
            <p className="mb-1 text-[0.65rem] font-semibold text-primary-green">
              Endereço / Contato
            </p>
            <Row compact className="grid-cols-1 sm:grid-cols-3">
              <Field label="Andar" compact>
                <input
                  readOnly={ro}
                  value={form.req_andar}
                  onChange={(e) => set(update, "req_andar", e.target.value)}
                  className={inputCls}
                />
              </Field>
              <Field label="Local" compact>
                <input
                  readOnly={ro}
                  value={form.req_local}
                  onChange={(e) => set(update, "req_local", e.target.value)}
                  className={inputCls}
                />
              </Field>
              <Field label="Ramal" compact>
                <input
                  readOnly={ro}
                  value={form.req_ramal}
                  onChange={(e) => set(update, "req_ramal", e.target.value)}
                  className={inputCls}
                />
              </Field>
            </Row>
          </div>
        </div>
        <PhotoBox
          deputyPhoto={deputyPhoto}
          name={form.req_solicitante}
          className="w-[9rem] shrink-0"
        />
      </div>
    </GerenciaPanel>
  );
}

export function GerenciaOrdemSection({
  form,
  update,
  readOnly,
  layout = "page",
}: Pick<GerenciaSectionProps, "form" | "update" | "readOnly" | "layout">) {
  const ro = readOnly;

  if (layout === "modal") {
    return (
      <ModalGrid>
        <Field label="OS / Ano" className="col-span-6">
          <div className="mt-1 flex items-center gap-1">
            <input
              readOnly
              value={form.op_os}
              placeholder="0000"
              className={cn(gerenciaInputClass, "mt-0 text-center")}
            />
            <span className="font-bold text-slate-500">/</span>
            <input
              readOnly
              value={form.op_ano}
              placeholder="AAAA"
              className={cn(gerenciaInputClass, "mt-0 text-center")}
            />
          </div>
        </Field>
        <Field label="Data Entrada" className="col-span-6">
          <input
            type="date"
            readOnly={ro}
            value={form.op_data_entrada}
            onChange={(e) => set(update, "op_data_entrada", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>

        <Field label="Título da Obra" className="col-span-12">
          <input
            readOnly={ro}
            value={form.val_titulo}
            onChange={(e) => set(update, "val_titulo", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>

        <Field label="Processo" className="col-span-6">
          <input
            readOnly={ro}
            value={form.op_processo}
            onChange={(e) => set(update, "op_processo", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>
        <Field label="Com. Serviço" className="col-span-6">
          <input
            readOnly={ro}
            value={form.op_cs}
            onChange={(e) => set(update, "op_cs", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>
      </ModalGrid>
    );
  }

  return (
    <GerenciaPanel title="Ordem de Produção">
      <div className="flex h-full flex-col gap-2.5">
        <Row className="grid-cols-1 sm:grid-cols-2">
          <Field label="OS / Ano">
            <div className="mt-1 flex items-center gap-1">
              <input
                readOnly
                value={form.op_os}
                placeholder="0000"
                className={cn(gerenciaInputClass, "mt-0 text-center")}
              />
              <span className="font-bold text-slate-500">/</span>
              <input
                readOnly
                value={form.op_ano}
                placeholder="AAAA"
                className={cn(gerenciaInputClass, "mt-0 text-center")}
              />
            </div>
          </Field>
          <Field label="Data Entrada">
            <input
              type="date"
              readOnly={ro}
              value={form.op_data_entrada}
              onChange={(e) => set(update, "op_data_entrada", e.target.value)}
              className={gerenciaInputClass}
            />
          </Field>
        </Row>
        <Field label="Título da Obra">
          <input
            readOnly={ro}
            value={form.val_titulo}
            onChange={(e) => set(update, "val_titulo", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>
        <Row className="grid-cols-1 sm:grid-cols-2">
          <Field label="Processo">
            <input
              readOnly={ro}
              value={form.op_processo}
              onChange={(e) => set(update, "op_processo", e.target.value)}
              className={gerenciaInputClass}
            />
          </Field>
          <Field label="Com. Serviço">
            <input
              readOnly={ro}
              value={form.op_cs}
              onChange={(e) => set(update, "op_cs", e.target.value)}
              className={gerenciaInputClass}
            />
          </Field>
        </Row>
      </div>
    </GerenciaPanel>
  );
}

export function GerenciaEntregaSection({
  form,
  update,
  readOnly,
  layout = "page",
  formasEntrega,
  responsaveisGrafica,
}: Pick<
  GerenciaSectionProps,
  | "form"
  | "update"
  | "readOnly"
  | "layout"
  | "formasEntrega"
  | "responsaveisGrafica"
>) {
  const ro = readOnly;
  const turnos = optionsWithCurrent([...TURNO_GERENCIA], form.val_turno);
  const dataEntregaRequired = isEntregaDataRequired(form.val_prioridade);

  if (layout === "modal") {
    return (
      <ModalGrid>
        <Field label="Prioridade" className="col-span-12">
          <select
            disabled={ro}
            value={form.val_prioridade}
            onChange={(e) => set(update, "val_prioridade", e.target.value)}
            className={gerenciaInputClass}
          >
            {PRIORIDADE_GERENCIA.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Data Entrega" className="col-span-6" required={dataEntregaRequired}>
          <input
            type="date"
            readOnly={ro}
            required={dataEntregaRequired}
            aria-required={dataEntregaRequired}
            value={form.val_data}
            onChange={(e) => set(update, "val_data", e.target.value)}
            className={gerenciaInputClass}
          />
        </Field>
        <Field label="Turno" className="col-span-6">
          <select
            disabled={ro}
            value={form.val_turno}
            onChange={(e) => set(update, "val_turno", e.target.value)}
            className={gerenciaInputClass}
          >
            <SelectOptions items={turnos} current={form.val_turno} />
          </select>
        </Field>
        <Field label="Responsável na Gráfica" className="col-span-6">
          <SuggestInput
            listId={`gerencia-resp-grafica-${layout}`}
            value={form.val_resp_grafica}
            items={responsaveisGrafica}
            readOnly={ro}
            onChange={(v) => set(update, "val_resp_grafica", v)}
            ariaLabel="Responsável na Gráfica"
          />
        </Field>
        <Field label="Forma de entrega" className="col-span-6">
          <select
            disabled={ro}
            value={form.val_forma_entrega}
            onChange={(e) => set(update, "val_forma_entrega", e.target.value)}
            className={gerenciaInputClass}
          >
            <SelectOptions
              items={formasEntrega}
              current={form.val_forma_entrega}
            />
          </select>
        </Field>
        <Field label="Contato" className="col-span-12">
          <textarea
            readOnly={ro}
            rows={textareaRows("txt_contato", 3)}
            value={form.txt_contato}
            onChange={(e) => set(update, "txt_contato", e.target.value)}
            className={cn(gerenciaInputClass, "min-h-[4.5rem] resize-y")}
          />
        </Field>
      </ModalGrid>
    );
  }

  return (
    <GerenciaPanel title="Entrega">
      <div className="flex h-full flex-col gap-2.5">
        <Field label="Prioridade">
          <select
            disabled={ro}
            value={form.val_prioridade}
            onChange={(e) => set(update, "val_prioridade", e.target.value)}
            className={gerenciaInputClass}
          >
            {PRIORIDADE_GERENCIA.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </Field>
        <Row className="grid-cols-1 sm:grid-cols-2">
          <Field label="Data Entrega" required={dataEntregaRequired}>
            <input
              type="date"
              readOnly={ro}
              required={dataEntregaRequired}
              aria-required={dataEntregaRequired}
              value={form.val_data}
              onChange={(e) => set(update, "val_data", e.target.value)}
              className={gerenciaInputClass}
            />
          </Field>
          <Field label="Turno">
            <select
              disabled={ro}
              value={form.val_turno}
              onChange={(e) => set(update, "val_turno", e.target.value)}
              className={gerenciaInputClass}
            >
              <SelectOptions items={turnos} current={form.val_turno} />
            </select>
          </Field>
        </Row>
        <Field label="Responsável na Gráfica">
          <SuggestInput
            listId={`gerencia-resp-grafica-${layout}`}
            value={form.val_resp_grafica}
            items={responsaveisGrafica}
            readOnly={ro}
            onChange={(v) => set(update, "val_resp_grafica", v)}
            ariaLabel="Responsável na Gráfica"
          />
        </Field>
        <Field label="Forma de entrega">
          <select
            disabled={ro}
            value={form.val_forma_entrega}
            onChange={(e) => set(update, "val_forma_entrega", e.target.value)}
            className={gerenciaInputClass}
          >
            <SelectOptions
              items={formasEntrega}
              current={form.val_forma_entrega}
            />
          </select>
        </Field>
        <Field label="Contato">
          <textarea
            readOnly={ro}
            rows={4}
            value={form.txt_contato}
            onChange={(e) => set(update, "txt_contato", e.target.value)}
            className={cn(gerenciaInputClass, "min-h-[72px] resize-y")}
          />
        </Field>
      </div>
    </GerenciaPanel>
  );
}

export function GerenciaTecnicosSection({
  form,
  update,
  readOnly,
  layout = "page",
  produtos,
  maquinas,
  papeis,
  cores,
  formatos,
  acabamentos,
  techSpec,
  onTechSpecChange,
  especificacaoAviso,
  onDismissEspecificacaoAviso,
}: Omit<GerenciaSectionProps, "categorias" | "deputyPhoto" | "onSolicitanteBlur">) {
  const ro = readOnly;
  /** Produto com capa abre as abas Capa + Miolo; sem capa, Arquivo (só enquanto vazias). */
  const setProduto = (produto: string) => {
    set(update, "val_produto", produto);
    const padrao = componentesPadraoParaProduto(techSpec, produto);
    if (padrao) onTechSpecChange(padrao);
  };
  const [acabamentoRef, obsRef] = useSyncedTextareaHeight(2, [
    form.txt_acabamento,
    form.txt_obs,
    layout,
  ]);

  const componentes = (
    <>
    <EspecificacaoAccessBanner
      aviso={especificacaoAviso}
      onDismiss={onDismissEspecificacaoAviso}
    />
    <TrabalhoComponentes
      spec={techSpec}
      totalPaginas={form.val_pgs}
      onChange={onTechSpecChange}
      readOnly={ro}
      maquinas={maquinas}
      papeis={papeis}
      cores={cores}
      acabamentos={acabamentos}
      formatos={formatos}
      formatoOs={form.val_formato}
    />
    </>
  );

  // Acabamentos do produto como um todo (lombada automática entra aqui).
  // Texto livre já existente no banco (memo do Access) fica só no campo abaixo.
  const gerais = techSpec.acabamentosGerais ?? [];
  const isDoProduto = (a: TechSpecAcabamento) => a.catalog_id != null || Boolean(a.auto);
  const acabamentosProduto = gerais.filter(isDoProduto);
  const setAcabamentosProduto = (next: TechSpecAcabamento[]) =>
    onTechSpecChange({
      ...techSpec,
      acabamentosGerais: [...gerais.filter((a) => !isDoProduto(a)), ...next],
    });

  const acabamentosOs = (
    <div className="block min-w-0">
      <div className="mb-1 flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
        <span className={gerenciaLabelClass}>Acabamentos</span>
        <AcabamentosCell
          variant="inline"
          selected={acabamentosProduto}
          catalog={acabamentos}
          readOnly={ro}
          onChange={setAcabamentosProduto}
          techSpec={techSpec}
          ariaLabel="Acabamentos do produto"
          addLabel="Adicionar acabamento do produto"
        />
      </div>
      <textarea
        ref={acabamentoRef}
        readOnly={ro}
        rows={layout === "modal" ? textareaRows("txt_acabamento", 3) : 4}
        value={form.txt_acabamento}
        onChange={(e) => set(update, "txt_acabamento", e.target.value)}
        className={cn(
          gerenciaInputClass,
          "resize-none overflow-hidden",
          layout === "modal" ? "min-h-[4.5rem]" : "min-h-[72px]",
        )}
        aria-label="Acabamentos"
        data-testid={homeTestIds.gerenciaField("Acabamentos")}
      />
    </div>
  );

  const obsField = (
    <Field label="Obs">
      <textarea
        ref={obsRef}
        readOnly={ro}
        rows={layout === "modal" ? textareaRows("txt_obs", 3) : 4}
        value={form.txt_obs}
        onChange={(e) => set(update, "txt_obs", e.target.value)}
        className={cn(
          gerenciaInputClass,
          "resize-none overflow-hidden",
          layout === "modal" ? "min-h-[4.5rem]" : "min-h-[72px]",
        )}
        aria-label="Obs"
      />
    </Field>
  );

  const formatoField = (
    <FormatoCombobox
      value={form.val_formato}
      formatos={formatos}
      readOnly={ro}
      onChange={(v) => setFormato(update, v, formatos)}
    />
  );

  const alturaField = (
    <input
      type="number"
      min={0}
      step="0.1"
      readOnly={ro}
      value={form.calc_altura}
      onChange={(e) =>
        setDimensoes(update, { calc_altura: e.target.value }, formatos)
      }
      className={gerenciaInputClass}
    />
  );

  const larguraField = (
    <input
      type="number"
      min={0}
      step="0.1"
      readOnly={ro}
      value={form.calc_largura}
      onChange={(e) =>
        setDimensoes(update, { calc_largura: e.target.value }, formatos)
      }
      className={gerenciaInputClass}
    />
  );

  if (layout === "modal") {
    return (
      <div className="space-y-3">
        <ModalGrid>
          <Field label="Produto" className="col-span-3">
            <select
              disabled={ro}
              value={form.val_produto}
              onChange={(e) => setProduto(e.target.value)}
              className={gerenciaInputClass}
            >
              <SelectOptions items={produtos} />
            </select>
          </Field>
          <Field label="Qt. Modelos" className="col-span-2">
            <input
              readOnly={ro}
              value={form.val_modelos}
              onChange={(e) => setModelos(update, e.target.value, techSpec)}
              className={gerenciaInputClass}
            />
          </Field>
          <Field label="Formato" className="col-span-3">
            {formatoField}
          </Field>
          <Field label="Altura (mm)" className="col-span-2">
            {alturaField}
          </Field>
          <Field label="Largura (mm)" className="col-span-2">
            {larguraField}
          </Field>
        </ModalGrid>

        {componentes}

        <ModalGrid>
          <div className="col-span-6">{acabamentosOs}</div>
          <div className="col-span-6">{obsField}</div>
        </ModalGrid>
      </div>
    );
  }

  return (
    <GerenciaPanel
      title="Detalhes Técnicos"
      className="min-[1900px]:col-start-2 min-[1900px]:row-span-2 min-[1900px]:row-start-1"
    >
      <div className="space-y-3">
        <Row className="grid-cols-5">
          <Field label="Produto">
            <select
              disabled={ro}
              value={form.val_produto}
              onChange={(e) => setProduto(e.target.value)}
              className={gerenciaInputClass}
            >
              <SelectOptions items={produtos} />
            </select>
          </Field>
          <Field label="Qt. Modelos">
            <input
              readOnly={ro}
              value={form.val_modelos}
              onChange={(e) => setModelos(update, e.target.value, techSpec)}
              className={gerenciaInputClass}
            />
          </Field>
          <Field label="Formato">{formatoField}</Field>
          <Field label="Altura (mm)">{alturaField}</Field>
          <Field label="Largura (mm)">{larguraField}</Field>
        </Row>

        {componentes}

        <Row className="grid-cols-1 sm:grid-cols-2">
          {acabamentosOs}
          {obsField}
        </Row>
      </div>
    </GerenciaPanel>
  );
}

type MaterialCheckKey =
  | "el_brasao"
  | "el_timbre"
  | "el_arte"
  | "el_assinatura"
  | "mat_amostra"
  | "mat_fotolito"
  | "mat_dobra"
  | "mat_original";

const ELEMENTOS_ITEMS: { id: MaterialCheckKey; label: string }[] = [
  { id: "el_brasao", label: "Brasão" },
  { id: "el_timbre", label: "Timbre" },
  { id: "el_arte", label: "Arte Gab." },
  { id: "el_assinatura", label: "Assinatura" },
];

const MATERIAL_ITEMS: { id: MaterialCheckKey; label: string }[] = [
  { id: "mat_amostra", label: "Amostra" },
  { id: "mat_fotolito", label: "Fotolito" },
  { id: "mat_dobra", label: "Mod. Dobra" },
  { id: "mat_original", label: "Prova Imp." },
];

type MidiaSectionProps = Pick<
  GerenciaSectionProps,
  | "form"
  | "update"
  | "readOnly"
  | "layout"
  | "midiaTiposDisponiveis"
  | "midiaCarregada"
  | "osPersistida"
>;

/** Checkboxes de tabMidiaDigital (um por tipo) + observação única abaixo. */
function GerenciaMidiaFields({
  form,
  update,
  readOnly,
  tiposDisponiveis = MIDIA_TIPOS_PADRAO,
  carregada = true,
  boxed = false,
}: {
  form: GerenciaFormState;
  update: GerenciaFormUpdater;
  readOnly: boolean;
  tiposDisponiveis?: readonly string[];
  carregada?: boolean;
  boxed?: boolean;
}) {
  const ro = readOnly || !carregada;
  const tipos = ordenarMidiaTipos(
    [...tiposDisponiveis, ...form.midia_tipos],
    tiposDisponiveis,
  );
  return (
    <div className="flex flex-col gap-1.5">
      {!carregada ? (
        <p
          role="status"
          className="rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] text-amber-800"
        >
          Mídias indisponíveis no momento (MDB inacessível); elas não serão alteradas ao salvar.
        </p>
      ) : null}
      <div className="grid grid-cols-2 gap-1">
        {tipos.map((tipo) => {
          const id = midiaCheckboxId(tipo);
          const legado = !(MIDIA_TIPOS_PADRAO as readonly string[]).includes(tipo);
          return (
            <CheckRow
              key={tipo}
              id={id}
              label={legado ? `${tipo} (antigo)` : tipo}
              checked={form.midia_tipos.includes(tipo)}
              readOnly={ro}
              onChange={(v) =>
                update((prev) => ({
                  midia_tipos: toggleMidiaTipo(
                    prev.midia_tipos,
                    tipo,
                    v,
                    tiposDisponiveis,
                  ),
                }))
              }
              boxed={boxed}
              compact
            />
          );
        })}
      </div>
      <Field label="Obs. da mídia">
        <textarea
          id="midia_obs"
          readOnly={ro}
          rows={2}
          placeholder="Ex.: arquivos em PDF, pasta X..."
          value={form.midia_obs}
          onChange={(e) => set(update, "midia_obs", e.target.value)}
          className={cn(gerenciaInputClass, "min-h-[2.75rem] resize-y")}
          data-testid={homeTestIds.gerenciaField("midia_obs")}
        />
      </Field>
    </div>
  );
}

export function GerenciaMidiaSection({
  form,
  update,
  readOnly,
  midiaTiposDisponiveis,
  midiaCarregada,
}: MidiaSectionProps) {
  return (
    <GerenciaPanel title="Mídia Digital" bodyClassName="p-2.5">
      <GerenciaMidiaFields
        form={form}
        update={update}
        readOnly={readOnly}
        tiposDisponiveis={midiaTiposDisponiveis}
        carregada={midiaCarregada}
      />
    </GerenciaPanel>
  );
}

export function GerenciaMaterialSection({
  form,
  update,
  readOnly,
  layout = "page",
  midiaTiposDisponiveis,
  midiaCarregada,
  osPersistida = true,
}: MidiaSectionProps) {
  const ro = readOnly;

  if (layout === "modal") {
    const ano = Number.parseInt(form.op_ano, 10);
    const osId = Number.parseInt(form.op_os, 10);
    return (
      <div className="flex min-h-0 flex-1 flex-col gap-3">
        <div className="grid shrink-0 grid-cols-2 gap-3 lg:grid-cols-[8.5rem_8.5rem_minmax(0,1.35fr)_minmax(0,1fr)]">
          <div data-testid={homeTestIds.gerenciaField("bloco_elementos")}>
            <p className="mb-1 text-xs font-semibold text-slate-600">
              Elementos gráficos
            </p>
            <div className="flex flex-col gap-1">
              {ELEMENTOS_ITEMS.map((item) => (
                <CheckRow
                  key={item.id}
                  id={item.id}
                  label={item.label}
                  checked={form[item.id]}
                  readOnly={ro}
                  onChange={(v) => set(update, item.id, v)}
                  boxed
                  compact
                />
              ))}
            </div>
          </div>
          <div data-testid={homeTestIds.gerenciaField("bloco_material")}>
            <p className="mb-1 text-xs font-semibold text-slate-600">
              Material entregue
            </p>
            <div className="flex flex-col gap-1">
              {MATERIAL_ITEMS.map((item) => (
                <CheckRow
                  key={item.id}
                  id={item.id}
                  label={item.label}
                  checked={form[item.id]}
                  readOnly={ro}
                  onChange={(v) => set(update, item.id, v)}
                  boxed
                  compact
                />
              ))}
            </div>
          </div>
          <div data-testid={homeTestIds.gerenciaField("bloco_midia")}>
            <p className="mb-1 text-xs font-semibold text-slate-600">
              Mídia digital
            </p>
            <GerenciaMidiaFields
              form={form}
              update={update}
              readOnly={ro}
              tiposDisponiveis={midiaTiposDisponiveis}
              carregada={midiaCarregada}
              boxed
            />
          </div>
          <Field label="Insumos Fornecidos" className="col-span-2 lg:col-span-1">
            <textarea
              readOnly={ro}
              rows={textareaRows("mat_insumos", 4)}
              placeholder="Descreva os insumos..."
              value={form.mat_insumos}
              onChange={(e) => set(update, "mat_insumos", e.target.value)}
              className={cn(gerenciaInputClass, "min-h-[5.5rem] resize-y")}
            />
          </Field>
        </div>
        <OsOriginalFilesPanel
          ano={osPersistida && Number.isFinite(ano) ? ano : null}
          osId={osPersistida && Number.isFinite(osId) ? osId : null}
        />
      </div>
    );
  }

  return (
    <GerenciaPanel
      title="Material Entregue"
      className="h-full min-h-0"
      bodyClassName="flex min-h-0 flex-1 flex-col gap-1.5 p-2.5"
    >
      <div className="grid shrink-0 grid-cols-2 gap-1.5">
        <CheckRow
          id="mat_amostra"
          label="Amostra"
          checked={form.mat_amostra}
          readOnly={ro}
          onChange={(v) => set(update, "mat_amostra", v)}
        />
        <CheckRow
          id="mat_fotolito"
          label="Fotolito"
          checked={form.mat_fotolito}
          readOnly={ro}
          onChange={(v) => set(update, "mat_fotolito", v)}
        />
        <CheckRow
          id="mat_dobra"
          label="Mod. Dobra"
          checked={form.mat_dobra}
          readOnly={ro}
          onChange={(v) => set(update, "mat_dobra", v)}
        />
        <CheckRow
          id="mat_original"
          label="Prova Imp."
          checked={form.mat_original}
          readOnly={ro}
          onChange={(v) => set(update, "mat_original", v)}
        />
      </div>
      <Field
        label="Insumos Fornecidos"
        className="flex min-h-0 flex-1 flex-col"
      >
        <textarea
          readOnly={ro}
          rows={2}
          placeholder="Descreva os insumos..."
          value={form.mat_insumos}
          onChange={(e) => set(update, "mat_insumos", e.target.value)}
          className={cn(
            gerenciaInputClass,
            "min-h-[3.5rem] flex-1 resize-y",
          )}
        />
      </Field>
    </GerenciaPanel>
  );
}

export function GerenciaElementosSection({
  form,
  update,
  readOnly,
  layout = "page",
}: Pick<GerenciaSectionProps, "form" | "update" | "readOnly" | "layout">) {
  const ro = readOnly;

  if (layout === "modal") {
    return (
      <div className="space-y-2">
        <p className="text-xs text-slate-500">
          Selecione os elementos institucionais:
        </p>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          <ElementCard
            id="el_brasao"
            icon="🛡️"
            label="Brasão"
            checked={form.el_brasao}
            readOnly={ro}
            onChange={(v) => set(update, "el_brasao", v)}
          />
          <ElementCard
            id="el_timbre"
            icon="📝"
            label="Timbre"
            checked={form.el_timbre}
            readOnly={ro}
            onChange={(v) => set(update, "el_timbre", v)}
          />
          <ElementCard
            id="el_arte"
            icon="🎨"
            label="Arte Gab."
            checked={form.el_arte}
            readOnly={ro}
            onChange={(v) => set(update, "el_arte", v)}
          />
          <ElementCard
            id="el_assinatura"
            icon="✍️"
            label="Assinatura"
            checked={form.el_assinatura}
            readOnly={ro}
            onChange={(v) => set(update, "el_assinatura", v)}
          />
        </div>
      </div>
    );
  }

  return (
    <GerenciaPanel title="Elementos Gráficos" bodyClassName="p-2.5">
      <div className="grid grid-cols-2 gap-1.5">
        <CheckRow
          id="el_brasao"
          label="Brasão"
          checked={form.el_brasao}
          readOnly={ro}
          onChange={(v) => set(update, "el_brasao", v)}
        />
        <CheckRow
          id="el_timbre"
          label="Timbre"
          checked={form.el_timbre}
          readOnly={ro}
          onChange={(v) => set(update, "el_timbre", v)}
        />
        <CheckRow
          id="el_arte"
          label="Arte Gab."
          checked={form.el_arte}
          readOnly={ro}
          onChange={(v) => set(update, "el_arte", v)}
        />
        <CheckRow
          id="el_assinatura"
          label="Assinatura"
          checked={form.el_assinatura}
          readOnly={ro}
          onChange={(v) => set(update, "el_assinatura", v)}
        />
      </div>
    </GerenciaPanel>
  );
}

export function GerenciaCustosSection({
  form,
  update,
  readOnly,
  layout = "page",
  techSpec,
}: Pick<
  GerenciaSectionProps,
  "form" | "update" | "readOnly" | "layout" | "techSpec"
>) {
  const body = (
    <CalculosCustosPanel
      form={form}
      update={update}
      techSpec={techSpec}
      readOnly={readOnly}
    />
  );

  if (layout === "modal") {
    return (
      <div className="space-y-4">
        {body}
        <OrcamentoCamposEmbed variant="compact" readOnly />
        <PermissionGate permission="ctx_orcamento">
          <div className="flex justify-end">
            <OrcamentoCotaHeaderButton ano={form.op_ano} osId={form.op_os} />
          </div>
        </PermissionGate>
      </div>
    );
  }
  return (
    <GerenciaPanel
      title="Cota e Orçamento"
      icon={<Calculator className="size-4 text-secondary-blue" aria-hidden />}
      headerRight={
        <OrcamentoCotaHeaderButton ano={form.op_ano} osId={form.op_os} />
      }
    >
      {body}
    </GerenciaPanel>
  );
}

export function renderGerenciaSection(
  sectionId: GerenciaSectionId,
  props: GerenciaSectionProps,
) {
  switch (sectionId) {
    case "solicitante":
      return <GerenciaSolicitanteSection {...props} />;
    case "ordem":
      return <GerenciaOrdemSection {...props} />;
    case "entrega":
      return <GerenciaEntregaSection {...props} />;
    case "tecnicos":
      return <GerenciaTecnicosSection {...props} />;
    case "material":
      return <GerenciaMaterialSection {...props} />;
    case "elementos":
      return <GerenciaElementosSection {...props} />;
    case "custos":
      return <GerenciaCustosSection {...props} />;
    default:
      return null;
  }
}

function CheckRow({
  id,
  label,
  checked,
  readOnly,
  onChange,
  boxed = false,
  compact = false,
}: {
  id: string;
  label: string;
  checked: boolean;
  readOnly: boolean;
  onChange: (v: boolean) => void;
  boxed?: boolean;
  /** Linha baixa e estreita (aba Material do modal / mídia). */
  compact?: boolean;
}) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "flex min-w-0 items-center text-slate-700",
        compact ? "gap-1.5 text-xs leading-tight" : "gap-2 text-sm",
        boxed &&
          (compact
            ? "rounded border border-slate-200 bg-slate-50/80 px-2 py-1"
            : "rounded-md border border-slate-200 bg-slate-50/80 px-3 py-2.5"),
        boxed && checked && "border-primary-green/40 bg-primary-green/5",
        readOnly && "opacity-70",
      )}
    >
      <input
        id={id}
        type="checkbox"
        disabled={readOnly}
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className={cn(
          "shrink-0 rounded border-slate-300",
          compact ? "size-3.5" : "size-4",
        )}
        data-testid={homeTestIds.gerenciaField(id)}
      />
      <span className="min-w-0 truncate" title={label}>
        {label}
      </span>
    </label>
  );
}

function ElementCard({
  id,
  icon,
  label,
  checked,
  readOnly,
  onChange,
}: {
  id: string;
  icon: string;
  label: string;
  checked: boolean;
  readOnly: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label
      htmlFor={id}
      className={cn(
        "flex cursor-pointer flex-col items-center gap-1 rounded-lg border p-2.5 text-center transition",
        checked
          ? "border-primary-green bg-primary-green/5"
          : "border-slate-200 bg-white hover:border-slate-300",
        readOnly && "cursor-not-allowed opacity-70",
      )}
    >
      <input
        id={id}
        type="checkbox"
        className="sr-only"
        disabled={readOnly}
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        data-testid={homeTestIds.gerenciaField(id)}
      />
      <span className="text-lg">{icon}</span>
      <span className="text-xs font-medium">{label}</span>
    </label>
  );
}
