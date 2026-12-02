import { useEffect, useRef, useState } from "react";
import { fetchOsDetails, searchOs } from "@/api/os";
import { fetchTerminalOsConsulta } from "@/api/painelTerminal";
import { fetchUserNameByPonto } from "@/features/auth/api";
import type { DashboardTerminalConsulta } from "@/features/dashboard-setor/types";
import type { OsSearchResponse, OsSearchRow } from "@/features/os/types";
import { apiFetch } from "@/lib/api";
import { formatDateBr } from "@/lib/format";
import { formatOsIdentifier } from "../formatOsIdentifier";
import "../painel-consulta-terminal.css";

type Campo = "titulo" | "solicitante" | "numero";
const campos: Array<[Campo, string]> = [["numero", "Número da OS / ano"], ["titulo", "Título"], ["solicitante", "Solicitante"]];
function detailText(value: unknown): string {
  if (value == null || String(value).trim() === "") return "—";
  return String(value).trim();
}

function DetailField({ label, value, field }: { label: string; value: unknown; field: string }) {
  return <div className={`consulta-detail-field consulta-detail--${field}`}><span className="consulta-detail-label">{label}:</span>{" "}<span className="consulta-detail-value">{detailText(value)}</span></div>;
}

export function ConsultaOsDetails({ row, data }: { row: OsSearchRow; data: Record<string, unknown> }) {
  const prazo = detailText(data["EntregPrazoLink"] ?? row.prioridade);
  const priority = /prometido/i.test(prazo) ? "prometido" : /solicitado/i.test(prazo) ? "solicitado" : undefined;
  const ponto = detailText(row.andamento_ponto);
  const usuario = detailText(row.andamento_usuario);
  const responsavel = ponto !== "—" && usuario !== "—" ? `${ponto} (${usuario})` : ponto !== "—" ? ponto : usuario;
  const entrega = data["EntregData"] ?? row.data_entrega;
  return <div className="consulta-details-list">
    <DetailField label="NROS/ANO" field="numero" value={formatOsIdentifier(row.nr_os, row.ano)} />
    <div className="consulta-detail-columns">
      <div className="consulta-detail-section">
        <DetailField label="Produto" field="produto" value={data["TipoPublicacaoLink"] ?? row.produto} />
        <DetailField label="Título" field="titulo" value={data["Titulo"] ?? row.titulo} />
        <DetailField label="Solicitante" field="solicitante" value={data["NomeUsuario"] ?? row.solicitante} />
      </div>
      <div className="consulta-detail-section">
        <DetailField label="Tiragem" field="tiragem" value={data["Tiragem"] ?? row.tiragem} />
        <DetailField label="Acabamento" field="acabamento" value={data["DescAcabamento"]} />
      </div>
    </div>
    <div className="consulta-detail-section consulta-detail-row consulta-detail-deadline" data-priority={priority}>
      <DetailField label="Prazo" field="prazo" value={prazo} />
      <DetailField label="Data Entrega" field="entrega" value={formatDateBr(typeof entrega === "string" ? entrega : null)} />
      <DetailField label="Forma de entrega" field="forma" value={data["EntregaFormaLink"]} />
    </div>
    <div className="consulta-detail-section consulta-detail-row consulta-detail-status">
      <DetailField label="Situação" field="situacao" value={row.situacao} />
      <DetailField label="Setor" field="setor" value={row.setor} />
      <DetailField label="Data" field="data" value={formatDateBr(row.last_update)} />
      <DetailField label="Ponto (Usuário)" field="ponto" value={responsavel} />
    </div>
  </div>;
}

function consultar(campo: Campo, term: string, page: number, signal?: AbortSignal) {
  const match = campo === "numero" ? /^(\d{1,9})(?:\/(\d{0,4}))?$/.exec(term) : null;
  return searchOs({ anos: match?.[2]?.length === 4 ? [Number(match[2])] : [], produtos: [], solicitantes: [], categorias: [], maquinas: [], situacao: [], setor: [], prioridade: [], includeFinished: true, includeOs: true, includeSp: true, page, limit: 50, includeTotal: false,
    ...(campo === "titulo" ? { titulo: term } : campo === "solicitante" ? { solicitante: term } : { nrOs: Number(match?.[1]) }),
  }, { signal });
}

async function consultarNomeAndamento(row: OsSearchRow, ponto: string): Promise<string | null> {
  try {
    const local = await fetchUserNameByPonto(Number(ponto));
    if (local.nome) return local.nome;
  } catch {
    // O lookup local pode estar indisponível também para painéis externos.
  }
  const params = new URLSearchParams({ nr_os: String(row.nr_os), anos: String(row.ano), painel: "true", include_finished: "true", limit: "1" });
  const result = await apiFetch<OsSearchResponse>(`/os/search?${params}`);
  const current = result.data.find((item) => String(item.andamento_ponto ?? "").trim() === ponto);
  return current?.andamento_usuario?.trim() || null;
}

export function PainelConsultaTerminal({ config, blocked, authenticated }: { config?: DashboardTerminalConsulta; blocked: boolean; authenticated: boolean }) {
  const [open, setOpen] = useState(false);
  const [campo, setCampo] = useState<Campo>("numero");
  const [values, setValues] = useState<Record<Campo, string>>({ titulo: "", solicitante: "", numero: "" });
  const [rows, setRows] = useState<OsSearchRow[]>([]);
  const [selected, setSelected] = useState(0);
  const [detail, setDetail] = useState<{ row: OsSearchRow; data: Record<string, unknown> | null } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [hasNext, setHasNext] = useState(false);
  const [page, setPage] = useState(1);
  const [loadingMore, setLoadingMore] = useState(false);
  const inputRefs = useRef<Partial<Record<Campo, HTMLInputElement | null>>>({});
  const generation = useRef(0);
  const searchGeneration = useRef(0);
  const returningFromDetail = useRef(false);
  const lastSearch = useRef("");
  const focusBefore = useRef<HTMLElement | null>(null);
  const [activity, setActivity] = useState(0);
  const close = () => { generation.current++; searchGeneration.current++; returningFromDetail.current = false; lastSearch.current = ""; setOpen(false); setDetail(null); setCampo("numero"); setValues({ titulo: "", solicitante: "", numero: "" }); setRows([]); setError(""); focusBefore.current?.focus(); };
  const selectCampo = (next: Campo) => {
    if (next === campo) return;
    setValues((previous) => ({ titulo: "", solicitante: "", numero: "", [next]: previous[next] }));
    setCampo(next);
  };

  useEffect(() => { if (config?.enabled !== true && open) close(); }, [config?.enabled, open]);
  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(close, 60_000);
    return () => window.clearTimeout(timer);
  }, [open, activity]);
  useEffect(() => { if (open && !detail) inputRefs.current[campo]?.focus(); }, [open, detail, campo]);
  useEffect(() => {
    if (!open) return;
    const mark = () => setActivity((n) => n + 1);
    document.addEventListener("pointerdown", mark);
    document.addEventListener("wheel", mark, { passive: true });
    return () => { document.removeEventListener("pointerdown", mark); document.removeEventListener("wheel", mark); };
  }, [open]);
  useEffect(() => {
    if (!open || detail) return;
    const term = values[campo].trim();
    const searchKey = `${campo}:${term}`;
    if (returningFromDetail.current && lastSearch.current === searchKey) {
      returningFromDetail.current = false;
      setLoadingMore(false);
      return;
    }
    returningFromDetail.current = false;
    lastSearch.current = searchKey;
    searchGeneration.current++; setPage(1); setLoadingMore(false);
    setSelected(0); setError(""); setRows([]); setHasNext(false);
    if (!term) { setLoading(false); return; }
    if (campo !== "numero" && term.length < 3) { setLoading(false); setError("Digite pelo menos 3 caracteres."); return; }
    const match = campo === "numero" ? /^(\d{1,9})(?:\/(\d{0,4}))?$/.exec(term) : null;
    if (campo === "numero" && !match) { setLoading(false); setError("Informe o número ou número/ano da OS."); return; }
    const controller = new AbortController();
    setLoading(true);
    const timer = window.setTimeout(() => {
      void consultar(campo, term, 1, controller.signal).then((result) => { setRows(result.data); setHasNext(result.meta.has_next === true); }).catch(() => { if (!controller.signal.aborted) setError("Não foi possível consultar as OSs."); }).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 300);
    return () => { searchGeneration.current++; window.clearTimeout(timer); controller.abort(); };
  }, [open, detail, campo, values]);

  const loadMore = () => {
    if (!hasNext || loadingMore) return;
    const current = searchGeneration.current;
    const nextPage = page + 1;
    setLoadingMore(true); setError("");
    void consultar(campo, values[campo].trim(), nextPage).then((result) => {
      if (current !== searchGeneration.current) return;
      const previousLength = rows.length;
      setRows((previous) => [...previous, ...result.data]);
      setPage(nextPage); setHasNext(result.meta.has_next === true);
      if (result.data.length) setSelected(previousLength);
    }).catch(() => { if (current === searchGeneration.current) setError("Não foi possível carregar mais OSs."); }).finally(() => { if (current === searchGeneration.current) setLoadingMore(false); });
  };
  const openDetail = (row: OsSearchRow) => {
    const current = ++generation.current;
    searchGeneration.current++;
    setDetail({ row, data: null }); setError("");
    const request = authenticated ? fetchOsDetails(row.ano, row.nr_os) : fetchTerminalOsConsulta(row.ano, row.nr_os);
    void request.then((data) => { if (generation.current === current) setDetail((previous) => previous ? { ...previous, data: data as Record<string, unknown> } : previous); }).catch(() => { if (generation.current === current) setError("Não foi possível carregar os detalhes desta OS."); });
    const ponto = String(row.andamento_ponto ?? "").trim();
    if (!row.andamento_usuario && /^\d+$/.test(ponto)) {
      void consultarNomeAndamento(row, ponto).then((nome) => {
        if (generation.current === current && nome) setDetail((previous) => previous ? { ...previous, row: { ...previous.row, andamento_usuario: nome } } : previous);
      }).catch(() => {});
    }
  };
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!open) {
        const target = event.target instanceof Element ? event.target : null;
        if (config?.enabled && !blocked && event.key === " " && !event.repeat && !event.ctrlKey && !event.altKey && !event.metaKey && !target?.closest("input, textarea, select, button, [contenteditable=true], [role=dialog]")) {
          event.preventDefault(); focusBefore.current = document.activeElement as HTMLElement; setOpen(true); setActivity((n) => n + 1);
        }
        return;
      }
      setActivity((n) => n + 1);
      const selectedField = campos.find(([name]) => config?.[name] === event.key)?.[0];
      if (selectedField && !event.ctrlKey && !event.altKey && !event.metaKey) {
        event.preventDefault(); event.stopPropagation(); generation.current++; returningFromDetail.current = detail !== null; setDetail(null); setError(""); selectCampo(selectedField); requestAnimationFrame(() => inputRefs.current[selectedField]?.focus()); return;
      }
      if (event.key === "Escape") {
        event.preventDefault(); event.stopPropagation();
        if (detail) { generation.current++; returningFromDetail.current = true; setDetail(null); setError(""); } else close();
        return;
      }
      if (!detail && (event.key === "ArrowLeft" || event.key === "ArrowRight") && !event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey) {
        event.preventDefault();
        const index = campos.findIndex(([name]) => name === campo);
        const next = campos[Math.max(0, Math.min(campos.length - 1, index + (event.key === "ArrowRight" ? 1 : -1)))];
        if (next) inputRefs.current[next[0]]?.focus();
        return;
      }
      if (!detail && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
        event.preventDefault();
        if (event.key === "ArrowDown" && selected === rows.length - 1 && hasNext) loadMore();
        else setSelected((n) => Math.max(0, Math.min(rows.length - 1, n + (event.key === "ArrowDown" ? 1 : -1))));
        return;
      }
      if (!detail && event.key === "Enter" && rows[selected]) { event.preventDefault(); openDetail(rows[selected]); }
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  });
  useEffect(() => { document.getElementById(`terminal-consulta-row-${selected}`)?.scrollIntoView?.({ block: "nearest" }); }, [selected]);
  if (!open || !config) return null;
  return <div className="consulta-overlay" onClick={(e) => { if (e.target === e.currentTarget) close(); }}>
    <section className={`consulta-dialog${detail ? " consulta-dialog--details" : ""}`} role="dialog" aria-modal="true" aria-labelledby="consulta-title">
      <header><div><h2 id="consulta-title">{detail ? `OS ${formatOsIdentifier(detail.row.nr_os, detail.row.ano)}` : "Terminal de consulta"}</h2><p>{detail ? "Detalhes da ordem de serviço" : "Escolha um filtro e digite para consultar"}</p></div><button type="button" onClick={close} aria-label="Fechar terminal">×</button></header>
      {detail ? <div className="consulta-details">{error ? <p role="alert">{error}</p> : !detail.data ? <p>Carregando detalhes…</p> : <ConsultaOsDetails row={detail.row} data={detail.data} />}</div> : <>
        <div className="consulta-filters">{campos.map(([name, label]) => <label key={name}><span><kbd>{config[name]}</kbd> {label}</span><input ref={(node) => { inputRefs.current[name] = node; }} value={values[name]} onFocus={() => selectCampo(name)} onChange={(e) => setValues((prev) => ({ ...prev, [name]: e.target.value }))} placeholder={name === "numero" ? "Ex.: 1234/2026" : `Digite ${label.toLowerCase()}`} autoComplete="off" /></label>)}</div>
        <div className="consulta-results" aria-live="polite">{loading ? <p>Consultando…</p> : error && rows.length === 0 ? <p role="alert">{error}</p> : !values[campo].trim() ? <p>Digite no filtro selecionado para iniciar a consulta.</p> : rows.length === 0 ? <p>Nenhuma OS encontrada.</p> : <><ul>{rows.map((row, index) => <li key={`${row.nr_os}-${row.ano}`} id={`terminal-consulta-row-${index}`}><button type="button" className={index === selected ? "selected" : ""} onMouseMove={() => setSelected(index)} onClick={() => openDetail(row)}><strong>{formatOsIdentifier(row.nr_os, row.ano)}</strong><span>{row.titulo || "Sem título"}</span><small>{row.solicitante || "Solicitante não informado"} · {row.situacao || "Sem situação"}</small></button></li>)}</ul>{error && <p role="alert">{error}</p>}{hasNext && <button type="button" onClick={loadMore} disabled={loadingMore}>{loadingMore ? "Carregando…" : "Carregar mais OSs ↓"}</button>}</>}</div>
      </>}
      <footer>{detail ? "Esc: voltar à consulta" : "← →: escolher filtro · ↑ ↓: navegar · Enter: abrir · Esc: fechar"} · Fecha após 1 minuto sem interação</footer>
    </section>
  </div>;
}
