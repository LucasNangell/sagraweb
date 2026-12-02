import { act, cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DashboardOsItem } from "@/features/dashboard-setor/types";
import { distributeCards, ModernLaneContent } from "./ModernLaneContent";

vi.mock("./ModernQueueCard", () => ({
  ModernQueueCard: ({ item }: { item: DashboardOsItem }) => (
    <div className="setor-modern-card-motion">
      <article data-card-key={item.uniqueKey}>{item.uniqueKey}</article>
    </div>
  ),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("distribuição de cards por altura", () => {
  it("preenche as colunas em ordem e deixa o excedente na última", () => {
    expect(distributeCards([40, 50, 30, 60, 30, 30, 40], 100, 10, 3)).toEqual([
      2, 4,
    ]);
  });
  it("mantém cards grandes inteiros e não perde cards com pouco espaço", () => {
    expect(distributeCards([120, 30, 30], 100, 8, 3)).toEqual([1, 3]);
    expect(distributeCards([50], 100, 8, 5)).toEqual([1, 1, 1, 1]);
    expect(distributeCards([50, 50], 100, 8, 1)).toEqual([]);
  });
});

it("usa a altura das colunas sem rodapé e redistribui ao redimensionar", async () => {
  let height = 100;
  let notifyResize = () => {};
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockImplementation(
    function (this: HTMLElement) {
      return this.getAttribute("aria-label")?.endsWith("coluna 3 de 3")
        ? height - 50
        : height;
    },
  );
  vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockImplementation(
    () => 40,
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(callback: () => void) {
        notifyResize = callback;
      }
      observe() {}
      disconnect() {}
    },
  );
  const items = Array.from(
    { length: 7 },
    (_, index) => ({ uniqueKey: String(index + 1) }) as DashboardOsItem,
  );
  render(
    <ModernLaneContent
      items={items}
      count={3}
      title="Triagem"
      loading={false}
      showTime={false}
      cardSkinKey=""
    />,
  );
  const regions = screen.getAllByRole("region");
  expect(
    regions.map((region) => within(region).getAllByRole("article").length),
  ).toEqual([2, 2, 3]);
  height = 150;
  await act(async () => {
    notifyResize();
    await new Promise<void>((resolve) =>
      requestAnimationFrame(() => resolve()),
    );
  });
  expect(
    regions.map((region) => within(region).getAllByRole("article").length),
  ).toEqual([3, 3, 1]);
});
