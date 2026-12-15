import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createEmptyGerenciaForm } from "@/features/gerencia/defaults";
import { createEmptyTechSpec } from "@/features/gerencia/techSpec";

const { allowed } = vi.hoisted(() => ({
  allowed: new Set<string>([
    "ctx_duplicar_os",
    "ctx_vincular_os",
    "ctx_nova_os",
    "ctx_imprimir_ficha",
    "ctx_editar_os",
  ]),
}));

const fetchOsVinculos = vi.fn();
const fetchOsFolderBrowse = vi.fn();
const useDevFeature = vi.fn(() => false);
const openNetworkFolder = vi.fn();

vi.mock("../osFolderActions", () => ({
  openNetworkFolder: (...args: unknown[]) => openNetworkFolder(...args),
}));

vi.mock("@/api/os", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/api/os")>();
  return {
    ...actual,
    fetchOsVinculos: (...args: unknown[]) => fetchOsVinculos(...args),
    fetchOsFolderBrowse: (...args: unknown[]) => fetchOsFolderBrowse(...args),
  };
});

vi.mock("@/features/configuracoes/hooks/useDevFeature", () => ({
  useDevFeature: (...args: unknown[]) => useDevFeature(...args),
}));

vi.mock("@/features/auth/useAccessControl", () => ({
  useAccessControl: () => ({
    can: (key: string) => allowed.has(key),
  }),
}));

vi.mock("@/features/auth/authStore", () => ({
  useAuthStore: (sel: (s: { user: { setor: string | null } }) => unknown) =>
    sel({ user: { setor: "SEFOC" } }),
}));

vi.mock("@/api/hooks/useAuxLookups", () => ({
  useSetoresLookup: () => ({ data: ["SEFOC", "SEIMP"], isLoading: false }),
  useSituacoesLookup: () => ({ data: [], isLoading: false }),
}));

const { acquireLock, releaseLock } = vi.hoisted(() => ({
  acquireLock: vi.fn(async () => true),
  releaseLock: vi.fn(async () => undefined),
}));

const editorState = vi.hoisted(() => ({
  loading: false,
  loadError: null as string | null,
  dirty: false,
  rebaseline: vi.fn(),
}));

vi.mock("@/features/os/hooks/useOsEditLock", () => ({
  useOsEditLock: () => ({
    acquire: acquireLock,
    release: releaseLock,
    acquiring: false,
  }),
}));

vi.mock("@/features/orcamento/hooks/useOrcamentoEditor", () => ({
  OrcamentoEditorProvider: ({ children }: { children: React.ReactNode }) =>
    children,
}));

vi.mock("@/features/gerencia/hooks/useGerenciaOsEditor", () => ({
  useGerenciaOsEditor: () => ({
    form: { ...createEmptyGerenciaForm(), op_ano: "2026", op_os: "100" },
    update: vi.fn(),
    techSpec: createEmptyTechSpec(),
    handleTechSpecChange: vi.fn(),
    loading: editorState.loading,
    saving: false,
    save: vi.fn(),
    validateForSave: () => true,
    dirty: editorState.dirty,
    resetToSnapshot: vi.fn(),
    rebaseline: editorState.rebaseline,
    deputyPhoto: null,
    photoUploading: false,
    fetchDeputadoIfNeeded: vi.fn(),
    uploadSolicitantePhoto: vi.fn(),
    loadError: editorState.loadError,
    ponto: "1234",
    aux: {
      categorias: [],
      produtos: [],
      maquinas: [],
      papeis: [],
      cores: [],
      formatos: [],
      formasEntrega: [],
      responsaveisGrafica: [],
      acabamentos: [],
    },
  }),
}));

vi.mock(
  "@/features/gerencia/components/GerenciaFormSections",
  async (importOriginal) => {
    const actual =
      await importOriginal<
        typeof import("@/features/gerencia/components/GerenciaFormSections")
      >();
    return {
      ...actual,
      renderGerenciaSection: (
        section: Parameters<typeof actual.renderGerenciaSection>[0],
        props: Parameters<typeof actual.renderGerenciaSection>[1],
      ) =>
        section === "material" ? (
          actual.renderGerenciaSection(section, props)
        ) : section === "tecnicos" ? (
          <div data-os-machine-field><button disabled={props.readOnly}>Máquina de impressão</button></div>
        ) : (
          <div>seção gerência</div>
        ),
    };
  },
);

vi.mock("./OsVinculosEditor", () => ({
  OsVinculosEditor: () => (
    <div data-testid="os-vinculos-editor-stub">editor</div>
  ),
}));

vi.mock("./OsPrintFichaModal", () => ({
  OsPrintFichaModal: ({
    open,
    mode,
    provaCor,
  }: {
    open: boolean;
    mode: string;
    provaCor?: { capa: string; miolo: string };
  }) =>
    open ? (
      <div data-testid="ficha-resultado">
        {mode}:{provaCor?.capa}:{provaCor?.miolo}
      </div>
    ) : null,
}));

vi.mock("./OsSequenciaProducaoTab", () => ({
  OsSequenciaProducaoTab: () => (
    <div data-testid="os-sequencia-producao-tab-stub">sequência</div>
  ),
}));

import {
  buildGerenciaModalNavSections,
  OsGerenciaDetailModal,
} from "./OsGerenciaDetailModal";
import type { OsSearchRow } from "../types";

const row: OsSearchRow = {
  nr_os: 100,
  ano: 2026,
  titulo: "Teste",
  solicitante: "Maria",
};

function renderModal(options: Partial<Parameters<typeof OsGerenciaDetailModal>[0]> = {}) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <OsGerenciaDetailModal row={row} open onClose={vi.fn()} {...options} />
    </QueryClientProvider>,
  );
}

describe("abertura para definir máquina", () => {
  beforeEach(() => {
    editorState.loading = false;
    editorState.loadError = null;
    allowed.add("ctx_editar_os");
    fetchOsVinculos.mockResolvedValue([]);
    acquireLock.mockClear();
  });

  it("abre Detalhes Técnicos em edição e foca os campos destacados", async () => {
    renderModal({ initialSection: "tecnicos", highlightMaquinas: true, startEditing: true });
    await waitFor(() => expect(screen.getByTestId("os-gerencia-save")).toBeInTheDocument());
    expect(screen.getByTestId("os-gerencia-section-tecnicos")).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: "Máquina de impressão" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Máquina de impressão" })).toHaveFocus();
    expect(screen.getByRole("button", { name: "Máquina de impressão" }).closest("[data-highlight-maquinas]")).toHaveAttribute("data-highlight-maquinas", "true");
    expect(acquireLock).toHaveBeenCalledOnce();
  });

  it("aguarda a carga da OS antes de entrar em edição", async () => {
    editorState.loading = true;
    const options = { initialSection: "tecnicos" as const, highlightMaquinas: true, startEditing: true };
    const { rerender } = renderModal(options);
    expect(acquireLock).not.toHaveBeenCalled();
    editorState.loading = false;
    rerender(<QueryClientProvider client={new QueryClient()}><OsGerenciaDetailModal row={row} open onClose={vi.fn()} {...options} /></QueryClientProvider>);
    await waitFor(() => expect(screen.getByTestId("os-gerencia-save")).toBeInTheDocument());
  });
});

describe("buildGerenciaModalNavSections", () => {
  it("inclui Vínculos da OS só quando pedido", () => {
    expect(
      buildGerenciaModalNavSections({
        showHistorico: false,
        showSequenciaProducao: false,
        showVinculos: false,
      }).map((s) => s.id),
    ).not.toContain("vinculos");
    const withVinculos = buildGerenciaModalNavSections({
      showHistorico: true,
      showSequenciaProducao: true,
      showVinculos: true,
    });
    expect(withVinculos.map((s) => s.id)).toContain("sequencia-producao");
    expect(withVinculos.map((s) => s.id)).toContain("vinculos");
    expect(withVinculos.find((s) => s.id === "vinculos")?.label).toBe(
      "Vínculos da OS",
    );
  });

  it("inclui Fluxo de Produção só quando pedido", () => {
    expect(
      buildGerenciaModalNavSections({
        showHistorico: false,
        showFluxoProducao: false,
        showVinculos: false,
      }).map((s) => s.id),
    ).not.toContain("fluxo-producao");
    expect(
      buildGerenciaModalNavSections({
        showHistorico: true,
        showFluxoProducao: true,
        showVinculos: false,
      }).map((s) => s.id),
    ).toContain("fluxo-producao");
  });
});

describe("OsGerenciaDetailModal vínculos", () => {
  beforeEach(() => {
    fetchOsVinculos.mockReset();
    useDevFeature.mockReset();
    useDevFeature.mockReturnValue(false);
  });

  it("mostra o botão Vincular OS ao lado de Duplicar OS", () => {
    fetchOsVinculos.mockResolvedValue([]);
    renderModal();
    expect(screen.getByTestId("os-gerencia-duplicate")).toBeInTheDocument();
    expect(screen.getByTestId("os-gerencia-vincular")).toBeInTheDocument();
    expect(
      screen.queryByTestId("os-gerencia-section-vinculos"),
    ).not.toBeInTheDocument();
  });

  it("mostra a aba Vínculos da OS quando a OS tem vínculo", async () => {
    fetchOsVinculos.mockResolvedValue([{ numero: 200, ano: 2026 }]);
    renderModal();
    expect(
      await screen.findByTestId("os-gerencia-section-vinculos"),
    ).toHaveTextContent("Vínculos da OS");
  });
});

describe("OsGerenciaDetailModal sequência de produção", () => {
  beforeEach(() => {
    fetchOsVinculos.mockReset();
    fetchOsVinculos.mockResolvedValue([]);
    useDevFeature.mockReset();
  });

  it("oculta a aba quando a flag de desenvolvimento está desligada", () => {
    useDevFeature.mockReturnValue(false);
    renderModal();
    expect(
      screen.queryByTestId("os-gerencia-section-sequencia-producao"),
    ).not.toBeInTheDocument();
  });

  it("mostra a aba quando a flag de desenvolvimento está ligada", () => {
    useDevFeature.mockReturnValue(true);
    renderModal();
    expect(
      screen.getByTestId("os-gerencia-section-sequencia-producao"),
    ).toHaveTextContent("Sequência de produção");
  });
});

describe("OsGerenciaDetailModal fluxo de produção", () => {
  beforeEach(() => {
    fetchOsVinculos.mockReset();
    fetchOsVinculos.mockResolvedValue([]);
    useDevFeature.mockReset();
  });

  it("oculta a aba quando a flag está desligada", () => {
    useDevFeature.mockReturnValue(false);
    renderModal();
    expect(
      screen.queryByTestId("os-gerencia-section-fluxo-producao"),
    ).not.toBeInTheDocument();
  });

  it("mostra a aba quando a flag fluxo_producao está ligada", () => {
    useDevFeature.mockImplementation((id: string) => id === "fluxo_producao");
    renderModal();
    expect(
      screen.getByTestId("os-gerencia-section-fluxo-producao"),
    ).toHaveTextContent("Fluxo de Produção");
  });
});

describe("OsGerenciaDetailModal Excluir OP", () => {
  beforeEach(() => {
    fetchOsVinculos.mockReset();
    fetchOsVinculos.mockResolvedValue([]);
    useDevFeature.mockReset();
    useDevFeature.mockReturnValue(false);
  });

  it("oculta o botão sem a permissão ctx_excluir_os", () => {
    allowed.delete("ctx_excluir_os");
    renderModal();
    expect(screen.queryByTestId("os-excluir-open")).not.toBeInTheDocument();
  });

  it("hideActions abre só para consulta, sem o menu lateral de ações", () => {
    renderModal({ hideActions: true });
    expect(screen.queryByRole("complementary", { name: "Ações da OS" })).not.toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Seções da OS" })).toBeInTheDocument();
  });

  it("mostra Excluir OS na barra lateral com a permissão", () => {
    allowed.add("ctx_excluir_os");
    try {
      renderModal();
      const botao = screen.getByTestId("os-excluir-open");
      expect(botao).toHaveTextContent("Excluir OS");
      expect(
        screen.getByRole("complementary", { name: "Ações da OS" }),
      ).toContainElement(botao);
    } finally {
      allowed.delete("ctx_excluir_os");
    }
  });
});

describe("ações da barra lateral", () => {
  beforeEach(() => {
    fetchOsVinculos.mockResolvedValue([]);
    useDevFeature.mockReturnValue(false);
  });

  it.each([
    { loading: true, loadError: null },
    { loading: false, loadError: "Erro ao carregar OS" },
  ])("desabilita todas as ações durante carregamento ou erro", (state) => {
    const extra = [
      "ctx_excluir_os",
      "ctx_abrir_pasta",
      "ctx_mover_pastas",
      "ctx_imprimir_boneca_ficha",
      "ctx_imprimir_boneca_rs",
      "ctx_imprimir_guia",
    ];
    extra.forEach((permission) => allowed.add(permission));
    Object.assign(editorState, state);
    try {
      renderModal();
      const aside = screen.getByRole("complementary", { name: "Ações da OS" });
      expect(within(aside).getAllByRole("button")).toHaveLength(13);
      within(aside)
        .getAllByRole("button")
        .forEach((button) => expect(button).toBeDisabled());
    } finally {
      Object.assign(editorState, { loading: false, loadError: null });
      extra.forEach((permission) => allowed.delete(permission));
    }
  });

  it("organiza ações e abas, respeitando permissões e sem checklist", () => {
    const extra = [
      "ctx_excluir_os",
      "ctx_abrir_pasta",
      "ctx_mover_pastas",
      "ctx_imprimir_boneca_ficha",
      "ctx_imprimir_boneca_rs",
      "ctx_imprimir_guia",
    ];
    extra.forEach((permission) => allowed.add(permission));
    try {
      renderModal();
      const aside = screen.getByRole("complementary", { name: "Ações da OS" });
      expect(
        within(aside)
          .getAllByRole("button")
          .map((button) => button.textContent),
      ).toEqual([
        "Nova OS",
        "Duplicar OS",
        "Vincular OS",
        "Editar OS",
        "Excluir OS",
        "Abrir Pasta",
        "Mover Pasta",
        "Ficha OS",
        "Ficha de Prévia",
        "Ficha de Prova",
        "Ficha Boneca",
        "RS Boneca",
        "Guia SECOG/SEDIR",
      ]);
      expect(aside.querySelectorAll("hr")).toHaveLength(2);
      expect(
        screen.getByRole("navigation", { name: "Seções da OS" }),
      ).toContainElement(screen.getByTestId("os-gerencia-section-solicitante"));
      const header = screen
        .getByTestId("os-gerencia-root")
        .querySelector("header");
      expect(header).toContainElement(
        screen.getByRole("navigation", { name: "Seções da OS" }),
      );
      expect(screen.queryByText("Somente leitura")).not.toBeInTheDocument();
      expect(header).toHaveTextContent("OS 100/2026");
      expect(header).toHaveTextContent("Maria");
    } finally {
      extra.forEach((permission) => allowed.delete(permission));
    }
  });

  it("mantém todas as ações visíveis e desabilitadas durante a edição", async () => {
    const extra = [
      "ctx_excluir_os",
      "ctx_abrir_pasta",
      "ctx_mover_pastas",
      "ctx_imprimir_boneca_ficha",
      "ctx_imprimir_boneca_rs",
      "ctx_imprimir_guia",
    ];
    extra.forEach((permission) => allowed.add(permission));
    try {
      renderModal();
      const aside = screen.getByRole("complementary", { name: "Ações da OS" });
      const buttons = within(aside).getAllByRole("button");
      fireEvent.click(screen.getByRole("button", { name: "Editar OS" }));
      await waitFor(() =>
        expect(screen.getByTestId("os-gerencia-save")).toBeInTheDocument(),
      );
      expect(within(aside).getAllByRole("button")).toEqual(buttons);
      buttons.forEach((button) => expect(button).toBeDisabled());
      expect(screen.queryByText("Editando")).not.toBeInTheDocument();
      fireEvent.click(screen.getByTestId("os-gerencia-cancel"));
      buttons.forEach((button) => expect(button).toBeEnabled());
    } finally {
      extra.forEach((permission) => allowed.delete(permission));
    }
  });

  it("ao cancelar a edição só pergunta se houve alteração", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    editorState.rebaseline.mockClear();
    try {
      renderModal();
      fireEvent.click(screen.getByRole("button", { name: "Editar OS" }));
      await waitFor(() =>
        expect(screen.getByTestId("os-gerencia-cancel")).toBeInTheDocument(),
      );
      // o preenchimento automático pós-carga não conta como alteração
      expect(editorState.rebaseline).toHaveBeenCalledTimes(1);
      fireEvent.click(screen.getByTestId("os-gerencia-cancel"));
      expect(confirmSpy).not.toHaveBeenCalled();

      editorState.dirty = true;
      fireEvent.click(screen.getByRole("button", { name: "Editar OS" }));
      await waitFor(() =>
        expect(screen.getByTestId("os-gerencia-cancel")).toBeInTheDocument(),
      );
      fireEvent.click(screen.getByTestId("os-gerencia-cancel"));
      expect(confirmSpy).toHaveBeenCalledWith("Descartar alterações?");
    } finally {
      editorState.dirty = false;
      confirmSpy.mockRestore();
    }
  });

  it("envia as ações de pasta e impressos para os fluxos existentes", () => {
    const extra = [
      "ctx_abrir_pasta",
      "ctx_mover_pastas",
      "ctx_imprimir_boneca_ficha",
      "ctx_imprimir_boneca_rs",
      "ctx_imprimir_guia",
    ];
    extra.forEach((permission) => allowed.add(permission));
    const move = vi.fn();
    const impressos = vi.fn();
    window.addEventListener("sagra:os-mover-pastas", move);
    window.addEventListener("sagra:os-impresso", impressos);
    try {
      renderModal();
      fireEvent.click(screen.getByRole("button", { name: "Abrir Pasta" }));
      expect(openNetworkFolder).toHaveBeenCalledWith(row, expect.any(Function));
      fireEvent.click(screen.getByRole("button", { name: "Mover Pasta" }));
      expect(move).toHaveBeenCalledOnce();
      for (const [label, tipo] of [
        ["Ficha Boneca", "boneca_ficha"],
        ["RS Boneca", "boneca_rs"],
        ["Guia SECOG/SEDIR", "guia"],
      ]) {
        fireEvent.click(screen.getByRole("button", { name: label }));
        expect(impressos.mock.lastCall?.[0].detail).toEqual({
          tipo,
          itens: [{ ano: 2026, nro: 100 }],
        });
      }
    } finally {
      window.removeEventListener("sagra:os-mover-pastas", move);
      window.removeEventListener("sagra:os-impresso", impressos);
      extra.forEach((permission) => allowed.delete(permission));
    }
  });

  it("abre a ficha, a prévia e a prova com as cores selecionadas", () => {
    renderModal();
    fireEvent.click(screen.getByRole("button", { name: "Ficha OS" }));
    expect(screen.getByTestId("ficha-resultado")).toHaveTextContent("normal");
    fireEvent.click(screen.getByRole("button", { name: "Ficha de Prévia" }));
    expect(screen.getByTestId("ficha-resultado")).toHaveTextContent("prova");
    fireEvent.click(screen.getByRole("button", { name: "Ficha de Prova" }));
    const picker = screen.getByTestId("os-print-root");
    const pb = within(picker).getAllByLabelText("PB");
    fireEvent.click(pb[0]!);
    fireEvent.click(within(picker).getByRole("button", { name: "OK" }));
    expect(screen.getByTestId("ficha-resultado")).toHaveTextContent(
      "prova_ficha:pb:",
    );
  });
});

describe("pastas ao duplicar OS", () => {
  it("oculta as pastas da origem até salvar e volta a mostrá-las ao cancelar", async () => {
    fetchOsVinculos.mockResolvedValue([]);
    fetchOsFolderBrowse.mockReset();
    fetchOsFolderBrowse.mockResolvedValue({
      root_path: "rede/os",
      entries: [
        { name: "Original da origem", type: "folder", relative: "Original da origem" },
      ],
    });
    renderModal();

    fireEvent.click(screen.getByTestId("os-gerencia-section-material"));
    expect(await screen.findByText("Original da origem")).toBeInTheDocument();
    expect(fetchOsFolderBrowse).toHaveBeenCalledWith(2026, 100, "");
    fetchOsFolderBrowse.mockClear();

    fireEvent.click(screen.getByTestId("os-gerencia-duplicate"));
    fireEvent.click(screen.getByTestId("os-gerencia-section-material"));
    expect(screen.queryByText("Original da origem")).not.toBeInTheDocument();
    expect(screen.getByText("Salve a OS para listar as pastas Original.")).toBeInTheDocument();
    expect(fetchOsFolderBrowse).not.toHaveBeenCalled();

    fireEvent.click(screen.getByTestId("os-gerencia-cancel"));
    fireEvent.click(screen.getByTestId("os-gerencia-section-material"));
    expect(await screen.findByText("Original da origem")).toBeInTheDocument();
  });
});
