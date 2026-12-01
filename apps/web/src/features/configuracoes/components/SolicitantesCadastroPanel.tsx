import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import {
  Hash,
  Loader2,
  Pencil,
  Plus,
  Save,
  Search,
  Trash2,
  UserCheck,
  UserMinus,
  X,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  ativarSolicitante,
  atualizarSolicitante,
  criarSolicitante,
  excluirSolicitante,
  fetchSolicitantes,
  fetchSolicitantesMeta,
  gerarCodigoRs,
  inativarSolicitante,
  type SolicitanteCategoria,
  type SolicitanteCategoriaMeta,
  type SolicitanteItem,
} from "@/api/solicitantes";
import { toast } from "@/components/ui/toastStore";

import {
  CAMPO_SIGLA,
  FILTRO_VAZIO,
  MOTIVO_MAX,
  ROTULO_CATEGORIA,
  estaInativo,
  filtrarSolicitantes,
  rotuloCampo,
  tamanhoCampo,
  textoCampo,
  validarFormulario,
  valoresAlterados,
  valoresDoItem,
  type FiltroSolicitantes,
} from "../solicitantesCadastro";
import { ConfigErrorState, ConfigLoadingState, ConfigSubsection } from "./ConfigSectionLayout";

const LISTA_MAX = 300;

type Modo = "ver" | "editar" | "novo" | "inativar" | "ativar";

const inputCls =
  "h-8 w-full rounded-md border border-slate-300 bg-white px-2 text-xs outline-none ring-secondary-blue/30 focus:ring-2 disabled:bg-slate-50 disabled:text-slate-600";

function listaQueryKey(categoria: SolicitanteCategoria) {
  return ["admin", "solicitantes", categoria] as const;
}

function mensagemErro(error: unknown): string {
  return error instanceof Error ? error.message : "Operação falhou.";
}

/**
 * Cadastro de solicitantes do Access (formUsuariosRS): Deputados, Órgãos e Mesa,
 * gravados no MDB AntigaCore (com espelho no MySQL).
 */
export function SolicitantesCadastroPanel() {
  const qc = useQueryClient();
  const [categoria, setCategoria] = useState<SolicitanteCategoria>("Deputado");
  const [filtro, setFiltro] = useState<FiltroSolicitantes>(FILTRO_VAZIO);
  const [codSel, setCodSel] = useState<string | null>(null);
  const [modo, setModo] = useState<Modo>("ver");
  const [form, setForm] = useState<Record<string, string>>({});
  const [motivo, setMotivo] = useState("");
  const [substituir, setSubstituir] = useState("");

  const metaQuery = useQuery({
    queryKey: ["admin", "solicitantes", "meta"],
    queryFn: fetchSolicitantesMeta,
    staleTime: 5 * 60_000,
  });
  const listaQuery = useQuery({
    queryKey: listaQueryKey(categoria),
    queryFn: () => fetchSolicitantes(categoria),
  });

  const meta = useMemo<SolicitanteCategoriaMeta | undefined>(
    () => metaQuery.data?.categorias.find((c) => c.chave === categoria),
    [metaQuery.data, categoria],
  );
  const itens = useMemo(() => listaQuery.data?.itens ?? [], [listaQuery.data]);
  const filtrados = useMemo(
    () => filtrarSolicitantes(itens, categoria, filtro),
    [itens, categoria, filtro],
  );
  const selecionado = useMemo(
    () => (codSel ? (itens.find((i) => i.cod === codSel) ?? null) : null),
    [itens, codSel],
  );
  const deputadosAtivos = useMemo(
    () =>
      categoria === "Deputado"
        ? itens.filter((i) => i.cod && !estaInativo(i) && i.cod !== codSel)
        : [],
    [itens, categoria, codSel],
  );
  const somenteLeitura = Boolean(listaQuery.data?.somente_leitura);
  const motivos = metaQuery.data?.motivos ?? [];

  useEffect(() => {
    setCodSel(null);
    setModo("ver");
    setFiltro(FILTRO_VAZIO);
  }, [categoria]);

  const resetAcao = () => {
    setMotivo("");
    setSubstituir("");
  };

  const selecionar = (item: SolicitanteItem) => {
    if (modo !== "ver" && modo !== "inativar" && modo !== "ativar") return;
    setCodSel(item.cod);
    setModo("ver");
    resetAcao();
  };

  const recarregar = async (cod?: string | null) => {
    await qc.invalidateQueries({ queryKey: listaQueryKey(categoria) });
    void qc.invalidateQueries({ queryKey: ["aux"] });
    if (cod !== undefined) setCodSel(cod);
    setModo("ver");
    resetAcao();
  };

  const salvarMutation = useMutation({
    mutationFn: async () => {
      if (!meta) throw new Error("Categoria não carregada.");
      const criando = modo === "novo";
      const erro = validarFormulario(meta, form, criando);
      if (erro) throw new Error(erro);
      if (criando) {
        const valores = valoresAlterados(meta, null, form);
        return criarSolicitante(categoria, {
          valores,
          substituir_cod: substituir || null,
          motivo_substituido: substituir ? motivo : null,
        });
      }
      if (!selecionado?.cod) throw new Error("Selecione um usuário.");
      const valores = valoresAlterados(meta, selecionado, form);
      if (Object.keys(valores).length === 0) return { cod: selecionado.cod };
      return atualizarSolicitante(categoria, selecionado.cod, valores);
    },
    onSuccess: async (res) => {
      toast.success(modo === "novo" ? `Usuário ${res.cod} cadastrado.` : "Alterações salvas.");
      await recarregar(res.cod);
    },
    onError: (e) => toast.error(mensagemErro(e)),
  });

  const acaoMutation = useMutation({
    mutationFn: async (acao: "rs" | "excluir" | "inativar" | "ativar") => {
      const cod = selecionado?.cod;
      if (!cod) throw new Error("Selecione um usuário.");
      if (acao === "rs") {
        const r = await gerarCodigoRs(categoria, cod);
        return { cod, msg: `Código RS ${r.codigo_rs} gerado.` };
      }
      if (acao === "excluir") {
        await excluirSolicitante(categoria, cod);
        return { cod: null, msg: `Usuário ${cod} excluído.` };
      }
      if (acao === "inativar") {
        if (!motivo.trim()) throw new Error("Informe o motivo do afastamento.");
        await inativarSolicitante(categoria, cod, motivo);
        return { cod, msg: "Deputado marcado como inativo." };
      }
      if (substituir && !motivo.trim()) {
        throw new Error("Informe o motivo do afastamento do deputado substituído.");
      }
      await ativarSolicitante(categoria, cod, {
        substituir_cod: substituir || null,
        motivo_substituido: substituir ? motivo : null,
      });
      return { cod, msg: substituir ? "Deputado ativado no lugar do substituído." : "Deputado ativado." };
    },
    onSuccess: async (res) => {
      toast.success(res.msg);
      await recarregar(res.cod);
    },
    onError: (e) => toast.error(mensagemErro(e)),
  });

  const pendente = salvarMutation.isPending || acaoMutation.isPending;

  const iniciarEdicao = () => {
    if (!meta || !selecionado) return;
    setForm(valoresDoItem(meta, selecionado));
    setModo("editar");
  };

  const iniciarNovo = () => {
    if (!meta) return;
    setForm(valoresDoItem(meta, null));
    setCodSel(null);
    resetAcao();
    setModo("novo");
  };

  const cancelar = () => {
    setModo("ver");
    resetAcao();
  };

  const confirmarExcluir = () => {
    if (!selecionado?.cod) return;
    const ok = window.confirm(
      `Excluir ${selecionado.nome ?? selecionado.cod} (${selecionado.cod})?\n\nEsta ação não pode ser desfeita.`,
    );
    if (ok) acaoMutation.mutate("excluir");
  };

  const confirmarGerarRs = () => {
    if (!selecionado?.cod) return;
    if (window.confirm("Deseja realmente gerar um Código de RS para o usuário atual?")) {
      acaoMutation.mutate("rs");
    }
  };

  const editando = modo === "editar" || modo === "novo";
  const sigla = CAMPO_SIGLA[categoria];
  const origem = listaQuery.data?.origem;

  return (
    <ConfigSubsection className="space-y-3" tone="highlight">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-sm font-bold text-slate-800">Cadastro de solicitantes</h3>
          <p className="mt-1 text-xs leading-relaxed text-slate-600">
            Deputados, órgãos e Mesa usados como solicitantes das OSs e nas RS (mesmo cadastro do
            Access). Os tamanhos dos campos seguem o banco do Access.
          </p>
        </div>
        {origem ? (
          <span
            className={cn(
              "rounded-full px-2 py-1 text-[10px] font-semibold uppercase tracking-wide ring-1",
              origem === "mysql-espelho"
                ? "bg-amber-50 text-amber-700 ring-amber-200"
                : "bg-white text-slate-500 ring-slate-200",
            )}
            data-testid="solicitantes-origem"
          >
            {origem === "mdb"
              ? "Access (AntigaCore)"
              : origem === "mysql"
                ? "MySQL"
                : "Access indisponível — somente leitura"}
          </span>
        ) : null}
      </div>

      <div className="flex flex-wrap gap-1" role="tablist" aria-label="Categoria do solicitante">
        {(["Deputado", "Orgao", "Mesa"] as const).map((c) => (
          <button
            key={c}
            type="button"
            role="tab"
            aria-selected={categoria === c}
            disabled={editando || pendente}
            onClick={() => setCategoria(c)}
            className={cn(
              "rounded-md px-3 py-1.5 text-xs font-semibold transition-colors disabled:opacity-60",
              categoria === c
                ? "bg-secondary-blue text-white shadow-sm"
                : "bg-white text-slate-600 ring-1 ring-slate-200 hover:text-secondary-blue",
            )}
            data-testid={`solicitantes-cat-${c}`}
          >
            {ROTULO_CATEGORIA[c]}
          </button>
        ))}
      </div>

      {metaQuery.isError || listaQuery.isError ? (
        <ConfigErrorState>{mensagemErro(metaQuery.error ?? listaQuery.error)}</ConfigErrorState>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <div className="min-w-0 space-y-2">
          <div className="grid grid-cols-[minmax(0,1fr)_5.5rem_6.5rem] gap-1.5">
            <label className="relative min-w-0">
              <Search
                className="pointer-events-none absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-slate-400"
                aria-hidden
              />
              <input
                type="search"
                value={filtro.nome}
                onChange={(e) => setFiltro((f) => ({ ...f, nome: e.target.value }))}
                placeholder="Nome do usuário"
                aria-label="Filtrar por nome"
                className={cn(inputCls, "pl-7")}
              />
            </label>
            <input
              type="search"
              value={filtro.rs}
              onChange={(e) => setFiltro((f) => ({ ...f, rs: e.target.value }))}
              placeholder="Cód. RS"
              aria-label="Filtrar por código RS"
              className={inputCls}
            />
            <input
              type="search"
              value={filtro.sigla}
              onChange={(e) => setFiltro((f) => ({ ...f, sigla: e.target.value }))}
              placeholder={sigla.rotulo}
              aria-label={`Filtrar por ${sigla.rotulo}`}
              className={inputCls}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
            <span>
              {filtrados.length} de {itens.length}
              {filtrados.length > LISTA_MAX ? ` — mostrando ${LISTA_MAX}, refine o filtro` : ""}
            </span>
            {categoria === "Deputado" ? (
              <label className="inline-flex cursor-pointer items-center gap-1.5">
                <input
                  type="checkbox"
                  checked={filtro.incluirInativos}
                  onChange={(e) => setFiltro((f) => ({ ...f, incluirInativos: e.target.checked }))}
                  className="accent-primary-green"
                />
                Incluir inativos
              </label>
            ) : null}
          </div>

          <div className="max-h-[26rem] overflow-y-auto rounded-lg border border-slate-200 bg-white">
            {listaQuery.isPending ? (
              <div className="p-3">
                <ConfigLoadingState>
                  <Loader2 className="size-4 animate-spin" />
                  Carregando…
                </ConfigLoadingState>
              </div>
            ) : filtrados.length === 0 ? (
              <p className="px-3 py-6 text-center text-xs text-slate-500">Nenhum usuário encontrado.</p>
            ) : (
              <ul className="divide-y divide-slate-100" data-testid="solicitantes-lista">
                {filtrados.slice(0, LISTA_MAX).map((item, idx) => {
                  const ativo = item.cod !== null && item.cod === codSel;
                  return (
                    <li key={item.cod ?? `sem-cod-${idx}`}>
                      <button
                        type="button"
                        onClick={() => selecionar(item)}
                        disabled={!item.cod}
                        aria-current={ativo ? "true" : undefined}
                        className={cn(
                          "flex w-full items-center gap-2 px-2.5 py-1.5 text-left text-xs disabled:cursor-not-allowed disabled:opacity-60",
                          ativo ? "bg-secondary-blue/10 font-semibold text-secondary-blue" : "hover:bg-slate-50",
                        )}
                      >
                        <span className="min-w-0 flex-1 truncate">{item.nome ?? "(sem nome)"}</span>
                        {textoCampo(item, sigla.campo) ? (
                          <span className="max-w-[7rem] shrink-0 truncate text-[10px] text-slate-500">
                            {textoCampo(item, sigla.campo)}
                          </span>
                        ) : null}
                        <span className="w-12 shrink-0 text-right font-mono text-[10px] text-slate-500">
                          {textoCampo(item, "CodigoRequisic")}
                        </span>
                        {estaInativo(item) ? (
                          <span className="shrink-0 rounded bg-amber-50 px-1 text-[9px] font-bold uppercase text-amber-700">
                            inativo
                          </span>
                        ) : null}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
          {meta?.pode_criar ? (
            <button
              type="button"
              onClick={iniciarNovo}
              disabled={somenteLeitura || editando || pendente}
              className="sagra-btn sagra-btn--add sagra-btn--sm"
              data-testid="solicitantes-novo"
            >
              <Plus className="size-3.5" />
              Novo {ROTULO_CATEGORIA[categoria].toLowerCase()}
            </button>
          ) : (
            <p className="text-[11px] text-slate-500">
              A Mesa não aceita inclusão nem exclusão (igual ao Access); edite os dados existentes.
            </p>
          )}
        </div>

        <div className="min-w-0 rounded-lg border border-slate-200 bg-white p-3">
          {!meta ? null : modo === "novo" || selecionado ? (
            <DetalheSolicitante
              meta={meta}
              item={modo === "novo" ? null : selecionado}
              modo={modo}
              form={form}
              setForm={setForm}
              motivos={motivos}
              motivo={motivo}
              setMotivo={setMotivo}
              substituir={substituir}
              setSubstituir={setSubstituir}
              deputadosAtivos={deputadosAtivos}
              somenteLeitura={somenteLeitura}
              pendente={pendente}
              onEditar={iniciarEdicao}
              onSalvar={() => salvarMutation.mutate()}
              onCancelar={cancelar}
              onGerarRs={confirmarGerarRs}
              onExcluir={confirmarExcluir}
              onModo={(m) => {
                resetAcao();
                setModo(m);
              }}
              onConfirmarAcao={() => acaoMutation.mutate(modo === "inativar" ? "inativar" : "ativar")}
            />
          ) : (
            <p className="py-10 text-center text-xs text-slate-500">
              Selecione um usuário na lista para ver ou editar os dados.
            </p>
          )}
        </div>
      </div>
    </ConfigSubsection>
  );
}

interface DetalheProps {
  meta: SolicitanteCategoriaMeta;
  item: SolicitanteItem | null;
  modo: Modo;
  form: Record<string, string>;
  setForm: (fn: (f: Record<string, string>) => Record<string, string>) => void;
  motivos: string[];
  motivo: string;
  setMotivo: (v: string) => void;
  substituir: string;
  setSubstituir: (v: string) => void;
  deputadosAtivos: SolicitanteItem[];
  somenteLeitura: boolean;
  pendente: boolean;
  onEditar: () => void;
  onSalvar: () => void;
  onCancelar: () => void;
  onGerarRs: () => void;
  onExcluir: () => void;
  onModo: (m: Modo) => void;
  onConfirmarAcao: () => void;
}

function DetalheSolicitante({
  meta,
  item,
  modo,
  form,
  setForm,
  motivos,
  motivo,
  setMotivo,
  substituir,
  setSubstituir,
  deputadosAtivos,
  somenteLeitura,
  pendente,
  onEditar,
  onSalvar,
  onCancelar,
  onGerarRs,
  onExcluir,
  onModo,
  onConfirmarAcao,
}: DetalheProps) {
  const editando = modo === "editar" || modo === "novo";
  const ehDeputado = meta.chave === "Deputado";
  const inativo = item ? estaInativo(item) : false;
  const rs = textoCampo(item, "CodigoRequisic");
  const bloqueado = somenteLeitura || pendente;

  return (
    <div className="space-y-3" data-testid="solicitantes-detalhe">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p
          className={cn(
            "text-xs font-bold",
            editando ? "text-red-700" : "text-slate-700",
          )}
        >
          {modo === "novo" ? "Adicionar usuário" : editando ? "Editando dados" : "Dados do usuário"}
        </p>
        {item?.cod ? (
          <span className="font-mono text-[11px] text-slate-500">{item.cod}</span>
        ) : null}
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {meta.editaveis.map((campo) => {
          const largo = campo === meta.campo_nome || campo === "NomeCivil" || campo === "TitularOrgao" || campo === "TitularMesa";
          const max = tamanhoCampo(meta, campo);
          const obrigatorio =
            campo === meta.campo_nome || (modo === "novo" && meta.obrigatorios_criacao.includes(campo));
          const valor = editando ? (form[campo] ?? "") : textoCampo(item, campo);
          return (
            <label key={campo} className={cn("min-w-0 text-[11px]", largo ? "col-span-2 sm:col-span-4" : "")}>
              <span className="font-semibold text-slate-600">
                {rotuloCampo(meta, campo)}
                {obrigatorio && editando ? <span className="text-red-600"> *</span> : null}
              </span>
              <input
                type="text"
                value={valor}
                readOnly={!editando}
                disabled={editando && pendente}
                maxLength={max}
                inputMode={campo === "CodigoRequisic" || campo === "Ramal" ? "numeric" : undefined}
                onChange={(e) => setForm((f) => ({ ...f, [campo]: e.target.value }))}
                className={cn(inputCls, "mt-0.5", !editando && "bg-slate-50")}
                aria-label={rotuloCampo(meta, campo)}
              />
            </label>
          );
        })}
      </div>

      {ehDeputado && item && !editando ? (
        <p className="text-[11px] text-slate-600">
          Situação:{" "}
          <strong className={inativo ? "text-amber-700" : "text-emerald-700"}>
            {inativo ? "Inativo" : "Ativo"}
          </strong>
          {inativo && textoCampo(item, "MotivoAfastamento")
            ? ` — afastado por: ${textoCampo(item, "MotivoAfastamento")}`
            : ""}
        </p>
      ) : null}

      {modo === "novo" && ehDeputado ? (
        <SubstituicaoCampos
          titulo="O novo deputado entra inativo. Para assumir um gabinete, escolha o deputado que sai:"
          deputadosAtivos={deputadosAtivos}
          substituir={substituir}
          setSubstituir={setSubstituir}
          motivos={motivos}
          motivo={motivo}
          setMotivo={setMotivo}
        />
      ) : null}

      {modo === "inativar" ? (
        <div className="space-y-2 rounded-md border border-amber-200 bg-amber-50/60 p-2">
          <MotivoInput motivos={motivos} motivo={motivo} setMotivo={setMotivo} rotulo="Motivo do afastamento" />
        </div>
      ) : null}

      {modo === "ativar" ? (
        <div className="space-y-2 rounded-md border border-emerald-200 bg-emerald-50/60 p-2">
          <SubstituicaoCampos
            titulo="Opcional: o deputado assume o gabinete, andar, ramal e anexo de um deputado ativo, que passa a inativo."
            deputadosAtivos={deputadosAtivos}
            substituir={substituir}
            setSubstituir={setSubstituir}
            motivos={motivos}
            motivo={motivo}
            setMotivo={setMotivo}
          />
        </div>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 pt-2">
        <div className="flex flex-wrap gap-1.5">
          {!editando && modo === "ver" && item ? (
            <>
              <button
                type="button"
                onClick={onGerarRs}
                disabled={bloqueado || Boolean(rs)}
                title={rs ? "O usuário já tem Código RS" : "Gera o próximo Código de RS"}
                className="sagra-btn sagra-btn--outline sagra-btn--sm"
                data-testid="solicitantes-gerar-rs"
              >
                <Hash className="size-3.5" />
                Gerar Cód. RS
              </button>
              {ehDeputado ? (
                inativo ? (
                  <button
                    type="button"
                    onClick={() => onModo("ativar")}
                    disabled={bloqueado}
                    className="sagra-btn sagra-btn--outline sagra-btn--sm"
                    data-testid="solicitantes-ativar"
                  >
                    <UserCheck className="size-3.5" />
                    Tornar ativo
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => onModo("inativar")}
                    disabled={bloqueado}
                    className="sagra-btn sagra-btn--outline sagra-btn--sm"
                    data-testid="solicitantes-inativar"
                  >
                    <UserMinus className="size-3.5" />
                    Tornar inativo
                  </button>
                )
              ) : null}
              {meta.pode_excluir ? (
                <button
                  type="button"
                  onClick={onExcluir}
                  disabled={bloqueado || !item.ultimo}
                  title={
                    item.ultimo
                      ? "Excluir (só se não houver OS em nome do usuário)"
                      : "Só o último usuário cadastrado pode ser excluído"
                  }
                  className="sagra-btn sagra-btn--delete sagra-btn--sm"
                  data-testid="solicitantes-excluir"
                >
                  <Trash2 className="size-3.5" />
                  Excluir
                </button>
              ) : null}
            </>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {modo === "ver" && item ? (
            <button
              type="button"
              onClick={onEditar}
              disabled={bloqueado}
              className="sagra-btn sagra-btn--edit sagra-btn--sm"
              data-testid="solicitantes-editar"
            >
              <Pencil className="size-3.5" />
              Editar
            </button>
          ) : null}
          {editando ? (
            <button
              type="button"
              onClick={onSalvar}
              disabled={bloqueado}
              className="sagra-btn sagra-btn--save sagra-btn--sm"
              data-testid="solicitantes-salvar"
            >
              {pendente ? <Loader2 className="size-3.5 animate-spin" /> : <Save className="size-3.5" />}
              Salvar
            </button>
          ) : null}
          {modo === "inativar" || modo === "ativar" ? (
            <button
              type="button"
              onClick={onConfirmarAcao}
              disabled={bloqueado}
              className="sagra-btn sagra-btn--save sagra-btn--sm"
              data-testid="solicitantes-confirmar"
            >
              {pendente ? <Loader2 className="size-3.5 animate-spin" /> : null}
              {modo === "inativar" ? "Confirmar afastamento" : "Confirmar ativação"}
            </button>
          ) : null}
          {modo !== "ver" ? (
            <button
              type="button"
              onClick={onCancelar}
              disabled={pendente}
              className="sagra-btn sagra-btn--cancel sagra-btn--sm"
            >
              <X className="size-3.5" />
              Cancelar
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function MotivoInput({
  motivos,
  motivo,
  setMotivo,
  rotulo,
}: {
  motivos: string[];
  motivo: string;
  setMotivo: (v: string) => void;
  rotulo: string;
}) {
  return (
    <label className="block text-[11px]">
      <span className="font-semibold text-slate-600">{rotulo}</span>
      <input
        type="text"
        list="solicitantes-motivos"
        value={motivo}
        maxLength={MOTIVO_MAX}
        onChange={(e) => setMotivo(e.target.value)}
        className={cn(inputCls, "mt-0.5")}
        aria-label={rotulo}
        placeholder="Escolha ou digite (até 20 caracteres)"
      />
      <datalist id="solicitantes-motivos">
        {motivos.map((m) => (
          <option key={m} value={m.slice(0, MOTIVO_MAX)} />
        ))}
      </datalist>
    </label>
  );
}

function SubstituicaoCampos({
  titulo,
  deputadosAtivos,
  substituir,
  setSubstituir,
  motivos,
  motivo,
  setMotivo,
}: {
  titulo: string;
  deputadosAtivos: SolicitanteItem[];
  substituir: string;
  setSubstituir: (v: string) => void;
  motivos: string[];
  motivo: string;
  setMotivo: (v: string) => void;
}) {
  return (
    <div className="space-y-2">
      <p className="text-[11px] text-slate-600">{titulo}</p>
      <label className="block text-[11px]">
        <span className="font-semibold text-slate-600">Deputado substituído</span>
        <select
          value={substituir}
          onChange={(e) => setSubstituir(e.target.value)}
          className={cn(inputCls, "mt-0.5")}
          aria-label="Deputado substituído"
        >
          <option value="">— nenhum —</option>
          {deputadosAtivos.map((d) => (
            <option key={d.cod ?? ""} value={d.cod ?? ""}>
              {d.nome}
              {textoCampo(d, "NroGab") ? ` (Gab. ${textoCampo(d, "NroGab")})` : ""}
            </option>
          ))}
        </select>
      </label>
      {substituir ? (
        <MotivoInput
          motivos={motivos}
          motivo={motivo}
          setMotivo={setMotivo}
          rotulo="Motivo do afastamento do substituído"
        />
      ) : null}
    </div>
  );
}
