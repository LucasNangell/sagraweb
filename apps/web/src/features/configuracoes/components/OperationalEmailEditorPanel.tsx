import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  Eye,
  Loader2,
  Plus,
  Save,
  Send,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import {
  activateEmailTemplateModel,
  createEmailTemplateModel,
  deleteEmailTemplateModel,
  fetchEmailTemplateModels,
  previewEmailTemplateModel,
  sendTestEmailTemplateModel,
  updateEmailTemplateModel,
} from "@/api/adminSystem";
import type {
  EmailTemplateModelGrupo,
  EmailTemplateModelRecord,
  EmailTemplateModelVariante,
} from "@/features/configuracoes/types";
import { toast } from "@/components/ui/toastStore";

const GRUPO_LABELS: Record<EmailTemplateModelGrupo, string> = {
  prova_os: "Prova OS",
  prova_sp: "Prova SP",
  problema_tecnico: "Problemas técnicos",
  timbrado_a4_digital: "Timbrado A4 Digital",
  resposta: "E-mails de resposta",
};

const VARIANTE_LABELS: Record<EmailTemplateModelVariante, string> = {
  portal: "Com portal / link",
  sem_portal: "Sem portal",
};

function variantHint(grupo: EmailTemplateModelGrupo, variante: EmailTemplateModelVariante) {
  if (grupo === "problema_tecnico" && variante === "sem_portal") {
    return "Use {TEXTO_AQUI} no ponto onde os problemas técnicos devem aparecer no corpo do e-mail.";
  }
  if (grupo === "resposta") {
    return "Aparece na lista do botão «Responder» da página E-mail. Assunto em branco usa «RE: assunto original». Variáveis: {{nr_os}}, {{ano}}, {{produto}}, {{titulo}}, {{solicitante}}, {{operador}}.";
  }
  if (grupo === "timbrado_a4_digital") {
    return "Envio com os 2 DOCX (Cor/PB) da pasta Sefoc — sem portal.";
  }
  if (grupo.startsWith("prova_") && variante === "sem_portal") {
    return "Quando este modelo estiver ativo e «habilitar envio de anexo» estiver ligado, o PDF selecionado da prova será anexado ao e-mail.";
  }
  if (variante === "portal" && grupo.startsWith("prova_")) {
    return "Envio com link do portal de aprovação ou da Prova WEB, conforme o modelo ativo.";
  }
  return "Relatório com link do portal do cliente quando aplicável.";
}

export type OperationalEditorPreview = {
  subject: string;
  html: string;
  editable: boolean;
  loading: boolean;
};

type OperationalEmailEditorPanelProps = {
  selectedModelId: number | null;
  creatingGrupo: EmailTemplateModelGrupo | null;
  creatingVariante: EmailTemplateModelVariante;
  onPreviewChange: (preview: OperationalEditorPreview) => void;
  onHtmlEditorReady?: (api: { setHtml: (html: string) => void }) => void;
  onCreated: (model: EmailTemplateModelRecord) => void;
  onDeleted: () => void;
};

export function OperationalEmailEditorPanel({
  selectedModelId,
  creatingGrupo,
  creatingVariante,
  onPreviewChange,
  onHtmlEditorReady,
  onCreated,
  onDeleted,
}: OperationalEmailEditorPanelProps) {
  const qc = useQueryClient();
  const modelsQuery = useQuery({
    queryKey: ["admin", "email-template-models"],
    queryFn: () => fetchEmailTemplateModels(),
  });

  const [nome, setNome] = useState("");
  const [assunto, setAssunto] = useState("");
  const [html, setHtml] = useState("");
  const [anexarPdf, setAnexarPdf] = useState(false);
  const [previewSubject, setPreviewSubject] = useState("");
  const [previewHtml, setPreviewHtml] = useState("");
  const [testRecipient, setTestRecipient] = useState("");

  const models = modelsQuery.data?.models ?? [];
  const selected = useMemo(
    () => models.find((m) => m.id === selectedModelId) ?? null,
    [models, selectedModelId],
  );

  const applyModel = (m: EmailTemplateModelRecord) => {
    setNome(m.nome);
    setAssunto(m.assunto);
    setHtml(m.html);
    setAnexarPdf(m.anexar_pdf);
    setPreviewSubject("");
    setPreviewHtml("");
  };

  useEffect(() => {
    if (creatingGrupo) return;
    if (!selectedModelId) return;
    const m = models.find((item) => item.id === selectedModelId);
    if (m) applyModel(m);
  }, [creatingGrupo, selectedModelId, models]);

  useEffect(() => {
    setPreviewSubject("");
    setPreviewHtml("");
  }, [html, assunto]);

  useEffect(() => {
    onPreviewChange({
      subject: previewSubject || assunto,
      html: previewHtml || html,
      editable: true,
      loading: false,
    });
  }, [previewSubject, previewHtml, assunto, html, onPreviewChange]);

  useEffect(() => {
    onHtmlEditorReady?.({ setHtml });
  }, [onHtmlEditorReady]);

  const reportError = (error: unknown) => {
    toast.error(error instanceof Error ? error.message : "Operação falhou.");
  };

  const saveMutation = useMutation({
    mutationFn: () => {
      if (!selectedModelId) throw new Error("Selecione um modelo.");
      return updateEmailTemplateModel(selectedModelId, {
        nome,
        assunto,
        html,
        anexar_pdf: anexarPdf,
      });
    },
    onSuccess: (data) => {
      applyModel(data.model);
      void qc.invalidateQueries({ queryKey: ["admin", "email-template-models"] });
      toast.success("Modelo salvo.");
    },
    onError: reportError,
  });

  const createMutation = useMutation({
    mutationFn: () => {
      if (!creatingGrupo) throw new Error("Selecione o grupo.");
      return createEmailTemplateModel({
        grupo: creatingGrupo,
        variante: creatingVariante,
        nome:
          nome.trim() ||
          (creatingGrupo === "resposta"
            ? "Novo modelo"
            : `Novo modelo (${VARIANTE_LABELS[creatingVariante]})`),
        assunto,
        html: html.trim() || "<html><body><p>Novo modelo</p></body></html>",
        anexar_pdf:
          (creatingGrupo.startsWith("prova_") ||
            creatingGrupo === "timbrado_a4_digital") &&
          creatingVariante === "sem_portal",
      });
    },
    onSuccess: (data) => {
      void qc.invalidateQueries({ queryKey: ["admin", "email-template-models"] });
      onCreated(data.model);
      toast.success("Modelo criado.");
    },
    onError: reportError,
  });

  const activateMutation = useMutation({
    mutationFn: (id: number) => activateEmailTemplateModel(id),
    onSuccess: (data) => {
      applyModel(data.model);
      void qc.invalidateQueries({ queryKey: ["admin", "email-template-models"] });
    },
    onError: reportError,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteEmailTemplateModel(id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin", "email-template-models"] });
      onDeleted();
      toast.error("Modelo excluído.");
    },
    onError: reportError,
  });

  const previewMutation = useMutation({
    mutationFn: () => {
      if (!selectedModelId) throw new Error("Selecione um modelo.");
      return previewEmailTemplateModel(selectedModelId);
    },
    onSuccess: (data) => {
      setPreviewSubject(data.subject);
      setPreviewHtml(data.html);
    },
    onError: reportError,
  });

  const sendTestMutation = useMutation({
    mutationFn: () => {
      if (!selectedModelId) throw new Error("Selecione um modelo.");
      const to = testRecipient.trim();
      if (!to.includes("@")) throw new Error("Informe um e-mail válido para o teste.");
      return sendTestEmailTemplateModel(selectedModelId, to);
    },
    onSuccess: (data) => {
      toast.success(`Teste enviado para ${data.to}\nAssunto: ${data.subject}`);
    },
    onError: reportError,
  });

  const isProva = selected?.grupo.startsWith("prova_") ?? false;

  if (creatingGrupo) {
    return (
      <div className="email-admin-col email-admin-editor-scroll space-y-3 rounded border border-slate-200 p-3">
        <p className="text-xs font-semibold text-slate-700">
          Novo modelo — {GRUPO_LABELS[creatingGrupo]}
          {creatingGrupo !== "resposta" ? ` / ${VARIANTE_LABELS[creatingVariante]}` : null}
        </p>
        <p className="text-[11px] text-slate-500">{variantHint(creatingGrupo, creatingVariante)}</p>
        <label className="block text-xs">
          Nome
          <input
            value={nome}
            onChange={(e) => setNome(e.target.value)}
            className="mt-1 h-9 w-full rounded-lg border border-slate-300 px-2 text-sm"
          />
        </label>
        <label className="block text-xs">
          Assunto
          <input
            value={assunto}
            onChange={(e) => setAssunto(e.target.value)}
            className="mt-1 h-9 w-full rounded-lg border border-slate-300 px-2 font-mono text-sm"
          />
        </label>
        <label className="block text-xs">
          Corpo HTML
          <textarea
            value={html}
            onChange={(e) => setHtml(e.target.value)}
            rows={8}
            spellCheck={false}
            className="mt-1 w-full resize-y rounded-lg border border-slate-300 px-2 py-1 font-mono text-xs"
          />
        </label>
        <button
          type="button"
          disabled={createMutation.isPending}
          onClick={() => void createMutation.mutate()}
          className="sagra-btn sagra-btn--secondary sagra-btn--md"
        >
          {createMutation.isPending ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Plus className="size-3.5" />
          )}
          Criar modelo
        </button>
      </div>
    );
  }

  if (!selected) {
    return (
      <div className="email-admin-col flex items-center justify-center rounded border border-dashed border-slate-200 bg-slate-50/50 p-6 text-xs text-slate-500">
        Selecione um modelo operacional na lista.
      </div>
    );
  }

  return (
    <div className="email-admin-col email-admin-editor-scroll space-y-3 rounded border border-slate-200 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-slate-800">{selected.nome}</h3>
          <p className="text-[11px] text-slate-500">
            {GRUPO_LABELS[selected.grupo]}
            {selected.grupo !== "resposta" ? ` · ${VARIANTE_LABELS[selected.variante]}` : null}
            {selected.ativo ? (
              <span className="ml-2 inline-flex items-center gap-0.5 text-emerald-700">
                <CheckCircle2 className="size-3" />
                Ativo
              </span>
            ) : null}
          </p>
        </div>
        <div className="flex flex-wrap gap-1">
          {!selected.ativo && selected.grupo !== "resposta" ? (
            <button
              type="button"
              onClick={() => activateMutation.mutate(selected.id)}
              disabled={activateMutation.isPending}
              className="h-8 rounded-lg border border-emerald-300 bg-emerald-50 px-2 text-xs font-semibold text-emerald-800"
            >
              Ativar
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => {
              if (!window.confirm("Excluir este modelo?")) return;
              deleteMutation.mutate(selected.id);
            }}
            disabled={deleteMutation.isPending || selected.ativo}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-red-200 px-2 text-xs text-red-700 disabled:opacity-40"
          >
            <Trash2 className="size-3" />
            Excluir
          </button>
        </div>
      </div>

      <p className="rounded-md bg-slate-50 px-2 py-1.5 text-[11px] text-slate-600">
        {variantHint(selected.grupo, selected.variante)}
      </p>

      <label className="block text-xs">
        Nome
        <input
          value={nome}
          onChange={(e) => setNome(e.target.value)}
          className="mt-1 h-9 w-full rounded-lg border border-slate-300 px-2 text-sm"
        />
      </label>
      <label className="block text-xs">
        Assunto
        <input
          value={assunto}
          onChange={(e) => setAssunto(e.target.value)}
          className="mt-1 h-9 w-full rounded-lg border border-slate-300 px-2 font-mono text-sm"
        />
      </label>
      {isProva ? (
        <label className="flex items-center gap-2 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={anexarPdf}
            onChange={(e) => setAnexarPdf(e.target.checked)}
            disabled={selected.variante === "portal"}
          />
          Habilitar envio de anexo PDF
        </label>
      ) : null}
      <label className="block text-xs">
        Corpo HTML
        <textarea
          value={html}
          onChange={(e) => setHtml(e.target.value)}
          rows={10}
          spellCheck={false}
          className="mt-1 w-full resize-y rounded-lg border border-slate-300 px-2 py-1 font-mono text-xs"
        />
      </label>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={saveMutation.isPending}
          onClick={() => void saveMutation.mutate()}
          className="sagra-btn sagra-btn--secondary sagra-btn--md"
        >
          {saveMutation.isPending ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Save className="size-3.5" />
          )}
          Salvar
        </button>
        <button
          type="button"
          onClick={() => void previewMutation.mutate()}
          className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-300 px-3 text-xs"
        >
          <Eye className="size-3.5" />
          Pré-visualizar (variáveis)
        </button>
      </div>

      <div className="rounded-lg border border-dashed border-slate-200 p-2">
        <p className="text-[10px] font-semibold text-slate-500">Envio de teste</p>
        <div className="mt-1 flex flex-wrap gap-2">
          <input
            type="email"
            value={testRecipient}
            onChange={(e) => setTestRecipient(e.target.value)}
            placeholder="destinatario@exemplo.gov.br"
            className="h-8 min-w-[200px] flex-1 rounded-lg border border-slate-300 px-2 text-xs"
          />
          <button
            type="button"
            disabled={sendTestMutation.isPending}
            onClick={() => {
              if (!window.confirm("Enviar e-mail de teste real?")) return;
              void sendTestMutation.mutate();
            }}
            className="inline-flex h-8 items-center gap-1 rounded-lg border border-slate-300 px-2 text-xs"
          >
            <Send className="size-3" />
            Testar
          </button>
        </div>
      </div>
    </div>
  );
}
