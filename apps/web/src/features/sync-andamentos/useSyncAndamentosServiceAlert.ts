import { useEffect, useState } from "react";

import {
  fetchSyncAndamentosServiceStatus,
  type SyncAndamentosServiceStatus,
} from "./api";

/** Intervalo de poll do status SCM do sync andamentos. */
export const SYNC_ANDAMENTOS_STATUS_POLL_MS = 10_000;

export function useSyncAndamentosServiceAlert(
  enabled = true,
  alertDelayMs = 0,
): boolean {
  const [alert, setAlert] = useState(false);

  useEffect(() => {
    if (!enabled) {
      setAlert(false);
      return;
    }

    let cancelled = false;
    let timer: number | null = null;
    let polling = false;
    let firstAlertAt: number | null = null;

    const poll = async () => {
      if (cancelled || document.hidden || polling) {
        return;
      }
      polling = true;
      try {
        const status: SyncAndamentosServiceStatus =
          await fetchSyncAndamentosServiceStatus();
        if (cancelled || document.hidden) {
          return;
        }
        if (!status.alert) {
          firstAlertAt = null;
          setAlert(false);
          return;
        }

        const now = performance.now();
        firstAlertAt ??= now;
        if (alertDelayMs === 0 || now - firstAlertAt > alertDelayMs) {
          setAlert(true);
        }
      } catch {
        firstAlertAt = null;
      } finally {
        polling = false;
      }
    };

    const schedule = () => {
      if (cancelled) {
        return;
      }
      timer = window.setTimeout(() => {
        void poll().finally(() => {
          schedule();
        });
      }, SYNC_ANDAMENTOS_STATUS_POLL_MS);
    };

    void poll().finally(() => {
      schedule();
    });

    const onVisibility = () => {
      if (document.hidden) {
        firstAlertAt = null;
        return;
      }
      void poll();
    };
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelled = true;
      if (timer != null) {
        window.clearTimeout(timer);
      }
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [enabled, alertDelayMs]);

  return alert;
}
