/**
 * Orquestra render do Análise Lab: tenta Folder Opener 1.4+, senão servidor.
 */
import {
  commitAnaliseLabRender,
  fallbackAnaliseLabRender,
  prepareAnaliseLabRender,
  reportAnaliseLabRenderProgress,
  type AnaliseLabRenderPlan,
} from "@/api/analiseLab";
import {
  fetchLocalAnaliseLabProgress,
  probeLocalAnaliseLab,
  startLocalAnaliseLabRender,
} from "@/lib/sagraLocalOpener";

export type AnaliseLabRenderOutcome =
  | { execution: "local"; plan: AnaliseLabRenderPlan }
  | { execution: "server" };

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitLocalJob(
  ano: number,
  osId: number,
  plan: AnaliseLabRenderPlan,
  sessionId: string,
): Promise<void> {
  for (;;) {
    const progress = await fetchLocalAnaliseLabProgress(sessionId);
    try {
      await reportAnaliseLabRenderProgress(ano, osId, {
        token: plan.token,
        done: progress.done,
        total: progress.total || plan.total || 0,
      });
    } catch {
      // progresso na sessão é best-effort
    }
    if (progress.finished) {
      if (progress.cancelled) {
        throw new Error("Render local cancelado.");
      }
      if (progress.error) {
        throw new Error(progress.error);
      }
      await commitAnaliseLabRender(ano, osId, {
        token: plan.token,
        engine: "local",
      });
      return;
    }
    await sleep(750);
  }
}

export async function startAnaliseLabRender(
  ano: number,
  osId: number,
): Promise<AnaliseLabRenderOutcome> {
  const prepared = await prepareAnaliseLabRender(ano, osId);
  const plan = prepared.plan;
  const probe = await probeLocalAnaliseLab();
  if (probe.ok) {
    try {
      const started = await startLocalAnaliseLabRender(
        plan as unknown as Record<string, unknown>,
      );
      await waitLocalJob(ano, osId, plan, started.session_id);
      return { execution: "local", plan };
    } catch {
      // fallback silencioso
    }
  }
  await fallbackAnaliseLabRender(ano, osId);
  return { execution: "server" };
}
