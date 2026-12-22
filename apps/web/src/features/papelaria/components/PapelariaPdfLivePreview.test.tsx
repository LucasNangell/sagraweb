import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ previaPdfAoVivo: vi.fn() }));
vi.mock("@/api/papelariaProvaPdf", () => api);

import type { ProvaPdfRegiao } from "@/api/papelariaProvaPdf";
import { interpretarEdicao } from "@/features/papelaria/papelariaTextosEditados";

import {
  clampZoom,
  deveUsarPreviaPdfAoVivo,
  PapelariaPdfLivePreview,
  tamanhoPaginaPrevia,
} from "./PapelariaPdfLivePreview";

describe("deveUsarPreviaPdfAoVivo", () => {
  it("prioriza PDF mesmo com campos dinamicos no modelo", () => {
    expect(deveUsarPreviaPdfAoVivo(true, 12, true)).toBe(true);
  });

  it("sem tem_prova_pdf nao usa previa PDF", () => {
    expect(deveUsarPreviaPdfAoVivo(false, 12, true)).toBe(false);
    expect(deveUsarPreviaPdfAoVivo(undefined, 12, true)).toBe(false);
  });

  it("exige modelo e valores", () => {
    expect(deveUsarPreviaPdfAoVivo(true, null, true)).toBe(false);
    expect(deveUsarPreviaPdfAoVivo(true, 12, false)).toBe(false);
  });
});

describe("clampZoom", () => {
  it("limita entre 50% e 300% em passos de 25%", () => {
    expect(clampZoom(0.1)).toBe(0.5);
    expect(clampZoom(1.12)).toBe(1);
    expect(clampZoom(1.2)).toBe(1.25);
    expect(clampZoom(4)).toBe(3);
  });
});

describe("tamanhoPaginaPrevia", () => {
  it("em zoom 1 ocupa o maximo que cabe na viewport (contain)", () => {
    const size = tamanhoPaginaPrevia({
      natural: { w: 900, h: 1270 },
      viewport: { w: 800, h: 700 },
      layout: "row",
      pageCount: 1,
      zoom: 1,
    });
    expect(size).not.toBeNull();
    // Altura limita: (700-16-22)=662 → scale 662/1270; largura 900*scale < 784
    expect(size!.h).toBeCloseTo(662, 0);
    expect(size!.w).toBeCloseTo((900 / 1270) * 662, 0);
    expect(size!.w).toBeLessThanOrEqual(800);
  });

  it("zoom 2 dobra o tamanho ajustado", () => {
    const base = tamanhoPaginaPrevia({
      natural: { w: 900, h: 1270 },
      viewport: { w: 800, h: 700 },
      layout: "row",
      pageCount: 1,
      zoom: 1,
    })!;
    const z2 = tamanhoPaginaPrevia({
      natural: { w: 900, h: 1270 },
      viewport: { w: 800, h: 700 },
      layout: "row",
      pageCount: 1,
      zoom: 2,
    })!;
    expect(z2.w).toBeCloseTo(base.w * 2, 0);
    expect(z2.h).toBeCloseTo(base.h * 2, 0);
  });
});

function renderPreview(values: Record<string, string>) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ui = (v: Record<string, string>) => (
    <QueryClientProvider client={qc}>
      <PapelariaPdfLivePreview modeloId={7} values={v} />
    </QueryClientProvider>
  );
  const r = render(ui(values));
  return { ...r, update: (v: Record<string, string>) => r.rerender(ui(v)) };
}

describe("PapelariaPdfLivePreview", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockImplementation(async (_id: number, dados: Record<string, string>) => ({
      paginas: [`data:image/png;base64,${dados["nome_deputado"] ?? ""}`],
      ms: 10,
    }));
  });
  afterEach(() => vi.useRealTimers());

  it("renderiza o PDF do modelo com os valores do formulário (com debounce)", async () => {
    const { update } = renderPreview({ nome_deputado: "Ana" });
    expect(await screen.findByAltText("Prévia da página 1")).toHaveAttribute(
      "src",
      "data:image/png;base64,Ana",
    );
    expect(api.previaPdfAoVivo).toHaveBeenCalledTimes(1);
    expect(api.previaPdfAoVivo.mock.calls[0]![0]).toBe(7);
    expect(screen.getByTestId("papelaria-previa-zoom")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Aumentar zoom" }));
    expect(screen.getByText("125%")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Ajustar à área" }));
    expect(screen.getByText("100%")).toBeInTheDocument();

    update({ nome_deputado: "Ana M" });
    update({ nome_deputado: "Ana Maria" });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(600);
    });
    expect(await screen.findByAltText("Prévia da página 1")).toHaveAttribute(
      "src",
      "data:image/png;base64,Ana Maria",
    );
    // Digitação rápida gera uma única requisição nova.
    expect(api.previaPdfAoVivo).toHaveBeenCalledTimes(2);
  });

  it("mostra o erro do servidor quando não há prévia anterior", async () => {
    api.previaPdfAoVivo.mockRejectedValue(new Error("A fonte não tem os caracteres ŵ"));
    renderPreview({ nome_deputado: "ŵ" });
    expect(await screen.findByText(/A fonte não tem os caracteres/)).toBeInTheDocument();
  });

  it("empilha frente e verso com títulos, sem abas", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,FRENTE", "data:image/png;base64,VERSO"],
      ms: 8,
    });
    renderPreview({ nome_deputado: "Ana" });
    expect(await screen.findByText("Frente")).toBeInTheDocument();
    expect(screen.getByText("Verso")).toBeInTheDocument();
    expect(screen.getByAltText("Prévia da página 1")).toHaveAttribute(
      "src",
      "data:image/png;base64,FRENTE",
    );
    expect(screen.getByAltText("Prévia da página 2")).toHaveAttribute(
      "src",
      "data:image/png;base64,VERSO",
    );
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
    expect(screen.getByTestId("papelaria-previa-pagina-0").parentElement).toHaveAttribute(
      "data-layout",
      "stack",
    );
  });

  it("layout row coloca frente e verso lado a lado", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,F", "data:image/png;base64,V"],
      ms: 8,
    });
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview modeloId={7} values={{}} layout="row" />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Frente")).toBeInTheDocument();
    expect(screen.getByTestId("papelaria-previa-pagina-0").parentElement).toHaveAttribute(
      "data-layout",
      "row",
    );
  });
});

describe("PapelariaPdfLivePreview — edição de texto", () => {
  beforeEach(() => {
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          chave: "7:1:NOME",
          modelo_id: 7,
          pagina: 1,
          pagina_saida: 0,
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Ana",
          negrito: [],
          template: "{nome_deputado}",
          valores: { nome_deputado: "Ana" },
          editado: false,
        },
      ],
    });
  });

  function renderEditavel(onEditarTexto = vi.fn(), onRestaurarTexto = vi.fn()) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={onEditarTexto}
          onRestaurarTexto={onRestaurarTexto}
        />
      </QueryClientProvider>,
    );
    return { onEditarTexto, onRestaurarTexto };
  }

  it("clicar no texto abre o editor; Enter quebra a linha e Shift+Enter aplica", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    const campo = screen.getByRole("textbox", { name: "Texto" });
    expect(campo).toHaveValue("Ana");
    // Sem quebra automática: cada linha da caixa é uma linha do PDF.
    expect(campo).toHaveAttribute("wrap", "off");
    fireEvent.keyDown(campo, { key: "Enter" });
    expect(onEditarTexto).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.change(campo, { target: { value: "Ana Maria\nSegunda linha" } });
    expect(campo).toHaveAttribute("rows", "2");
    fireEvent.change(campo, { target: { value: "1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\n13\n14" } });
    // Sem limite: todas as linhas à vista.
    expect(campo).toHaveAttribute("rows", "14");
    fireEvent.change(campo, { target: { value: "Ana Maria\nSegunda linha" } });
    fireEvent.keyDown(campo, { key: "Enter", shiftKey: true });
    expect(onEditarTexto).toHaveBeenCalledWith(
      expect.objectContaining({ chave: "7:1:NOME" }),
      "Ana Maria\nSegunda linha",
      expect.objectContaining({
        tamanho_pt: expect.any(Number),
      }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("negrito: na seleção só o trecho; sem seleção, o texto todo", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    const campo = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Texto" });
    const botao = screen.getByRole("button", { name: "Negrito" });
    fireEvent.click(botao);
    expect(botao).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(botao);
    expect(botao).toHaveAttribute("aria-pressed", "false");
    campo.setSelectionRange(0, 2);
    fireEvent.click(botao);
    fireEvent.keyDown(campo, { key: "Enter", shiftKey: true });
    expect(onEditarTexto).toHaveBeenCalledWith(
      expect.objectContaining({ chave: "7:1:NOME" }),
      "Ana",
      expect.objectContaining({ negrito: [[0, 2]] }),
    );
  });

  it("editar sem mexer no alinhamento não desfaz a posição do campo movido", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    fireEvent.click(screen.getByRole("button", { name: "Negrito" }));
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Texto" }), { key: "Enter", shiftKey: true });
    const meta = onEditarTexto.mock.calls[0]?.[2] as Record<string, unknown>;
    expect(meta).not.toHaveProperty("x_pt");
    expect(meta).not.toHaveProperty("y_pt");
  });

  it("nome que nasce em negrito: apagar e redigitar segue inteiro em negrito", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    const campo = screen.getByRole("textbox", { name: "Texto" });
    fireEvent.click(screen.getByRole("button", { name: "Negrito" }));
    for (const value of ["", "B", "Bi", "Bia"]) fireEvent.change(campo, { target: { value } });
    fireEvent.keyDown(campo, { key: "Enter", shiftKey: true });
    const [r, texto, meta] = onEditarTexto.mock.calls[0] as [ProvaPdfRegiao, string, { negrito: Array<[number, number]> }];
    expect(meta.negrito).toEqual([[0, 3]]);
    expect(
      interpretarEdicao({ ...r, fonte_negrito: true, negrito: [[0, 3]] }, texto, new Set(["nome_deputado"]), meta.negrito),
    ).toEqual({ tipo: "variavel", chave: "nome_deputado", valor: "Bia" });
  });

  it("Ctrl+Enter também aplica", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    const campo = screen.getByRole("textbox", { name: "Texto" });
    fireEvent.change(campo, { target: { value: "Ana Maria" } });
    fireEvent.keyDown(campo, { key: "Enter", ctrlKey: true });
    expect(onEditarTexto).toHaveBeenCalledWith(
      expect.objectContaining({ chave: "7:1:NOME" }),
      "Ana Maria",
      expect.objectContaining({
        tamanho_pt: expect.any(Number),
      }),
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("editor de campo do modelo mostra tipografia e alinhamento", async () => {
    renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    expect(screen.getByTestId("papelaria-extra-tamanho")).toBeInTheDocument();
    expect(screen.getByTestId("papelaria-extra-negrito")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /Alinhamento/i })).toBeInTheDocument();
  });

  it("Esc cancela sem aplicar e fecha o modal", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    expect(screen.getByRole("dialog", { name: "Editar texto da prévia" })).toBeInTheDocument();
    const campo = screen.getByRole("textbox", { name: "Texto" });
    fireEvent.change(campo, { target: { value: "X" } });
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onEditarTexto).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog", { name: "Editar texto da prévia" })).not.toBeInTheDocument();
  });

  it("Esc cancela com foco no tamanho da tipografia", async () => {
    const { onEditarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Ana" }));
    const tam = screen.getByTestId("papelaria-extra-tamanho");
    tam.focus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onEditarTexto).not.toHaveBeenCalled();
    expect(screen.queryByRole("dialog", { name: "Editar texto da prévia" })).not.toBeInTheDocument();
  });

  it("botão direito fecha o editor antes do menu de contexto", async () => {
    const onAdicionar = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          permitirCamposExtras
          onAdicionarCampoExtra={onAdicionar}
        />
      </QueryClientProvider>,
    );
    const regiao = await screen.findByRole("button", { name: "Editar texto: Ana" });
    fireEvent.doubleClick(regiao);
    expect(screen.getByRole("dialog", { name: "Editar texto da prévia" })).toBeInTheDocument();
    fireEvent.contextMenu(regiao);
    expect(screen.queryByRole("dialog", { name: "Editar texto da prévia" })).not.toBeInTheDocument();
    expect(await screen.findByTestId("papelaria-previa-extras-menu")).toBeInTheDocument();
  });

  it("Ctrl+clique seleciona; menu agrupa; Delete apaga os selecionados", async () => {
    const regiao = (marcador: string, texto: string, y: number) => ({
      chave: `0:1:${marcador}`,
      modelo_id: 0,
      pagina: 1,
      pagina_saida: 0,
      marcador,
      area: [0.1, y, 0.6, y + 0.05],
      texto,
      negrito: [],
      template: "",
      valores: {},
      editado: false,
    });
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [regiao("A", "Gabinete 773", 0.2), regiao("B", "Anexo III", 0.3)],
    });
    const onAgrupar = vi.fn();
    const onApagar = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          permitirCamposExtras
          onAdicionarCampoExtra={vi.fn()}
          onAgruparTextos={onAgrupar}
          onApagarTextos={onApagar}
        />
      </QueryClientProvider>,
    );
    const a = await screen.findByRole("button", { name: "Editar texto: Gabinete 773" });
    const b = screen.getByRole("button", { name: "Editar texto: Anexo III" });
    fireEvent.click(a, { ctrlKey: true });
    fireEvent.click(b, { ctrlKey: true });
    expect(screen.queryByRole("dialog", { name: "Editar texto da prévia" })).not.toBeInTheDocument();
    expect(a).toHaveAttribute("aria-pressed", "true");
    expect(b).toHaveAttribute("aria-pressed", "true");

    fireEvent.contextMenu(b);
    fireEvent.click(await screen.findByTestId("papelaria-previa-agrupar"));
    expect(onAgrupar).toHaveBeenCalledWith([
      expect.objectContaining({ chave: "0:1:A" }),
      expect.objectContaining({ chave: "0:1:B" }),
    ]);
    expect(a).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(a, { ctrlKey: true });
    fireEvent.keyDown(window, { key: "Delete" });
    expect(onApagar).toHaveBeenCalledWith([expect.objectContaining({ chave: "0:1:A" })]);
  });

  it("objeto gráfico da réplica: Delete apaga, duplo clique edita tamanho e posição, apagado some", async () => {
    const objeto = (marcador: string, extra = {}) => ({
      chave: `0:1:${marcador}`,
      modelo_id: 0,
      pagina: 1,
      pagina_saida: 0,
      marcador,
      tipo: "objeto",
      area: [0.1, 0.2, 0.2, 0.3],
      texto: "Objeto gráfico",
      negrito: [],
      template: "",
      valores: {},
      editado: false,
      escala: 1,
      page_w: 200,
      page_h: 100,
      ...extra,
    });
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [objeto("#objeto 1"), objeto("#objeto 2", { texto: "", editado: true })],
    });
    const onApagar = vi.fn();
    const onEditar = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome: "Ana" }}
          onEditarTexto={onEditar}
          onAdicionarCampoExtra={vi.fn()}
          onApagarTextos={onApagar}
        />
      </QueryClientProvider>,
    );
    const logo = await screen.findByRole("button", { name: "Objeto gráfico" });
    fireEvent.click(logo);
    fireEvent.keyDown(window, { key: "Delete" });
    expect(onApagar).toHaveBeenCalledWith([expect.objectContaining({ chave: "0:1:#objeto 1" })]);

    fireEvent.doubleClick(logo);
    fireEvent.change(await screen.findByLabelText("Tamanho (%)"), { target: { value: "150" } });
    fireEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    const [regiao, , meta] = onEditar.mock.calls[0]!;
    expect(regiao.chave).toBe("0:1:#objeto 1");
    expect(meta.escala).toBe(1.5);
    expect(meta.x_pt).toBeCloseTo(20, 1);
    expect(meta.y_pt).toBeCloseTo(20, 1);
  });

  it("grupo é uma região só: o editor mostra e devolve o texto do grupo inteiro", async () => {
    const regiao = (marcador: string, texto: string, y: number) => ({
      chave: `0:1:${marcador}`,
      modelo_id: 0,
      pagina: 1,
      pagina_saida: 0,
      marcador,
      area: [0.1, y, 0.6, y + 0.05],
      texto,
      negrito: [],
      template: "",
      valores: {},
      editado: true,
      grupo: "g1",
    });
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        regiao("B", "Anexo III", 0.3),
        regiao("A", "Gabinete 773", 0.2),
        { ...regiao("C", "", 0.4) },
      ],
    });
    const onEditarGrupo = vi.fn();
    const onRestaurarTexto = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          onRestaurarTexto={onRestaurarTexto}
          onEditarGrupo={onEditarGrupo}
        />
      </QueryClientProvider>,
    );
    expect(await screen.findAllByTestId("papelaria-previa-regiao")).toHaveLength(1);
    fireEvent.doubleClick(screen.getByRole("button", { name: "Editar texto: Gabinete 773\nAnexo III" }));
    const campo = screen.getByRole("textbox", { name: "Texto" });
    expect(campo).toHaveValue("Gabinete 773\nAnexo III");
    fireEvent.change(campo, { target: { value: "Gabinete 773\nAnexo III\nBloco B" } });
    fireEvent.keyDown(campo, { key: "Enter", ctrlKey: true });
    expect(onEditarGrupo).toHaveBeenCalledWith(
      expect.arrayContaining([
        expect.objectContaining({ chave: "0:1:A" }),
        expect.objectContaining({ chave: "0:1:B" }),
        expect.objectContaining({ chave: "0:1:C" }),
      ]),
      "Gabinete 773\nAnexo III\nBloco B",
      [],
      expect.objectContaining({ align_v: "topo" }),
    );
    fireEvent.doubleClick(screen.getByRole("button", { name: "Editar texto: Gabinete 773\nAnexo III" }));
    fireEvent.click(screen.getByRole("button", { name: /Restaurar original/ }));
    expect(onRestaurarTexto).toHaveBeenCalledTimes(3);
  });

  it("texto editado oferece restaurar o original", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          chave: "7:1:NOME",
          modelo_id: 7,
          pagina: 1,
          pagina_saida: 0,
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Livre",
          negrito: [],
          template: "",
          valores: {},
          editado: true,
        },
      ],
    });
    const { onRestaurarTexto } = renderEditavel();
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: Livre" }));
    fireEvent.click(screen.getByRole("button", { name: /Restaurar original/ }));
    expect(onRestaurarTexto).toHaveBeenCalledWith(expect.objectContaining({ chave: "7:1:NOME" }));
  });

  it("sem callback de edição não mostra as áreas clicáveis", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview modeloId={7} values={{}} />
      </QueryClientProvider>,
    );
    await screen.findByAltText("Prévia da página 1");
    expect(screen.queryByTestId("papelaria-previa-regiao")).not.toBeInTheDocument();
  });

  it("região com bloquear_edicao não abre o editor", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          chave: "7:1:NOME",
          modelo_id: 7,
          pagina: 1,
          pagina_saida: 0,
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Ana",
          negrito: [],
          template: "{nome_deputado}",
          valores: { nome_deputado: "Ana" },
          editado: false,
          bloquear_edicao: true,
        },
      ],
    });
    renderEditavel();
    await screen.findByAltText("Prévia da página 1");
    expect(screen.queryByRole("button", { name: /Editar texto/ })).not.toBeInTheDocument();
    expect(screen.getByTestId("papelaria-previa-regiao-bloqueada")).toBeInTheDocument();
  });

  it("menu de campos extras abre modal de texto herdando estilo da âncora", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          chave: "7:1:NOME",
          modelo_id: 7,
          pagina: 1,
          pagina_saida: 0,
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Ana",
          negrito: [],
          template: "{nome_deputado}",
          valores: { nome_deputado: "Ana" },
          editado: false,
          tamanho_pt: 9,
          align_h: "centro",
          align_v: "base",
        },
      ],
    });
    const onAdicionar = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          permitirCamposExtras
          onAdicionarCampoExtra={onAdicionar}
        />
      </QueryClientProvider>,
    );
    const regiao = await screen.findByTestId("papelaria-previa-regiao");
    fireEvent.contextMenu(regiao);
    expect(await screen.findByTestId("papelaria-previa-extras-menu")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("papelaria-extra-texto-abaixo"));
    expect(await screen.findByTestId("papelaria-extra-texto-dialog")).toBeInTheDocument();
    expect(screen.getByTestId("papelaria-extra-tamanho")).toHaveValue(9);
    fireEvent.change(screen.getByLabelText("Texto"), { target: { value: "Cargo" } });
    fireEvent.click(screen.getByRole("button", { name: "Adicionar" }));
    expect(onAdicionar).toHaveBeenCalledWith(
      expect.objectContaining({
        tipo: "texto",
        ancora_chave: "7:1:NOME",
        direcao: "abaixo",
        texto: "Cargo",
        tamanho_pt: 9,
        align_h: "centro",
        align_v: "base",
      }),
    );
  });

  it("portal sem permitirCamposExtras não oferece menu de extras", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          permitirCamposExtras={false}
          onAdicionarCampoExtra={vi.fn()}
        />
      </QueryClientProvider>,
    );
    const regiao = await screen.findByTestId("papelaria-previa-regiao");
    fireEvent.contextMenu(regiao);
    expect(screen.queryByTestId("papelaria-previa-extras-menu")).not.toBeInTheDocument();
  });
});

describe("PapelariaPdfLivePreview — logo do partido", () => {
  const partido = {
    chave: "UNIAO",
    sigla: "UNIÃO",
    nome: "União Brasil",
    logos: [
      { id: "aaaa01", arquivo: "a.png", rotulo: "Atual", padrao: true, url: "/papelaria/partidos/UNIAO/logos/aaaa01.png" },
      { id: "aaaa02", arquivo: "b.png", rotulo: "Antiga", padrao: false, url: "/papelaria/partidos/UNIAO/logos/aaaa02.png" },
    ],
  };
  const regiaoNome = {
    chave: "7:1:NOME",
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    marcador: "NOME",
    area: [0.1, 0.2, 0.6, 0.3] as [number, number, number, number],
    texto: "Ana",
    negrito: [],
    template: "{nome_deputado}",
    valores: { nome_deputado: "Ana" },
    editado: false,
    align_h: "centro" as const,
    align_v: "topo" as const,
  };
  const regiaoLogo = {
    chave: "extra:extra_p",
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    marcador: "__extra_partido:extra_p",
    area: [0.1, 0.4, 0.3, 0.5] as [number, number, number, number],
    texto: "UNIÃO",
    negrito: [],
    template: "",
    valores: {},
    editado: true,
    tipo: "partido_extra" as const,
    extra_id: "extra_p",
    partido_chave: "UNIAO",
    logo_id: "aaaa01",
    logo_altura_pt: 28.35,
  };

  beforeEach(() => {
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [regiaoNome],
    });
  });

  function renderPartido(props: Partial<Parameters<typeof PapelariaPdfLivePreview>[0]> = {}) {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onAdicionar = vi.fn();
    const onEditarTexto = vi.fn();
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={onEditarTexto}
          permitirCamposExtras
          onAdicionarCampoExtra={onAdicionar}
          partido={partido}
          {...props}
        />
      </QueryClientProvider>,
    );
    return { onAdicionar, onEditarTexto };
  }

  it("menu adiciona a logo do partido com modelo, altura e posição", async () => {
    const { onAdicionar } = renderPartido();
    fireEvent.contextMenu(await screen.findByTestId("papelaria-previa-regiao"));
    expect(await screen.findByText("Adicionar logo do partido")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("papelaria-extra-partido-direita"));
    expect(await screen.findByTestId("papelaria-extra-partido-dialog")).toBeInTheDocument();
    expect(screen.getByText("UNIÃO")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("papelaria-partido-logo-aaaa02"));
    fireEvent.change(screen.getByTestId("papelaria-partido-altura"), { target: { value: "20" } });
    fireEvent.click(screen.getByTestId("papelaria-extra-partido-confirmar"));
    expect(onAdicionar).toHaveBeenCalledWith(
      expect.objectContaining({
        tipo: "partido",
        ancora_chave: "7:1:NOME",
        direcao: "direita",
        logo_id: "aaaa02",
        logo_altura_pt: expect.closeTo(56.69, 1),
        align_h: "centro",
      }),
    );
  });

  it("sem partido cadastrado a opção fica indisponível", async () => {
    renderPartido({ partido: null });
    fireEvent.contextMenu(await screen.findByTestId("papelaria-previa-regiao"));
    expect(await screen.findByTestId("papelaria-extra-partido-indisponivel")).toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-extra-partido-abaixo")).not.toBeInTheDocument();
  });

  it("com logo já na prova o menu passa a mover", async () => {
    renderPartido({ temLogoPartido: true });
    fireEvent.contextMenu(await screen.findByTestId("papelaria-previa-regiao"));
    expect(await screen.findByText("Mover logo do partido")).toBeInTheDocument();
  });

  it("clicar na logo abre a troca de modelo e de tamanho", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [regiaoNome, regiaoLogo],
    });
    const { onEditarTexto } = renderPartido({
      temLogoPartido: true,
      extrasMeta: { extra_p: { logo_id: null, logo_altura_pt: 28.35, align_h: "esquerda", align_v: "topo" } },
    });
    fireEvent.doubleClick(await screen.findByRole("button", { name: "Editar texto: UNIÃO" }));
    expect(screen.getByRole("dialog", { name: "Editar logo do partido" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Texto" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("papelaria-extra-tamanho")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("papelaria-partido-logo-aaaa02"));
    fireEvent.change(screen.getByTestId("papelaria-partido-altura"), { target: { value: "15" } });
    fireEvent.click(screen.getByRole("button", { name: "Aplicar" }));
    expect(onEditarTexto).toHaveBeenCalledWith(
      expect.objectContaining({ tipo: "partido_extra" }),
      expect.any(String),
      expect.objectContaining({ logo_id: "aaaa02", logo_altura_pt: expect.closeTo(42.52, 1) }),
    );
  });

  it("no portal (sem extras) a logo do partido não é editável", async () => {
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [regiaoNome, regiaoLogo],
    });
    renderPartido({ permitirCamposExtras: false });
    await screen.findByRole("button", { name: "Editar texto: Ana" });
    expect(screen.queryByRole("button", { name: "Editar texto: UNIÃO" })).not.toBeInTheDocument();
  });
});

describe("PapelariaPdfLivePreview — drag otimista", () => {
  const regiaoExtra = {
    chave: "extra:extra_1",
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    marcador: "__extra:extra_1",
    area: [0.1, 0.2, 0.4, 0.3] as [number, number, number, number],
    texto: "Cargo",
    negrito: [] as Array<[number, number]>,
    template: "",
    valores: {},
    editado: true,
    tipo: "campo_extra" as const,
    extra_id: "extra_1",
    page_w: 100,
    page_h: 100,
    tamanho_pt: 12,
  };

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [regiaoExtra],
    });
  });
  afterEach(() => vi.useRealTimers());

  it("mudança só em __campos_extras dispara fetch sem esperar 250ms", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { rerender } = render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview modeloId={7} values={{ nome_deputado: "Ana" }} />
      </QueryClientProvider>,
    );
    await screen.findByAltText("Prévia da página 1");
    const calls = api.previaPdfAoVivo.mock.calls.length;
    rerender(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{
            nome_deputado: "Ana",
            __campos_extras: '[{"id":"extra_1","tipo":"texto","ancora_chave":"7:1:NOME","direcao":"abaixo","texto":"X"}]',
          }}
        />
      </QueryClientProvider>,
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(api.previaPdfAoVivo.mock.calls.length).toBeGreaterThan(calls);
  });
});

describe("PapelariaPdfLivePreview — alterações do cliente", () => {
  const regiaoBase = {
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    negrito: [] as Array<[number, number]>,
    editado: false,
  };

  beforeEach(() => {
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          ...regiaoBase,
          chave: "7:1:NOME",
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Dep. Ana Maria",
          template: "Dep. {nome_deputado}",
          valores: { nome_deputado: "Ana Maria" },
        },
        {
          ...regiaoBase,
          chave: "7:1:FONE",
          marcador: "FONE",
          area: [0.1, 0.4, 0.6, 0.5],
          texto: "Tel. 2222",
          template: "",
          valores: {},
          editado: true,
        },
        {
          ...regiaoBase,
          chave: "7:1:EMAIL",
          marcador: "EMAIL",
          area: [0.1, 0.6, 0.6, 0.7],
          texto: "ana@x.com",
          template: "{email}",
          valores: { email: "ana@x.com" },
        },
      ],
    });
  });

  it("balão só nas regiões que o cliente alterou (campo ou texto da prévia)", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana Maria" }}
          onEditarTexto={vi.fn()}
          alteracoesCliente={{ campos: ["nome_deputado"], textos: ["7:1:FONE"], redes: [] }}
        />
      </QueryClientProvider>,
    );
    await screen.findByRole("button", { name: "Editar texto: Dep. Ana Maria" });
    const baloes = screen.getAllByTestId("papelaria-balao-alterado-cliente");
    expect(baloes).toHaveLength(2);
    expect(baloes[0]).toHaveTextContent("Esse campo foi alterado pelo cliente");
    // Aviso de tela: não recebe cliques (a prova vem do servidor, sem o balão).
    expect(baloes[0]).toHaveClass("pointer-events-none");
  });

  it("sem alterações do cliente não há balão", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview modeloId={7} values={{}} onEditarTexto={vi.fn()} />
      </QueryClientProvider>,
    );
    await screen.findByRole("button", { name: "Editar texto: Dep. Ana Maria" });
    expect(screen.queryByTestId("papelaria-balao-alterado-cliente")).not.toBeInTheDocument();
  });
});

describe("PapelariaPdfLivePreview — teclado e alinhamento", () => {
  const extra = (id: string, area: [number, number, number, number], texto: string) => ({
    chave: `extra:${id}`,
    modelo_id: 7,
    pagina: 1,
    pagina_saida: 0,
    marcador: `__extra:${id}`,
    area,
    texto,
    negrito: [] as Array<[number, number]>,
    template: "",
    valores: {},
    editado: true,
    tipo: "campo_extra" as const,
    extra_id: id,
    page_w: 100,
    page_h: 100,
    tamanho_pt: 12,
  });

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [extra("a", [0.1, 0.2, 0.4, 0.3], "Cargo"), extra("b", [0.3, 0.5, 0.5, 0.6], "Fone")],
    });
  });
  afterEach(() => vi.useRealTimers());

  function montar() {
    const onMover = vi.fn();
    const historico = { podeDesfazer: true, podeRefazer: false, desfazer: vi.fn(), refazer: vi.fn() };
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <input aria-label="campo do formulário" />
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{}}
          onEditarTexto={vi.fn()}
          onAdicionarCampoExtra={vi.fn()}
          onMoverCampoExtra={onMover}
          historico={historico}
        />
      </QueryClientProvider>,
    );
    return { onMover, historico };
  }

  it("seta move o selecionado uma vez por rajada (0,5 mm por toque)", async () => {
    const { onMover } = montar();
    fireEvent.click(await screen.findByRole("button", { name: "Editar texto: Cargo" }), { ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    fireEvent.keyDown(document.body, { key: "ArrowRight" });
    expect(onMover).not.toHaveBeenCalled();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
    });
    expect(onMover).toHaveBeenCalledTimes(1);
    const { extraId, x_pt, y_pt } = onMover.mock.calls[0]![0];
    expect(extraId).toBe("a");
    expect(x_pt).toBeCloseTo(10 + 2 * 0.5 * (72 / 25.4), 3);
    expect(y_pt).toBeCloseTo(20, 3);
  });

  it("Ctrl+Z desfaz fora dos campos e não age com foco num input", async () => {
    const { historico } = montar();
    await screen.findByRole("button", { name: "Editar texto: Cargo" });
    fireEvent.keyDown(screen.getByLabelText("campo do formulário"), { key: "z", ctrlKey: true });
    expect(historico.desfazer).not.toHaveBeenCalled();
    fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
    expect(historico.desfazer).toHaveBeenCalledTimes(1);
  });

  it("alinha à esquerda os selecionados num passo", async () => {
    const { onMover } = montar();
    fireEvent.click(await screen.findByRole("button", { name: "Editar texto: Cargo" }), { ctrlKey: true });
    fireEvent.click(screen.getByRole("button", { name: "Editar texto: Fone" }), { ctrlKey: true });
    fireEvent.click(screen.getByRole("button", { name: "Alinhar à esquerda" }));
    expect(onMover).toHaveBeenCalledTimes(1);
    expect(onMover.mock.calls[0]![0]).toMatchObject({ extraId: "b" });
    expect(onMover.mock.calls[0]![0].x_pt).toBeCloseTo(10, 3);
  });
});

describe("PapelariaPdfLivePreview — clique, duplo clique e clicar fora", () => {
  beforeEach(() => {
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [
        {
          chave: "7:1:NOME",
          modelo_id: 7,
          pagina: 1,
          pagina_saida: 0,
          marcador: "NOME",
          area: [0.1, 0.2, 0.6, 0.3],
          texto: "Ana",
          negrito: [],
          template: "{nome_deputado}",
          valores: { nome_deputado: "Ana" },
          editado: false,
        },
      ],
    });
  });

  it("clique seleciona sem abrir o editor; duplo clique abre; clicar fora tira a seleção", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <p>fora</p>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{ nome_deputado: "Ana" }}
          onEditarTexto={vi.fn()}
          onAdicionarCampoExtra={vi.fn()}
        />
      </QueryClientProvider>,
    );
    const regiao = await screen.findByRole("button", { name: "Editar texto: Ana" });
    fireEvent.click(regiao);
    expect(regiao).toHaveAttribute("aria-pressed", "true");
    expect(screen.queryByRole("dialog", { name: "Editar texto da prévia" })).not.toBeInTheDocument();
    fireEvent.pointerDown(screen.getByText("fora"));
    expect(regiao).toHaveAttribute("aria-pressed", "false");
    fireEvent.doubleClick(regiao);
    expect(screen.getByRole("dialog", { name: "Editar texto da prévia" })).toBeInTheDocument();
  });
});

describe("PapelariaPdfLivePreview — bloco (réplica) move como os outros campos", () => {
  const linha = (marcador: string, area: [number, number, number, number]) => ({
    chave: `0:1:${marcador}`,
    modelo_id: 0,
    pagina: 1,
    pagina_saida: 0,
    marcador,
    area,
    texto: marcador,
    negrito: [] as Array<[number, number]>,
    template: "",
    valores: {},
    editado: false,
    grupo: "auto-1",
    page_w: 100,
    page_h: 100,
  });

  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.previaPdfAoVivo.mockReset();
    api.previaPdfAoVivo.mockResolvedValue({
      paginas: ["data:image/png;base64,AAA"],
      ms: 5,
      regioes: [linha("Gabinete", [0.1, 0.2, 0.4, 0.25]), linha("Anexo", [0.1, 0.26, 0.3, 0.31])],
    });
  });
  afterEach(() => vi.useRealTimers());

  it("seta no bloco move cada linha o mesmo tanto", async () => {
    const onMover = vi.fn();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <PapelariaPdfLivePreview
          modeloId={7}
          values={{}}
          onEditarTexto={vi.fn()}
          onEditarGrupo={vi.fn()}
          onAdicionarCampoExtra={vi.fn()}
          onMoverCampoModelo={onMover}
        />
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole("button", { name: /Editar texto: Gabinete/ }), { ctrlKey: true });
    fireEvent.keyDown(document.body, { key: "ArrowDown", shiftKey: true });
    await act(async () => {
      await vi.advanceTimersByTimeAsync(400);
    });
    const porChave = Object.fromEntries(onMover.mock.calls.map(([p]) => [p.chave, p]));
    const passo = (5 * 72) / 25.4;
    expect(porChave["0:1:Gabinete"].y_pt).toBeCloseTo(20 + passo, 1);
    expect(porChave["0:1:Anexo"].y_pt).toBeCloseTo(26 + passo, 1);
    expect(porChave["0:1:Anexo"].x_pt).toBeCloseTo(10, 1);
  });
});
