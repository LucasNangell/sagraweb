import { cn } from "@sagra/ui";
import {
  Braces,
  Briefcase,
  Calculator,
  ClipboardList,
  Coins,
  Database,
  FlaskConical,
  IdCard,
  LayoutGrid,
  Mail,
  Package,
  Printer,
  RefreshCw,
  Settings,
  Share2,
  Wallet,
} from "lucide-react";
import { useState, type ReactNode } from "react";

import { hasPermission } from "@/features/auth/permissions";
import { useAuthStore } from "@/features/auth/authStore";

import { BoxModelsSection } from "./BoxModelsSection";
import { CotasGrafSettingsSection } from "./CotasGrafSettingsSection";
import { CredenciaisDepolModelosSection } from "./CredenciaisDepolModelosSection";
import { CustosSettingsSection } from "./CustosSettingsSection";
import { DesenvolvimentoSettingsSection } from "./DesenvolvimentoSettingsSection";
import { EmailTemplatesSection } from "./EmailTemplatesSection";
import { GerenciaSettingsSection } from "./GerenciaSettingsSection";
import { OrcamentoSettingsSection } from "./OrcamentoSettingsSection";
import { PapelariaProdutosAdminSection } from "./PapelariaProdutosAdminSection";
import { PapelariaPartidosSection } from "./PapelariaPartidosSection";
import { PapelariaFontesSection } from "./PapelariaFontesSection";
import { PapelariaRedesSection } from "./PapelariaRedesSection";
import { PapelariaVariaveisSection } from "./PapelariaVariaveisSection";
import { PapelariaWorkerQueueSection } from "./PapelariaWorkerQueueSection";
import { AnaliseWorkers } from "./AnaliseWorkers";
import { PreAnaliseChecksSection } from "./PreAnaliseChecksSection";
import { SetorPainelDefaultsPanel } from "./SetorPainelDefaultsSection";
import { SincronizacaoSettingsSection } from "./SincronizacaoSettingsSection";
import { SistemaSettingsSection } from "./SistemaSettingsSection";
import "./configuracoesPage.css";

type ConfigTab =
  | "analise"
  | "email"
  | "gerencia"
  | "cotas_graf"
  | "papelaria"
  | "variaveis"
  | "redes_sociais"
  | "credenciais_depol"
  | "caixas"
  | "sistema"
  | "custos"
  | "orcamento"
  | "paineis_setor"
  | "sincronizacao"
  | "desenvolvimento";

const TAB_META: Record<
  ConfigTab,
  {
    label: string;
    description: string;
    icon: ReactNode;
    /** Oculta o bloco de introdução (a própria aba já é autoexplicativa). */
    hideIntro?: boolean;
  }
> = {
  analise: {
    label: "Scripts de pré-análise",
    description:
      "Habilite ou desabilite verificações automáticas executadas na análise de PDF.",
    icon: <ClipboardList className="size-3.5" aria-hidden />,
  },
  email: {
    label: "E-mail",
    description:
      "Ativação de cadastro, recuperação de senha, provas OS/SP, problemas técnicos, contas Exchange e tipo de envio.",
    icon: <Mail className="size-3.5" aria-hidden />,
  },
  gerencia: {
    label: "Gerência",
    description: "Opções do fluxo de abertura de OS e solicitação de arquivos ao cliente.",
    icon: <Briefcase className="size-3.5" aria-hidden />,
  },
  cotas_graf: {
    label: "CotasGraf",
    description: "Semestre aberto, limites, recálculo de cache e importação da Gráfica Rápida.",
    icon: <Coins className="size-3.5" aria-hidden />,
  },
  papelaria: {
    label: "Papelaria",
    description:
      "Produtos, frentes e versos, mockup 3D, textos e prévia (Prova PDF), imposição e fila do worker.",
    icon: <Printer className="size-3.5" aria-hidden />,
    hideIntro: true,
  },
  variaveis: {
    label: "Variáveis",
    description:
      "Variáveis dos textos do PDF dos modelos: rótulo do campo na página Papelaria e o que o sistema preenche automaticamente.",
    icon: <Braces className="size-3.5" aria-hidden />,
    hideIntro: true,
  },
  redes_sociais: {
    label: "Redes sociais",
    description: "Catálogo de redes sociais (nome, logo e exemplo) e logos de partidos usados nas provas da Papelaria.",
    icon: <Share2 className="size-3.5" aria-hidden />,
    hideIntro: true,
  },
  credenciais_depol: {
    label: "Credenciais DEPOL",
    description:
      "Modelos JPG da pasta DEPOL, ativação no pedido e layout do SVG (posição/tamanho em mm) compartilhado com o worker.",
    icon: <IdCard className="size-3.5" aria-hidden />,
  },
  caixas: {
    label: "Caixas (Prova WEB)",
    description:
      "Pré-cadastro de facas: painéis, vincos, ângulo e sequência. Usados no mockup 3D da Prova WEB com overlay da arte.",
    icon: <Package className="size-3.5" aria-hidden />,
  },
  sistema: {
    label: "Sistema",
    description:
      "Cadastros de setores, clientes, produtos, papel, máquinas e demais listas usadas no fluxo operacional.",
    icon: <Database className="size-3.5" aria-hidden />,
  },
  custos: {
    label: "Custos",
    description:
      "Mão de obra (custo mensal → custo/hora) e matéria-prima: preços dos insumos e vínculos de papel e acabamento usados no orçamento.",
    icon: <Wallet className="size-3.5" aria-hidden />,
  },
  orcamento: {
    label: "Orçamento",
    description:
      "Alíquotas, cliques, formatos e textos do ofício usados no cálculo Digital/Offset. Preços de material e vínculos ficam na aba Custos.",
    icon: <Calculator className="size-3.5" aria-hidden />,
  },
  paineis_setor: {
    label: "Painéis por setor",
    description:
      "Layout padrão do painel de setor: usuários sem configuração salva recebem este layout na primeira abertura, conforme o setor do cadastro.",
    icon: <LayoutGrid className="size-3.5" aria-hidden />,
  },
  sincronizacao: {
    label: "Sincronização",
    description:
      "Política MDB↔MySQL por tabela, status dos serviços Windows e fila segura de exclusões de OS.",
    icon: <RefreshCw className="size-3.5" aria-hidden />,
  },
  desenvolvimento: {
    label: "Desenvolvimento",
    description:
      "Habilite ou oculte ferramentas, páginas e botões ainda em desenvolvimento para os usuários.",
    icon: <FlaskConical className="size-3.5" aria-hidden />,
  },
};

function isConfigTab(value: string | undefined): value is ConfigTab {
  return Boolean(value) && Object.prototype.hasOwnProperty.call(TAB_META, value as string);
}

export function ConfiguracoesPage({ initialTab }: { initialTab?: string } = {}) {
  const permissions = useAuthStore((state) => state.permissions);
  const [selectedTab, setActiveTab] = useState<ConfigTab>(() =>
    isConfigTab(initialTab) ? initialTab : "analise",
  );
  const [openedTabs, setOpenedTabs] = useState<ConfigTab[]>([]);
  const allowedTabs = (Object.keys(TAB_META) as ConfigTab[]).filter(
    (tab) => hasPermission(permissions, "sb_admin_configuracoes") &&
      hasPermission(permissions, `cfg_${tab}`),
  );
  const activeTab = allowedTabs.includes(selectedTab) ? selectedTab : allowedTabs[0];
  const mountedTabs = allowedTabs.filter((tab) => tab === activeTab || openedTabs.includes(tab));
  const activeMeta = activeTab ? TAB_META[activeTab] : null;
  const panels: Record<ConfigTab, ReactNode> = {
    analise: <><PreAnaliseChecksSection /><AnaliseWorkers /></>,
    email: <EmailTemplatesSection />,
    gerencia: <GerenciaSettingsSection />,
    cotas_graf: <CotasGrafSettingsSection />,
    papelaria: <><PapelariaProdutosAdminSection /><PapelariaFontesSection /><PapelariaWorkerQueueSection /></>,
    variaveis: <PapelariaVariaveisSection />,
    redes_sociais: (
      <>
        <PapelariaRedesSection />
        <PapelariaPartidosSection />
      </>
    ),
    credenciais_depol: <CredenciaisDepolModelosSection />,
    caixas: <BoxModelsSection />,
    sistema: <SistemaSettingsSection />,
    custos: <CustosSettingsSection />,
    orcamento: <OrcamentoSettingsSection />,
    paineis_setor: <SetorPainelDefaultsPanel />,
    sincronizacao: <SincronizacaoSettingsSection />,
    desenvolvimento: <DesenvolvimentoSettingsSection />,
  };

  return (
    <div className="configuracoes-page-shell flex h-full min-h-0 flex-1 flex-col overflow-hidden">
      <div className="configuracoes-page-scroll mx-auto flex min-h-0 w-full max-w-none flex-1 flex-col gap-4 overflow-y-auto overscroll-contain px-4 py-4 xl:px-6">
        <header className="configuracoes-page-header shrink-0">
          <h1 className="flex items-center gap-2 text-lg font-bold text-slate-800">
            <Settings className="size-5 text-secondary-blue" />
            Configurações do sistema
          </h1>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600">
            Painel administrativo do SAGRA. Alterações aqui afetam o comportamento global —
            revise cada seção antes de salvar.
          </p>
          <div
            className="configuracoes-tab-list mt-4"
            role="tablist"
            aria-label="Seções de configuração"
          >
            {allowedTabs.map((tab) => {
              const meta = TAB_META[tab];
              const active = activeTab === tab;
              return (
                <TabButton
                  key={tab}
                  id={`config-tab-${tab}`}
                  active={active}
                  panelId={`config-panel-${tab}`}
                  onClick={() => {
                    setOpenedTabs((previous) => Array.from(new Set([
                      ...previous, ...(activeTab ? [activeTab] : []), tab,
                    ])));
                    setActiveTab(tab);
                  }}
                >
                  {meta.icon}
                  {meta.label}
                </TabButton>
              );
            })}
          </div>
        </header>

        {!activeMeta || activeMeta.hideIntro ? null : (
          <div className="configuracoes-tab-intro shrink-0" role="note">
            <p className="flex items-center gap-2 text-xs font-semibold text-slate-800">
              {activeMeta.icon}
              {activeMeta.label}
            </p>
            <p className="mt-0.5 text-xs leading-relaxed text-slate-600">{activeMeta.description}</p>
          </div>
        )}

        {mountedTabs.map((tab) => (
          <div
            key={tab}
            role="tabpanel"
            id={`config-panel-${tab}`}
            aria-labelledby={`config-tab-${tab}`}
            hidden={tab !== activeTab}
            className="configuracoes-tab-panel pb-4"
          >
            {panels[tab]}
          </div>
        ))}
        {!activeTab && (
          <p role="status" className="text-sm text-slate-600">
            Nenhuma aba de configurações está liberada. Solicite a liberação ao administrador do sistema.
          </p>
        )}
      </div>
    </div>
  );
}

function TabButton({
  id,
  active,
  panelId,
  onClick,
  children,
}: {
  id: string;
  active: boolean;
  panelId: string;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      id={id}
      role="tab"
      aria-selected={active}
      aria-controls={panelId}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md px-3 py-2 text-xs font-semibold transition-colors",
        active
          ? "bg-white text-secondary-blue shadow-sm ring-1 ring-slate-200/80"
          : "text-slate-600 hover:bg-white/60 hover:text-secondary-blue",
      )}
      onClick={onClick}
    >
      {children}
    </button>
  );
}
