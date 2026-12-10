import { FileCog, FolderOpen, LayoutGrid, Printer, SquarePen } from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { useAccessControl } from "@/features/auth/useAccessControl";
import type { PapelariaPendingSpAction } from "../papelariaPendingSpAction";
import { buildPapelariaSpMenuItems } from "./PapelariaSpContextMenu";

type Props = {
  produto: string;
  /** Bloqueia as ações que disparam Corel/imposição enquanto há job em andamento. */
  producaoDisabled: boolean;
  onAction: (action: PapelariaPendingSpAction) => void;
};

const ICONS: Partial<Record<PapelariaPendingSpAction, LucideIcon>> = {
  "abrir-pasta": FolderOpen,
  "print-ficha": Printer,
  "gerar-corel": FileCog,
  "abrir-corel": SquarePen,
  imposicao: LayoutGrid,
};

const PRODUCAO: ReadonlySet<PapelariaPendingSpAction> = new Set([
  "gerar-corel",
  "abrir-corel",
  "imposicao",
]);

/** Mesmas ações do menu de contexto da lista, visíveis no cabeçalho da SP. */
export function PapelariaSpActionBar({ produto, producaoDisabled, onAction }: Props) {
  const { can, isReady } = useAccessControl();
  if (!isReady) return null;
  // Timbrado Digital já tem botão próprio em PapelariaSpPrimaryActions.
  const items = buildPapelariaSpMenuItems({ produto }).filter(
    (item) =>
      item.action !== "timbrado-digital" &&
      (!item.permission || can(item.permission)),
  );
  if (items.length === 0) return null;

  return (
    <div
      className="mt-2 flex flex-wrap gap-1.5"
      role="toolbar"
      aria-label="Ações da SP"
      data-testid="papelaria-sp-action-bar"
    >
      {items.map((item) => {
        const Icon = ICONS[item.action];
        return (
          <button
            key={item.id}
            type="button"
            className="sagra-btn sagra-btn--outline sagra-btn--sm"
            disabled={PRODUCAO.has(item.action) && producaoDisabled}
            onClick={() => onAction(item.action)}
            data-testid={`papelaria-sp-acao-${item.id}`}
          >
            {Icon ? <Icon className="size-3.5" aria-hidden /> : null}
            {item.label}
          </button>
        );
      })}
    </div>
  );
}
