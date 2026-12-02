import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import ts from "typescript";

const source = ts.transpileModule(readFileSync(new URL("../src/stationIdentity.ts", import.meta.url), "utf8"), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { groupInstances, memberMatches } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

const rows = [
  { hostName: "PC-A", windowsUser: "DOM\\ana", online: false, lastSeen: "2026-01-01" },
  { hostName: "pc-a", windowsUser: "bruno", online: true, lastSeen: "2026-01-02" },
  { hostName: "PC-B", windowsUser: "Ana", online: true, lastSeen: "2026-01-03" },
];

test("lista um computador por nome e um usuário por username, priorizando sessões online", () => {
  const computers = groupInstances(rows, "computer");
  const users = groupInstances(rows, "user");
  assert.equal(computers.length, 2);
  assert.equal(computers[0][0].windowsUser, "bruno");
  assert.equal(users.length, 2);
  assert.equal(users[0][0].hostName, "PC-B");
});

test("membros de grupo acompanham computadores e usuários sem alterar grupos antigos", () => {
  assert.deepEqual(rows.filter(row => memberMatches(row, { hostName: "pc-A", windowsUser: "" })).map(row => row.windowsUser), ["DOM\\ana", "bruno"]);
  assert.deepEqual(rows.filter(row => memberMatches(row, { hostName: "", windowsUser: "ANA" })).map(row => row.hostName), ["PC-A", "PC-B"]);
  assert.deepEqual(rows.filter(row => memberMatches(row, { hostName: "PC-A", windowsUser: "ana" })).map(row => row.hostName), ["PC-A"]);
  assert.equal(memberMatches(rows[0], { hostName: "", windowsUser: "" }), false);
});
