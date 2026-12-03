import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SolicitantesCadastroPanel } from "./SolicitantesCadastroPanel";

const api = vi.hoisted(() => ({
  fetchSolicitantesMeta: vi.fn(),
  fetchSolicitantes: vi.fn(),
  criarSolicitante: vi.fn(),
  atualizarSolicitante: vi.fn(),
  gerarCodigoRs: vi.fn(),
  inativarSolicitante: vi.fn(),
  ativarSolicitante: vi.fn(),
  excluirSolicitante: vi.fn(),
}));
const toast = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }));

vi.mock("@/api/solicitantes", () => api);
vi.mock("@/components/ui/toastStore", () => ({ toast }));

const meta = {
  mdb_ligado: true,
  motivos: ["Falecimento", "Posse como Secret. Estado"],
  categorias: [
    {
      chave: "Deputado",
      rotulo: "Deputados",
      campo_cod: "CodDep",
      campo_nome: "NomeDep",
      pode_criar: true,
      pode_excluir: true,
      tem_inativo: true,
      editaveis: ["NomeDep", "NomeCivil", "NroGab", "Ramal", "CodigoRequisic"],
      obrigatorios_criacao: ["NomeDep", "NomeCivil"],
      campos: [
        { nome: "NomeDep", rotulo: "Nome do deputado", tamanho: 51 },
        { nome: "NomeCivil", rotulo: "Nome civil", tamanho: 90 },
        { nome: "NroGab", rotulo: "Gabinete", tamanho: 5 },
        { nome: "Ramal", rotulo: "Ramal", tamanho: 5 },
        { nome: "CodigoRequisic", rotulo: "Código RS", tamanho: 10 },
      ],
    },
    {
      chave: "Mesa",
      rotulo: "Mesa",
      campo_cod: "CodMesa",
      campo_nome: "NomeMesa",
      pode_criar: false,
      pode_excluir: false,
      tem_inativo: false,
      editaveis: ["NomeMesa"],
      obrigatorios_criacao: [],
      campos: [{ nome: "NomeMesa", rotulo: "Nome", tamanho: 50 }],
    },
  ],
};

const deputados = {
  categoria: "Deputado",
  origem: "mdb",
  somente_leitura: false,
  itens: [
    { cod: "Dep-00001", nome: "ANA", NomeDep: "ANA", NomeCivil: "Ana", NroGab: "101", Ramal: "55101", CodigoRequisic: "31403", Inativo: false, ultimo: false },
    { cod: "Dep-00002", nome: "BETO", NomeDep: "BETO", NomeCivil: "Beto", NroGab: "202", Ramal: null, CodigoRequisic: null, Inativo: true, MotivoAfastamento: "Renúncia", ultimo: true },
  ],
};

function renderPanel() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <SolicitantesCadastroPanel />
    </QueryClientProvider>,
  );
}

async function selecionar(nome: string) {
  const lista = await screen.findByTestId("solicitantes-lista");
  fireEvent.click(within(lista).getByText(nome));
}

describe("SolicitantesCadastroPanel", () => {
  beforeEach(() => {
    Object.values(api).forEach((fn) => fn.mockReset());
    Object.values(toast).forEach((fn) => fn.mockReset());
    api.fetchSolicitantesMeta.mockResolvedValue(meta);
    api.fetchSolicitantes.mockResolvedValue(deputados);
    vi.spyOn(window, "confirm").mockReturnValue(true);
  });

  it("lista deputados ativos e mostra os inativos sob demanda", async () => {
    renderPanel();
    const lista = await screen.findByTestId("solicitantes-lista");
    expect(within(lista).getByText("ANA")).toBeTruthy();
    expect(within(lista).queryByText("BETO")).toBeNull();
    fireEvent.click(screen.getByLabelText("Incluir inativos"));
    expect(within(lista).getByText("BETO")).toBeTruthy();
    expect(screen.getByTestId("solicitantes-origem")).toHaveTextContent("Access (AntigaCore)");
  });

  it("edita e envia só o que mudou", async () => {
    api.atualizarSolicitante.mockResolvedValue({ cod: "Dep-00001", alterados: ["Ramal"] });
    renderPanel();
    await selecionar("ANA");
    fireEvent.click(screen.getByTestId("solicitantes-editar"));
    fireEvent.change(screen.getByLabelText("Ramal"), { target: { value: "55999" } });
    fireEvent.click(screen.getByTestId("solicitantes-salvar"));
    await waitFor(() =>
      expect(api.atualizarSolicitante).toHaveBeenCalledWith("Deputado", "Dep-00001", {
        Ramal: "55999",
      }),
    );
    expect(toast.success).toHaveBeenCalledWith("Alterações salvas.");
  });

  it("valida o tamanho do campo antes de enviar", async () => {
    renderPanel();
    fireEvent.click(await screen.findByTestId("solicitantes-novo"));
    fireEvent.change(screen.getByLabelText("Nome do deputado"), { target: { value: "NOVO" } });
    fireEvent.click(screen.getByTestId("solicitantes-salvar"));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith("Informe nome civil."));
    expect(api.criarSolicitante).not.toHaveBeenCalled();
  });

  it("cria deputado assumindo o gabinete de outro", async () => {
    api.criarSolicitante.mockResolvedValue({ cod: "Dep-00003" });
    renderPanel();
    fireEvent.click(await screen.findByTestId("solicitantes-novo"));
    fireEvent.change(screen.getByLabelText("Nome do deputado"), { target: { value: "SUPLENTE" } });
    fireEvent.change(screen.getByLabelText("Nome civil"), { target: { value: "Suplente" } });
    fireEvent.change(screen.getByLabelText("Deputado substituído"), {
      target: { value: "Dep-00001" },
    });
    fireEvent.change(screen.getByLabelText("Motivo do afastamento do substituído"), {
      target: { value: "Falecimento" },
    });
    fireEvent.click(screen.getByTestId("solicitantes-salvar"));
    await waitFor(() =>
      expect(api.criarSolicitante).toHaveBeenCalledWith("Deputado", {
        valores: { NomeDep: "SUPLENTE", NomeCivil: "Suplente" },
        substituir_cod: "Dep-00001",
        motivo_substituido: "Falecimento",
      }),
    );
  });

  it("gera Código RS só para quem não tem e exclui só o último", async () => {
    api.gerarCodigoRs.mockResolvedValue({ cod: "Dep-00002", codigo_rs: "31404" });
    renderPanel();
    await selecionar("ANA");
    expect(screen.getByTestId("solicitantes-gerar-rs")).toBeDisabled();
    expect(screen.getByTestId("solicitantes-excluir")).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Incluir inativos"));
    await selecionar("BETO");
    expect(screen.getByTestId("solicitantes-excluir")).toBeEnabled();
    fireEvent.click(screen.getByTestId("solicitantes-gerar-rs"));
    await waitFor(() => expect(api.gerarCodigoRs).toHaveBeenCalledWith("Deputado", "Dep-00002"));
    expect(toast.success).toHaveBeenCalledWith("Código RS 31404 gerado.");
  });

  it("inativa com motivo e reativa", async () => {
    api.inativarSolicitante.mockResolvedValue({ cod: "Dep-00001", motivo: "Falecimento" });
    api.ativarSolicitante.mockResolvedValue({ cod: "Dep-00002", substituido: null });
    renderPanel();
    await selecionar("ANA");
    expect(screen.getByRole("switch", { name: "Situação de ANA" })).toBeChecked();
    fireEvent.click(screen.getByTestId("solicitantes-inativar"));
    expect(api.inativarSolicitante).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Motivo do afastamento"), {
      target: { value: "Falecimento" },
    });
    fireEvent.click(screen.getByTestId("solicitantes-confirmar"));
    await waitFor(() =>
      expect(api.inativarSolicitante).toHaveBeenCalledWith("Deputado", "Dep-00001", "Falecimento"),
    );

    fireEvent.click(screen.getByLabelText("Incluir inativos"));
    await selecionar("BETO");
    expect(screen.getByText(/afastado por: Renúncia/)).toBeTruthy();
    expect(screen.getByRole("switch", { name: "Situação de BETO" })).not.toBeChecked();
    fireEvent.click(screen.getByTestId("solicitantes-ativar"));
    expect(api.ativarSolicitante).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("solicitantes-confirmar"));
    await waitFor(() =>
      expect(api.ativarSolicitante).toHaveBeenCalledWith("Deputado", "Dep-00002", {
        substituir_cod: null,
        motivo_substituido: null,
      }),
    );
  });

  it("Mesa não oferece inclusão", async () => {
    api.fetchSolicitantes.mockResolvedValue({ ...deputados, categoria: "Mesa", itens: [] });
    renderPanel();
    await screen.findByTestId("solicitantes-lista").catch(() => null);
    fireEvent.click(screen.getByTestId("solicitantes-cat-Mesa"));
    await waitFor(() => expect(screen.getByText(/A Mesa não aceita inclusão/)).toBeTruthy());
    expect(screen.queryByTestId("solicitantes-novo")).toBeNull();
  });
});
