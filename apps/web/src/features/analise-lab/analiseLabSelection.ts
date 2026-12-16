import type {
  AnaliseLabFonte, AnaliseLabItem, AnaliseLabPreparation, AnaliseLabSession, SaveAnaliseLabPayload,
} from "@/api/analiseLab";
import type { ProvaWebCropJson } from "@/api/provaWeb";
import { itemMatchesVersion } from "../analise/analiseItemsTree";
import type { AnaliseFileReview, OsVersionItem } from "../analise/types";
import { produtoExigeCapaMiolo, versionFolderIsSingleComponent } from "../analise/versionPdfClassify";
import { deriveLegacyPaths, identityLabCropJson, normalizeRelPath } from "./analiseLabFontes";
import { defaultFolhearModo } from "./analiseLabFolhearModo";

export type Pdf = { name: string; path: string; pages: number };
type Part = "Capa" | "Miolo";
export type LabVersion = OsVersionItem & { prepared?: Pdf[] };
export const folderOf = (version: OsVersionItem) => normalizeRelPath(version.path).split("/").filter(Boolean).pop() ?? "";

export function labVersions(versions: OsVersionItem[], rows: AnaliseLabPreparation[]): LabVersion[] {
  const all = new Map<number, LabVersion>(versions.map((v) => [v.version, v]));
  for (const { Estado, Catalogo } of rows) {
    if (Estado !== "ready" || !Catalogo) continue;
    const version = Catalogo.revision;
    const os = all.get(version);
    if (os?.prepared) continue;
    const folder = Catalogo.files[0]?.sourcePath?.split(/[\\/]/)[0] || (os && folderOf(os));
    if (!folder) continue;
    const prepared = Catalogo.files.map((file) => ({
      path: normalizeRelPath(file.sourcePath || `${folder}/${file.path}`),
      name: normalizeRelPath(file.path).split("/").pop()!,
      pages: file.pages.length,
    }));
    all.set(version, { ...(os ?? { version, path: folder, label: `v${version} (${folder})` }), prepared });
  }
  return [...all.values()].sort((a, b) => a.version - b.version);
}

export function relativePath(version: OsVersionItem, pdf: Pdf) {
  const path = normalizeRelPath(pdf.path);
  const prefix = normalizeRelPath(version.path).replace(/\/$/, "") + "/";
  return path.toLowerCase().startsWith(prefix.toLowerCase())
    ? folderOf(version) + "/" + path.slice(prefix.length) : path;
}

function identify(files: Pdf[], version: OsVersionItem, split: boolean, reviews: AnaliseFileReview[]) {
  const folder = folderOf(version);
  const reviewed = reviews.find((r) => r.pasta.toLowerCase() === folder.toLowerCase());
  const hints = files.map((file) => {
    const known = reviewed?.arquivos.find((f) => f.nome.toLowerCase() === file.name.toLowerCase());
    if (known) return known.componente;
    const capa = /capa/i.test(file.name);
    const miolo = /miolo|conte[uú]do|texto/i.test(file.name);
    if (capa && miolo) return null;
    return capa ? "Capa" : miolo ? "Miolo" : versionFolderIsSingleComponent(folder) as Part | null;
  });
  if (files.length === 1 && /capa/i.test(files[0]!.name) && /miolo/i.test(files[0]!.name)) {
    return ["Arq. Único"] as const;
  }
  if (files.length === 1 && !hints[0] && !split) return ["Arq. Único"] as const;
  if (files.length === 2 && hints.filter(Boolean).length === 1) {
    const missing = hints.includes("Capa") ? "Miolo" : "Capa";
    return hints.map((part) => part ?? missing);
  }
  if (hints.every(Boolean)) return hints;
  if (split && files.length <= 2 && files.every((f) => f.pages > 0)) {
    const inferred = files.map((file, i) => hints[i] ?? (file.pages > 4 ? "Miolo" : "Capa"));
    if (new Set(inferred).size === files.length) return inferred;
  }
  return null;
}

export function selectLabSources(
  versions: OsVersionItem[], perVersion: Record<string, Pdf[]>, produto: string,
  reviews: AnaliseFileReview[], session?: AnaliseLabSession | null,
): SaveAnaliseLabPayload | null {
  const parts = new Map<Part, AnaliseLabFonte[]>();
  const current = versions.find((v) => itemMatchesVersion(session?.versaoLabel, v));
  let latest: OsVersionItem | undefined;
  let fontes: AnaliseLabFonte[] = [];
  for (const version of versions) {
    if (version === current && session?.modo === "capa_miolo" && session.fontes?.length) {
      for (const component of ["Capa", "Miolo"] as const) {
        const selected = session.fontes.filter((f) => f.componente === component);
        if (selected.length) parts.set(component, selected);
      }
      latest = version;
      fontes = [];
      continue;
    }
    const files = perVersion[`v${version.version}`];
    if (!files) {
      parts.clear();
      latest = undefined;
      continue;
    }
    if (!files.length) continue;
    latest = version;
    fontes = [];
    const types = identify(files, version, produtoExigeCapaMiolo(produto) || parts.size > 0, reviews);
    if (!types) {
      parts.clear();
      continue;
    }
    if (types[0] === "Arq. Único") {
      parts.clear();
      fontes = [{ path: relativePath(version, files[0]!), componente: "Arq. Único", ordem: 0 }];
      continue;
    }
    for (const component of ["Capa", "Miolo"] as const) {
      const selected = files.filter((_, i) => types[i] === component);
      if (selected.length) parts.set(component, selected.map((file, ordem) => ({
        path: relativePath(version, file), componente: component, ordem,
      })));
    }
    if (parts.has("Capa") && parts.has("Miolo")) fontes = [...parts.get("Capa")!, ...parts.get("Miolo")!];
  }
  if (!latest || !fontes.length) return null;
  const modo = parts.size ? "capa_miolo" : "unico";
  if (session && (!current || current.version >= latest.version)) return null;
  const crop = identityLabCropJson(modo);
  const previous = session?.cropJson as ProvaWebCropJson | null;
  if (previous && session?.modo === modo) {
    // Mantém ajustes apenas para os originais que não mudaram.
    const kept = fontes.filter((f) => session.fontes?.some((old) =>
      old.componente === f.componente && normalizeRelPath(old.path) === f.path));
    if (kept.some((f) => f.componente === "Capa") && previous.capa) crop.capa = previous.capa;
    if (kept.some((f) => f.componente === "Miolo")) {
      if (previous.miolo) crop.miolo = previous.miolo;
      crop.lab!.mioloCentral = previous.lab?.mioloCentral;
    }
    for (const { path } of kept) {
      const file = previous.lab?.files?.[path];
      if (file) crop.lab!.files![path] = file;
      for (const [key, value] of Object.entries(previous.lab?.pages ?? {})) {
        if (key.startsWith(path + "#")) crop.lab!.pages![key] = value;
      }
    }
  }
  return {
    automatico: true, versao_anterior: session?.versaoLabel, crop_versao_anterior: session?.cropVersao,
    versao_label: latest.label, modo, fontes, ...deriveLegacyPaths(fontes, modo), crop_json: crop,
    folhear_modo: defaultFolhearModo(modo),
  };
}

export function labReviewStatus(
  versions: OsVersionItem[], session: AnaliseLabSession | null,
  reviews: AnaliseFileReview[], items: AnaliseLabItem[],
) {
  const watermarks = new Map<string, string>();
  const alerts: string[] = [];
  const current = versions.find((v) => itemMatchesVersion(session?.versaoLabel, v));
  if (!current || session?.modo !== "capa_miolo") return { watermarks, alerts };
  const reviewed = new Map(reviews.map((r) => [r.pasta.toLowerCase(), r.arquivos]));
  for (const source of session.fontes ?? []) {
    const path = normalizeRelPath(source.path);
    const folder = path.split("/")[0]!.toLowerCase();
    const version = versions.find((v) => folderOf(v).toLowerCase() === folder);
    if (!version) continue;
    const component = source.componente;
    const name = path.split("/").pop()!;
    const result = reviewed.get(folder)?.find((f) =>
      f.componente === component && f.nome.toLowerCase() === name.toLowerCase());
    if (version.version < current.version) {
      const pending = items.some((i) => itemMatchesVersion(i.versaoLabel, version) && !i.corrigidoSefoc &&
        (i.componente === component || !["Capa", "Miolo"].includes(i.componente)));
      watermarks.set(path, result?.semProblemas && !pending ? "JÁ ANALISADO" : "VERSÃO ATUAL NÃO ENVIADA");
    } else if (!result && version.version === current.version) {
      for (const prior of [...versions].reverse()) {
        if (prior.version >= current.version) continue;
        const files = reviewed.get(folderOf(prior).toLowerCase())?.filter((f) => f.componente === component);
        if (!files?.length) continue;
        if (files.every((f) => f.semProblemas)) alerts.push(`${component} · ${name}`);
        break;
      }
    }
  }
  return { watermarks, alerts };
}
