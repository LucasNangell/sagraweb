import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { groupInstances, identityKey, memberMatches, membersForSelection, userKey, type IdentityKind } from "./stationIdentity";
import {
  BookMarked,
  Monitor,
  Settings2,
  Menu,
  X,
  RefreshCw,
  Plus,
  Trash2,
  ChevronDown,
  ArrowRight,
  Bell,
  Check,
  CircleAlert,
  Layers3,
  LoaderCircle,
  Radio,
  Save,
  Search,
  SlidersHorizontal,
  Unplug,
  Users,
} from "lucide-react";
import { ConfigPreview, SettingsSummary } from "./ui";
import DevicesPanel from "./DevicesPanel";
import {
  api,
  ApiError,
  type AppConfig,
  type BoardColumn,
  type ConfigProfile,
  type ConfigProfileAssignment,
  type Instance,
  type StationGroup,
} from "./api";
import {
  CLASSIC_ENTRY_ANIMATIONS,
  clampColumnAnimation,
  clampEntryAnimation,
  visualFromPreset,
} from "./notificationStyle";
import {
  MUTE_SOUND,
  clampColumnSound,
  clampNotificationSound,
  resolveFilterAnimation,
  resolveFilterSound,
  type LetreiroSound,
} from "./notificationSounds";
import { TICKER_CARD_MODELS, clampTickerModel } from "./tickerModels";

type View = "computers" | "settings";
type SettingsSection = "bar" | "notifications" | "filters" | "profiles" | "connection";

const SETTINGS_NAV: { id: SettingsSection; label: string; icon: typeof Monitor }[] = [
  { id: "bar", label: "Barra do letreiro", icon: SlidersHorizontal },
  { id: "notifications", label: "Notificações", icon: Bell },
  { id: "filters", label: "Filtros", icon: Layers3 },
  { id: "profiles", label: "Perfis", icon: BookMarked },
  { id: "connection", label: "Conexão e acesso", icon: Unplug },
];

const PAGE_INFO: Record<View, { title: string; description: string }> = {
  computers: { title: "Computadores", description: "Gerencie as estações conectadas, seus perfis de exibição e filtros." },
  settings: { title: "Ajustes do letreiro", description: "Personalize a exibição, os avisos e as informações que você acompanha." },
};

const NAV: { id: View; label: string; icon: typeof Monitor }[] = [
  { id: "computers", label: "Computadores", icon: Monitor },
  { id: "settings", label: "Ajustes", icon: Settings2 },
];

function normalizeSam(value: string) {
  const raw = (value ?? "").trim();
  const slash = Math.max(raw.lastIndexOf("\\"), raw.lastIndexOf("/"));
  return (slash >= 0 ? raw.slice(slash + 1) : raw).toLowerCase();
}

function keyOf(row: Pick<Instance, "hostName" | "windowsUser">) {
  return `${row.hostName.trim().toLowerCase()}\n${normalizeSam(row.windowsUser)}`;
}

function uniqueInstances(rows: Instance[]) {
  const seen = new Map<string, Instance>();
  for (const row of rows) {
    const key = keyOf(row);
    const prev = seen.get(key);
    if (!prev) {
      seen.set(key, row);
      continue;
    }
    const prevSeen = Date.parse(String(prev.lastSeen ?? "")) || 0;
    const nextSeen = Date.parse(String(row.lastSeen ?? "")) || 0;
    const newer = nextSeen >= prevSeen ? row : prev;
    const older = newer === row ? prev : row;
    seen.set(key, {
      ...newer,
      nome: newer.nome || older.nome,
      setor: newer.setor || older.setor,
      hasConfig: newer.hasConfig || older.hasConfig,
      online: newer.online,
    });
  }
  return [...seen.values()];
}

function foldText(value: string) {
  return value.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

function textMatches(haystack: string, needle: string) {
  const q = foldText(needle);
  if (!q) return true;
  return foldText(haystack).includes(q);
}

function compareInstancesByNome(a: Instance, b: Instance) {
  const an = (a.nome ?? "").trim();
  const bn = (b.nome ?? "").trim();
  if (!an && bn) return 1;
  if (an && !bn) return -1;
  const byNome = an.localeCompare(bn, "pt", { sensitivity: "base" });
  if (byNome) return byNome;
  const byHost = a.hostName.localeCompare(b.hostName, "pt", { sensitivity: "base" });
  if (byHost) return byHost;
  return a.windowsUser.localeCompare(b.windowsUser, "pt", { sensitivity: "base" });
}

function compareInstances(a: Instance, b: Instance) {
  if (a.online !== b.online) return a.online ? -1 : 1;
  return compareInstancesByNome(a, b);
}

function errText(ex: unknown) {
  return ex instanceof Error ? ex.message : String(ex);
}

function currentHash() {
  return window.location.hash.replace(/^#/, "");
}

type FilterFonte = "situacao" | "inbox";

type DisplayFilter = {
  key: string;
  setor: string;
  situacao: string;
  fonte: FilterFonte;
  notify: boolean;
  ponto: string;
  observacao: string;
  animation: string;
  sound: string;
};

const DEFAULT_SITUACOES = [
  "Saída p/",
  "Saída parcial p/",
  "Entrada Inicial",
  "Tramit. de Prova p/",
  "Tramit. de Prévia p/",
  "Comentário",
  "Em Execução",
  "Recebido",
  "Problemas Técnicos",
  "Problema Técnico",
  "Encam. de Docum.",
];

function filtersFromColumns(columns: BoardColumn[]): DisplayFilter[] {
  const rows: DisplayFilter[] = [];
  columns.forEach((col, colIndex) => {
    if (col.source === "inbox") {
      rows.push({
        key: col.id ?? `inbox-${colIndex}`,
        setor: col.sector ?? "",
        situacao: "",
        fonte: "inbox",
        notify: !!col.notify,
        ponto: col.ponto ?? "",
        observacao: col.observacao ?? "",
        animation: clampColumnAnimation(col.animation),
        sound: clampColumnSound(col.sound),
      });
      return;
    }
    const statuses = col.statuses?.length ? col.statuses : [""];
    statuses.forEach((situacao, i) => {
      rows.push({
        key: `${col.id ?? colIndex}:${i}:${situacao}`,
        setor: col.sector ?? "",
        situacao,
        fonte: "situacao",
        notify: !!col.notify,
        ponto: col.ponto ?? "",
        observacao: col.observacao ?? "",
        animation: clampColumnAnimation(col.animation),
        sound: clampColumnSound(col.sound),
      });
    });
  });
  return rows;
}

function columnsFromFilters(filters: DisplayFilter[]): BoardColumn[] {
  return filters.map((item, i) => {
    const ponto = item.ponto.trim();
    const observacao = item.observacao.trim();
    const animation = clampColumnAnimation(item.animation);
    const sound = clampColumnSound(item.sound);
    const extras = {
      ...(ponto ? { ponto } : {}),
      ...(observacao ? { observacao } : {}),
      ...(animation ? { animation } : {}),
      ...(sound ? { sound } : {}),
    };
    if (item.fonte === "inbox") {
      return {
        id: `col_${i}`,
        title: "Inbox",
        source: "inbox",
        statuses: [],
        sector: item.setor || undefined,
        notify: !!item.notify,
        ...extras,
      };
    }
    const situacao = item.situacao.trim();
    return {
      id: `col_${i}`,
      title: situacao || `Filtro ${i + 1}`,
      statuses: situacao ? [situacao] : [],
      sector: item.setor || undefined,
      notify: !!item.notify,
      ...extras,
    };
  });
}

function withFreshPresetVisual(
  cfg: AppConfig,
  presets: { id: number; nome: string; payload: unknown }[],
): AppConfig {
  const id = cfg.window?.notificationVisual?.presetId;
  if (!id) return cfg;
  const preset = presets.find((item) => item.id === id);
  if (!preset) return cfg;
  return {
    ...cfg,
    window: {
      ...cfg.window,
      notificationVisual: visualFromPreset(preset.payload, preset.id, preset.nome),
    },
  };
}

function anyNotify(columns: BoardColumn[] | undefined): boolean {
  return (columns ?? []).some((col) => !!col.notify);
}

function withNotifyMigration(cfg: AppConfig): AppConfig {
  const columns = cfg.board?.columns ?? [];
  const migrated = anyNotify(columns)
    ? columns
    : cfg.window?.notificationsEnabled
      ? columns.map((col) => ({ ...col, notify: true }))
      : columns;
  return {
    ...cfg,
    board: { ...cfg.board, columns: migrated, columnCount: migrated.length },
    window: { ...cfg.window, notificationsEnabled: anyNotify(migrated) },
  };
}

function mergeProfile(base: AppConfig, profile: AppConfig): AppConfig {
  return withNotifyMigration({
    ...base,
    board: profile.board ?? base.board,
    window: {
      ...base.window,
      ...profile.window,
      x: base.window?.x,
    },
  });
}

function remoteWindow(cfg: AppConfig, columns: BoardColumn[]) {
  return {
    width: cfg.window?.width ?? 20,
    opacity: cfg.window?.opacity ?? 0.95,
    speedPxPerSec: cfg.window?.speedPxPerSec ?? 40,
    transparentBg: !!cfg.window?.transparentBg,
    notificationsEnabled: columns.some((col) => !!col.notify),
    notificationWidth: cfg.window?.notificationWidth ?? 320,
    notificationHeight: cfg.window?.notificationHeight ?? 96,
    notificationTitleFontSize: cfg.window?.notificationTitleFontSize ?? 22,
    notificationSituationFontSize: cfg.window?.notificationSituationFontSize ?? 14,
    notificationPadX: cfg.window?.notificationPadX ?? 16,
    notificationTextGap: cfg.window?.notificationTextGap ?? 4,
    notificationOffsetRight: cfg.window?.notificationOffsetRight ?? 24,
    notificationOffsetBottom: cfg.window?.notificationOffsetBottom ?? 24,
    notificationAnimation: clampEntryAnimation(cfg.window?.notificationAnimation),
    notificationSound: clampNotificationSound(cfg.window?.notificationSound),
    notificationVisual: cfg.window?.notificationVisual,
    tickerHtml: cfg.window?.tickerHtml !== false,
    tickerCardModel: clampTickerModel(cfg.window?.tickerCardModel),
  };
}

function remotePayload(cfg: AppConfig): AppConfig {
  const cols = cfg.board?.columns ?? [];
  return {
    ...cfg,
    board: { ...cfg.board, columns: cols, columnCount: cols.length },
    window: remoteWindow(cfg, cols),
  };
}

function seedClientConfig(row: Instance, payload: AppConfig | null): AppConfig {
  const base = payload ?? {};
  const columns = base.board?.columns ?? [];
  return withNotifyMigration({
    ...base,
    ponto: base.ponto || "654321",
    nome: base.nome || "usr_sefoc",
    board: {
      sector: base.board?.sector || row.setor || "SEFOC",
      showOs: base.board?.showOs !== false,
      showSp: base.board?.showSp !== false,
      columns,
      columnCount: columns.length,
    },
    window: {
      width: base.window?.width ?? 20,
      opacity: base.window?.opacity ?? 0.95,
      speedPxPerSec: base.window?.speedPxPerSec ?? 40,
      transparentBg: !!base.window?.transparentBg,
      notificationsEnabled: !!base.window?.notificationsEnabled,
      notificationWidth: base.window?.notificationWidth ?? 320,
      notificationHeight: base.window?.notificationHeight ?? 96,
      notificationTitleFontSize: base.window?.notificationTitleFontSize ?? 22,
      notificationSituationFontSize: base.window?.notificationSituationFontSize ?? 14,
      notificationPadX: base.window?.notificationPadX ?? 16,
      notificationTextGap: base.window?.notificationTextGap ?? 4,
      notificationOffsetRight: base.window?.notificationOffsetRight ?? 24,
      notificationOffsetBottom: base.window?.notificationOffsetBottom ?? 24,
      notificationAnimation: clampEntryAnimation(base.window?.notificationAnimation),
      notificationVisual: base.window?.notificationVisual,
      tickerHtml: base.window?.tickerHtml !== false,
      tickerCardModel: clampTickerModel(base.window?.tickerCardModel),
    },
  });
}

function withFilters(cfg: AppConfig, next: DisplayFilter[]): AppConfig {
  const cols = columnsFromFilters(next);
  return {
    ...cfg,
    board: { ...cfg.board, columns: cols, columnCount: cols.length },
    window: { ...cfg.window, notificationsEnabled: cols.some((col) => !!col.notify) },
  };
}

function playCatalogSound(id: string) {
  const resolved = clampNotificationSound(id);
  if (resolved === MUTE_SOUND) return;
  try {
    const audio = new Audio(api.soundUrl(resolved));
    void audio.play();
  } catch {
    /* preview best-effort */
  }
}

function previewNotificationPayload(cfg: AppConfig, opts?: { animation?: string; sound?: string; priority?: string }) {
  return {
    width: cfg.window?.notificationWidth ?? 320,
    height: cfg.window?.notificationHeight ?? 96,
    titleFontSize: cfg.window?.notificationTitleFontSize ?? 22,
    situationFontSize: cfg.window?.notificationSituationFontSize ?? 14,
    padX: cfg.window?.notificationPadX ?? 16,
    textGap: cfg.window?.notificationTextGap ?? 4,
    priority: opts?.priority ?? "",
    offsetRight: cfg.window?.notificationOffsetRight ?? 24,
    offsetBottom: cfg.window?.notificationOffsetBottom ?? 24,
    animation: clampEntryAnimation(
      opts?.animation ?? cfg.window?.notificationAnimation,
    ),
    sound: opts?.sound ?? clampNotificationSound(cfg.window?.notificationSound),
    visual: cfg.window?.notificationVisual,
  };
}

function SoundUploadButton({
  onUploaded,
  onError,
}: {
  onUploaded: (sound: LetreiroSound, catalog: LetreiroSound[]) => void;
  onError?: (msg: string) => void;
}) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept=".mp3,audio/mpeg"
        className="hidden"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (!file) return;
          setBusy(true);
          void api.uploadSound(file)
            .then(async (res) => {
              const listed = await api.listSounds().catch(() => ({ sounds: [res.sound] }));
              const catalog = listed.sounds?.length ? listed.sounds : [res.sound];
              onUploaded(res.sound, catalog);
            })
            .catch((ex) => onError?.(ex instanceof Error ? ex.message : String(ex)))
            .finally(() => setBusy(false));
        }}
      />
      <button
        type="button"
        className="rounded-lg bg-slate-800 px-3 py-2 text-sm disabled:opacity-50"
        disabled={busy}
        onClick={() => inputRef.current?.click()}
      >
        {busy ? "Enviando…" : "Enviar MP3"}
      </button>
    </>
  );
}

function LetreiroDisplayFields({
  cfg,
  onChange,
  setores,
  listId,
  onPreview,
  presets = [],
  sounds = [],
  onSoundsChange,
  onError,
  section = "all",
}: {
  cfg: AppConfig;
  onChange: (next: AppConfig) => void;
  setores: string[];
  listId: string;
  onPreview?: (priority: string) => void;
  presets?: { id: number; nome: string; payload: unknown }[];
  sounds?: LetreiroSound[];
  onSoundsChange?: (next: LetreiroSound[]) => void;
  onError?: (msg: string) => void;
  section?: "bar" | "notifications" | "all";
}) {
  const [previewPriority, setPreviewPriority] = useState("");
  const globalSound = clampNotificationSound(cfg.window?.notificationSound);
  return (
    <div className="display-fields">
      {section !== "notifications" ? <div className="bar-fields form-grid">
      <label className="mt-4 block min-w-0 text-sm text-slate-400">
        Setor padrão
        <input
          list={listId}
          className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          value={cfg.board?.sector ?? ""}
          onChange={(e) => onChange({ ...cfg, board: { ...cfg.board, sector: e.target.value } })}
        />
        <datalist id={listId}>{setores.map((s) => <option key={s} value={s} />)}</datalist>
      </label>
      <label className="mt-4 block min-w-0 text-sm text-slate-400">
        Largura da barra (px)
        <input
          type="number"
          min={20}
          max={4000}
          step={1}
          className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          value={cfg.window?.width ?? 20}
          onChange={(e) => {
            const width = Number(e.target.value);
            if (!Number.isFinite(width)) return;
            onChange({ ...cfg, window: { ...cfg.window, width } });
          }}
        />
        <span className="mt-1 block text-xs text-slate-500">Entre 20 e 4000. Arrastar a faixa só move a posição.</span>
      </label>
      <label className="mt-4 block text-sm text-slate-400">
        Velocidade do deslize ({Math.round(cfg.window?.speedPxPerSec ?? 40)} px/s)
        <input type="range" min={8} max={160} className="mt-2 w-full" value={cfg.window?.speedPxPerSec ?? 40} onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, speedPxPerSec: Number(e.target.value) } })} />
      </label>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={cfg.window?.tickerHtml !== false}
          onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, tickerHtml: e.target.checked } })}
        />
        Cards HTML na barra
      </label>
      <label className="mt-3 block min-w-0 text-sm text-slate-400">
        Modelo do card da barra
        <select
          className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          value={clampTickerModel(cfg.window?.tickerCardModel)}
          disabled={cfg.window?.tickerHtml === false}
          onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, tickerCardModel: e.target.value } })}
        >
          {TICKER_CARD_MODELS.map((item) => (
            <option key={item.id} value={item.id}>{item.label}</option>
          ))}
        </select>
        <span className="mt-1 block text-xs text-slate-500">Escolha o estilo dos cards exibidos na barra.</span>
      </label>
      <label className="mt-3 block text-sm text-slate-400">
        Opacidade ({Math.round((cfg.window?.opacity ?? 0.95) * 100)}%)
        <input type="range" min={0.4} max={1} step={0.01} className="mt-2 w-full" value={cfg.window?.opacity ?? 0.95} onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, opacity: Number(e.target.value) } })} />
      </label>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={!!cfg.window?.transparentBg} onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, transparentBg: e.target.checked } })} />
        Fundo transparente
      </label>
      <div className="mt-3 flex flex-wrap gap-4 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={cfg.board?.showOs !== false} onChange={(e) => onChange({ ...cfg, board: { ...cfg.board, showOs: e.target.checked } })} />
          Ordens de serviço · OS (nº &lt; 5000)
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={cfg.board?.showSp !== false} onChange={(e) => onChange({ ...cfg, board: { ...cfg.board, showSp: e.target.checked } })} />
          Solicitações · SP (nº ≥ 5000)
        </label>
      </div>
      </div> : null}
      {section !== "bar" ? <div className="notification-fields">
      {section === "all" ? <h4 className="form-group-title"><Bell size={17} /> Notificações</h4> : null}
      {onPreview ? (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="min-w-[10rem] text-sm text-slate-400">
            Prioridade do teste
            <select
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
              value={previewPriority}
              onChange={(e) => setPreviewPriority(e.target.value)}
            >
              <option value="">Normal</option>
              <option value="priority-medium">Média</option>
              <option value="priority-high">Alta</option>
            </select>
          </label>
          <button
            type="button"
            className="rounded-lg bg-slate-800 px-3 py-2 text-sm text-slate-100"
            onClick={() => onPreview(previewPriority)}
          >
            Testar notificação
          </button>
        </div>
      ) : null}
      <div className="mt-3 grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-sm text-slate-400">
          Largura do card (px)
          <input
            type="number"
            min={180}
            max={900}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationWidth ?? 320}
            onChange={(e) => {
              const notificationWidth = Number(e.target.value);
              if (!Number.isFinite(notificationWidth)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationWidth } });
            }}
          />
        </label>
        <label className="min-w-0 text-sm text-slate-400">
          Altura do card (px)
          <input
            type="number"
            min={56}
            max={280}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationHeight ?? 96}
            onChange={(e) => {
              const notificationHeight = Number(e.target.value);
              if (!Number.isFinite(notificationHeight)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationHeight } });
            }}
          />
        </label>
      </div>
      <div className="mt-3 grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-sm text-slate-400">
          Fonte do nº da OS (px)
          <input
            type="number"
            min={10}
            max={72}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationTitleFontSize ?? 22}
            onChange={(e) => {
              const notificationTitleFontSize = Number(e.target.value);
              if (!Number.isFinite(notificationTitleFontSize)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationTitleFontSize } });
            }}
          />
        </label>
        <label className="min-w-0 text-sm text-slate-400">
          Fonte da situação (px)
          <input
            type="number"
            min={8}
            max={56}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationSituationFontSize ?? 14}
            onChange={(e) => {
              const notificationSituationFontSize = Number(e.target.value);
              if (!Number.isFinite(notificationSituationFontSize)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationSituationFontSize } });
            }}
          />
        </label>
      </div>
      <div className="mt-3 grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-sm text-slate-400">
          Espaço interno lateral (px)
          <input
            type="number"
            min={4}
            max={48}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationPadX ?? 16}
            onChange={(e) => {
              const notificationPadX = Number(e.target.value);
              if (!Number.isFinite(notificationPadX)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationPadX } });
            }}
          />
        </label>
        <label className="min-w-0 text-sm text-slate-400">
          Espaço entre textos (px)
          <input
            type="number"
            min={0}
            max={40}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationTextGap ?? 4}
            onChange={(e) => {
              const notificationTextGap = Number(e.target.value);
              if (!Number.isFinite(notificationTextGap)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationTextGap } });
            }}
          />
        </label>
      </div>
      <div className="mt-3 grid min-w-0 gap-3 sm:grid-cols-2">
        <label className="min-w-0 text-sm text-slate-400">
          Distância da direita do monitor (px)
          <input
            type="number"
            min={0}
            max={1200}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationOffsetRight ?? 24}
            onChange={(e) => {
              const notificationOffsetRight = Number(e.target.value);
              if (!Number.isFinite(notificationOffsetRight)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationOffsetRight } });
            }}
          />
        </label>
        <label className="min-w-0 text-sm text-slate-400">
          Distância da borda inferior (px)
          <input
            type="number"
            min={0}
            max={1200}
            step={1}
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={cfg.window?.notificationOffsetBottom ?? 24}
            onChange={(e) => {
              const notificationOffsetBottom = Number(e.target.value);
              if (!Number.isFinite(notificationOffsetBottom)) return;
              onChange({ ...cfg, window: { ...cfg.window, notificationOffsetBottom } });
            }}
          />
        </label>
      </div>
      <p className="mt-1 text-xs text-slate-500">Do card até as bordas direita e inferior do monitor em que o letreiro está.</p>
      <label className="mt-3 block min-w-0 text-sm text-slate-400">
        Animação de entrada
        <select
          className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          value={clampEntryAnimation(cfg.window?.notificationAnimation)}
          onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, notificationAnimation: e.target.value } })}
        >
          {CLASSIC_ENTRY_ANIMATIONS.map((item) => (
            <option key={item.id} value={item.id}>{item.label}</option>
          ))}
        </select>
      </label>
      <div className="mt-3 grid min-w-0 gap-2 sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-end">
        <label className="min-w-0 text-sm text-slate-400">
          Som de notificação (global)
          <select
            className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            value={globalSound}
            onChange={(e) => onChange({ ...cfg, window: { ...cfg.window, notificationSound: e.target.value } })}
          >
            <option value={MUTE_SOUND}>Sem som</option>
            {sounds.map((item) => (
              <option key={item.id} value={item.id}>{item.name}</option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="rounded-lg bg-slate-800 px-3 py-2 text-sm disabled:opacity-50"
          disabled={globalSound === MUTE_SOUND}
          onClick={() => playCatalogSound(globalSound)}
        >
          Ouvir
        </button>
        <SoundUploadButton
          onError={onError}
          onUploaded={(sound, catalog) => {
            onSoundsChange?.(catalog);
            onChange({ ...cfg, window: { ...cfg.window, notificationSound: sound.id } });
          }}
        />
      </div>
      <p className="mt-1 text-xs text-slate-500">
        O som padrão é usado nos filtros com notificação. Você pode escolher um som específico em cada filtro.
      </p>
      <label className="mt-3 block min-w-0 text-sm text-slate-400">
        Estilo visual da notificação
        <select
          className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
          value={cfg.window?.notificationVisual?.presetId ?? ""}
          onChange={(e) => {
            const id = Number(e.target.value);
            if (!id) {
              onChange({ ...cfg, window: { ...cfg.window, notificationVisual: {} } });
              return;
            }
            const preset = presets.find((item) => item.id === id);
            if (!preset) return;
            onChange({
              ...cfg,
              window: {
                ...cfg.window,
                notificationVisual: visualFromPreset(preset.payload, preset.id, preset.nome),
              },
            });
          }}
        >
          <option value="">Padrão do letreiro</option>
          {presets.map((item) => (
            <option key={item.id} value={item.id}>{item.nome}</option>
          ))}
        </select>
      </label>
      <p className="mt-1 text-xs text-slate-500">
        Os estilos salvos nos painéis definem cores, fontes e efeitos. O tamanho e a animação seguem os ajustes desta página.
      </p>
      </div> : null}
    </div>
  );
}

function FilterListFields({
  cfg,
  onChange,
  setores,
  situacoes,
  listId,
  actions,
  sounds = [],
  onPreviewFilter,
}: {
  cfg: AppConfig;
  onChange: (next: AppConfig) => void;
  setores: string[];
  situacoes: string[];
  listId: string;
  actions?: ReactNode;
  sounds?: LetreiroSound[];
  onPreviewFilter?: (row: DisplayFilter) => void;
}) {
  const filters = filtersFromColumns(cfg.board?.columns ?? []);
  const situacaoOptions = [...new Set([...situacoes, ...filters.map((row) => row.situacao).filter(Boolean)])];

  function patchFilter(index: number, patch: Partial<DisplayFilter>) {
    onChange(withFilters(cfg, filters.map((row, i) => (i === index ? { ...row, ...patch } : row))));
  }

  function addFilter() {
    onChange(withFilters(cfg, [
      ...filters,
      { key: `new-${Date.now()}`, setor: cfg.board?.sector ?? "", situacao: "", fonte: "situacao", notify: false, ponto: "", observacao: "", animation: "", sound: "" },
    ]));
  }

  function removeFilter(index: number) {
    onChange(withFilters(cfg, filters.filter((_, i) => i !== index)));
  }

  return (
    <>
      <datalist id={listId}>{setores.map((s) => <option key={s} value={s} />)}</datalist>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">Filtros de exibição <span className="count-badge">{filters.length}</span></h2>
          <p className="mt-1 max-w-xl text-sm text-slate-400">
            Escolha quais informações aparecem na barra. Ative Notificar para receber um aviso quando uma OS entrar na situação escolhida.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 px-3 py-2 text-sm" onClick={addFilter}>
            <Plus size={16} /> Adicionar
          </button>
          {actions}
        </div>
      </div>
      {filters.length === 0 ? (
        <p className="rounded-xl border border-dashed border-slate-700 px-4 py-8 text-center text-sm text-slate-400">
          Nenhum filtro. Adicione um para exibir cards no letreiro.
        </p>
      ) : (
        <div className="grid gap-2">
          {filters.map((row, index) => (
            <div
              key={row.key}
              className="filter-card"
            >
              <div className="filter-card-heading"><span className="filter-number">{String(index + 1).padStart(2, "0")}</span><strong>{row.fonte === "inbox" ? "Caixa de entrada" : row.situacao || "Novo filtro"}</strong><span className={row.notify ? "filter-notify is-enabled" : "filter-notify"}><Bell size={12} />{row.notify ? "Com aviso" : "Só na barra"}</span></div>
              <div className="filter-primary">
                <label className="min-w-0 text-xs text-slate-500">
                  Setor
                  <input
                    list={listId}
                    aria-label="Setor"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                    value={row.setor}
                    placeholder={cfg.board?.sector || "Setor"}
                    onChange={(e) => patchFilter(index, { setor: e.target.value })}
                  />
                </label>
                <label className="min-w-0 text-xs text-slate-500">
                  Situação
                  <select
                    aria-label="Situação"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 disabled:text-slate-500"
                    value={row.fonte === "inbox" ? "" : row.situacao}
                    disabled={row.fonte === "inbox"}
                    onChange={(e) => patchFilter(index, { situacao: e.target.value })}
                  >
                    <option value="">{row.fonte === "inbox" ? "—" : "Selecione…"}</option>
                    {situacaoOptions.map((item) => (
                      <option key={item} value={item}>{item}</option>
                    ))}
                  </select>
                </label>
                <label className="min-w-0 text-xs text-slate-500">
                  Fonte
                  <select
                    aria-label="Fonte"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                    value={row.fonte}
                    onChange={(e) => {
                      const fonte = e.target.value as FilterFonte;
                      patchFilter(index, { fonte, situacao: fonte === "inbox" ? "" : row.situacao });
                    }}
                  >
                    <option value="situacao">Situação</option>
                    <option value="inbox">Inbox</option>
                  </select>
                </label>
                <label className="flex min-w-0 flex-col text-xs text-slate-500 lg:items-center">
                  Notificar
                  <input
                    type="checkbox"
                    className="mt-2 h-4 w-4 accent-sky-400"
                    checked={!!row.notify}
                    aria-label="Notificar nesta situação"
                    onChange={(e) => patchFilter(index, { notify: e.target.checked })}
                  />
                </label>
                <button
                  type="button"
                  className="inline-flex h-10 w-10 items-center justify-center justify-self-end rounded-lg text-slate-400 hover:bg-slate-800 hover:text-rose-300"
                  title="Remover filtro"
                  aria-label={`Remover filtro ${index + 1}`}
                  onClick={() => removeFilter(index)}
                >
                  <Trash2 size={16} />
                </button>
              </div>
              <details className="filter-details" open={!!(row.notify || row.ponto || row.observacao || row.animation || row.sound)}>
              <summary>Refinar filtro e personalizar aviso <ChevronDown size={14} /></summary>
              <div className="filter-advanced">
                <label className="min-w-0 text-xs text-slate-500">
                  Ponto
                  <input
                    aria-label="Ponto de quem registrou"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                    value={row.ponto}
                    placeholder="Qualquer"
                    onChange={(e) => patchFilter(index, { ponto: e.target.value })}
                  />
                </label>
                <label className="min-w-0 text-xs text-slate-500">
                  Observação
                  <input
                    aria-label="Texto na observação da OS"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                    value={row.observacao}
                    placeholder="Trecho em qualquer lugar"
                    onChange={(e) => patchFilter(index, { observacao: e.target.value })}
                  />
                </label>
                <label className="min-w-0 text-xs text-slate-500">
                  Animação
                  <select
                    aria-label="Animação deste filtro"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 disabled:text-slate-500"
                    value={clampColumnAnimation(row.animation)}
                    disabled={!row.notify}
                    onChange={(e) => patchFilter(index, { animation: e.target.value })}
                  >
                    <option value="">Padrão</option>
                    {CLASSIC_ENTRY_ANIMATIONS.map((item) => (
                      <option key={item.id} value={item.id}>{item.label}</option>
                    ))}
                  </select>
                </label>
                <label className="min-w-0 text-xs text-slate-500">
                  Som
                  <select
                    aria-label="Som deste filtro"
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 disabled:text-slate-500"
                    value={clampColumnSound(row.sound)}
                    disabled={!row.notify}
                    onChange={(e) => patchFilter(index, { sound: e.target.value })}
                  >
                    <option value="">Padrão</option>
                    <option value={MUTE_SOUND}>Sem som</option>
                    {sounds.map((item) => (
                      <option key={item.id} value={item.id}>{item.name}</option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="rounded-lg bg-violet-500/90 px-3 py-2 text-sm font-semibold text-white disabled:opacity-40"
                  disabled={!row.notify || !onPreviewFilter}
                  title={!row.notify ? "Marque Notificar para testar" : "Testar notificação deste filtro"}
                  onClick={() => onPreviewFilter?.(row)}
                >
                  Testar
                </button>
              </div>
              </details>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

export default function App() {
  const [view, setView] = useState<View>("computers");
  const [settingsSection, setSettingsSection] = useState<SettingsSection>("bar");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savedConfig, setSavedConfig] = useState("");
  const [instanceSearch, setInstanceSearch] = useState("");
  const [instanceStatus, setInstanceStatus] = useState("all");
  const [identityKind, setIdentityKind] = useState<IdentityKind>("computer");
  const [menuOpen, setMenuOpen] = useState(false);
  const [status, setStatus] = useState("Carregando…");
  const [error, setError] = useState("");
  const [instances, setInstances] = useState<Instance[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [profile, setProfile] = useState({ nome: "", setor: "" });
  const [localCfg, setLocalCfg] = useState<AppConfig>({});
  const [clientEdit, setClientEdit] = useState<{ row: Instance; cfg: AppConfig } | null>(null);
  const clientDialogRef = useRef<HTMLDivElement>(null);
  const [clientBusy, setClientBusy] = useState(false);
  const [painelPresets, setPainelPresets] = useState<{ id: number; nome: string; payload: unknown }[]>([]);
  const [sounds, setSounds] = useState<LetreiroSound[]>([]);
  const [configProfiles, setConfigProfiles] = useState<ConfigProfile[]>([]);
  const [profileAssignments, setProfileAssignments] = useState<ConfigProfileAssignment[]>([]);
  const [assignBusyKey, setAssignBusyKey] = useState("");
  const [profileDraftName, setProfileDraftName] = useState("");
  const [settingsProfileId, setSettingsProfileId] = useState(0);
  const [editingProfileId, setEditingProfileId] = useState(0);
  const profileReturnConfig = useRef<AppConfig | null>(null);
  const [applyProfileId, setApplyProfileId] = useState(0);
  const [stationGroups, setStationGroups] = useState<StationGroup[]>([]);
  const [identityGroupsSupported, setIdentityGroupsSupported] = useState(false);
  const [groupDraftName, setGroupDraftName] = useState("");
  const [editingGroupId, setEditingGroupId] = useState(0);
  const [groupBusy, setGroupBusy] = useState(false);
  const [setores, setSetores] = useState<string[]>(["SEFOC", "Papelaria", "Gravação"]);
  const [situacoes, setSituacoes] = useState<string[]>(DEFAULT_SITUACOES);
  const [isAdmin, setIsAdmin] = useState(false);
  const [hash, setHash] = useState(currentHash);
  const userAjustes = !isAdmin || hash === "ajustes";

  const selectedRows = useMemo(
    () => uniqueInstances(instances).filter((row) => selected.has(keyOf(row))),
    [instances, selected],
  );
  const oneSelectedUser = selectedRows.length > 0 && selectedRows.every(row => userKey(row.windowsUser) === userKey(selectedRows[0].windowsUser));
  const visibleIdentities = useMemo(() => {
    const groups = groupInstances(uniqueInstances(instances).sort(compareInstances), identityKind);
    return groups.filter(group => group.some(row => textMatches(`${row.nome} ${row.setor} ${row.hostName} ${row.windowsUser}`, instanceSearch))
      && (instanceStatus === "all" || (instanceStatus === "online" ? group.some(row => row.online) : group.every(row => !row.online))));
  }, [instances, instanceSearch, instanceStatus, identityKind]);
  const settingsInstances = useMemo(
    () => uniqueInstances(instances).sort(compareInstances),
    [instances],
  );
  const assignmentByKey = useMemo(() => {
    const map = new Map<string, ConfigProfileAssignment>();
    for (const row of profileAssignments) map.set(keyOf(row), row);
    return map;
  }, [profileAssignments]);

  const loadAll = useCallback(async () => {
    try {
      const [inst, groupList] = await Promise.all([
        api.instances(),
        api.groups().catch(() => ({ groups: [] as StationGroup[] })),
      ]);
      setInstances(inst.instances ?? []);
      setStationGroups(groupList.groups ?? []);
      setIdentityGroupsSupported("identityGroups" in groupList && groupList.identityGroups === true);
      setError("");
      setStatus(`${inst.instances?.length ?? 0} computador(es)`);
    } catch (ex) {
      setError(ex instanceof ApiError ? ex.message : "Falha ao carregar a administração.");
      setStatus("Sem dados");
    }
  }, []);

  useEffect(() => {
    void (async () => {
      const pageHash = currentHash();
      setHash(pageHash);
      if (pageHash === "ajustes") setView("settings");
      try {
        const me = await api.me();
        setIsAdmin(me.isAdmin);
        const onlyAjustes = pageHash === "ajustes" || !me.isAdmin;
        if (onlyAjustes) setView("settings");
        const [local, setorList, situacaoList, presetList, profileList, assignmentList, soundList] = await Promise.all([
          api.localConfig(),
          api.setores(),
          api.situacoes().catch(() => ({ situacoes: [] as string[] })),
          api.painelPresets().catch(() => ({ presets: [] as { id: number; nome: string; payload: unknown }[] })),
          api.configProfiles().catch(() => ({ profiles: [] as ConfigProfile[] })),
          api.configProfileAssignments().catch(() => ({ assignments: [] as ConfigProfileAssignment[] })),
          api.listSounds().catch(() => ({ sounds: [] as LetreiroSound[] })),
        ]);
        setPainelPresets(presetList.presets ?? []);
        setSounds(soundList.sounds ?? []);
        const loadedConfig = withNotifyMigration(withFreshPresetVisual(local, presetList.presets ?? []));
        setLocalCfg(loadedConfig);
        setSavedConfig(JSON.stringify(loadedConfig));
        setConfigProfiles(profileList.profiles ?? []);
        setProfileAssignments(assignmentList.assignments ?? []);
        if (setorList.setores?.length) setSetores(setorList.setores);
        if (situacaoList.situacoes?.length) {
          setSituacoes([...new Set([...situacaoList.situacoes, ...DEFAULT_SITUACOES])]);
        }
        if (me.isAdmin && !onlyAjustes) await loadAll();
        else {
          setError("");
          setStatus("Ajustes deste computador");
        }
      } catch (ex) {
        setError(ex instanceof ApiError ? ex.message : "Falha ao carregar a administração.");
        setStatus("Sem dados");
        setView("settings");
      } finally {
        setLoading(false);
      }
    })();
  }, [loadAll]);

  useEffect(() => {
    const onHash = () => {
      const pageHash = currentHash();
      setHash(pageHash);
      if (pageHash === "ajustes") setView("settings");
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  useEffect(() => {
    if (view !== "settings" || !isAdmin || userAjustes) return;
    void (async () => {
      try {
        if (instances.length === 0) await loadAll();
        await refreshProfileAssignments();
      } catch (ex) {
        setError(errText(ex));
      }
    })();
  }, [view, isAdmin, userAjustes, instances.length, loadAll]);

  useEffect(() => {
    if (!clientEdit) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !clientBusy) setClientEdit(null);
      if (e.key === "Tab") {
        const controls = [...(clientDialogRef.current?.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled):not([type=hidden]), select:not(:disabled), summary, textarea:not(:disabled), [tabindex='0']") ?? [])].filter(el => el.getClientRects().length);
        const first = controls[0];
        const last = controls[controls.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last?.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [clientEdit, clientBusy]);

  const clientDialogOpen = clientEdit !== null;
  useEffect(() => {
    if (!clientDialogOpen) return;
    const previous = document.activeElement as HTMLElement | null;
    clientDialogRef.current?.querySelector<HTMLButtonElement>("button")?.focus();
    return () => previous?.focus();
  }, [clientDialogOpen]);

  function syncProfileFromSelection(next: Set<string>, fallback?: Instance) {
    if (next.size === 0) {
      setProfile({ nome: "", setor: "" });
      return;
    }
    const current = fallback && next.has(keyOf(fallback))
      ? fallback
      : instances.find((item) => next.has(keyOf(item)));
    setProfile({ nome: current?.nome ?? "", setor: current?.setor ?? "" });
  }

  async function saveProfile() {
    const row = selectedRows[0];
    if (!row) return setError("Selecione um computador.");
    if (!identityGroupsSupported) return setError("Atualize a API do letreiro antes de salvar dados por usuário.");
    await api.saveProfile(row.hostName, row.windowsUser, profile.nome, profile.setor);
    setStatus(`Dados de ${row.windowsUser} gravados.`);
    await loadAll();
  }

  function patchLocal(next: AppConfig) {
    setLocalCfg(next);
  }

  async function openClientConfig(row: Instance) {
    setError("");
    setSelected(new Set([keyOf(row)]));
    setProfile({ nome: row.nome ?? "", setor: row.setor ?? "" });
    try {
      const data = await api.getConfig(row.hostName, row.windowsUser);
      setClientEdit({ row, cfg: seedClientConfig(row, data.payload) });
    } catch (ex) {
      setError(errText(ex));
    }
  }

  async function applyClientConfig() {
    if (!clientEdit) return;
    const { row, cfg } = clientEdit;
    setClientBusy(true);
    setError("");
    try {
      await api.putConfig(remotePayload(cfg), row.hostName, row.windowsUser, false);
      setStatus(`Filtros e exibição aplicados em ${row.hostName} (${row.windowsUser}).`);
      setClientEdit(null);
    } catch (ex) {
      setError(errText(ex));
    } finally {
      setClientBusy(false);
    }
  }

  async function saveLocal() {
    setSaving(true);
    setError("");
    try {
      const saved = await api.saveLocalConfig(localCfg);
      setLocalCfg(saved);
      setSavedConfig(JSON.stringify(saved));
      setStatus("Ajustes deste computador gravados.");
    } finally {
      setSaving(false);
    }
  }

  async function restoreGroups() {
    if (!window.confirm("Restaurar a lista padrão de filtros (SEFOC)?")) return;
    const restored = await api.restoreBoard();
    setLocalCfg(restored);
    setSavedConfig(JSON.stringify(restored));
    setStatus("Filtros restaurados.");
  }

  async function refreshConfigProfiles() {
    const list = await api.configProfiles();
    setConfigProfiles(list.profiles ?? []);
  }

  async function refreshProfileAssignments() {
    const list = await api.configProfileAssignments();
    setProfileAssignments(list.assignments ?? []);
  }

  function selectSettingsProfile(id: number) {
    setSettingsProfileId(id);
    const row = configProfiles.find((item) => item.id === id);
    setProfileDraftName(row?.name ?? "");
  }

  async function saveConfigProfile() {
    const name = profileDraftName.trim();
    if (!name) return setError("Informe o nome do perfil.");
    if (configProfiles.some((item) => item.id !== settingsProfileId && item.name.toLocaleLowerCase() === name.toLocaleLowerCase()))
      return setError("Já existe um perfil com este nome.");
    setError("");
    setSaving(true);
    try {
      const saved = settingsProfileId
        ? await api.updateConfigProfile(settingsProfileId, name, localCfg)
        : await api.saveConfigProfile(name, localCfg);
      setConfigProfiles((items) => [...items.filter((item) => item.id !== saved.id), saved]);
      setSettingsProfileId(saved.id);
      setProfileDraftName(saved.name);
      setApplyProfileId(saved.id);
      if (editingProfileId) {
        if (profileReturnConfig.current) setLocalCfg(profileReturnConfig.current);
        profileReturnConfig.current = null;
        setEditingProfileId(0);
        setSettingsSection("profiles");
      }
      setStatus(`Perfil “${saved.name}” gravado.`);
    } finally {
      setSaving(false);
    }
  }

  function loadConfigProfile() {
    const row = configProfiles.find((item) => item.id === settingsProfileId);
    if (!row) return setError("Selecione um perfil para carregar.");
    setError("");
    profileReturnConfig.current = structuredClone(localCfg);
    setEditingProfileId(row.id);
    setLocalCfg(mergeProfile(localCfg, row.payload ?? {}));
    setProfileDraftName(row.name);
    setSettingsSection("bar");
    setStatus(`Editando o perfil “${row.name}”. Altere os ajustes e clique em Salvar perfil.`);
  }

  function cancelProfileEdit() {
    if (profileReturnConfig.current) setLocalCfg(profileReturnConfig.current);
    profileReturnConfig.current = null;
    setEditingProfileId(0);
    setError("");
    setSettingsSection("profiles");
    setStatus("Edição do perfil cancelada.");
  }

  async function deleteConfigProfile() {
    const row = configProfiles.find((item) => item.id === settingsProfileId);
    if (!row) return setError("Selecione um perfil para excluir.");
    if (!window.confirm(`Excluir o perfil “${row.name}”?`)) return;
    await api.deleteConfigProfile(row.id);
    await refreshConfigProfiles();
    await refreshProfileAssignments().catch(() => undefined);
    setSettingsProfileId(0);
    setProfileDraftName("");
    if (applyProfileId === row.id) setApplyProfileId(0);
    setStatus(`Perfil “${row.name}” excluído.`);
  }

  async function applyConfigProfileToSelected() {
    const row = configProfiles.find((item) => item.id === applyProfileId);
    if (!row) return setError("Selecione um perfil de configuração.");
    if (selectedRows.length === 0) return setError("Selecione pelo menos um usuário.");
    setClientBusy(true);
    setError("");
    try {
      for (const target of selectedRows) {
        const data = await api.getConfig(target.hostName, target.windowsUser);
        const merged = mergeProfile(seedClientConfig(target, data.payload), row.payload ?? {});
        const cols = merged.board?.columns ?? [];
        if (cols.length === 0) throw new Error(`O perfil “${row.name}” não tem filtros.`);
        await api.putConfig(remotePayload(merged), target.hostName, target.windowsUser, false);
        await api.setConfigProfileAssignment(target.hostName, target.windowsUser, row.id);
      }
      await refreshProfileAssignments().catch(() => undefined);
      setStatus(`Perfil “${row.name}” aplicado em ${selectedRows.length} usuário(s). A posição da faixa permanece em cada PC.`);
    } catch (ex) {
      setError(errText(ex));
    } finally {
      setClientBusy(false);
    }
  }

  async function assignProfileFromSettings(row: Instance, profileId: number) {
    const busy = keyOf(row);
    setAssignBusyKey(busy);
    setError("");
    try {
      if (profileId <= 0) {
        await api.setConfigProfileAssignment(row.hostName, row.windowsUser, 0);
        await refreshProfileAssignments();
        setStatus(`Perfil removido de ${row.hostName} (${row.windowsUser}).`);
        return;
      }
      const profileRow = configProfiles.find((item) => item.id === profileId);
      if (!profileRow) throw new Error("Perfil não encontrado.");
      const data = await api.getConfig(row.hostName, row.windowsUser);
      const merged = mergeProfile(seedClientConfig(row, data.payload), profileRow.payload ?? {});
      const cols = merged.board?.columns ?? [];
      if (cols.length === 0) throw new Error(`O perfil “${profileRow.name}” não tem filtros.`);
      await api.putConfig(remotePayload(merged), row.hostName, row.windowsUser, false);
      await api.setConfigProfileAssignment(row.hostName, row.windowsUser, profileRow.id);
      await refreshProfileAssignments();
      setStatus(`Perfil “${profileRow.name}” aplicado em ${row.hostName} (${row.windowsUser}).`);
    } catch (ex) {
      setError(errText(ex));
    } finally {
      setAssignBusyKey("");
    }
  }

  function fillClientEditFromProfile(id: number) {
    const row = configProfiles.find((item) => item.id === id);
    if (!row || !clientEdit) return;
    setClientEdit({ ...clientEdit, cfg: mergeProfile(clientEdit.cfg, row.payload ?? {}) });
    setStatus(`Perfil “${row.name}” carregado. Clique em Aplicar configurações para gravar neste usuário.`);
  }

  function selectGroupMembers(group: StationGroup, replace = false) {
    if (group.members.length && group.members.every(member => member.hostName && !member.windowsUser)) setIdentityKind("computer");
    if (group.members.length && group.members.every(member => !member.hostName && member.windowsUser)) setIdentityKind("user");
    const next = replace ? new Set<string>() : new Set(selected);
    for (const member of group.members) {
      const matches = uniqueInstances(instances).filter(row => memberMatches(row, member));
      const online = matches.filter(row => row.online);
      const targets = member.hostName && member.windowsUser ? matches : online.length ? online : matches.slice(0, 1);
      for (const row of targets) next.add(keyOf(row));
    }
    setSelected(next);
    syncProfileFromSelection(next);
    setEditingGroupId(group.id);
    setGroupDraftName(group.name);
    setStatus(`Grupo "${group.name}" · ${group.members.length} membro(s)`);
  }

  async function saveStationGroup() {
    const name = groupDraftName.trim();
    if (!name) return setError("Informe o nome do grupo.");
    if (!identityGroupsSupported) return setError("Atualize a API do letreiro antes de salvar grupos por computador ou usuário.");
    if (!selectedRows.length && editingGroupId <= 0) return setError("Selecione estações para montar o grupo.");
    const members = membersForSelection(selectedRows, identityKind);
    setGroupBusy(true);
    try {
      if (editingGroupId > 0) {
        const current = stationGroups.find((item) => item.id === editingGroupId);
        const payload = members.length ? members : (current?.members ?? []);
        await api.updateGroup(editingGroupId, name, payload);
        setStatus(`Grupo "${name}" atualizado.`);
      } else {
        const created = await api.createGroup(name, members);
        setEditingGroupId(created.id);
        setStatus(`Grupo "${name}" criado.`);
      }
      const refreshed = await api.groups();
      setStationGroups(refreshed.groups ?? []);
      setError("");
    } finally {
      setGroupBusy(false);
    }
  }

  async function deleteStationGroup(group: StationGroup) {
    if (!window.confirm(`Excluir o grupo "${group.name}"?`)) return;
    setGroupBusy(true);
    try {
      await api.deleteGroup(group.id);
      if (editingGroupId === group.id) {
        setEditingGroupId(0);
        setGroupDraftName("");
      }
      const refreshed = await api.groups();
      setStationGroups(refreshed.groups ?? []);
      setStatus(`Grupo "${group.name}" excluído.`);
      setError("");
    } finally {
      setGroupBusy(false);
    }
  }

  const fillView = view === "computers";
  const dirty = !!savedConfig && savedConfig !== JSON.stringify(localCfg);
  const computers = groupInstances(settingsInstances, "computer");
  const onlineCount = computers.filter(group => group.some(row => row.online)).length;
  const pageInfo = PAGE_INFO[userAjustes ? "settings" : view];

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content" onClick={e => { e.preventDefault(); document.getElementById("main-content")?.focus(); }}>Ir para o conteúdo</a>
      <header className="mobile-header">
        <div className="brand"><span className="brand-mark"><Radio size={20} /></span><div><strong>SAGRA <span>Letreiro</span></strong><small>{userAjustes ? "Meu espaço" : "Administração"}</small></div></div>
        <button className="icon-button" onClick={() => setMenuOpen((v) => !v)} aria-label={menuOpen ? "Fechar menu" : "Abrir menu"} aria-expanded={menuOpen} aria-controls="app-navigation">
          {menuOpen ? <X size={18} /> : <Menu size={18} />}
        </button>
      </header>

      <aside
        id="app-navigation"
        className={`app-sidebar ${menuOpen ? "is-open" : ""}`}
      >
        <div className="brand sidebar-brand"><span className="brand-mark"><Radio size={22} /></span><div><strong>SAGRA <span>Letreiro</span></strong><small>Central de {userAjustes ? "ajustes" : "administração"}</small></div></div>
        <p className="eyebrow sidebar-label">{userAjustes ? "Personalização" : "Gerenciamento"}</p>
        <nav className="sidebar-nav" aria-label="Navegação principal">
          {(userAjustes ? NAV.filter((item) => item.id === "settings") : NAV).map((item) => {
            const Icon = item.icon;
            const active = view === item.id;
            return (
              <button
                key={item.id}
                onClick={() => {
                  setView(item.id);
                  setMenuOpen(false);
                }}
                aria-current={active ? "page" : undefined}
                className={`sidebar-link ${active ? "is-active" : ""}`}
              >
                <Icon size={18} />
                {item.label}
                {item.id === "computers" ? <span className="nav-count">{computers.length}</span> : null}
              </button>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
        <div className="sidebar-context"><span className="context-icon"><Monitor size={18} /></span><div><strong>{userAjustes ? "Este computador" : "Gestão centralizada"}</strong><span>{userAjustes ? localCfg.board?.sector || "Ajustes locais" : `${onlineCount} ${onlineCount === 1 ? "estação" : "estações"} online`}</span></div></div>
        <button
          onClick={() => {
            if (userAjustes) void api.localConfig().then(cfg => { const next = withNotifyMigration(withFreshPresetVisual(cfg, painelPresets)); setLocalCfg(next); setSavedConfig(JSON.stringify(next)); }).catch((ex) => setError(errText(ex)));
            else void loadAll();
          }}
          disabled={loading || saving}
          className="refresh-button"
        >
          <RefreshCw size={16} /> Atualizar
        </button>
        <p className="sidebar-version">SAGRA Letreiro <span>v{__APP_VERSION__}</span></p>
        </div>
      </aside>

      <main id="main-content" tabIndex={-1} className={`app-main ${fillView && !userAjustes ? "app-main--workspace" : ""}`}>
        <div className="page-heading">
          <div className="min-w-0"><p className="eyebrow">{userAjustes ? "Meu letreiro" : "Administração"}<span className="breadcrumb-separator">/</span>{view === "settings" ? "Preferências" : NAV.find(item => item.id === view)?.label}</p><h1>{pageInfo.title}</h1><p className="page-description">{pageInfo.description}</p></div>
          {view === "settings" ? <span className="scope-badge"><Monitor size={14} /> Este computador</span> : <span className="scope-badge"><span className="status-dot online" />{onlineCount} online</span>}
        </div>
        <div role="status" aria-live="polite" className="feedback-status"><Check size={14} /><span>{status}</span></div>
        {error ? (
          <div role="alert" className="feedback-error"><CircleAlert size={18} /><span>{error}</span><button className="icon-button" aria-label="Fechar aviso" onClick={() => setError("")}><X size={16} /></button></div>
        ) : null}
        {loading ? <div className="loading-state"><LoaderCircle className="animate-spin" size={24} /><strong>Carregando seu letreiro</strong><span>Preparando configurações e informações…</span></div> : <>

        {view === "computers" ? (
          <>
          <div className="overview-metrics">
            <div><span className="metric-icon"><Monitor size={18} /></span><div><span>Computadores registrados</span><strong>{computers.length}</strong></div></div>
            <div><span className="metric-icon metric-icon--green"><Radio size={18} /></span><div><span>Online agora</span><strong>{onlineCount}<small>disponíveis</small></strong></div></div>
            <div><span className="metric-icon"><Unplug size={18} /></span><div><span>Offline</span><strong>{computers.length - onlineCount}</strong></div></div>
            <div><span className="metric-icon"><Check size={18} /></span><div><span>Selecionadas</span><strong>{selectedRows.length}<small>para ações</small></strong></div></div>
          </div>
          <section className="computers-workspace computers-workspace--no-client">
            <div className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow-card">
              <div className="shrink-0 border-b border-slate-800 px-3 py-3 sm:px-4">
                <div className="flex items-center justify-between gap-2"><h2 className="font-semibold">{identityKind === "computer" ? "Computadores" : "Usuários"}</h2><span className="count-badge">{visibleIdentities.length}</span></div>
                <div className="search-field"><Search size={16} /><input aria-label="Buscar computadores" placeholder="Buscar nome, setor ou computador…" value={instanceSearch} onChange={e => setInstanceSearch(e.target.value)} /></div>
                <div className="status-filters mt-2">{([["computer", "Computadores"], ["user", "Usuários"]] as const).map(([value, label]) => <button type="button" key={value} aria-pressed={identityKind === value} className={identityKind === value ? "is-active" : ""} onClick={() => { setIdentityKind(value); setSelected(new Set()); setEditingGroupId(0); setGroupDraftName(""); }}>{label}</button>)}</div>
                <div className="instance-list-toolbar"><div className="status-filters">{[["all", "Todos"], ["online", "Online"], ["offline", "Offline"]].map(([value, label]) => <button type="button" key={value} aria-pressed={instanceStatus === value} className={instanceStatus === value ? "is-active" : ""} onClick={() => setInstanceStatus(value)}>{label}</button>)}</div>{selected.size ? <button type="button" className="text-xs text-sky-300" onClick={() => { setSelected(new Set()); syncProfileFromSelection(new Set()); }}>Limpar seleção</button> : null}</div>
                <div className="station-groups mt-3 rounded-xl border border-slate-800 bg-slate-950/50 p-2">
                  <div className="mb-2 flex items-center justify-between gap-2">
                    <strong className="inline-flex items-center gap-1.5 text-sm text-slate-200"><Users size={14} /> Grupos</strong>
                    <button
                      type="button"
                      className="text-xs text-sky-300"
                      onClick={() => {
                        setEditingGroupId(0);
                        setGroupDraftName("");
                      }}
                    >
                      Novo
                    </button>
                  </div>
                  <div className="mb-2 flex flex-wrap gap-1.5">
                    {stationGroups.length === 0 ? (
                      <span className="text-[11px] text-slate-500">Nenhum grupo. Selecione estações e salve.</span>
                    ) : (
                      stationGroups.map((group) => (
                        <button
                          key={group.id}
                          type="button"
                          className={`rounded-full px-2.5 py-1 text-[11px] font-semibold ${editingGroupId === group.id ? "bg-sky-400 text-slate-950" : "bg-slate-800 text-slate-200"}`}
                          onClick={() => selectGroupMembers(group, true)}
                          title={`${group.members.length} membro(s)`}
                        >
                          {group.name}
                          <span className="ml-1 opacity-70">{group.members.length}</span>
                        </button>
                      ))
                    )}
                  </div>
                  <p className="mb-2 text-[11px] text-slate-500">Ao salvar, o grupo usa os {identityKind === "computer" ? "computadores" : "usuários"} selecionados e acompanha suas sessões online.</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-slate-100"
                      placeholder={editingGroupId ? "Renomear grupo" : "Nome do novo grupo"}
                      value={groupDraftName}
                      onChange={(e) => setGroupDraftName(e.target.value)}
                    />
                    <button
                      type="button"
                      className="rounded-lg bg-sky-400 px-2.5 py-1.5 text-xs font-semibold text-slate-950 disabled:opacity-60"
                      disabled={groupBusy}
                      onClick={() => void saveStationGroup().catch((ex) => setError(errText(ex)))}
                    >
                      {editingGroupId ? "Salvar" : "Criar"}
                    </button>
                    {editingGroupId ? (
                      <button
                        type="button"
                        className="rounded-lg bg-rose-900 px-2.5 py-1.5 text-xs text-slate-100 disabled:opacity-60"
                        disabled={groupBusy}
                        onClick={() => {
                          const group = stationGroups.find((item) => item.id === editingGroupId);
                          if (group) void deleteStationGroup(group).catch((ex) => setError(errText(ex)));
                        }}
                      >
                        Excluir
                      </button>
                    ) : null}
                  </div>
                </div>
              </div>
              <div className="min-h-0 flex-1 overflow-auto">
                <div className="instance-list">
                    {visibleIdentities.length === 0 ? (
                      <div className="empty-state"><Monitor size={28} /><strong>{instances.length === 0 ? "Nenhuma estação conectada" : "Nenhum resultado"}</strong><p>{instances.length === 0 ? "Os computadores aparecerão aqui quando o letreiro se conectar." : "Tente outro nome, setor ou estado de conexão."}</p></div>
                    ) : null}
                    {visibleIdentities.map((group) => {
                      const row = group[0];
                      const targets = group.filter(item => item.online);
                      const applicable = targets.length ? targets : [row];
                      const on = applicable.every(item => selected.has(keyOf(item)));
                      const label = identityKind === "computer" ? row.hostName : (row.nome || row.windowsUser);
                      const selectIdentity = (additive: boolean) => {
                        const next = additive ? new Set(selected) : new Set<string>();
                        const remove = additive && applicable.every(item => next.has(keyOf(item)));
                        for (const item of applicable) remove ? next.delete(keyOf(item)) : next.add(keyOf(item));
                        setSelected(next);
                        syncProfileFromSelection(next, row);
                      };
                      return (
                        <div
                          key={identityKey(row, identityKind)}
                          className={`instance-card ${on ? "is-selected" : ""}`}
                          onClick={(e) => selectIdentity(e.ctrlKey || e.metaKey)}
                          onDoubleClick={() => void openClientConfig(row)}
                        >
                          <input type="checkbox" checked={on} aria-label={`Selecionar ${label}`} onClick={e => e.stopPropagation()} onChange={() => selectIdentity(true)} />
                          <div className="instance-card-content"><div className="instance-card-title"><strong>{label}</strong><span className={`connection-badge ${row.online ? "is-online" : ""}`}><i />{row.online ? "Online" : "Offline"}</span></div><span className="instance-user">{row.windowsUser}</span><div className="instance-meta"><span><Monitor size={12} />{identityKind === "computer" ? `${group.length} usuário(s)` : row.hostName}</span><span>{row.setor || "Sem setor"}</span></div>{group.length > 1 ? <div className="mt-1 flex flex-wrap gap-1">{group.map(item => <button key={keyOf(item)} type="button" className="rounded bg-slate-800 px-1.5 py-0.5 text-[11px] text-slate-300" onClick={e => { e.stopPropagation(); setSelected(new Set([keyOf(item)])); syncProfileFromSelection(new Set([keyOf(item)]), item); }} title="Selecionar esta sessão">{identityKind === "computer" ? item.windowsUser : item.hostName}{item.online ? " · online" : " · offline"}</button>)}</div> : null}</div>
                          <button type="button" className="icon-button" aria-label={`Editar filtros de ${row.nome || row.windowsUser}`} onClick={e => { e.stopPropagation(); void openClientConfig(row); }}><Settings2 size={16} /></button>
                        </div>
                      );
                    })}
                </div>
              </div>
            </div>

            <div className="computer-detail">
              <div className="selection-panel">
              <div className="selection-heading"><div><h2>{selectedRows.length ? `${selectedRows.length} ${selectedRows.length === 1 ? "estação selecionada" : "estações selecionadas"}` : "Selecione uma estação"}</h2><p>{selectedRows.length ? "Aplique um perfil de exibição ou ajuste nome e setor." : "Use as caixas de seleção da lista para escolher os destinos."}</p></div><ArrowRight size={18} /></div>
              <div className="grid shrink-0 gap-2 sm:grid-cols-2">
                <label className="min-w-0 text-sm text-slate-400">
                  Nome
                  <input
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    value={profile.nome}
                    disabled={!oneSelectedUser}
                    placeholder="Nome de exibição"
                    onChange={(e) => setProfile((p) => ({ ...p, nome: e.target.value }))}
                  />
                </label>
                <label className="min-w-0 text-sm text-slate-400">
                  Setor
                  <input
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    value={profile.setor}
                    disabled={!oneSelectedUser}
                    placeholder="Setor de trabalho"
                    onChange={(e) => setProfile((p) => ({ ...p, setor: e.target.value }))}
                  />
                </label>
              </div>
              <div className="flex shrink-0 flex-wrap items-end gap-2">
                <label className="min-w-[12rem] flex-1 text-sm text-slate-400">
                  Perfil de configuração
                  <select
                    className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    value={applyProfileId}
                    onChange={(e) => setApplyProfileId(Number(e.target.value))}
                  >
                    <option value={0}>Escolher perfil…</option>
                    {configProfiles.map((item) => (
                      <option key={item.id} value={item.id}>{item.name}</option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  className="whitespace-nowrap rounded-lg bg-sky-400 px-3 py-2 text-sm font-semibold text-slate-950 disabled:opacity-60"
                  disabled={clientBusy || !selectedRows.length || !applyProfileId}
                  onClick={() => void applyConfigProfileToSelected().catch((ex) => setError(errText(ex)))}
                >
                  {clientBusy ? "Aplicando…" : "Aplicar aos selecionados"}
                </button>
                <button
                  type="button"
                  className="whitespace-nowrap rounded-lg bg-slate-800 px-3 py-2 text-sm font-semibold text-slate-100"
                  disabled={!oneSelectedUser}
                  onClick={() => void saveProfile().catch(ex => setError(errText(ex)))}
                >
                  Salvar nome/setor
                </button>
              </div>
              </div>
            </div>
          </section>
          </>
        ) : null}

        {view === "settings" ? (
          <section className="settings-page" aria-label="Configurações do letreiro">
            <SettingsSummary cfg={localCfg} profiles={configProfiles.length} />
            <nav className="settings-nav" aria-label="Categorias de ajustes">
              {SETTINGS_NAV.filter(item => !userAjustes || item.id !== "connection").map(item => {
                const Icon = item.icon;
                return <button type="button" key={item.id} aria-pressed={settingsSection === item.id} className={settingsSection === item.id ? "is-active" : ""} onClick={() => setSettingsSection(item.id)}><Icon size={16} />{item.label}</button>;
              })}
            </nav>
            <fieldset disabled={saving || !savedConfig} className="min-w-0 space-y-5">
            <div className={settingsSection === "bar" || settingsSection === "notifications" ? "settings-layout" : "min-w-0"}>
              {!userAjustes && settingsSection === "connection" ? (
                <div className="settings-card">
                  <div className="section-heading"><span className="section-icon"><Unplug size={20} /></span><div><h2>Conexão e acesso</h2>
                  <p className="mt-1 text-sm text-slate-400">Conta e API deste computador.</p>
                  </div></div>
                  <div className="mt-4 grid gap-3">
                    <Field label="API" value={localCfg.apiBaseUrl ?? ""} onChange={(v) => patchLocal({ ...localCfg, apiBaseUrl: v })} />
                    <div className="grid gap-3 sm:grid-cols-2">
                      <Field label="Ponto" value={localCfg.ponto ?? ""} onChange={(v) => patchLocal({ ...localCfg, ponto: v })} />
                      <Field label="Nome" value={localCfg.nome ?? ""} onChange={(v) => patchLocal({ ...localCfg, nome: v })} />
                    </div>
                    <Field label="Senha (se o IP exigir)" value={localCfg.password ?? ""} onChange={(v) => patchLocal({ ...localCfg, password: v })} password />
                    <p className="text-xs text-slate-400">A API precisa usar HTTPS; o certificado é sempre verificado.</p>
                  </div>
                </div>
              ) : null}
              {settingsSection === "bar" || settingsSection === "notifications" ? <>
              <div className="settings-card">
                <div className="section-heading"><span className="section-icon">{settingsSection === "bar" ? <SlidersHorizontal size={20} /> : <Bell size={20} />}</span><div><h2>{settingsSection === "bar" ? "Barra do letreiro" : "Notificações"}</h2>
                <p>{settingsSection === "bar" ? "Defina como as informações aparecem na sua área de trabalho." : "Ajuste os cards de aviso, as animações e os sons."}</p></div></div>
                <LetreiroDisplayFields
                  section={settingsSection}
                  cfg={localCfg}
                  onChange={patchLocal}
                  setores={setores}
                  listId="setores-list"
                  presets={painelPresets}
                  sounds={sounds}
                  onSoundsChange={setSounds}
                  onError={setError}
                  onPreview={(priority) => void api.previewNotification(previewNotificationPayload(localCfg, { priority }))
                    .then(() => setStatus("Notificação de teste disparada."))
                    .catch((ex) => setError(errText(ex)))}
                />
              </div>
              <ConfigPreview cfg={localCfg} notifications={settingsSection === "notifications"} editingProfile={!!editingProfileId} />
              </> : null}
            </div>

            {settingsSection === "filters" ? <div className="settings-card">
                <FilterListFields
                  cfg={localCfg}
                  onChange={patchLocal}
                  setores={setores}
                  situacoes={situacoes}
                  sounds={sounds}
                  listId="setores-list-filtros"
                  onPreviewFilter={(row) => void api.previewNotification(previewNotificationPayload(localCfg, {
                    animation: resolveFilterAnimation(row.animation, localCfg.window?.notificationAnimation),
                    sound: resolveFilterSound(row.sound, localCfg.window?.notificationSound),
                  }))
                    .then(() => setStatus(`Teste do filtro “${row.situacao || row.fonte}” disparado.`))
                    .catch((ex) => setError(errText(ex)))}
                  actions={
                    <>
                      <button type="button" className="rounded-lg bg-slate-800 px-3 py-2 text-sm" onClick={() => void restoreGroups().catch((ex) => setError(errText(ex)))}>Restaurar padrão</button>
                    </>
                  }
                />
              </div> : null}

              {!userAjustes && settingsSection === "connection" ? (
                <div className="min-w-0 space-y-4">
                  <DevicesPanel onStatus={setStatus} onError={setError} />
                </div>
              ) : null}

            {!userAjustes && settingsSection === "profiles" ? (
              <div className="min-w-0 overflow-hidden rounded-2xl border border-slate-800 bg-slate-900/80 shadow-card">
                <div className="border-b border-slate-800 px-4 py-4 sm:px-5">
                  <h2 className="text-xl font-bold">Computadores e perfis</h2>
                  <p className="mt-1 text-sm text-slate-400">
                    Escolha o perfil salvo na coluna Perfil para aplicar imediatamente naquela máquina. A posição da faixa permanece no PC de destino.
                  </p>
                </div>
                <div className="max-h-[min(28rem,55vh)] overflow-auto">
                  <table className="profiles-table w-full min-w-[42rem] text-sm">
                    <thead className="sticky top-0 bg-slate-900 text-left text-slate-400">
                      <tr>
                        <th className="w-6 px-3 py-3 font-medium" aria-label="Estado" />
                        {["Nome", "Setor", "Computador", "Usuário", "Perfil"].map((h) => (
                          <th key={h} className="px-3 py-3 font-medium">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {settingsInstances.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="px-3 py-8 text-center text-sm text-slate-400">
                            Nenhum computador com letreiro.
                          </td>
                        </tr>
                      ) : null}
                      {settingsInstances.map((row) => {
                        const busy = assignBusyKey === keyOf(row);
                        const assignedId = assignmentByKey.get(keyOf(row))?.profileId ?? 0;
                        return (
                          <tr key={keyOf(row)} className="border-t border-slate-800 hover:bg-slate-800/40">
                            <td data-label="Conexão" className="px-3 py-3">
                              <span
                                className={`mx-auto block h-2 w-2 rounded-full ${row.online ? "bg-emerald-400" : "bg-rose-500"}`}
                                title={row.online ? "Online" : "Offline"}
                                aria-label={row.online ? "Online" : "Offline"}
                              />
                              <span className="table-status-label">{row.online ? "Online" : "Offline"}</span>
                            </td>
                            <td data-label="Nome" className="max-w-[8rem] truncate px-3 py-3 font-medium" title={row.nome || undefined}>{row.nome || "—"}</td>
                            <td data-label="Setor" className="max-w-[7rem] truncate px-3 py-3" title={row.setor || undefined}>{row.setor || "—"}</td>
                            <td data-label="Computador" className="max-w-[8rem] truncate px-3 py-3" title={row.hostName}>{row.hostName}</td>
                            <td data-label="Usuário" className="max-w-[8rem] truncate px-3 py-3" title={row.windowsUser}>{row.windowsUser}</td>
                            <td data-label="Perfil" className="min-w-[12rem] px-3 py-2">
                              <select
                                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100 disabled:opacity-60"
                                value={assignedId}
                                disabled={busy || clientBusy || configProfiles.length === 0}
                                title={configProfiles.length === 0 ? "Cadastre um perfil abaixo" : undefined}
                                aria-label={`Perfil de ${row.nome || row.windowsUser} em ${row.hostName}`}
                                onChange={(e) => void assignProfileFromSettings(row, Number(e.target.value))}
                              >
                                <option value={0}>{configProfiles.length ? "Sem perfil" : "Sem perfis salvos"}</option>
                                {configProfiles.map((item) => (
                                  <option key={item.id} value={item.id}>{item.name}</option>
                                ))}
                              </select>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : null}

            {settingsSection === "profiles" ? <div className="settings-card">
              <h2 className="text-xl font-bold">Perfis de configuração</h2>
              <p className="mt-1 text-sm text-slate-400">
                Salve a aparência e os filtros atuais para reutilizar depois.{!userAjustes ? " Aplique um perfil aos computadores da lista acima ou aos selecionados na administração." : " Carregue um perfil para preencher os ajustes deste computador."}
              </p>
              <div className="mt-4 grid min-w-0 gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(12rem,16rem)]">
                <label className="min-w-0 text-sm text-slate-400">
                  Perfil
                  <select
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    value={settingsProfileId}
                    disabled={!!editingProfileId}
                    onChange={(e) => selectSettingsProfile(Number(e.target.value))}
                  >
                    <option value={0}>Novo perfil…</option>
                    {configProfiles.map((item) => (
                      <option key={item.id} value={item.id}>{item.name}</option>
                    ))}
                  </select>
                </label>
                <label className="min-w-0 text-sm text-slate-400">
                  Nome
                  <input
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    value={profileDraftName}
                    placeholder="Ex.: TV SEFOC"
                    onChange={(e) => setProfileDraftName(e.target.value)}
                  />
                </label>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  className="rounded-lg bg-sky-400 px-3 py-2 text-sm font-semibold text-slate-950"
                  onClick={() => void saveConfigProfile().catch((ex) => setError(errText(ex)))}
                >
                  Salvar perfil
                </button>
                <button
                  type="button"
                  className="rounded-lg bg-slate-800 px-3 py-2 text-sm disabled:opacity-50"
                  disabled={!settingsProfileId || !!editingProfileId}
                  onClick={() => loadConfigProfile()}
                >
                  Carregar no formulário
                </button>
                <button
                  type="button"
                  className="rounded-lg bg-slate-800 px-3 py-2 text-sm text-rose-200 disabled:opacity-50"
                  disabled={!settingsProfileId || !!editingProfileId}
                  onClick={() => void deleteConfigProfile().catch((ex) => setError(errText(ex)))}
                >
                  Excluir
                </button>
              </div>
            </div> : null}
            </fieldset>
            <div className="settings-savebar">
              {editingProfileId ? <>
                <div><span className="save-indicator is-dirty"><CircleAlert size={17} /></span><div><strong>Editando perfil: {profileDraftName}</strong><p>Os ajustes deste computador serão preservados.</p></div></div>
                <div className="flex flex-wrap gap-2"><button type="button" className="rounded-lg bg-slate-800 px-3 py-2 text-sm disabled:opacity-50" disabled={saving} onClick={cancelProfileEdit}>Cancelar edição</button><button type="button" className="primary-button" disabled={saving} onClick={() => void saveConfigProfile().catch((ex) => setError(errText(ex)))}>{saving ? <LoaderCircle size={16} className="animate-spin" /> : <Save size={16} />}{saving ? "Salvando…" : "Salvar perfil"}</button></div>
              </> : <>
                <div><span className={`save-indicator ${dirty || !savedConfig ? "is-dirty" : ""}`}>{dirty || !savedConfig ? <CircleAlert size={17} /> : <Check size={17} />}</span><div><strong>{!savedConfig ? "Configuração não carregada" : dirty ? "Alterações pendentes" : "Configuração sincronizada"}</strong><p>{!savedConfig ? "Atualize a página para tentar novamente." : dirty ? "Salve para aplicar os ajustes neste computador." : "Personalize seu letreiro em cada categoria acima."}</p></div></div>
                <button type="button" className="primary-button" disabled={saving || !savedConfig} onClick={() => void saveLocal().catch((ex) => setError(errText(ex)))}>{saving ? <LoaderCircle size={16} className="animate-spin" /> : <Save size={16} />}{saving ? "Salvando…" : "Salvar alterações"}</button>
              </>}
            </div>
          </section>
        ) : null}
        </>}
      </main>

      {clientEdit ? (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/70 p-4 sm:p-8"
          role="presentation"
          onClick={() => {
            if (!clientBusy) setClientEdit(null);
          }}
        >
          <div
            role="dialog"
            ref={clientDialogRef}
            aria-modal="true"
            aria-labelledby="client-config-title"
            className="my-auto flex max-h-[min(90vh,100dvh-2rem)] w-full max-w-5xl min-w-0 flex-col overflow-hidden rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex shrink-0 items-start justify-between gap-3 border-b border-slate-800 px-4 py-4 sm:px-5">
              <div>
                <h2 id="client-config-title" className="text-xl font-bold">Filtros e exibição</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Aplica somente em {clientEdit.row.hostName} ({clientEdit.row.windowsUser}).
                  {clientEdit.row.nome ? ` ${clientEdit.row.nome}` : ""}
                </p>
              </div>
              <button
                type="button"
                className="rounded-lg p-2 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
                aria-label="Fechar"
                disabled={clientBusy}
                onClick={() => setClientEdit(null)}
              >
                <X size={18} />
              </button>
            </div>
            <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-4 overflow-y-auto p-4 sm:p-5">
              {configProfiles.length ? (
                <label className="text-sm text-slate-400">
                  Preencher com perfil
                  <select
                    className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                    defaultValue={0}
                    onChange={(e) => {
                      const id = Number(e.target.value);
                      e.currentTarget.value = "0";
                      if (id) fillClientEditFromProfile(id);
                    }}
                  >
                    <option value={0}>Escolher perfil…</option>
                    {configProfiles.map((item) => (
                      <option key={item.id} value={item.id}>{item.name}</option>
                    ))}
                  </select>
                </label>
              ) : null}
              <div className="rounded-2xl border border-slate-800 bg-slate-950/60 p-4">
                <h3 className="text-lg font-bold">Letreiro</h3>
                <p className="mt-1 text-sm text-slate-400">Aparência, tamanho da barra e filtro OS/SP.</p>
                <LetreiroDisplayFields
                  cfg={clientEdit.cfg}
                  onChange={(next) => setClientEdit((cur) => (cur ? { ...cur, cfg: next } : cur))}
                  setores={setores}
                  listId="client-setores-list"
                  presets={painelPresets}
                  sounds={sounds}
                  onSoundsChange={setSounds}
                  onError={setError}
                />
              </div>
              <div className="rounded-2xl border border-slate-800 bg-slate-950/60 p-4">
                <FilterListFields
                  cfg={clientEdit.cfg}
                  onChange={(next) => setClientEdit((cur) => (cur ? { ...cur, cfg: next } : cur))}
                  setores={setores}
                  situacoes={situacoes}
                  sounds={sounds}
                  listId="client-setores-filtros"
                  onPreviewFilter={(row) => void api.previewNotification(previewNotificationPayload(clientEdit.cfg, {
                    animation: resolveFilterAnimation(row.animation, clientEdit.cfg.window?.notificationAnimation),
                    sound: resolveFilterSound(row.sound, clientEdit.cfg.window?.notificationSound),
                  }))
                    .then(() => setStatus(`Teste do filtro “${row.situacao || row.fonte}” disparado.`))
                    .catch((ex) => setError(errText(ex)))}
                />
              </div>
            </div>
            <div className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-slate-800 bg-slate-900 px-4 py-4 sm:px-5">
              <button
                type="button"
                className="rounded-lg bg-slate-800 px-3 py-2 text-sm"
                disabled={clientBusy}
                onClick={() => setClientEdit(null)}
              >
                Cancelar
              </button>
              <button
                type="button"
                className="rounded-lg bg-sky-400 px-4 py-2 text-sm font-semibold text-slate-950 disabled:opacity-60"
                disabled={clientBusy}
                onClick={() => void applyClientConfig()}
              >
                {clientBusy ? "Aplicando…" : "Aplicar configurações"}
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function Field({ label, value, onChange, password }: { label: string; value: string; onChange: (v: string) => void; password?: boolean }) {
  return (
    <label className="min-w-0 text-sm text-slate-400">
      {label}
      <input type={password ? "password" : "text"} className="mt-1 w-full min-w-0 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100" value={value} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}
