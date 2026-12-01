import { ChevronDown, FileText } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useAccessControl } from "@/features/auth/useAccessControl";
import { homeTestIds } from "@/lib/testId";
import {
  IMPRESSOS,
  abrirImpresso,
  type ImpressoOsRef,
} from "../utils/impressoReportUrl";

interface OsImpressosMenuButtonProps {
  itens: ImpressoOsRef[];
  disabled?: boolean;
  className?: string;
}

/** Botão "Impressos" com os impressos do Access liberados para o usuário. */
export function OsImpressosMenuButton({
  itens,
  disabled = false,
  className,
}: OsImpressosMenuButtonProps) {
  const { can } = useAccessControl();
  const [aberto, setAberto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const permitidos = IMPRESSOS.filter((i) => can(i.permission));

  useEffect(() => {
    if (!aberto) return;
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setAberto(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAberto(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [aberto]);

  if (permitidos.length === 0) return null;

  return (
    <div ref={ref} className="relative inline-flex">
      <button
        type="button"
        onClick={() => setAberto((v) => !v)}
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={aberto}
        className={
          className ??
          "sagra-btn sagra-btn--outline sagra-btn--sm shadow-sm transition hover:bg-slate-50 disabled:opacity-50"
        }
        data-testid={homeTestIds.osGerenciaImpresso("menu")}
      >
        <FileText className="size-4" aria-hidden />
        Impressos
        <ChevronDown className="size-3.5" aria-hidden />
      </button>
      {aberto ? (
        <div
          role="menu"
          className="absolute bottom-full left-0 z-50 mb-1 min-w-[11rem] rounded-md border border-sagra-border bg-white p-1 shadow-lg"
        >
          {permitidos.map((info) => (
            <button
              key={info.tipo}
              type="button"
              role="menuitem"
              onClick={() => {
                setAberto(false);
                abrirImpresso(info.tipo, itens);
              }}
              className="flex w-full items-center rounded-sm px-2 py-1.5 text-left text-sm hover:bg-slate-100"
              data-testid={homeTestIds.osGerenciaImpresso(info.tipo)}
            >
              {info.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
