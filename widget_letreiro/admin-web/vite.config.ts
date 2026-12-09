import type { IncomingMessage, ServerResponse } from "node:http";
import type { Connect, PreviewServer, ViteDevServer } from "vite";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { readFileSync } from "node:fs";

const appVersion = JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf8")).version as string;
const MOCK_BOARD = {
  sector: "SEFOC",
  columnCount: 4,
  showOs: true,
  showSp: true,
  columns: [
    { id: "col_0", title: "p/ Triagem", statuses: ["Saída p/", "Saída parcial p/", "Entrada Inicial", "Tramit. de Prova p/", "Tramit. de Prévia p/", "Comentário"] },
    { id: "col_1", title: "p/ Execução", statuses: ["Em Execução", "Recebido"] },
    { id: "col_2", title: "Prob. Téc.", statuses: ["Problemas Técnicos", "Problema Técnico"] },
    { id: "col_3", title: "enviar E-mail", statuses: ["Encam. de Docum."] },
  ],
};

function sendJson(res: ServerResponse, data: unknown) {
  res.statusCode = 200;
  res.setHeader("Content-Type", "application/json");
  res.end(JSON.stringify(data));
}

function localPreviewMock(): Connect.NextHandleFunction {
  const config = {
    apiBaseUrl: "https://cgrafsysvm.redecamara.camara.gov.br/sagra/api",
    ponto: "654321",
    nome: "usr_sefoc",
    board: MOCK_BOARD,
    window: { width: 720, speedPxPerSec: 40, opacity: 0.95, transparentBg: false, notificationsEnabled: false, notificationWidth: 320, notificationHeight: 96, notificationAnimation: "fx-iris", tickerHtml: true, tickerCardModel: "fx-02-shimmer" },
  };
  const remoteByTarget: Record<string, unknown> = {
    "PC-DEV\nusr_sefoc": { ...config },
  };
  const configProfiles: { id: number; name: string; payload: unknown }[] = [];
  const profileAssignments: { hostName: string; windowsUser: string; profileId: number; profileName: string }[] = [];
  const stationGroups: { id: number; name: string; members: { hostName: string; windowsUser: string }[] }[] = [
    { id: 1, name: "SEFOC", members: [{ hostName: "PC-DEV", windowsUser: "usr_sefoc" }, { hostName: "PC-CARLOS", windowsUser: "carlos" }] },
  ];
  let nextProfileId = 1;
  let nextGroupId = 2;
  const devices = [
    { id: 1, hostName: "PC-SALA", windowsUser: "ana", status: "pendente", version: "3.0.0", createdAt: new Date().toISOString(), createdIp: "10.0.0.21", lastSeen: null, lastIp: "" },
    { id: 2, hostName: "PC-DEV", windowsUser: "usr_sefoc", status: "aprovado", version: "3.0.0", createdAt: new Date().toISOString(), createdIp: "10.0.0.10", lastSeen: new Date().toISOString(), lastIp: "10.0.0.10" },
  ];
  return (req: IncomingMessage, res: ServerResponse, next: Connect.NextFunction) => {
    let url = (req.url ?? "").split("?")[0];
    // Aliases POST de gravação, como na API real.
    const alias = req.method === "POST" ? url.match(/^(\/api\/letreiro\/(?:config|instances|groups\/\d+|sounds\/[A-Za-z0-9_-]+))\/(update|delete)$/) : null;
    if (alias) {
      url = alias[1];
      req.method = alias[2] === "delete" ? "DELETE" : "PUT";
    }
    const decision = url.match(/^\/api\/letreiro\/dispositivos\/(aprovar|revogar)$/);
    if (decision && req.method === "POST") {
      const chunks: Buffer[] = [];
      req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
      req.on("end", () => {
        const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as { ids?: number[] };
        let updated = 0;
        for (const row of devices) {
          if (!(body.ids ?? []).includes(row.id)) continue;
          if (decision[1] === "aprovar" && row.status === "pendente") { row.status = "aprovado"; updated++; }
          if (decision[1] === "revogar" && row.status !== "revogado") { row.status = "revogado"; updated++; }
        }
        sendJson(res, { status: "ok", updated });
      });
      return;
    }
    if (url === "/api/letreiro/dispositivos") return sendJson(res, { devices, approvalMode: "manual", legacyLogin: true });
    if (url === "/local/me") return sendJson(res, { isAdmin: process.env.LETREIRO_MOCK_ADMIN === "1" });
    if (url === "/local/config" && req.method === "PUT") {
      const chunks: Buffer[] = [];
      req.on("data", chunk => chunks.push(Buffer.from(chunk)));
      req.on("end", () => {
        try {
          Object.assign(config, JSON.parse(Buffer.concat(chunks).toString("utf8")));
          sendJson(res, config);
        } catch {
          res.statusCode = 400;
          res.end(JSON.stringify({ detail: "Configuração inválida" }));
        }
      });
      return;
    }
    if (url === "/local/restore-board") {
      config.board = structuredClone(MOCK_BOARD);
      return sendJson(res, config);
    }
    if (url === "/local/config") return sendJson(res, config);
    if (url === "/api/letreiro/sounds") return sendJson(res, { sounds: [] });
    if (url === "/local/config-profile-assignments") {
      if (req.method !== "PUT") return sendJson(res, { assignments: profileAssignments });
      const chunks: Buffer[] = [];
      req.on("data", chunk => chunks.push(Buffer.from(chunk)));
      req.on("end", () => {
        try {
          const body = JSON.parse(Buffer.concat(chunks).toString("utf8")) as { hostName: string; windowsUser: string; profileId: number };
          const index = profileAssignments.findIndex(row => row.hostName === body.hostName && row.windowsUser === body.windowsUser);
          if (index >= 0) profileAssignments.splice(index, 1);
          const assignment = { ...body, profileName: configProfiles.find(row => row.id === body.profileId)?.name ?? "" };
          if (body.profileId) profileAssignments.push(assignment);
          sendJson(res, assignment);
        } catch {
          res.statusCode = 400;
          res.end(JSON.stringify({ detail: "Atribuição de perfil inválida" }));
        }
      });
      return;
    }
    if (url === "/local/preview-notification") return sendJson(res, { status: "ok" });
    if (url === "/local/config-profiles") {
      if (req.method === "POST") {
        const chunks: Buffer[] = [];
        req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
        req.on("end", () => {
          try {
            const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as { name?: string; payload?: unknown };
            const name = (body.name ?? "").trim();
            if (!name) {
              res.statusCode = 400;
              res.end(JSON.stringify({ detail: "Nome do perfil é obrigatório" }));
              return;
            }
            const existing = configProfiles.find((item) => item.name.toLowerCase() === name.toLowerCase());
            if (existing) {
              existing.name = name;
              existing.payload = body.payload ?? existing.payload;
              sendJson(res, existing);
              return;
            }
            const row = { id: nextProfileId++, name, payload: body.payload ?? { ...config } };
            configProfiles.push(row);
            sendJson(res, row);
          } catch {
            res.statusCode = 400;
            res.end(JSON.stringify({ detail: "perfil inválido" }));
          }
        });
        return;
      }
      return sendJson(res, { profiles: configProfiles });
    }
    const profileMatch = url.match(/^\/local\/config-profiles\/(\d+)$/);
    if (profileMatch) {
      const id = Number(profileMatch[1]);
      const idx = configProfiles.findIndex((item) => item.id === id);
      if (idx < 0) {
        res.statusCode = 404;
        res.end(JSON.stringify({ detail: "perfil não encontrado" }));
        return;
      }
      if (req.method === "DELETE") {
        configProfiles.splice(idx, 1);
        return sendJson(res, { status: "ok" });
      }
      if (req.method === "PUT") {
        const chunks: Buffer[] = [];
        req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
        req.on("end", () => {
          try {
            const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as { name?: string; payload?: unknown };
            const row = configProfiles[idx];
            if (body.name?.trim()) row.name = body.name.trim();
            if (body.payload) row.payload = body.payload;
            sendJson(res, row);
          } catch {
            res.statusCode = 400;
            res.end(JSON.stringify({ detail: "perfil inválido" }));
          }
        });
        return;
      }
    }
    if (url === "/api/letreiro/painel-presets") {
      return sendJson(res, {
        presets: [
          {
            id: 1,
            nome: "TV SEFOC vermelho",
            payload: {
              cardStyle: {
                entryAnimation: "fx-mercury",
                models: { high: { effect: "v80", colors: { bg: "#b91c1c", border: "#fecaca", accent: "#fde047" } } },
                typography: { titleColor: "#fff7ed", situationColor: "#fecaca" },
              },
            },
          },
        ],
      });
    }
    if (url === "/local/setores") return sendJson(res, { setores: ["SEFOC", "Papelaria", "Gravação"] });
    if (url === "/local/situacoes") {
      return sendJson(res, { situacoes: ["Saída p/", "Em Execução", "Recebido", "Encam. de Docum."] });
    }
    if (url === "/api/letreiro/instances") {
      return sendJson(res, {
        instances: [
          { hostName: "PC-DEV", windowsUser: "usr_sefoc", nome: "Dev", setor: "SEFOC", version: "2.18.0", ponto: "654321", online: true, hasConfig: true },
          { hostName: "PC-SALA", windowsUser: "ana", nome: "Ana Souza", setor: "Papelaria", version: process.env.LETREIRO_MOCK_TRUNCATED_CAPTURE === "1" ? "2.40.2" : "2.15.0", ponto: "654321", online: true, hasConfig: true },
          { hostName: "PC-SALA", windowsUser: "bruno", nome: "Bruno Alves", setor: "Gravação", version: "2.18.0", ponto: "654321", online: true, hasConfig: false },
          { hostName: "PC-CARLOS", windowsUser: "carlos", nome: "Carlos Lima", setor: "SEFOC", version: "2.13.2", ponto: "654321", online: false, hasConfig: true },
        ],
      });
    }
    if (url === "/api/letreiro/groups") {
      if (req.method === "POST") {
        const chunks: Buffer[] = [];
        req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
        req.on("end", () => {
          const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as {
            name?: string;
            members?: { hostName: string; windowsUser: string }[];
          };
          const id = nextGroupId++;
          stationGroups.push({ id, name: body.name?.trim() || `Grupo ${id}`, members: body.members ?? [] });
          sendJson(res, { status: "ok", id });
        });
        return;
      }
      return sendJson(res, { groups: stationGroups, identityGroups: true });
    }
    const groupMatch = url.match(/^\/api\/letreiro\/groups\/(\d+)$/);
    if (groupMatch) {
      const groupId = Number(groupMatch[1]);
      const index = stationGroups.findIndex((item) => item.id === groupId);
      if (req.method === "PUT") {
        const chunks: Buffer[] = [];
        req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
        req.on("end", () => {
          if (index < 0) {
            res.statusCode = 404;
            return sendJson(res, { detail: "Grupo não encontrado." });
          }
          const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as {
            name?: string;
            members?: { hostName: string; windowsUser: string }[];
          };
          stationGroups[index] = {
            id: groupId,
            name: body.name?.trim() || stationGroups[index].name,
            members: body.members ?? stationGroups[index].members,
          };
          sendJson(res, { status: "ok" });
        });
        return;
      }
      if (req.method === "DELETE") {
        if (index >= 0) stationGroups.splice(index, 1);
        return sendJson(res, { status: "ok" });
      }
    }
    if (url === "/api/letreiro/config") {
      if (req.method === "PUT") {
        const chunks: Buffer[] = [];
        req.on("data", (chunk) => chunks.push(Buffer.from(chunk)));
        req.on("end", () => {
          try {
            const body = JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}") as {
              payload?: unknown;
              hostName?: string;
              targetUser?: string;
              applyToAll?: boolean;
            };
            if (!body.applyToAll && body.hostName && body.targetUser) {
              remoteByTarget[`${body.hostName}\n${body.targetUser}`] = body.payload ?? {};
            }
            sendJson(res, { ok: true });
          } catch {
            res.statusCode = 400;
            res.end(JSON.stringify({ detail: "payload inválido" }));
          }
        });
        return;
      }
      const query = new URL(req.url ?? "/", "http://letreiro.local").searchParams;
      const key = `${query.get("host") ?? ""}\n${query.get("user") ?? ""}`;
      return sendJson(res, { payload: remoteByTarget[key] ?? { ...config } });
    }
    next();
  };
}

function attachMock(server: ViteDevServer | PreviewServer) {
  server.middlewares.use(localPreviewMock());
}

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(appVersion) },
  plugins: [
    react(),
    {
      name: "letreiro-local-mock",
      configureServer: attachMock,
      configurePreviewServer: attachMock,
    },
  ],
  base: "./",
  server: {
    port: 17891,
  },
  preview: {
    port: 17891,
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
