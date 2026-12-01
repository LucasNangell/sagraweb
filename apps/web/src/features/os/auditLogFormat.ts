import { formatDateBr } from "@/lib/format";

import type { OsAuditLogRow } from "./types";

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  CREATE: "Criação",
  UPDATE: "Alteração",
  ANDAMENTO_ADD: "Andamento adicionado",
  ANDAMENTO_UPDATE: "Andamento alterado",
  ANDAMENTO_DELETE: "Andamento excluído",
  VINCULO_ADD: "Vínculo criado",
  VINCULO_DELETE: "Vínculo removido",
  DUPLICATE: "Duplicação",
  LINK_GENERATED: "Link gerado",
};

/** URL http(s) no texto — para linkificar detalhes do histórico. */
const URL_IN_TEXT_RE = /(https?:\/\/[^\s<>"']+)/gi;

export function formatAuditEventDate(value?: string | null): string {
  if (!value) {
    return "-";
  }
  const normalized = value.includes("T") ? value : value.replace(" ", "T");
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) {
    return formatDateBr(value);
  }
  return date.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatAuditChange(row: OsAuditLogRow): string {
  if (row.campo && (row.valor_anterior || row.valor_novo)) {
    const from = row.valor_anterior?.trim() || "(vazio)";
    const to = row.valor_novo?.trim() || "(vazio)";
    return `${row.campo}: ${from} → ${to}`;
  }
  return row.descricao?.trim() || "-";
}

/** Prefere valor_novo quando for URL (links gerados); senão usa o texto de detalhes. */
export function resolveAuditDetailText(row: OsAuditLogRow): string {
  const novo = row.valor_novo?.trim() ?? "";
  if (
    row.acao === "LINK_GENERATED" &&
    (novo.startsWith("http://") || novo.startsWith("https://"))
  ) {
    const prefix = row.descricao?.split(": http")[0]?.trim();
    if (prefix && !prefix.startsWith("http")) {
      return `${prefix}: ${novo}`;
    }
    return novo;
  }
  return formatAuditChange(row);
}

export type AuditTextPart =
  | { type: "text"; value: string }
  | { type: "url"; value: string };

/** Divide o texto em partes de texto e URL para renderização. */
export function splitAuditTextWithUrls(text: string): AuditTextPart[] {
  const parts: AuditTextPart[] = [];
  let last = 0;
  const re = new RegExp(URL_IN_TEXT_RE.source, "gi");
  let match: RegExpExecArray | null;
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) {
      parts.push({ type: "text", value: text.slice(last, match.index) });
    }
    parts.push({ type: "url", value: match[1] });
    last = match.index + match[1].length;
  }
  if (last < text.length) {
    parts.push({ type: "text", value: text.slice(last) });
  }
  return parts.length > 0 ? parts : [{ type: "text", value: text }];
}

export function formatAuditActionLabel(acao: string): string {
  return AUDIT_ACTION_LABELS[acao] ?? acao;
}

export function formatAuditClientIp(ip?: string | null): string {
  const value = ip?.trim();
  return value || "-";
}

const AUDIT_ORIGEM_LABELS: Record<string, string> = {
  ACCESS: "Access",
  API: "Web",
  API_REPLICATE_JUNTADA: "Web (replicação na juntada)",
  ANALISE: "Web (Análise)",
  EMAIL: "E-mail",
  EMAIL_AUTO: "E-mail automático",
  PORTAL_CLIENTE: "Portal do cliente",
  PROVA_WEB: "Prova web",
  BACKFILL: "Importado do Access",
};

/** Rotinas do Access que enviam eventos para sync_eventos. */
const AUDIT_ROTINA_LABELS: Record<string, string> = {
  AdicionarEditarAndamento: "Adicionar/editar andamento",
  RemoverAndamento: "Remover andamento",
  CriarTramitacao: "Criar tramitação",
  CriarTramitInicial: "Tramitação inicial",
  cxTramitacaoObs_Exit: "Observação da tramitação",
  formPrincipalDetalhesSub: "Detalhes do serviço",
  ReimprimirOS: "Reimpressão da OS",
  StatusDeProducao: "Status de produção",
};

export function isAccessAuditOrigem(origem?: string | null): boolean {
  return (origem ?? "").trim().toUpperCase() === "ACCESS";
}

export function formatAuditOrigem(origem?: string | null): string {
  const value = (origem ?? "").trim().toUpperCase();
  if (!value) {
    return "Web";
  }
  return AUDIT_ORIGEM_LABELS[value] ?? "Web";
}

export function formatAuditRotina(rotina?: string | null): string {
  const value = rotina?.trim() ?? "";
  if (!value) {
    return "";
  }
  return AUDIT_ROTINA_LABELS[value] ?? value;
}

type AuditOriginSource = Pick<
  OsAuditLogRow,
  "origem" | "client_ip" | "maquina" | "usuario_rede" | "rotina"
>;

/** Linha curta para a lista: "Access · DC-402437 · P_923935". */
export function formatAuditOriginSummary(source: AuditOriginSource): string {
  const partes = [formatAuditOrigem(source.origem)];
  if (isAccessAuditOrigem(source.origem)) {
    for (const parte of [source.maquina, source.usuario_rede]) {
      const value = parte?.trim();
      if (value) {
        partes.push(value);
      }
    }
  }
  return partes.join(" · ");
}

export interface AuditOriginDetail {
  label: string;
  value: string;
}

/** Quem/onde fez a alteração (só os campos preenchidos). */
export function auditOriginDetails(source: AuditOriginSource): AuditOriginDetail[] {
  const details: AuditOriginDetail[] = [
    { label: "Origem", value: formatAuditOrigem(source.origem) },
  ];
  const push = (label: string, value?: string | null) => {
    const trimmed = value?.trim();
    if (trimmed) {
      details.push({ label, value: trimmed });
    }
  };
  push("Usuário Windows", source.usuario_rede);
  push("Máquina", source.maquina);
  push("IP", source.client_ip);
  push("Rotina do Access", formatAuditRotina(source.rotina));
  return details;
}

export function formatAuditEventDateParts(value?: string | null): {
  date: string;
  time: string;
} {
  if (!value) {
    return { date: "-", time: "-" };
  }
  const normalized = value.includes("T") ? value : value.replace(" ", "T");
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) {
    return { date: formatDateBr(value), time: "-" };
  }
  return {
    date: parsed.toLocaleDateString("pt-BR", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    }),
    time: parsed.toLocaleTimeString("pt-BR", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    }),
  };
}

export function auditEventSecondKey(value?: string | null): string {
  if (!value) {
    return "";
  }
  const normalized = value.includes("T") ? value : value.replace(" ", "T");
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return String(Math.floor(parsed.getTime() / 1000));
}

export interface AuditLogLaunch {
  id: string;
  evento_em: string | null;
  acao: string;
  ponto: string | null;
  usuario_nome: string | null;
  origem: string | null;
  client_ip: string | null;
  maquina: string | null;
  usuario_rede: string | null;
  rotina: string | null;
  rows: OsAuditLogRow[];
}

function auditLaunchKey(row: {
  acao: string;
  ponto?: string | null;
  origem?: string | null;
  evento_em?: string | null;
}): string {
  const origem = isAccessAuditOrigem(row.origem) ? "ACCESS" : "WEB";
  return `${row.acao}|${row.ponto ?? ""}|${origem}|${auditEventSecondKey(row.evento_em)}`;
}

export function groupAuditLogLaunches(rows: OsAuditLogRow[]): AuditLogLaunch[] {
  const sorted = [...rows].sort((a, b) => {
    const timeA = Number(auditEventSecondKey(a.evento_em) || 0);
    const timeB = Number(auditEventSecondKey(b.evento_em) || 0);
    if (timeA !== timeB) {
      return timeA - timeB;
    }
    return a.id - b.id;
  });
  const groups: AuditLogLaunch[] = [];
  for (const row of sorted) {
    const last = groups.at(-1);
    if (last && auditLaunchKey(last) === auditLaunchKey(row)) {
      last.rows.push(row);
      continue;
    }
    groups.push({
      id: String(row.id),
      evento_em: row.evento_em ?? null,
      acao: row.acao,
      ponto: row.ponto ?? null,
      usuario_nome: row.usuario_nome ?? null,
      origem: row.origem ?? null,
      client_ip: row.client_ip ?? null,
      maquina: row.maquina ?? null,
      usuario_rede: row.usuario_rede ?? null,
      rotina: row.rotina ?? null,
      rows: [row],
    });
  }
  return groups.reverse();
}

export function auditEmptyValue(value?: string | null): string {
  const trimmed = value?.trim() ?? "";
  return trimmed || "(vazio)";
}

export interface AuditLaunchDescriptionRow {
  campo: string;
  valorAntigo: string;
  valorAtual: string;
}

export function auditLaunchDescriptionRows(
  launch: AuditLogLaunch,
): AuditLaunchDescriptionRow[] {
  const fieldRows = launch.rows.filter((row) => row.campo?.trim());
  if (fieldRows.length > 0) {
    return fieldRows.map((row) => ({
      campo: row.campo!.trim(),
      valorAntigo: auditEmptyValue(row.valor_anterior),
      valorAtual: auditEmptyValue(row.valor_novo),
    }));
  }
  return launch.rows.map((row) => ({
    campo: formatAuditActionLabel(row.acao),
    valorAntigo: auditEmptyValue(row.valor_anterior),
    valorAtual: auditEmptyValue(row.valor_novo || row.descricao),
  }));
}

export function isOsMovementAuditRow(row: OsAuditLogRow): boolean {
  if (row.entidade === "andamento") {
    return true;
  }
  return row.acao.startsWith("ANDAMENTO_");
}

export function filterOsMovementRows(rows: OsAuditLogRow[]): OsAuditLogRow[] {
  return rows.filter(isOsMovementAuditRow);
}
