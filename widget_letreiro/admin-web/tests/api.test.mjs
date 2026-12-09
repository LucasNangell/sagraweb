import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

globalThis.window = { location: { search: "" } };
globalThis.sessionStorage = { getItem: () => "" };
const source = readFileSync(new URL("../src/api.ts", import.meta.url), "utf8");
const compiled = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { api, ApiError, HtmlApiResponse } = await import(`data:text/javascript;base64,${Buffer.from(compiled).toString("base64")}`);

function recorder(responses) {
  const calls = [];
  globalThis.fetch = async (path, init = {}) => {
    calls.push({ path, method: init.method ?? "GET", body: init.body ? JSON.parse(init.body) : undefined });
    const next = responses.shift() ?? { status: 200, body: "{}" };
    return new Response(next.body, { status: next.status, headers: { "Content-Type": next.type ?? "application/json" } });
  };
  return calls;
}

test("o painel não expõe comandos remotos nem capturas de tela", () => {
  for (const name of ["commands", "runCommand", "runAdhoc", "jobs", "clearJobs", "screenshotCapability", "screenshotResult", "settings", "saveSettings"]) {
    assert.equal(name in api, false, name);
  }
  assert.equal(/\/api\/letreiro\/(jobs|commands|screenshot|settings)/.test(source), false);
});

test("gravações usam POST nas rotas novas", async () => {
  const calls = recorder([{ status: 200, body: '{"ok":true}' }]);
  await api.putConfig({ board: { sector: "SEFOC" } }, "PC1", "ana");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].path, "/api/letreiro/config/update");
  assert.equal(calls[0].body.hostName, "PC1");
});

test("servidor anterior: repete com o método antigo quando a rota POST não existe", async () => {
  let calls = recorder([{ status: 404, body: '{"detail":"Not Found"}' }, { status: 200, body: "{}" }]);
  await api.updateGroup(3, "Sala", []);
  assert.deepEqual(calls.map(c => `${c.method} ${c.path}`), ["POST /api/letreiro/groups/3/update", "PUT /api/letreiro/groups/3"]);
  assert.equal(calls[1].body.windowsUser, "");

  calls = recorder([{ status: 405, body: '{"detail":"Method Not Allowed"}' }, { status: 200, body: "{}" }]);
  await api.deleteSound("alerta");
  assert.deepEqual(calls.map(c => `${c.method} ${c.path}`), ["POST /api/letreiro/sounds/alerta/delete", "DELETE /api/letreiro/sounds/alerta?windowsUser="]);
});

test("não repete a gravação quando o erro é de autorização", async () => {
  const calls = recorder([{ status: 403, body: '{"detail":"Acesso restrito"}' }]);
  await assert.rejects(api.putConfig({}), error => error instanceof ApiError && error.status === 403);
  assert.equal(calls.length, 1);
});

test("aprovação de dispositivos envia os ids", async () => {
  const calls = recorder([{ status: 200, body: '{"status":"ok","updated":2}' }]);
  const res = await api.approveDevices([1, 2]);
  assert.equal(res.updated, 2);
  assert.equal(calls[0].method, "POST");
  assert.equal(calls[0].path, "/api/letreiro/dispositivos/aprovar");
  assert.deepEqual(calls[0].body, { ids: [1, 2] });
});

test("informa HTML inesperado e JSON inválido", async () => {
  recorder([{ status: 200, body: "<!doctype html><html></html>", type: "text/html" }]);
  await assert.rejects(api.devices(), HtmlApiResponse);
  recorder([{ status: 200, body: '{"devices":' }]);
  await assert.rejects(api.devices(), /resposta inválida da API/);
});
