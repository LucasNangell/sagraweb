import type { Instance, StationGroupMember } from "./api";

export type IdentityKind = "computer" | "user";

export function userKey(value: string) {
  const raw = value.trim().replaceAll("/", "\\");
  return raw.slice(raw.lastIndexOf("\\") + 1).trim().toLowerCase();
}

export function identityKey(row: Pick<Instance, "hostName" | "windowsUser">, kind: IdentityKind) {
  return kind === "computer" ? row.hostName.trim().toLowerCase() : userKey(row.windowsUser);
}

export function groupInstances(rows: Instance[], kind: IdentityKind): Instance[][] {
  const groups = new Map<string, Instance[]>();
  for (const row of rows) {
    const key = identityKey(row, kind);
    if (!key) continue;
    const group = groups.get(key) ?? [];
    group.push(row);
    groups.set(key, group);
  }
  return [...groups.values()].map(group => group.sort((a, b) =>
    Number(b.online) - Number(a.online)
    || (Date.parse(String(b.lastSeen ?? "")) || 0) - (Date.parse(String(a.lastSeen ?? "")) || 0),
  ));
}

export function membersForSelection(rows: Instance[], kind: IdentityKind): StationGroupMember[] {
  return groupInstances(rows, kind).map(([row]) => kind === "computer"
    ? { hostName: row.hostName.trim(), windowsUser: "" }
    : { hostName: "", windowsUser: userKey(row.windowsUser) });
}

export function memberMatches(row: Instance, member: StationGroupMember) {
  const host = member.hostName.trim().toLowerCase();
  const user = userKey(member.windowsUser);
  return !!(host || user) && (!host || host === row.hostName.trim().toLowerCase())
    && (!user || user === userKey(row.windowsUser));
}
