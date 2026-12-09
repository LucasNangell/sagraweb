import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { cn } from "@sagra/ui";
import { ArrowDown, ArrowUp, Flag, ImagePlus, Loader2, Plus, RotateCcw, Save, Star, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  atualizarPapelariaPartidoLogo,
  excluirPapelariaPartidoLogo,
  fetchPapelariaPartidos,
  savePapelariaPartidos,
  uploadPapelariaPartidoLogo,
  type PapelariaPartido,
  type PapelariaPartidosResposta,
} from "@/api/adminSystem";
import { apiUrl } from "@/api/client";
import { toast } from "@/components/ui/toastStore";

import { InlineMessage, StatusPill } from "./PapelariaWorkspaceUi";

export const PARTIDOS_QUERY_KEY = ["admin", "papelaria-partidos"] as const;
const CHAVE_RE = /^[A-Z0-9]{1,20}$/;

type Linha = {
  _id: string;
  _nova?: boolean;
  chave: string;
  sigla: string;
  nome: string;
  /** Texto do campo (separado por vírgula). */
  aliasesTexto: string;
  ativo: boolean;
  logos: PapelariaPartido["logos"];
};

let seq = 0;

/** «UNIÃO/DF» → «UNIAO» (igual ao backend). */
export function normalizarSigla(valor: string): string {
  return String(valor || "")
    .split("/")[0]!
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toUpperCase()
    .replace(/[^A-Z0-9]/g, "")
    .slice(0, 20);
}

export function aliasesDoTexto(texto: string): string[] {
  const out: string[] = [];
  for (const parte of texto.split(/[,;\n]/)) {
    const s = parte.trim().slice(0, 40);
    if (s && !out.includes(s)) out.push(s);
  }
  return out.slice(0, 12);
}

const paraLinhas = (lista: PapelariaPartido[]): Linha[] =>
  lista.map((p) => ({
    _id: `p${++seq}`,
    chave: p.chave,
    sigla: p.sigla,
    nome: p.nome,
    aliasesTexto: p.aliases.join(", "),
    ativo: p.ativo,
    logos: p.logos,
  }));

const semExtras = (l: Linha) => ({
  chave: l.chave,
  sigla: l.sigla.trim(),
  nome: l.nome.trim(),
  aliases: aliasesDoTexto(l.aliasesTexto),
  ativo: l.ativo,
});

/**
 * Configurações → Redes sociais → Logos de partidos. Cada partido pode ter
 * vários modelos de logo; na prévia da Papelaria o operador acrescenta a logo
 * do partido do solicitante pelo menu de contexto e escolhe o modelo.
 */
export function PapelariaPartidosSection() {
  const qc = useQueryClient();
  const query = useQuery({ queryKey: PARTIDOS_QUERY_KEY, queryFn: fetchPapelariaPartidos });
  const [linhas, setLinhas] = useState<Linha[]>([]);
  const [base, setBase] = useState("");
  const [erro, setErro] = useState<string | null>(null);
  const [filtro, setFiltro] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const [alvo, setAlvo] = useState<string | null>(null);

  useEffect(() => {
    if (!query.data) return;
    const novas = paraLinhas(query.data.partidos);
    setLinhas(novas);
    setBase(JSON.stringify(novas.map(semExtras)));
  }, [query.data]);

  const dirty = Boolean(base) && JSON.stringify(linhas.map(semExtras)) !== base;

  const aplicarResposta = (data: PapelariaPartidosResposta) => {
    qc.setQueryData(PARTIDOS_QUERY_KEY, data);
    void qc.invalidateQueries({ queryKey: ["papelaria", "partido"] });
    void qc.invalidateQueries({ queryKey: ["papelaria", "previa-pdf"] });
  };

  const saveMutation = useMutation({
    mutationFn: () => savePapelariaPartidos(linhas.map(semExtras)),
    onSuccess: (data) => {
      aplicarResposta(data);
      setErro(null);
      toast.success("Partidos salvos.");
    },
    onError: (e: Error) => setErro(e.message),
  });

  const logoMutation = useMutation({
    mutationFn: (p: { chave: string; file: File }) => uploadPapelariaPartidoLogo(p.chave, p.file),
    onSuccess: (data) => {
      aplicarResposta(data);
      toast.success("Logo adicionada.");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const editarLogoMutation = useMutation({
    mutationFn: (p: { chave: string; id: string; rotulo?: string; padrao?: boolean }) =>
      atualizarPapelariaPartidoLogo(p.chave, p.id, { rotulo: p.rotulo, padrao: p.padrao }),
    onSuccess: aplicarResposta,
    onError: (e: Error) => toast.error(e.message),
  });

  const excluirLogoMutation = useMutation({
    mutationFn: (p: { chave: string; id: string }) => excluirPapelariaPartidoLogo(p.chave, p.id),
    onSuccess: (data) => {
      aplicarResposta(data);
      toast.success("Logo removida.");
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const atualizar = (id: string, patch: Partial<Linha>) => {
    setErro(null);
    setLinhas((prev) => prev.map((l) => (l._id === id ? { ...l, ...patch } : l)));
  };
  const mover = (id: string, d: number) =>
    setLinhas((prev) => {
      const i = prev.findIndex((l) => l._id === id);
      const j = i + d;
      if (i < 0 || j < 0 || j >= prev.length) return prev;
      const next = [...prev];
      const a = next[i];
      const b = next[j];
      if (!a || !b) return prev;
      next[i] = b;
      next[j] = a;
      return next;
    });

  const validar = (): boolean => {
    const semSigla = linhas.find((l) => !l.sigla.trim());
    if (semSigla) {
      setErro("Preencha a sigla de todos os partidos.");
      return false;
    }
    const invalida = linhas.find((l) => !CHAVE_RE.test(l.chave));
    if (invalida) {
      setErro(`A sigla «${invalida.sigla}» precisa ter letras ou números.`);
      return false;
    }
    const chaves = linhas.map((l) => l.chave);
    const repetida = chaves.find((c, i) => chaves.indexOf(c) !== i);
    if (repetida) {
      setErro(`Dois partidos com a mesma sigla «${repetida}».`);
      return false;
    }
    return true;
  };

  const salvar = () => {
    if (validar()) saveMutation.mutate();
  };

  /** Partido ainda não salvo: grava a lista antes de enviar o arquivo. */
  const enviarLogo = async (chave: string, file: File) => {
    if (dirty || linhas.some((l) => l._nova)) {
      if (!validar()) return;
      try {
        await saveMutation.mutateAsync();
      } catch {
        return;
      }
    }
    logoMutation.mutate({ chave, file });
  };

  const termo = normalizarSigla(filtro);
  const visiveis = useMemo(
    () =>
      termo
        ? linhas.filter(
            (l) =>
              l.chave.includes(termo) ||
              normalizarSigla(l.nome).includes(termo) ||
              aliasesDoTexto(l.aliasesTexto).some((a) => normalizarSigla(a).includes(termo)),
          )
        : linhas,
    [linhas, termo],
  );
  const ocupado =
    logoMutation.isPending || editarLogoMutation.isPending || excluirLogoMutation.isPending || saveMutation.isPending;

  return (
    <section
      className="pw-vars-section config-section mt-4"
      aria-labelledby="pw-partidos-title"
      data-testid="pw-partidos-section"
    >
      <header className="pw-workspace__header">
        <div className="flex min-w-0 items-center gap-3">
          <span className="pw-modo__icon" aria-hidden>
            <Flag className="size-4" />
          </span>
          <div className="min-w-0">
            <h2 id="pw-partidos-title" className="text-sm font-bold text-slate-800">
              Logos de partidos
            </h2>
            <p className="text-xs text-slate-500">
              Na prévia da Papelaria, o botão direito num campo oferece «Adicionar logo do partido»: entra a logo do
              partido informado no campo Partido do solicitante. A estrela marca a logo padrão de cada partido.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <input
            className="pw-input pw-input--sm w-36"
            aria-label="Filtrar partidos"
            placeholder="Filtrar…"
            value={filtro}
            onChange={(e) => setFiltro(e.target.value)}
          />
          <button
            type="button"
            className="sagra-btn sagra-btn--add sagra-btn--sm"
            onClick={() => {
              setFiltro("");
              setLinhas((prev) => [
                ...prev,
                { _id: `p${++seq}`, _nova: true, chave: "", sigla: "", nome: "", aliasesTexto: "", ativo: true, logos: [] },
              ]);
            }}
          >
            <Plus className="size-3.5" aria-hidden /> Novo partido
          </button>
        </div>
      </header>

      <input
        ref={inputRef}
        type="file"
        accept=".svg,.pdf,.png,.jpg,.jpeg,image/svg+xml,application/pdf,image/png,image/jpeg"
        className="hidden"
        data-testid="pw-partido-logo-input"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file && alvo) void enviarLogo(alvo, file);
        }}
      />

      {query.isPending ? (
        <p className="flex items-center gap-2 p-4 text-xs text-slate-500">
          <Loader2 className="size-4 animate-spin" aria-hidden /> Carregando partidos…
        </p>
      ) : query.isError ? (
        <InlineMessage tone="error" className="m-4">
          {(query.error as Error).message || "Erro ao carregar os partidos."}
        </InlineMessage>
      ) : (
        <div className="pw-redes-lista" role="list">
          {visiveis.map((l) => {
            const idx = linhas.indexOf(l);
            return (
              <div
                key={l._id}
                role="listitem"
                className={cn("pw-rede-row", !l.ativo && "is-off", l._nova && "is-new")}
                data-testid={`pw-partido-${l.chave || "novo"}`}
              >
                <div className="pw-var-row__order">
                  <button type="button" className="pw-icon-btn" aria-label={`Subir ${l.sigla}`} disabled={idx === 0 || Boolean(termo)} onClick={() => mover(l._id, -1)}>
                    <ArrowUp className="size-3.5" aria-hidden />
                  </button>
                  <button type="button" className="pw-icon-btn" aria-label={`Descer ${l.sigla}`} disabled={idx === linhas.length - 1 || Boolean(termo)} onClick={() => mover(l._id, 1)}>
                    <ArrowDown className="size-3.5" aria-hidden />
                  </button>
                </div>
                <div className="pw-rede-logos pw-partido-logos" role="group" aria-label={`Logos de ${l.sigla || "novo partido"}`}>
                  {l.logos.map((logo) => (
                    <div key={logo.id} className={cn("pw-rede-logo-slot pw-partido-logo-slot has-logo", logo.padrao && "is-padrao")}>
                      <button
                        type="button"
                        className="pw-rede-logo"
                        title={`${logo.rotulo} — clique para renomear`}
                        aria-label={`Renomear logo ${logo.rotulo} de ${l.sigla}`}
                        disabled={ocupado}
                        onClick={() => {
                          const novo = window.prompt(`Nome da logo de ${l.sigla}:`, logo.rotulo);
                          if (novo && novo.trim() && novo.trim() !== logo.rotulo) {
                            editarLogoMutation.mutate({ chave: l.chave, id: logo.id, rotulo: novo.trim() });
                          }
                        }}
                      >
                        <img src={apiUrl(logo.url)} alt="" />
                      </button>
                      <button
                        type="button"
                        className={cn("pw-partido-logo-padrao", logo.padrao && "is-on")}
                        aria-label={logo.padrao ? `${logo.rotulo} é a logo padrão` : `Usar ${logo.rotulo} como padrão`}
                        aria-pressed={logo.padrao}
                        title={logo.padrao ? "Logo padrão" : "Usar como padrão"}
                        disabled={logo.padrao || ocupado}
                        onClick={() => editarLogoMutation.mutate({ chave: l.chave, id: logo.id, padrao: true })}
                      >
                        <Star className="size-2.5" aria-hidden />
                      </button>
                      <button
                        type="button"
                        className="pw-rede-logo-remover"
                        aria-label={`Remover logo ${logo.rotulo} de ${l.sigla}`}
                        title="Remover logo"
                        disabled={ocupado}
                        onClick={() => {
                          if (window.confirm(`Remover a logo «${logo.rotulo}» de ${l.sigla}?`)) {
                            excluirLogoMutation.mutate({ chave: l.chave, id: logo.id });
                          }
                        }}
                      >
                        <X className="size-2.5" aria-hidden />
                      </button>
                      <span className="pw-rede-logo-rotulo">{logo.rotulo}</span>
                    </div>
                  ))}
                  <div className="pw-rede-logo-slot pw-partido-logo-slot">
                    <button
                      type="button"
                      className="pw-rede-logo"
                      title={l.chave ? "Adicionar logo (SVG ou PDF vetorial; PNG/JPG também)" : "Preencha a sigla para enviar a logo"}
                      aria-label={`Adicionar logo de ${l.sigla || "novo partido"}`}
                      disabled={!l.chave || ocupado}
                      onClick={() => {
                        setAlvo(l.chave);
                        inputRef.current?.click();
                      }}
                    >
                      {logoMutation.isPending && alvo === l.chave ? (
                        <Loader2 className="size-4 animate-spin" aria-hidden />
                      ) : (
                        <ImagePlus className="size-3.5" aria-hidden />
                      )}
                    </button>
                    <span className="pw-rede-logo-rotulo">Adicionar</span>
                  </div>
                </div>
                <div className="pw-var-row__cell pw-partido-campos" data-label="Partido">
                  <div className="grid gap-1.5 sm:grid-cols-[7rem_minmax(0,1fr)]">
                    <input
                      className="pw-input pw-input--sm w-full"
                      aria-label={`Sigla do partido ${l._nova ? "novo" : l.chave}`}
                      value={l.sigla}
                      maxLength={30}
                      placeholder="Sigla"
                      onChange={(e) =>
                        atualizar(
                          l._id,
                          l._nova ? { sigla: e.target.value, chave: normalizarSigla(e.target.value) } : { sigla: e.target.value },
                        )
                      }
                    />
                    <input
                      className="pw-input pw-input--sm w-full min-w-0"
                      aria-label={`Nome do partido ${l.chave}`}
                      value={l.nome}
                      maxLength={120}
                      placeholder="Nome do partido"
                      onChange={(e) => atualizar(l._id, { nome: e.target.value })}
                    />
                  </div>
                  <input
                    className="pw-input pw-input--sm mt-1.5 w-full"
                    aria-label={`Outras siglas de ${l.chave}`}
                    value={l.aliasesTexto}
                    placeholder="Outras siglas aceitas no campo Partido (separadas por vírgula)"
                    onChange={(e) => atualizar(l._id, { aliasesTexto: e.target.value })}
                  />
                </div>
                <label className="pw-rede-ativo">
                  <input
                    type="checkbox"
                    className="pw-switch"
                    checked={l.ativo}
                    onChange={(e) => atualizar(l._id, { ativo: e.target.checked })}
                  />
                  <span className="text-[11px] text-slate-600">{l.ativo ? "Ativo" : "Inativo"}</span>
                </label>
                <button
                  type="button"
                  className="pw-icon-btn pw-icon-btn--danger"
                  aria-label={`Remover ${l.sigla || "partido"}`}
                  onClick={() => {
                    if (l._nova || window.confirm(`Remover o partido ${l.sigla} e suas logos ao salvar?`)) {
                      setLinhas((prev) => prev.filter((x) => x._id !== l._id));
                    }
                  }}
                >
                  <Trash2 className="size-3.5" aria-hidden />
                </button>
              </div>
            );
          })}
          {!visiveis.length ? (
            <p className="p-4 text-xs text-slate-500">Nenhum partido {termo ? "encontrado" : "cadastrado"}.</p>
          ) : null}
          {erro ? <InlineMessage tone="error" className="m-3">{erro}</InlineMessage> : null}
        </div>
      )}

      <div className="pw-savebar pw-savebar--sticky pw-vars-savebar">
        <span className={dirty ? "pw-savebar__dirty" : "pw-savebar__clean"}>
          {dirty ? "Alterações não salvas" : `${linhas.filter((l) => l.ativo).length} partidos ativos`}
        </span>
        <div className="flex flex-wrap items-center gap-2">
          {dirty ? (
            <button
              type="button"
              className="sagra-btn sagra-btn--outline sagra-btn--sm"
              onClick={() => query.data && setLinhas(paraLinhas(query.data.partidos))}
            >
              <RotateCcw className="size-3.5" aria-hidden /> Descartar
            </button>
          ) : (
            <StatusPill tone="muted">Logos são salvas na hora · SVG/PDF mantém a nitidez</StatusPill>
          )}
          <button
            type="button"
            className="sagra-btn sagra-btn--save sagra-btn--sm"
            disabled={!dirty || saveMutation.isPending}
            onClick={salvar}
          >
            {saveMutation.isPending ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Save className="size-3.5" aria-hidden />}
            Salvar partidos
          </button>
        </div>
      </div>
    </section>
  );
}
