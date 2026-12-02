import { useLayoutEffect, useRef, useState } from "react";

import type {
  DashboardCardStyle,
  DashboardOsItem,
} from "@/features/dashboard-setor/types";
import { isRecebimentoChapasTabletCard } from "@/features/dashboard-tablet/recebimentoChapas";

import { ModernQueueCard } from "./ModernQueueCard";

/** Preenche cada coluna até a altura disponível; o excedente rola na última. */
export function distributeCards(
  heights: number[],
  available: number,
  gap: number,
  count: number,
): number[] {
  const ends: number[] = [];
  let index = 0;
  for (let column = 0; column < count - 1; column += 1) {
    let used = 0;
    while (index < heights.length) {
      const next = heights[index]! + (used > 0 ? gap : 0);
      if (used > 0 && used + next > available) break;
      used += next;
      index += 1;
    }
    ends.push(index);
  }
  return ends;
}

export function ModernLaneContent({
  items,
  count,
  title,
  loading,
  showTime,
  cardStyle,
  cardSkinKey,
  entryNonce,
  onActivate,
}: {
  items: DashboardOsItem[];
  count: number;
  title: string;
  loading: boolean;
  showTime: boolean;
  cardStyle?: DashboardCardStyle;
  cardSkinKey: string;
  entryNonce?: number;
  onActivate?: (item: DashboardOsItem) => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [ends, setEnds] = useState<number[]>([]);

  useLayoutEffect(() => {
    const element = root.current;
    if (!element || count <= 1 || loading) return;
    let frame = 0;
    const measure = () => {
      const content = element.querySelector<HTMLElement>(
        ".setor-modern-lane-content",
      );
      if (!content || !content.clientHeight) return;
      const style = getComputedStyle(content);
      const available =
        content.clientHeight -
        parseFloat(style.paddingTop || "0") -
        parseFloat(style.paddingBottom || "0");
      const gap = parseFloat(style.rowGap) || 0;
      const cards = new Map<string, number>();
      element
        .querySelectorAll<HTMLElement>("[data-card-key]")
        .forEach((card) => {
          const wrapper = card.parentElement;
          if (card.dataset["cardKey"] && wrapper)
            cards.set(card.dataset["cardKey"], wrapper.offsetHeight);
        });
      const heights = items.map((item) => cards.get(item.uniqueKey) ?? 0);
      if (available <= 0 || heights.some((height) => height <= 0)) return;
      const next = distributeCards(heights, available, gap, count);
      setEnds((previous) =>
        previous.length === next.length &&
        previous.every((value, index) => value === next[index])
          ? previous
          : next,
      );
    };
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(measure);
    };
    measure();
    const observer =
      typeof ResizeObserver === "undefined"
        ? null
        : new ResizeObserver(schedule);
    observer?.observe(element);
    element
      .querySelectorAll<HTMLElement>(
        ".setor-modern-card-motion, .setor-modern-lane-content",
      )
      .forEach((node) => observer?.observe(node));
    window.addEventListener("resize", schedule);
    return () => {
      cancelAnimationFrame(frame);
      observer?.disconnect();
      window.removeEventListener("resize", schedule);
    };
  }, [items, count, loading, showTime, cardSkinKey, ends]);

  return (
    <div
      ref={root}
      className={
        count > 1 ? "setor-modern-lane-columns" : "setor-modern-lane-single"
      }
      style={
        count > 1
          ? { gridTemplateColumns: `repeat(${count}, minmax(0, 1fr))` }
          : undefined
      }
    >
      {Array.from({ length: count }, (_, column) => {
        const start = column === 0 ? 0 : (ends[column - 1] ?? items.length);
        const end =
          column === count - 1 ? items.length : (ends[column] ?? items.length);
        return (
          <div
            className="setor-modern-lane-content"
            tabIndex={0}
            role="region"
            aria-label={
              count > 1
                ? `OPs em ${title}, coluna ${column + 1} de ${count}`
                : `OPs em ${title}`
            }
            key={column}
          >
            {loading && column === 0 ? (
              <div
                className="setor-modern-skeletons"
                aria-label="Carregando OPs"
              >
                {[0, 1, 2].map((n) => (
                  <div className="setor-modern-skeleton" key={n}>
                    <i />
                    <i />
                    <i />
                  </div>
                ))}
              </div>
            ) : (
              items
                .slice(start, end)
                .map((item, index) => (
                  <ModernQueueCard
                    key={`${item.uniqueKey}:${cardSkinKey}:${entryNonce ?? 0}`}
                    item={item}
                    index={start + index}
                    showTime={showTime}
                    cardStyle={cardStyle}
                    entryNonce={entryNonce}
                    onActivate={
                      onActivate && !isRecebimentoChapasTabletCard(item)
                        ? onActivate
                        : undefined
                    }
                  />
                ))
            )}
          </div>
        );
      })}
    </div>
  );
}
