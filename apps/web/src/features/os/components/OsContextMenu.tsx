import { useCallback } from "react";

import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { useOsPathMutation } from "@/api/hooks/useOsPath";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { homeTestIds } from "@/lib/testId";
import { abrirFichasLote } from "../utils/fichasLote";
import { describeOsList } from "../osListMultiselect";
import { openNetworkFolder } from "../osFolderActions";
import { normalizeOsSelection } from "../osTableRows";
import { useOsSelectionStore } from "../osSelectionStore";
import type { OsSearchRow } from "../types";
import { toast } from "@/components/ui/toastStore";

interface OsContextMenuProps {
  row: OsSearchRow;
  children: React.ReactNode;
  onSelectRow: (row: OsSearchRow | null) => void;
}

export function OsRowContextMenu({
  row,
  children,
  onSelectRow,
}: OsContextMenuProps) {
  const { can, contextMenuForRow, isReady } = useAccessControl();
  const setSelected = useOsSelectionStore((s) => s.setSelected);
  const multi = useOsSelectionStore((s) => s.multi);
  const clearMulti = useOsSelectionStore((s) => s.clearMulti);
  const inMulti =
    multi.length > 1 &&
    !row.is_sub_os &&
    row.kind !== "sub_os" &&
    multi.some((m) => m.ano === row.ano && m.nr_os === row.nr_os);

  const pathMutation = useOsPathMutation();
  const items = isReady ? contextMenuForRow(row) : [];

  const handleAction = useCallback(
    async (actionId: string) => {
      const required: Record<string, Parameters<typeof can>[0]> = {
        history: "ctx_detalhes_os",
        folder: "ctx_abrir_pasta",
        comparePdf: "ctx_comparar_versoes",
        provaWeb: "ctx_prova_web",
        print: "ctx_imprimir_ficha",
        separador: "ctx_imprimir_separador",
        notify: "ctx_detalhes_os",
      };
      const perm = required[actionId];
      if (perm && !can(perm)) {
        toast.warning("Você não tem permissão para esta ação.");
        return;
      }

      setSelected(normalizeOsSelection(row));
      onSelectRow(normalizeOsSelection(row));

      switch (actionId) {
        case "history":
          window.dispatchEvent(new CustomEvent("sagra:os-audit-log"));
          break;
        case "folder":
          await openNetworkFolder(row, (input) =>
            pathMutation.mutateAsync(input),
          );
          break;
        case "comparePdf":
          openComparePdfTab(row);
          break;
        case "provaWeb":
          openProvaWebTab(row);
          break;
        case "print":
          window.dispatchEvent(new CustomEvent("sagra:os-print-ficha"));
          break;
        case "separador":
          window.dispatchEvent(new CustomEvent("sagra:os-separador"));
          break;
        case "notify":
          window.dispatchEvent(new CustomEvent("sagra:os-notificar"));
          break;
        default:
          break;
      }
    },
    [can, onSelectRow, pathMutation, row, setSelected],
  );

  if (inMulti) {
    const itens = multi.map((m) => ({ ano: m.ano, nro: m.nr_os }));
    const canFicha = can("ctx_imprimir_ficha");
    return (
      <ContextMenu>
        <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
        <ContextMenuContent>
          <ContextMenuLabel title={describeOsList(multi, multi.length)}>
            {multi.length} OS selecionadas
          </ContextMenuLabel>
          <ContextMenuSeparator />
          <ContextMenuItem
            data-testid={homeTestIds.osMultiContext("andamento")}
            onSelect={() =>
              window.dispatchEvent(new CustomEvent("sagra:os-andamento-lote"))
            }
          >
            Lançar andamento
          </ContextMenuItem>
          {canFicha ? (
            <ContextMenuItem
              data-testid={homeTestIds.osMultiContext("fichas")}
              onSelect={() => abrirFichasLote(itens)}
            >
              Imprimir Fichas
            </ContextMenuItem>
          ) : null}
          <ContextMenuSeparator />
          <ContextMenuItem
            data-testid={homeTestIds.osMultiContext("limpar")}
            onSelect={clearMulti}
          >
            Limpar seleção
          </ContextMenuItem>
        </ContextMenuContent>
      </ContextMenu>
    );
  }

  if (items.length === 0) {
    return <>{children}</>;
  }

  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent>
        <ContextMenuLabel>OS {row.nr_os}/{row.ano}</ContextMenuLabel>
        <ContextMenuSeparator />
        {items.map((item, index) => (
          <span key={item.id}>
            {index > 0 && item.separatorBefore && <ContextMenuSeparator />}
            <ContextMenuItem
              data-testid={homeTestIds.osContext(item.id)}
              onSelect={() => void handleAction(item.id)}
            >
              {item.label}
            </ContextMenuItem>
          </span>
        ))}
      </ContextMenuContent>
    </ContextMenu>
  );
}

function openOsFeatureTab(row: OsSearchRow, pathSuffix: string): void {
  const base = import.meta.env.BASE_URL;
  const baseWithSlash = base.endsWith("/") ? base : `${base}/`;
  const url = new URL(
    `${baseWithSlash}${pathSuffix}`,
    window.location.origin,
  ).href;
  // Âncora sintética garante nova ABA na mesma janela (window.open pode virar janela separada).
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.target = "_blank";
  anchor.rel = "noopener";
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
}

function openProvaWebTab(row: OsSearchRow): void {
  openOsFeatureTab(row, `prova-web/${row.ano}/${row.nr_os}`);
}

function openComparePdfTab(row: OsSearchRow): void {
  openOsFeatureTab(row, `os/${row.ano}/${row.nr_os}/comparar-versoes`);
}
