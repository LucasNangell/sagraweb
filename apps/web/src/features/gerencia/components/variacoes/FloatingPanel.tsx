import { cn } from "@sagra/ui";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";

/** Marca os painéis flutuantes: clicar em qualquer um deles não fecha os demais (submenus). */
export const FLOATING_ATTR = "data-variacoes-floating";

const GAP = 4;
const VIEWPORT_MARGIN = 8;

type Placement = "below" | "right";

function computeStyle(
  anchor: HTMLElement,
  panel: HTMLElement | null,
  placement: Placement,
  minWidth: number | undefined,
): CSSProperties {
  const rect = anchor.getBoundingClientRect();
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const pw = panel?.offsetWidth ?? minWidth ?? rect.width;
  const ph = panel?.offsetHeight ?? 0;

  if (placement === "right") {
    let left = rect.right + GAP;
    if (left + pw > vw - VIEWPORT_MARGIN) left = Math.max(VIEWPORT_MARGIN, rect.left - GAP - pw);
    let top = rect.top - 4;
    if (top + ph > vh - VIEWPORT_MARGIN) top = Math.max(VIEWPORT_MARGIN, vh - VIEWPORT_MARGIN - ph);
    return { position: "fixed", top, left, maxHeight: vh - VIEWPORT_MARGIN * 2 };
  }

  const spaceBelow = vh - rect.bottom - VIEWPORT_MARGIN;
  const spaceAbove = rect.top - VIEWPORT_MARGIN;
  const flip = ph > spaceBelow && spaceAbove > spaceBelow;
  let left = rect.left;
  if (left + pw > vw - VIEWPORT_MARGIN) left = Math.max(VIEWPORT_MARGIN, vw - VIEWPORT_MARGIN - pw);
  return {
    position: "fixed",
    left,
    minWidth: Math.max(minWidth ?? 0, rect.width),
    ...(flip
      ? { bottom: vh - rect.top + GAP, maxHeight: spaceAbove - GAP }
      : { top: rect.bottom + GAP, maxHeight: spaceBelow - GAP }),
  };
}

/**
 * Painel flutuante ancorado (portal em document.body, acima do modal da OS).
 * Fecha ao clicar fora (exceto em outros painéis flutuantes) e com Esc — sem
 * deixar o Esc chegar ao modal da OS.
 */
export function FloatingPanel({
  anchor,
  onClose,
  placement = "below",
  minWidth,
  className,
  children,
  closeOnEscape = true,
  onEscape,
  ...rest
}: {
  anchor: HTMLElement | null;
  onClose: () => void;
  placement?: Placement;
  minWidth?: number;
  className?: string;
  children: ReactNode;
  closeOnEscape?: boolean;
  /** Esc com ação própria (ex.: cancelar); padrão = onClose. */
  onEscape?: () => void;
  role?: string;
  "aria-label"?: string;
  "data-testid"?: string;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const [style, setStyle] = useState<CSSProperties>({ position: "fixed", visibility: "hidden" });
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const onEscapeRef = useRef(onEscape);
  onEscapeRef.current = onEscape;

  const reposition = useCallback(() => {
    if (!anchor) return;
    setStyle(computeStyle(anchor, panelRef.current, placement, minWidth));
  }, [anchor, placement, minWidth]);

  useLayoutEffect(() => {
    reposition();
  }, [reposition]);

  useEffect(() => {
    // Segunda medida: agora o painel já tem altura real.
    const id = window.requestAnimationFrame(reposition);
    window.addEventListener("resize", reposition);
    window.addEventListener("scroll", reposition, true);
    return () => {
      window.cancelAnimationFrame(id);
      window.removeEventListener("resize", reposition);
      window.removeEventListener("scroll", reposition, true);
    };
  }, [reposition]);

  useEffect(() => {
    const onDown = (e: MouseEvent) => {
      const target = e.target as Element | null;
      if (!target) return;
      if (anchor?.contains(target)) return;
      if (target.closest?.(`[${FLOATING_ATTR}]`)) return;
      onCloseRef.current();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || !closeOnEscape) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      (onEscapeRef.current ?? onCloseRef.current)();
      anchor?.focus?.();
    };
    document.addEventListener("mousedown", onDown, true);
    window.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [anchor, closeOnEscape]);

  return createPortal(
    <div
      ref={panelRef}
      {...{ [FLOATING_ATTR]: "" }}
      style={style}
      className={cn(
        "z-[10030] flex flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-sm shadow-xl ring-1 ring-black/5",
        className,
      )}
      {...rest}
    >
      {children}
    </div>,
    document.body,
  );
}
