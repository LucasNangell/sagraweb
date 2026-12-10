import { useCallback } from "react";

import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuLabel,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { toast } from "@/components/ui/toastStore";
import { useAccessControl } from "@/features/auth/useAccessControl";
import { normalizeOsSelection } from "@/features/os/osTableRows";
import { useOsSelectionStore } from "@/features/os/osSelectionStore";
import type { OsSearchRow } from "@/features/os/types";
import {
  type PapelariaPendingSpAction,
  queuePapelariaSpAction,
} from "../papelariaPendingSpAction";
import { isTimbradoA4DigitalProduct } from "../papelariaSession";

export const PAPELARIA_SP_ACTION_EVENT = "sagra:papelaria-sp-action";

export type PapelariaSpMenuItem = {
  id: string;
  label: string;
  action: PapelariaPendingSpAction;
  separatorBefore?: boolean;
  permission?: Parameters<ReturnType<typeof useAccessControl>["can"]>[0];
};

type Props = {
  row: OsSearchRow;
  children: React.ReactNode;
  onSelect: (row: OsSearchRow) => void;
};

export function buildPapelariaSpMenuItems(row: Pick<OsSearchRow, "produto">): PapelariaSpMenuItem[] {
  const timbradoDigital = isTimbradoA4DigitalProduct(row.produto);
  const items: PapelariaSpMenuItem[] = [
    {
      id: "folder",
      label: "Abrir pasta",
      action: "abrir-pasta",
      permission: "ctx_abrir_pasta",
    },
    {
      id: "print",
      label: "Imprimir Ficha",
      action: "print-ficha",
      permission: "ctx_imprimir_ficha",
    },
    {
      id: "gerar-corel",
      label: "Gerar Corel",
      action: "gerar-corel",
      separatorBefore: true,
    },
    {
      id: "abrir-corel",
      label: "Abrir Corel",
      action: "abrir-corel",
    },
  ];
  if (timbradoDigital) {
    items.push({
      id: "timbrado-digital",
      label: "Timb A4 Digital",
      action: "timbrado-digital",
      separatorBefore: true,
    });
  } else {
    items.push({
      id: "imposicao",
      label: "Imposição",
      action: "imposicao",
      separatorBefore: true,
    });
  }
  return items;
}

export function PapelariaSpContextMenu({ row, children, onSelect }: Props) {
  const { can, isReady } = useAccessControl();
  const setSelected = useOsSelectionStore((s) => s.setSelected);
  const items = isReady
    ? buildPapelariaSpMenuItems(row).filter((item) => !item.permission || can(item.permission))
    : [];

  const handleAction = useCallback(
    (item: PapelariaSpMenuItem) => {
      if (item.permission && !can(item.permission)) {
        toast.warning("Você não tem permissão para esta ação.");
        return;
      }
      setSelected(normalizeOsSelection(row));
      queuePapelariaSpAction(item.action, row);
      onSelect(row);
      if (item.action === "print-ficha") {
        window.dispatchEvent(new CustomEvent("sagra:os-print-ficha"));
        return;
      }
      // Após a seleção, o painel da SP consome a ação (mesmo se remountar).
      window.setTimeout(() => {
        window.dispatchEvent(new CustomEvent(PAPELARIA_SP_ACTION_EVENT));
      }, 0);
    },
    [can, onSelect, row, setSelected],
  );

  if (items.length === 0) {
    return <>{children}</>;
  }

  return (
    <ContextMenu>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent data-testid="papelaria-sp-context-menu">
        <ContextMenuLabel>
          SP {row.nr_os}/{row.ano}
        </ContextMenuLabel>
        <ContextMenuSeparator />
        {items.map((item) => (
          <span key={item.id}>
            {item.separatorBefore ? <ContextMenuSeparator /> : null}
            <ContextMenuItem
              data-testid={`papelaria-sp-ctx-${item.id}`}
              onSelect={() => handleAction(item)}
            >
              {item.label}
            </ContextMenuItem>
          </span>
        ))}
      </ContextMenuContent>
    </ContextMenu>
  );
}
