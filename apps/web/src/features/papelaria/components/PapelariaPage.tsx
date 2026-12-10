import { useEffect, useState } from "react";
import { cn } from "@sagra/ui";

import { toast } from "@/components/ui/toastStore";
import { OsFolderBrowserModal } from "@/features/os/components/OsFolderBrowserModal";
import { OsPrintFichaModal } from "@/features/os/components/OsPrintFichaModal";
import { OsPrintModeModal } from "@/features/os/components/OsPrintModeModal";
import { useOsSelectionStore } from "@/features/os/osSelectionStore";
import type { OsSearchRow } from "@/features/os/types";
import type {
  ProvaFichaCorOptions,
  RequisicaoPrintMode,
} from "@/features/os/utils/requisicaoReportUrl";

import { sameOsRow } from "../papelariaSelection";
import { setPapelariaNavigationContext } from "../papelariaSession";
import { PapelariaCorelPanel } from "./PapelariaCorelPanel";
import { PapelariaSpList } from "./PapelariaSpList";
import { PapelariaSpTramitacao } from "./PapelariaSpTramitacao";

type MobilePane = "lista" | "trabalho";

export function PapelariaPage() {
  /** Só preenche o formulário/visualização após clique na lista de SPs. */
  const [selected, setSelected] = useState<OsSearchRow | null>(null);
  const [imposicaoPdfUrl, setImposicaoPdfUrl] = useState<string | null>(null);
  const [imposicaoOffsetPdfUrl, setImposicaoOffsetPdfUrl] = useState<string | null>(null);
  const [formHost, setFormHost] = useState<HTMLDivElement | null>(null);
  const [mobilePane, setMobilePane] = useState<MobilePane>("lista");
  const [folderBrowserOpen, setFolderBrowserOpen] = useState(false);
  const [printModePickerOpen, setPrintModePickerOpen] = useState(false);
  const [printOpen, setPrintOpen] = useState(false);
  const [printMode, setPrintMode] = useState<RequisicaoPrintMode>("normal");
  const [provaCorOptions, setProvaCorOptions] = useState<
    ProvaFichaCorOptions | undefined
  >(undefined);

  useEffect(() => {
    const onFolder = () => {
      if (!selected) return;
      setFolderBrowserOpen(true);
    };
    window.addEventListener("sagra:os-folder-browser", onFolder);
    return () =>
      window.removeEventListener("sagra:os-folder-browser", onFolder);
  }, [selected]);

  useEffect(() => {
    const onPrintPicker = () => {
      const fromStore = useOsSelectionStore.getState().selected;
      const row = selected ?? fromStore;
      if (!row) {
        toast.warning("Selecione uma SP.");
        return;
      }
      if (!sameOsRow(selected, row)) {
        setPapelariaNavigationContext({ nr_os: row.nr_os, ano: row.ano });
        setSelected(row as OsSearchRow);
        setMobilePane("trabalho");
      }
      setPrintModePickerOpen(true);
    };
    window.addEventListener("sagra:os-print-ficha", onPrintPicker);
    return () =>
      window.removeEventListener("sagra:os-print-ficha", onPrintPicker);
  }, [selected]);

  const osId = selected ? String(selected.nr_os) : null;
  const osAno = selected ? String(selected.ano) : null;
  const osPanelKey = `${osAno ?? ""}-${osId ?? ""}`;

  const handleSelect = (row: OsSearchRow) => {
    setImposicaoPdfUrl(null);
    setImposicaoOffsetPdfUrl(null);
    setPapelariaNavigationContext({
      nr_os: row.nr_os,
      ano: row.ano,
    });
    setSelected(row);
    setMobilePane("trabalho");
  };

  /** Quando a lista traz a linha completa, sincroniza metadados sem alternar expansão. */
  const handleSelectFromList = (row: OsSearchRow) => {
    if (sameOsRow(selected, row) && selected) {
      setSelected({ ...selected, ...row });
      return;
    }
    handleSelect(row);
  };

  const handleExitJob = () => {
    setImposicaoPdfUrl(null);
    setImposicaoOffsetPdfUrl(null);
    setSelected(null);
    setMobilePane("lista");
  };

  /** Modo job: com uma SP aberta a lista vira trilho e a prévia ganha a largura. */
  const jobMode = selected !== null;

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto md:h-full md:overflow-hidden">
      <div
        className="flex shrink-0 gap-1 rounded-lg border border-sagra-border bg-white p-1 shadow-sm lg:hidden"
        role="tablist"
        aria-label="Painéis da papelaria"
      >
        {(
          [
            ["lista", "Lista de SPs"],
            ["trabalho", "Prévia / Prova"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={mobilePane === id}
            onClick={() => setMobilePane(id)}
            className={cn(
              "flex-1 rounded-md px-2 py-1.5 text-[0.7rem] font-semibold transition-colors",
              mobilePane === id
                ? "bg-secondary-blue text-white"
                : "text-neutral-600 hover:bg-slate-50",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      <div
        className="flex min-h-0 flex-1 flex-col gap-2 md:flex-row md:overflow-hidden"
        data-papelaria-modo={jobMode ? "job" : "lista"}
      >
        <PapelariaSpList
          selected={selected}
          onSelect={handleSelectFromList}
          compact={jobMode}
          onExitCompact={handleExitJob}
          className={cn(
            "min-h-[min(70vh,720px)] w-full md:h-full md:min-h-0",
            mobilePane !== "lista" && "max-lg:hidden",
            jobMode ? "lg:w-64 lg:shrink-0" : "md:flex-1",
          )}
        />
        <div
          className={cn(
            "flex min-h-0 w-full min-w-0 flex-col gap-2 md:h-full md:w-72 md:shrink-0 lg:w-[clamp(17rem,24vw,22rem)]",
            mobilePane !== "trabalho" && "max-lg:hidden",
            !jobMode && "lg:hidden",
          )}
        >
          <PapelariaSpTramitacao
            row={selected}
            imposicaoPdfUrl={imposicaoPdfUrl}
            imposicaoOffsetPdfUrl={imposicaoOffsetPdfUrl}
            className="min-h-[220px] min-w-0 md:min-h-0 md:flex-1 md:basis-0"
          />
          <div
            ref={setFormHost}
            className="flex min-h-0 min-w-0 flex-col md:flex-[1.4] md:basis-0"
            data-testid="papelaria-form-host"
          />
        </div>
        <div
          className={cn(
            "flex min-h-0 min-w-0 flex-1 flex-col",
            mobilePane !== "trabalho" && "max-lg:hidden",
            !jobMode && "lg:hidden",
          )}
        >
          <PapelariaCorelPanel
            key={osPanelKey}
            osId={osId}
            osAno={osAno}
            formHost={formHost}
            dockForm
            onImposicaoPdfChange={setImposicaoPdfUrl}
            onImposicaoOffsetPdfChange={setImposicaoOffsetPdfUrl}
          />
        </div>
      </div>

      <OsFolderBrowserModal
        row={selected}
        open={folderBrowserOpen}
        onClose={() => setFolderBrowserOpen(false)}
      />

      <OsPrintModeModal
        open={printModePickerOpen}
        osLabel={selected ? `${selected.nr_os}/${selected.ano}` : undefined}
        onClose={() => setPrintModePickerOpen(false)}
        onSelect={(mode, provaCor) => {
          setPrintMode(mode);
          setProvaCorOptions(mode === "prova_ficha" ? provaCor : undefined);
          setPrintModePickerOpen(false);
          setPrintOpen(true);
        }}
      />

      <OsPrintFichaModal
        row={selected}
        open={printOpen}
        mode={printMode}
        provaCor={provaCorOptions}
        onClose={() => {
          setPrintOpen(false);
          setProvaCorOptions(undefined);
        }}
      />
    </div>
  );
}
