import { Settings } from "lucide-react";
import { useCallback, useRef, useState } from "react";

import { useAuthStore } from "@/features/auth/authStore";

import {
  clearDashboardConfigCache,
  loadDashboardConfig,
  saveDashboardConfig,
} from "../configStorage";
import { DEFAULT_DASHBOARD_CONFIG } from "../constants";
import { resolveDashboardHeading } from "../normalizeConfig";
import { useSyncAndamentosServiceAlert } from "@/features/sync-andamentos/useSyncAndamentosServiceAlert";

import { useDashboardFreshness } from "../hooks/useDashboardFreshness";
import { useDashboardSetorData } from "../hooks/useDashboardSetorData";
import {
  persistPainelDeviceConfig,
  usePainelOsRemoteConfig,
} from "../hooks/usePainelOsRemoteConfig";
import { usePriorityAlert } from "../hooks/usePriorityAlert";
import { useScreenWakeLock } from "../hooks/useScreenWakeLock";
import { formatQueueDisplayLabel, getVisibleDashboardColumns } from "../utils";
import type { DashboardConfig } from "../types";
import { DashboardSetorSettingsModal } from "./DashboardSetorSettingsModal";
import "../dashboard-setor.css";
import { toast } from "@/components/ui/toastStore";

const COLUMN_HEADER_CLASSES = [
  "column-header-first",
  "column-header-second",
  "column-header-third",
  "column-header-fourth",
  "column-header-fifth",
] as const;

function footerLabel(count: number): string {
  if (count === 0) {
    return "";
  }
  return `${count} ${count === 1 ? "OP" : "OPs"}`;
}

export function DashboardSetorPage() {
  const userSetor = useAuthStore((s) => s.user?.setor);
  const [config, setConfig] = useState<DashboardConfig>(() =>
    loadDashboardConfig(userSetor),
  );
  const [showSettings, setShowSettings] = useState(false);
  const configRef = useRef(config);
  configRef.current = config;

  usePainelOsRemoteConfig({
    route: "setor",
    config,
    setConfig,
    fallbackSector: userSetor,
  });

  const { triggerPriorityAlert } = usePriorityAlert(
    config.notificationSounds,
    config.notificationSound,
  );

  useScreenWakeLock();

  const {
    columns,
    lastSyncAt,
    setoresList,
    andamentosList,
    fetchError,
    fetchData,
    resetDataState,
    wsStatus,
    hasLoadedOnce,
  } = useDashboardSetorData({
    config,
    onNewItems: (priority) => {
      void triggerPriorityAlert(priority);
    },
  });

  const freshness = useDashboardFreshness({
    hasLoadedOnce,
    lastSyncAt,
    wsStatus,
    fetchError,
  });

  const syncAndamentosAlert = useSyncAndamentosServiceAlert();

  const visibleColumns = getVisibleDashboardColumns(columns);
  const visibleColumnCount = Math.max(visibleColumns.length, 1);

  const applyConfig = useCallback(
    (next: DashboardConfig) => {
      const normalized = {
        ...next,
        columnCount: next.columns.length,
      };
      saveDashboardConfig(normalized);
      void persistPainelDeviceConfig(normalized);
      setConfig(normalized);
      resetDataState();
    },
    [resetDataState],
  );

  const handleSaveSettings = (next: DashboardConfig) => {
    setShowSettings(false);
    applyConfig(next);
  };

  const handleClearCache = () => {
    clearDashboardConfigCache();
    const defaults = {
      ...DEFAULT_DASHBOARD_CONFIG,
      columnCount: DEFAULT_DASHBOARD_CONFIG.columns.length,
    };
    setShowSettings(false);
    applyConfig(defaults);
    toast.success("✅ Cache limpo! Configuração padrão restaurada.");
  };

  return (
    <div className="dashboard-setor-page" aria-busy={!hasLoadedOnce}>
      <header
        className={[
          "dashboard-setor-header",
          syncAndamentosAlert ? "dashboard-setor-header--sync-alert" : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <div className="dashboard-setor-header-left">
          <div className="dashboard-setor-status-indicator">
            <span
              className={`dashboard-setor-connection-status ${freshness.statusClass}`}
              aria-hidden
            />
            <span>
              {syncAndamentosAlert
                ? "Sync andamentos parado"
                : freshness.label}
            </span>
          </div>
        </div>

        <div className="dashboard-setor-header-center">
          <h1>{resolveDashboardHeading(config)}</h1>
        </div>

        <div className="dashboard-setor-header-right">
          <button
            type="button"
            className="dashboard-setor-settings-btn"
            onClick={() => setShowSettings(true)}
            aria-label="Configurações do painel"
          >
            <Settings className="size-5" />
          </button>
        </div>
      </header>

      <main
        className="dashboard-setor-board"
        data-columns={String(visibleColumnCount)}
      >
        {visibleColumns.map((col, index) => (
          <div key={col.id} className="dashboard-setor-column">
            <div
              className={[
                "dashboard-setor-column-header",
                COLUMN_HEADER_CLASSES[index] ?? "",
              ]
                .filter(Boolean)
                .join(" ")}
            >
              <span className="dashboard-setor-column-title">{col.title}</span>
              {col.items.length > 0 && (
                <span className="dashboard-setor-column-count">
                  {col.items.length}
                </span>
              )}
            </div>

            <div className="dashboard-setor-column-content">
              {col.items.map((os) => (
                <div
                  key={os.uniqueKey}
                  className={[
                    "dashboard-setor-card",
                    os.isNew ? "is-new" : "",
                    os.priorityType ?? "",
                    os.row_kind === "sub_os" ? "sub-os-card" : "",
                  ]
                    .filter(Boolean)
                    .join(" ")}
                >
                  <div className="dashboard-setor-card-header">
                    <span className="dashboard-setor-os-number">
                      {formatQueueDisplayLabel(os)}
                    </span>
                  </div>
                  <div
                    className="dashboard-setor-os-situation"
                    title={os.displaySituacao}
                  >
                    {os.displaySituacao}
                  </div>
                </div>
              ))}
            </div>

            <div className="dashboard-setor-column-footer">
              <span className="dashboard-setor-column-footer-content">
                {footerLabel(col.items.length)}
              </span>
            </div>
          </div>
        ))}
      </main>

      <DashboardSetorSettingsModal
        open={showSettings}
        config={config}
        setoresList={setoresList}
        andamentosList={andamentosList}
        onClose={() => setShowSettings(false)}
        onSave={handleSaveSettings}
        onClearCache={handleClearCache}
      />
    </div>
  );
}
