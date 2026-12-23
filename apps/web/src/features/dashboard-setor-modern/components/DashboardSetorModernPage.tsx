import {
  Check,
  ChevronRight,
  KeyRound,
  LayoutDashboard,
  Maximize2,
  Minimize2,
  RefreshCw,
  Settings2,
  WifiOff,
} from "lucide-react";
import {
  type ReactNode,
  type CSSProperties,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { useAuthStore } from "@/features/auth/authStore";
import { hasPainelTabletAccess } from "@/features/auth/permissions";
import { TabletOsModal } from "@/features/dashboard-tablet/components/TabletOsModal";
import { isRecebimentoChapasTabletCard } from "@/features/dashboard-tablet/recebimentoChapas";
import { DEFAULT_DASHBOARD_CONFIG } from "@/features/dashboard-setor/constants";
import { DashboardSetorSettingsModal } from "@/features/dashboard-setor/components/DashboardSetorSettingsModal";
import { useDashboardFreshness } from "@/features/dashboard-setor/hooks/useDashboardFreshness";
import { useDashboardSetorData } from "@/features/dashboard-setor/hooks/useDashboardSetorData";
import { useScreenWakeLock } from "@/features/dashboard-setor/hooks/useScreenWakeLock";
import {
  normalizeDashboardConfigFromRemote,
  resolveDashboardHeading,
  showsAndamentoTime,
} from "@/features/dashboard-setor/normalizeConfig";
import type {
  DashboardConfig,
  DashboardOsItem,
} from "@/features/dashboard-setor/types";
import {
  buildDashboardConfigSignature,
  getVisibleDashboardColumns,
} from "@/features/dashboard-setor/utils";
import { useSyncAndamentosServiceAlert } from "@/features/sync-andamentos/useSyncAndamentosServiceAlert";
import {
  persistPainelDeviceConfig,
  usePainelOsRemoteConfig,
} from "@/features/dashboard-setor/hooks/usePainelOsRemoteConfig";
import { usePainelTerminalState } from "@/features/painel-terminal/usePainelTerminalKey";

import {
  loadModernDashboardConfig,
  saveModernDashboardConfig,
} from "../configStorage";
import { useBoardMotion } from "../hooks/useBoardMotion";
import { useSectorArrivalSound } from "../hooks/useSectorArrivalSound";
import { sortModernDashboardColumns } from "../sortColumns";
import { buildBoardSpacing } from "../boardSpacing";
import { boardRootStyle, laneBoardStyle } from "../cardStyle";
import { AndamentoClock } from "./AndamentoTimer";
import { ModernLaneContent } from "./ModernLaneContent";
import { PainelConsultaTerminal } from "./PainelConsultaTerminal";
import "../dashboard-setor-modern.css";
import "../dashboard-setor-modern-cards.css";

function TerminalStatusSection({
  isAuthenticated,
  sessionHasTablet,
  sessionName,
  terminal,
  cardLaunchEnabled,
}: {
  isAuthenticated: boolean;
  sessionHasTablet: boolean;
  sessionName?: string;
  terminal: ReturnType<typeof usePainelTerminalState>;
  cardLaunchEnabled: boolean;
}) {
  let tone: "info" | "pending" | "ok" | "warn" = "info";
  let body: ReactNode;
  if (isAuthenticated) {
    tone = sessionHasTablet ? "ok" : "warn";
    body = sessionHasTablet ? (
      <p>
        Painel aberto com login{sessionName ? ` (${sessionName})` : ""}: o
        código de terminal não é necessário.{" "}
        {cardLaunchEnabled
          ? "Toque no card para lançar andamento; o operador confirma pelo rosto ou pelo ponto."
          : "Para lançar andamento pelo card, marque a opção abaixo."}
      </p>
    ) : (
      <p>
        Painel aberto com login{sessionName ? ` (${sessionName})` : ""}, mas
        este usuário não tem a permissão de <strong>painel tablet</strong>: o
        lançamento pelo card fica desligado. Libere em Controle de Acesso.
      </p>
    );
  } else if (!terminal || terminal.status === "idle") {
    body = <p>Consultando a chave deste terminal…</p>;
  } else if (terminal.status === "pendente") {
    tone = "pending";
    body = (
      <>
        <p>Código para liberar este terminal:</p>
        <p className="setor-modern-terminal-info-code">
          {terminal.codigo ?? "—"}
        </p>
        <p>
          No admin: <strong>Painéis OS → Terminais sem login</strong>, digite
          este código e clique em Aprovar. Para lançar andamento pelo card,
          marque também a permissão de painel tablet.
        </p>
      </>
    );
  } else if (terminal.status === "ativa") {
    tone = terminal.podeLancar ? "ok" : "warn";
    body = terminal.podeLancar ? (
      <p>
        Terminal liberado.{" "}
        {cardLaunchEnabled
          ? "Toque no card para lançar andamento."
          : "Para lançar andamento pelo card, marque a opção abaixo."}
      </p>
    ) : (
      <p>
        Terminal liberado, mas o IP não tem a permissão de painel tablet: o
        lançamento pelo card fica desligado. Libere em Controle de Acesso.
      </p>
    );
  } else if (terminal.status === "erro") {
    tone = "warn";
    body = <p>Não foi possível consultar a chave deste terminal agora.</p>;
  } else {
    tone = "warn";
    body = (
      <p>
        Terminal {terminal.status === "revogada" ? "revogado" : "sem liberação"}
        {terminal.motivo ? `: ${terminal.motivo}` : "."} Recarregue o painel para
        gerar um novo código.
      </p>
    );
  }
  return (
    <section className="setor-modern-terminal-info" data-tone={tone}>
      <h3>
        <KeyRound size={15} aria-hidden="true" />{" "}
        {isAuthenticated ? "Lançamento pelo card" : "Terminal sem login"}
      </h3>
      {body}
    </section>
  );
}

export function DashboardSetorModernPage() {
  const userSector = useAuthStore((s) => s.user?.setor);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const sessionPermissions = useAuthStore((s) => s.permissions);
  const sessionName = useAuthStore((s) => s.user?.nome);
  const sessionHasTablet =
    isAuthenticated &&
    sessionPermissions != null &&
    hasPainelTabletAccess(sessionPermissions);
  const [launchItem, setLaunchItem] = useState<DashboardOsItem | null>(null);
  const [config, setConfig] = useState(() =>
    loadModernDashboardConfig(userSector),
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [fullscreenError, setFullscreenError] = useState<string | null>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const rootRef = useRef<HTMLDivElement>(null);
  const settingsButton = useRef<HTMLButtonElement>(null);
  const { playArrivalSound } = useSectorArrivalSound(
    config.notificationSounds,
    config.notificationSound,
  );
  useScreenWakeLock();

  usePainelOsRemoteConfig({
    route: "setor-moderno",
    config,
    setConfig,
    fallbackSector: userSector,
  });

  const data = useDashboardSetorData({
    config,
    onSectorArrival: (priority) => {
      void playArrivalSound(priority);
    },
  });
  const freshness = useDashboardFreshness(data);
  const syncAlert = useSyncAndamentosServiceAlert();
  const terminal = usePainelTerminalState();
  const terminalPendingCode =
    terminal?.status === "pendente" ? terminal.codigo : undefined;
  // Lançamento pelo card (opção ligada na configuração):
  // - com login: usuário com permissão de painel tablet (rotas do tablet);
  // - sem login: chave do terminal ativa com permissão de painel tablet no IP.
  const cardLaunch = config.cardLaunch;
  const launchChannel: "tablet" | "terminal" | null = isAuthenticated
    ? sessionHasTablet
      ? "tablet"
      : null
    : terminal?.status === "ativa" && terminal.podeLancar === true
      ? "terminal"
      : null;
  const canLaunchFromCard =
    cardLaunch?.enabled === true && launchChannel != null;
  const handleCardActivate = useCallback((item: DashboardOsItem) => {
    if (isRecebimentoChapasTabletCard(item)) return;
    setLaunchItem(item);
  }, []);
  const modalOpen = settingsOpen || launchItem != null;
  const showTime = showsAndamentoTime(config);
  const heading = resolveDashboardHeading(config);
  const cardSkinKey = useMemo(
    () => JSON.stringify(config.cardStyle ?? null),
    [config.cardStyle],
  );
  const columns = useMemo(
    () => sortModernDashboardColumns(getVisibleDashboardColumns(data.columns)),
    [data.columns],
  );
  const total = columns.reduce((sum, col) => sum + col.items.length, 0);
  const grouped = columns.some((col) => (col.displayColumns ?? 1) > 1);
  const visualColumns = columns.reduce((sum, col) => sum + (col.displayColumns ?? 1), 0);
  const spacing = buildBoardSpacing(columns);
  useBoardMotion(boardRef, columns, {
    sectorItemKeys: data.sectorItemKeys,
    configKey: buildDashboardConfigSignature(config),
    enabled: data.hasLoadedOnce,
  });

  useEffect(() => {
    const onChange = () => setFullscreen(Boolean(document.fullscreenElement));
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  useEffect(() => {
    if (!canLaunchFromCard) setLaunchItem(null);
  }, [canLaunchFromCard]);

  useEffect(() => {
    if (!launchItem) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setLaunchItem(null);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [launchItem]);

  // O modal compartilhado mantém todas as configurações; o contêiner adiciona foco e Escape.
  useEffect(() => {
    if (!settingsOpen) return;
    const dialog =
      rootRef.current?.querySelector<HTMLElement>('[role="dialog"]');
    const focusable = () =>
      Array.from(
        dialog?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input:not(:disabled), select:not(:disabled), [tabindex="0"]',
        ) ?? [],
      );
    focusable()[0]?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setSettingsOpen(false);
      }
      if (event.key !== "Tab") return;
      const elements = focusable();
      const first = elements[0];
      const last = elements[elements.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      settingsButton.current?.focus();
    };
  }, [settingsOpen]);

  const applyConfig = (next: DashboardConfig) => {
    const normalized = normalizeDashboardConfigFromRemote(next, userSector);
    saveModernDashboardConfig(normalized);
    void persistPainelDeviceConfig(normalized);
    setConfig(normalized);
    setSettingsOpen(false);
  };

  const toggleFullscreen = async () => {
    try {
      setFullscreenError(null);
      if (document.fullscreenElement) await document.exitFullscreen();
      // No documento, e não no painel: a troca de versão substitui o painel sem sair da tela cheia.
      else await document.documentElement.requestFullscreen();
    } catch {
      setFullscreenError(
        "Não foi possível ativar a tela cheia neste navegador.",
      );
    }
  };

  const status = syncAlert
    ? "Sincronização de andamentos interrompida"
    : data.fetchError
      ? "Falha ao atualizar os dados"
      : freshness.level === "live"
        ? "Em tempo real"
        : freshness.level === "degraded"
          ? "Atualização periódica"
          : freshness.level === "loading"
            ? "Conectando"
            : "Aguardando sincronização";

  return (
    <div
      className="setor-modern"
      ref={rootRef}
      data-heading-color={
        config.cardStyle?.typography?.heading?.color ? "1" : undefined
      }
      data-column-color={
        config.cardStyle?.typography?.column?.color ? "1" : undefined
      }
      data-custom-header={config.theme?.headerBg ? "1" : undefined}
      style={boardRootStyle(config)}
    >
      <div className="setor-modern-workspace" inert={modalOpen || undefined}>
        <header className="setor-modern-header">
          <div className="setor-modern-identity">
            <div className="setor-modern-mark" aria-hidden="true">
              <LayoutDashboard size={23} />
            </div>
            <div>
              <div className="setor-modern-eyebrow">
                SAGRA <ChevronRight size={10} /> PAINEL DE PRODUÇÃO
              </div>
              <div
                className={`setor-modern-connection ${syncAlert || data.fetchError ? "is-alert" : freshness.statusClass}`}
                role="status"
              >
                <i aria-hidden="true" />
                <div>
                  <strong>{status}</strong>
                  <span>{freshness.label}</span>
                </div>
              </div>
            </div>
          </div>
          <div className="setor-modern-heading">
            <h1 title={heading}>{heading}</h1>
          </div>
          <div className="setor-modern-actions">
            {terminalPendingCode && (
              <button
                type="button"
                className="setor-modern-terminal-chip"
                title="Terminal aguardando liberação. No admin: Painéis OS → Terminais sem login → informe este código."
                aria-label={`Código para liberar este terminal: ${terminalPendingCode}`}
                onClick={() => setSettingsOpen(true)}
              >
                <KeyRound size={14} aria-hidden="true" />
                <span className="setor-modern-terminal-chip-label">
                  Liberar terminal
                </span>
                <span className="setor-modern-terminal-chip-code">
                  {terminalPendingCode}
                </span>
              </button>
            )}
            {document.fullscreenEnabled && (
              <button
                className="setor-modern-button setor-modern-icon-button"
                type="button"
                onClick={() => {
                  void toggleFullscreen();
                }}
                aria-label={
                  fullscreen ? "Sair da tela cheia" : "Entrar em tela cheia"
                }
              >
                {fullscreen ? <Minimize2 size={18} /> : <Maximize2 size={18} />}
              </button>
            )}
            <button
              ref={settingsButton}
              className="setor-modern-button setor-modern-icon-button"
              type="button"
              onClick={() => setSettingsOpen(true)}
              aria-label="Configurações do painel"
              title="Configurar painel"
            >
              <Settings2 size={18} />
            </button>
          </div>
        </header>

        <main className="setor-modern-main">
          {(data.fetchError || fullscreenError || syncAlert) && (
            <div className="setor-modern-notice" role="alert">
              <WifiOff size={16} />
              <span>
                {fullscreenError ??
                  (syncAlert
                    ? "O serviço de sincronização de andamentos está parado. Os dados podem estar desatualizados."
                    : data.hasLoadedOnce
                      ? "Não foi possível atualizar. Exibindo os últimos dados recebidos."
                      : "Não foi possível carregar as OPs.")}
              </span>
              {data.fetchError && (
                <button
                  type="button"
                  onClick={() => {
                    void data.fetchData();
                  }}
                  disabled={data.isFetching}
                >
                  <RefreshCw
                    size={14}
                    className={data.isFetching ? "is-spinning" : ""}
                  />
                  Tentar novamente
                </button>
              )}
            </div>
          )}

          <AndamentoClock enabled={showTime}>
            <div
              className="setor-modern-board"
              ref={boardRef}
              data-columns={String(Math.max(columns.length, 1))}
              data-grouped={grouped ? "1" : undefined}
              data-spaced={spacing.hasSpacing ? "1" : undefined}
              style={{ ...boardRootStyle(config), "--sm-board-columns": Math.max(visualColumns, 1), "--sm-board-tracks": spacing.tracks } as CSSProperties}
              aria-label="Fila de produção por etapa"
              aria-busy={!data.hasLoadedOnce}
            >
              {columns.map((col, index) => (
                <section
                  className="setor-modern-lane"
                  key={col.id}
                  style={{ ...laneBoardStyle(index, col, config.theme), ...(spacing.hasSpacing ? { gridColumn: spacing.positions[index] } : grouped ? { gridColumn: `span ${col.displayColumns ?? 1}` } : {}), "--sm-lane-columns": col.displayColumns ?? 1 } as CSSProperties}
                  aria-label={col.title}
                >
                  <header className="setor-modern-lane-header">
                    <div>
                      <i aria-hidden="true" />
                      <h2 title={col.title}>{col.title}</h2>
                      {col.items.length > 0 && (
                        <span
                          className="setor-modern-lane-count"
                          key={col.items.length}
                        >
                          {col.items.length}
                        </span>
                      )}
                    </div>
                    <div className="setor-modern-lane-meter" aria-hidden="true">
                      <span
                        style={{
                          width: `${total ? (col.items.length / total) * 100 : 0}%`,
                        }}
                      />
                    </div>
                  </header>
                  <ModernLaneContent
                    items={col.items}
                    count={col.displayColumns ?? 1}
                    title={col.title}
                    loading={!data.hasLoadedOnce && !data.fetchError}
                    showTime={showTime}
                    cardStyle={config.cardStyle}
                    cardSkinKey={cardSkinKey}
                    onActivate={canLaunchFromCard ? handleCardActivate : undefined}
                  />
                  <footer className={`setor-modern-lane-footer${(col.displayColumns ?? 1) > 1 ? " setor-modern-lane-footer-grouped" : ""}`}>
                    <span>
                      {col.items.length > 0
                        ? `${col.items.length} ${col.items.length === 1 ? "OP" : "OPs"}`
                        : ""}
                    </span>
                  </footer>
                </section>
              ))}
              {columns.length === 0 && (
                <div className="setor-modern-all-empty">
                  <Check size={28} />
                  <h2>Nenhuma etapa com OPs</h2>
                  <p>
                    As colunas vazias estão ocultas conforme a configuração.
                  </p>
                  <button
                    type="button"
                    className="setor-modern-button"
                    onClick={() => setSettingsOpen(true)}
                  >
                    Configurar colunas
                  </button>
                </div>
              )}
            </div>
          </AndamentoClock>
        </main>
      </div>

      <DashboardSetorSettingsModal
        open={settingsOpen}
        config={config}
        setoresList={data.setoresList}
        andamentosList={data.andamentosList}
        onClose={() => setSettingsOpen(false)}
        onSave={applyConfig}
        showTimeOption
        cardLaunchOption
        topSection={
          <TerminalStatusSection
            isAuthenticated={isAuthenticated}
            sessionHasTablet={sessionHasTablet}
            sessionName={sessionName}
            terminal={terminal}
            cardLaunchEnabled={cardLaunch?.enabled === true}
          />
        }
        onClearCache={() =>
          applyConfig({
            ...DEFAULT_DASHBOARD_CONFIG,
            sector: userSector || DEFAULT_DASHBOARD_CONFIG.sector,
          })
        }
      />

      <PainelConsultaTerminal config={config.terminalConsulta} blocked={modalOpen} authenticated={isAuthenticated} />

      {launchItem && canLaunchFromCard ? (
        <TabletOsModal
          item={launchItem}
          panelSector={config.sector}
          cardIdentity={cardLaunch?.identityMode ?? "face"}
          channel={launchChannel ?? "terminal"}
          onClose={() => setLaunchItem(null)}
          onAndamentoSaved={() => {
            void data.fetchData();
          }}
        />
      ) : null}
    </div>
  );
}
