import { useNavigate } from "@tanstack/react-router";
import { useCallback } from "react";

import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuSeparator,
  ContextMenuSub,
  ContextMenuSubContent,
  ContextMenuSubTrigger,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { useOsPathMutation } from "@/api/hooks/useOsPath";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { homeTestIds } from "@/lib/testId";
import {
  confirmNovaOsType,
  duplicateOsGerenciaSearch,
  gerenciaSearchFromRow,
  impressosSubmenuAfterIndex,
  novaOsGerenciaSearch,
} from "../contextMenuActions";
import { IMPRESSOS, abrirImpresso } from "../utils/impressoReportUrl";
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
  const navigate = useNavigate();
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
  const impressos = isReady ? IMPRESSOS.filter((i) => can(i.permission)) : [];
  const impressosAfter = impressosSubmenuAfterIndex(items);

  const goGerencia = useCallback(
    (extra?: Record<string, string>) => {
      void navigate({
        to: "/gerencia",
        search: gerenciaSearchFromRow(row, extra),
      });
    },
    [navigate, row],
  );

  const handleAction = useCallback(
    async (actionId: string) => {
      const required: Record<string, Parameters<typeof can>[0]> = {
        new: "ctx_nova_os",
        duplicate: "ctx_duplicar_os",
        edit: "ctx_editar_os",
        details: "ctx_detalhes_os",
        history: "ctx_detalhes_os",
        link: "ctx_vincular_os",
        folder: "ctx_abrir_pasta",
        comparePdf: "ctx_comparar_versoes",
        moveFolders: "ctx_mover_pastas",
        provaWeb: "ctx_prova_web",
        print: "ctx_imprimir_ficha",
        separador: "ctx_imprimir_separador",
        orcamento: "ctx_orcamento",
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
        case "new":
          void navigate({
            to: "/gerencia",
            search: novaOsGerenciaSearch(confirmNovaOsType()),
          });
          break;
        case "duplicate":
          void navigate({
            to: "/gerencia",
            search: duplicateOsGerenciaSearch(row),
          });
          break;
        case "edit":
          goGerencia();
          break;
        case "details":
          goGerencia({ modo: "detalhes" });
          break;
        case "history":
          window.dispatchEvent(new CustomEvent("sagra:os-audit-log"));
          break;
        case "link":
          window.dispatchEvent(new CustomEvent("sagra:os-vincular"));
          break;
        case "folder":
          await openNetworkFolder(row, (input) =>
            pathMutation.mutateAsync(input),
          );
          break;
        case "comparePdf":
          openComparePdfTab(row);
          break;
        case "moveFolders":
          window.dispatchEvent(new CustomEvent("sagra:os-mover-pastas"));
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
        case "orcamento":
          void navigate({
            to: "/orcamento",
            search: {
              ano: String(row.ano),
              id: String(row.nr_os),
            },
          });
          break;
        case "notify":
          window.dispatchEvent(new CustomEvent("sagra:os-notificar"));
          break;
        default:
          break;
      }
    },
    [can, goGerencia, navigate, onSelectRow, pathMutation, row, setSelected],
  );

  const handleImpresso = useCallback(
    (info: (typeof IMPRESSOS)[number]) => {
      if (!can(info.permission)) {
        toast.warning("Você não tem permissão para esta ação.");
        return;
      }
      setSelected(normalizeOsSelection(row));
      onSelectRow(normalizeOsSelection(row));
      abrirImpresso(info.tipo, [{ ano: row.ano, nro: row.nr_os }]);
    },
    [can, onSelectRow, row, setSelected],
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
          {impressos.length > 0 ? (
            <ContextMenuSub>
              <ContextMenuSubTrigger data-testid={homeTestIds.osMultiContext("impressos")}>
                Impressos
              </ContextMenuSubTrigger>
              <ContextMenuSubContent>
                {impressos.map((info) => (
                  <ContextMenuItem
                    key={info.tipo}
                    data-testid={homeTestIds.osMultiContext(`impresso-${info.tipo}`)}
                    onSelect={() => abrirImpresso(info.tipo, itens)}
                  >
                    {info.label}
                  </ContextMenuItem>
                ))}
              </ContextMenuSubContent>
            </ContextMenuSub>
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

  if (items.length === 0 && impressos.length === 0) {
    return <>{children}</>;
  }

  const impressosSubmenu =
    impressos.length > 0 ? (
      <ContextMenuSub>
        <ContextMenuSubTrigger data-testid={homeTestIds.osContext("impressos")}>
          Impressos
        </ContextMenuSubTrigger>
        <ContextMenuSubContent>
          {impressos.map((info) => (
            <ContextMenuItem
              key={info.tipo}
              data-testid={homeTestIds.osContext(`impresso-${info.tipo}`)}
              onSelect={() => handleImpresso(info)}
            >
              {info.label}
            </ContextMenuItem>
          ))}
        </ContextMenuSubContent>
      </ContextMenuSub>
    ) : null;

  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent>
        <ContextMenuLabel>OS {row.nr_os}/{row.ano}</ContextMenuLabel>
        <ContextMenuSeparator />
        {items.map((item, index) => (
          <span key={item.id}>
            {item.separatorBefore && <ContextMenuSeparator />}
            <ContextMenuItem
              data-testid={homeTestIds.osContext(item.id)}
              onSelect={() => void handleAction(item.id)}
            >
              {item.label}
            </ContextMenuItem>
            {index === impressosAfter ? impressosSubmenu : null}
          </span>
        ))}
        {impressosAfter === -1 && impressosSubmenu ? (
          <>
            {items.length > 0 ? <ContextMenuSeparator /> : null}
            {impressosSubmenu}
          </>
        ) : null}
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
