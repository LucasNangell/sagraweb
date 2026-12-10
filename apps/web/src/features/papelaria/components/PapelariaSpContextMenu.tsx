import { useQuery } from "@tanstack/react-query";
import { useCallback, useState } from "react";

import { fetchPapelariaCdrPath } from "@/api/papelaria";
import { queryKeys } from "@/api/query-keys";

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

/** A SP já tem um arquivo Corel na pasta (o «Gerar Corel» já rodou ou foi feito à mão). */
export function temCorelNaPasta(
  data: { filename?: string | null; files?: unknown[] | null } | null | undefined,
): boolean {
  return Boolean(data && (data.files?.length || data.filename));
}

export function buildPapelariaSpMenuItems(
  row: Pick<OsSearchRow, "produto">,
  opts: { temCorel?: boolean } = {},
): PapelariaSpMenuItem[] {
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
    opts.temCorel
      ? {
          id: "gerar-prova-corel",
          label: "Gerar prova do Corel",
          action: "gerar-prova-corel",
          separatorBefore: true,
        }
      : {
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
  const [aberto, setAberto] = useState(false);
  // Mesma consulta do painel da SP (cache de 30 s): só ao abrir o menu.
  const cdrQuery = useQuery({
    queryKey: queryKeys.papelaria.cdrPath(row.ano, row.nr_os),
    queryFn: async () => {
      try {
        return await fetchPapelariaCdrPath(row.ano, row.nr_os);
      } catch {
        return null;
      }
    },
    enabled: aberto,
    staleTime: 30_000,
    retry: false,
  });
  const items = isReady
    ? buildPapelariaSpMenuItems(row, { temCorel: temCorelNaPasta(cdrQuery.data) }).filter(
        (item) => !item.permission || can(item.permission),
      )
    : [];
  const verificandoCorel = aberto && cdrQuery.isLoading;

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
    <ContextMenu onOpenChange={setAberto}>
      <ContextMenuTrigger asChild>{children}</ContextMenuTrigger>
      <ContextMenuContent data-testid="papelaria-sp-context-menu">
        <ContextMenuLabel>
          SP {row.nr_os}/{row.ano}
        </ContextMenuLabel>
        <ContextMenuSeparator />
        {items.map((item) => (
          <span key={item.id}>
            {item.separatorBefore ? <ContextMenuSeparator /> : null}
            {item.id === "gerar-corel" && verificandoCorel ? (
              <ContextMenuItem disabled data-testid="papelaria-sp-ctx-corel-verificando">
                Verificando Corel…
              </ContextMenuItem>
            ) : (
              <ContextMenuItem
                data-testid={`papelaria-sp-ctx-${item.id}`}
                onSelect={() => handleAction(item)}
              >
                {item.label}
              </ContextMenuItem>
            )}
          </span>
        ))}
      </ContextMenuContent>
    </ContextMenu>
  );
}
