import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AnaliseLabPage } from "./AnaliseLabPage";
import * as api from "@/api/analiseLab";
import { fetchOsVersions } from "@/api/analise";

vi.mock("@/hooks/useMatchMedia", () => ({ useMatchMedia: () => true }));
vi.mock("@/api/analise", async (original) => ({
  ...await original<typeof import("@/api/analise")>(), fetchOsVersions: vi.fn(),
}));
vi.mock("@/api/analiseLab", async (original) => ({
  ...await original<typeof import("@/api/analiseLab")>(),
  fetchAnaliseLabInfo: vi.fn(), fetchAnaliseLabPreparation: vi.fn(), fetchAnaliseLabManifest: vi.fn(),
  saveAnaliseLab: vi.fn(), fetchLabQueue: vi.fn(), fetchAnaliseLabBiblioteca: vi.fn(async () => ({ problemas: [] })),
}));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
  Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
});

it.each([false, true])("abre a última montagem e sinaliza os PDFs afetados (sessão anterior %s)", async (existing) => {
  class Observer { observe() {} disconnect() {} }
  vi.stubGlobal("ResizeObserver", Observer);
  vi.stubGlobal("IntersectionObserver", Observer);
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { value: vi.fn(), configurable: true });
  const versions = ["Original", "Original V2"].map((folder, i) => ({
    version: i + 1, path: `os/${folder}`, label: `v${i + 1} (${folder})`,
  }));
  vi.mocked(fetchOsVersions).mockResolvedValue({ versions });
  const files = ["Capa.pdf", "Miolo.pdf"].map((path) => ({
    path, sourcePath: "Original/" + path, key: path, pages: [{ page: 1, widthPt: 300, heightPt: 500 }],
  }));
  const miolo = { ...files[1]!, sourcePath: "Original V2/Miolo.pdf", key: "new" };
  vi.mocked(api.fetchAnaliseLabPreparation).mockResolvedValue({ revisoes: [
    { Estado: "ready", Evento: "e2", Versao: 2, Catalogo: { revision: 2, files: [miolo] } },
    { Estado: "ready", Evento: "e1", Versao: 1, Catalogo: { revision: 1, files } },
  ] });
  const info: api.AnaliseLabInfo = {
    ano: 2026, os: 1, session: null, marks: [], itens: [], titulo: "Teste", produto: "Livro",
    osFolderFound: true, solicitante: "", revisoesArquivos: [{ pasta: "Original", arquivos: [
      { nome: "Capa.pdf", componente: "Capa", semProblemas: true },
      { nome: "Miolo.pdf", componente: "Miolo", semProblemas: true },
    ] }],
  };
  if (existing) info.session = {
    id: 1, versaoLabel: versions[0]!.label, modo: "capa_miolo", renderStatus: "ready", cropVersao: 1,
    pastaRender: "", anoProtocolo: 2026, nroProtocolo: 1, arquivoCapa: files[0]!.sourcePath,
    arquivoMiolo: files[1]!.sourcePath, arquivoUnico: null,
    fontes: files.map((file, i) => ({ path: file.sourcePath, ordem: 0, componente: i ? "Miolo" : "Capa" })),
  };
  vi.mocked(api.fetchAnaliseLabInfo).mockImplementation(async () => ({ ...info }));
  vi.mocked(api.saveAnaliseLab).mockImplementation(async (_ano, _os, data) => {
    info.session = {
      ...data, id: 1, versaoLabel: data.versao_label, renderStatus: "ready", cropJson: { preparedEvent: "e2" },
      pastaRender: "", anoProtocolo: 2026, nroProtocolo: 1, arquivoCapa: data.arquivo_capa!,
      arquivoMiolo: data.arquivo_miolo!, arquivoUnico: null,
    };
    return { ok: true, session: info.session, needsClientRender: false };
  });
  if (existing) {
    vi.mocked(api.saveAnaliseLab).mockResolvedValueOnce({ ok: true, session: info.session!, queued: [1, 2] });
    vi.mocked(api.fetchLabQueue).mockResolvedValue({ online: 2, total: 33, done: 33, ready: true, failed: false });
  }
  vi.mocked(api.fetchAnaliseLabManifest).mockImplementation(async () => ({
    session: info.session!, mode: "capa_miolo", pageCount: 2, pages: [files[0]!, miolo].map((f, i) => ({
      page: i + 1, sourcePage: 1, widthPt: 300, heightPt: 500, width: 300, height: 500,
      role: i === 0 ? "cover-front" : "page", sourcePath: f.sourcePath, preparedKey: f.key, file: "", url: "",
      componente: i === 0 ? "Capa" : "Miolo",
    })),
  } as api.AnaliseLabManifest));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(<QueryClientProvider client={client}><AnaliseLabPage ano={2026} osId={1} /></QueryClientProvider>);
  expect(await screen.findByText("Miolo · Miolo.pdf")).toBeVisible();
  expect(screen.getByText("Capa v1")).toBeVisible();
  expect(screen.getByText("Miolo v2")).toBeVisible();
  expect(screen.getAllByText("JÁ ANALISADO")).toHaveLength(1);
  expect(screen.getByText("Novo arquivo detectado, requer nova análise.")).toBeVisible();
  expect(api.saveAnaliseLab).toHaveBeenCalledTimes(existing ? 2 : 1);
  expect(api.fetchLabQueue).toHaveBeenCalledTimes(existing ? 1 : 0);
  expect(screen.queryByText("Gerar visualização")).toBeNull();
  view.unmount();
  client.clear();
});
