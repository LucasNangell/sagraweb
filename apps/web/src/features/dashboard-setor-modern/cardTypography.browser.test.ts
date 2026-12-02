import {
  existsSync,
  mkdtempSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve, sep } from "node:path";
import { spawnSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const chrome = [
  join(
    process.env["ProgramFiles(x86)"] ?? "",
    "Google/Chrome/Application/chrome.exe",
  ),
  join(
    process.env["ProgramFiles"] ?? "",
    "Google/Chrome/Application/chrome.exe",
  ),
  join(
    process.env["ProgramFiles(x86)"] ?? "",
    "Microsoft/Edge/Application/msedge.exe",
  ),
].find((path) => path && existsSync(path));

type FontValues = Record<string, { size: number; family: string }>;

function inspectFonts(
  width: number,
  customFont: boolean,
): {
  grouped: FontValues;
  single: FontValues;
  special: FontValues;
  base: FontValues;
  preview: FontValues;
  previewSpecial: FontValues;
} {
  const tempRoot = realpathSync(tmpdir());
  const tempDir = mkdtempSync(join(tempRoot, "sagra-card-font-"));
  const htmlPath = join(tempDir, "fixture.html");
  const stylesheet = (name: string) => pathToFileURL(resolve(here, name)).href;
  const card = (id: string, model: string) => `
    <div class="setor-modern-lane-content"><div class="setor-modern-card-motion">
      <article id="${id}" class="setor-modern-card" data-model="${model}">
        <div class="setor-modern-card-top"><h3>OS 1817/26</h3></div>
        <div class="setor-modern-situation">Saída p/</div>
        <div class="setor-modern-card-meta"><p class="setor-modern-card-author">Operador</p>
          <span class="setor-modern-timer-value">04:22:58</span></div>
      </article></div></div>`;
  const specialCard = (id: string) => `
    <div class="setor-modern-lane-content"><div class="setor-modern-card-motion">
      <article id="${id}" class="setor-modern-card" data-model="lab-vidro-fosco">
        <div class="mx-shell"><div class="mx-card"><div class="mx-content">
          <div class="mx-top setor-modern-card-top"><h3 class="mx-id">OS 1818/26</h3></div>
          <div class="mx-task setor-modern-situation">Saída p/</div>
          <div class="mx-footer setor-modern-card-meta"><p class="mx-author setor-modern-card-author">Operador</p>
            <span class="setor-modern-timer-value">04:22:58</span></div>
        </div></div></div>
      </article></div></div>`;
  const html = `<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=1">
    <link rel="stylesheet" href="${stylesheet("dashboard-setor-modern.css")}">
    <link rel="stylesheet" href="${stylesheet("dashboard-setor-modern-cards.css")}">
    <style>*,*::before,*::after{box-sizing:border-box}.fixture *{animation:none!important}
      .setor-modern-lane{height:250px;flex:none}.setor-modern-lane-content{width:400px;flex:none}</style>
    </head><body><div class="setor-modern fixture">
      <div class="setor-modern-board" style="${customFont ? "--sm-font-family:system-ui,sans-serif;" : ""}--sm-title-scale:1.2;--sm-situation-scale:1.4;--sm-author-scale:0.8;--sm-timer-scale:1.3">
        <section class="setor-modern-lane" style="width:800px">${card("grouped", "mod-terminal")}</section>
        <section class="setor-modern-lane" style="width:400px">${card("single", "v79")}</section>
        <section class="setor-modern-lane" style="width:400px">${specialCard("special")}</section>
      </div>
      <div class="setor-modern-board" style="${customFont ? "--sm-font-family:system-ui,sans-serif" : ""}">
        <section class="setor-modern-lane" style="width:400px">${card("base", "v79")}</section>
      </div></div>
      <div class="setor-modern painel-card-preview fixture"><div class="setor-modern-board" style="${customFont ? "--sm-font-family:system-ui,sans-serif;" : ""}--sm-title-scale:1.2;--sm-situation-scale:1.4;--sm-author-scale:0.8;--sm-timer-scale:1.3">
        <section class="setor-modern-lane" style="width:400px">${card("preview", "v79")}</section>
        <section class="setor-modern-lane" style="width:400px">${specialCard("previewSpecial")}</section>
      </div></div><pre id="result"></pre>
      <script>window.addEventListener('load',()=>{const collect=id=>{const el=document.getElementById(id);
        const css=selector=>{const x=getComputedStyle(el.querySelector(selector));return {size:parseFloat(x.fontSize),family:x.fontFamily}};
        return {title:css('h3'),situation:css('.setor-modern-situation'),author:css('.setor-modern-card-author'),timer:css('.setor-modern-timer-value')}};
        document.getElementById('result').textContent=JSON.stringify({grouped:collect('grouped'),single:collect('single'),special:collect('special'),base:collect('base'),preview:collect('preview'),previewSpecial:collect('previewSpecial')});});</script>
    </body></html>`;
  try {
    writeFileSync(htmlPath, html);
    const result = spawnSync(
      chrome!,
      [
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--allow-file-access-from-files",
        `--window-size=${width},900`,
        `--user-data-dir=${join(tempDir, "profile")}`,
        "--dump-dom",
        pathToFileURL(htmlPath).href,
      ],
      { encoding: "utf8", timeout: 20000 },
    );
    if (result.error || result.status !== 0)
      throw result.error ?? new Error(result.stderr);
    const match = result.stdout.match(/<pre id="result">([^<]*)<\/pre>/);
    if (!match)
      throw new Error("O navegador não retornou as medidas de fonte.");
    return JSON.parse(match[1]!) as {
      grouped: FontValues;
      single: FontValues;
      special: FontValues;
      base: FontValues;
      preview: FontValues;
      previewSpecial: FontValues;
    };
  } finally {
    if (resolve(tempDir).startsWith(`${resolve(tempRoot)}${sep}`)) {
      rmSync(tempDir, {
        recursive: true,
        force: true,
        maxRetries: 3,
        retryDelay: 100,
      });
    }
  }
}

describe.runIf(Boolean(chrome))("tipografia dos cards no navegador", () => {
  it.each([
    [1440, true],
    [500, true],
    [2700, true],
    [1440, false],
  ] as const)(
    "mantém a fonte e o tamanho configurados em colunas agrupadas e simples (%spx, personalizada: %s)",
    (width, customFont) => {
      const { grouped, single, special, base, preview, previewSpecial } =
        inspectFonts(width, customFont);
      for (const [key, scale] of Object.entries({
        title: 1.2,
        situation: 1.4,
        author: 0.8,
        timer: 1.3,
      })) {
        expect(grouped[key]!.family).toBe(single[key]!.family);
        expect(grouped[key]!.family).toContain(
          customFont ? "system-ui" : "Inter",
        );
        expect(grouped[key]!.size).toBeCloseTo(single[key]!.size, 1);
        expect(special[key]!.family).toBe(single[key]!.family);
        expect(special[key]!.size).toBeCloseTo(single[key]!.size, 1);
        expect(previewSpecial[key]!.family).toBe(preview[key]!.family);
        expect(previewSpecial[key]!.size).toBeCloseTo(preview[key]!.size, 1);
        expect(single[key]!.size / base[key]!.size).toBeCloseTo(scale, 2);
      }
    },
    30000,
  );
});
