import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { OsPdfCompareViewer } from "./OsPdfCompareViewer";
import type { ComparePage } from "./types";

const page: ComparePage = {
  index: 0,
  pageNumber: 1,
  status: "compared",
  changedPercent: 0,
  changedPixels: 0,
  totalPixels: 320_000,
  width: 640,
  height: 500,
  widthA: 280,
  heightA: 500,
  widthB: 640,
  heightB: 320,
  boxes: [],
  urls: {
    a: "http://localhost/anterior.jpg",
    b: "http://localhost/atual.jpg",
  },
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("alterna imagens prontas e mantém as proporções de formatos diferentes", () => {
  vi.useFakeTimers();
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  render(
    <OsPdfCompareViewer pages={[page]} pageIndex={0} onPageIndexChange={vi.fn()} viewMode="flicker" />,
  );

  const previous = screen.getByRole("img");
  fireEvent.load(previous);
  act(() => vi.advanceTimersByTime(600));
  expect(screen.getByRole("img")).toBe(previous);
  expect(previous).toHaveAttribute("src", page.urls.a);

  const current = screen.getByAltText("Atual");
  fireEvent.load(current);
  fireEvent.click(screen.getByRole("button", { name: "+" }));
  const previousSize = previous.getAttribute("style");
  const currentSize = current.getAttribute("style");
  expect(previousSize).not.toBe(currentSize);

  act(() => vi.advanceTimersByTime(450));
  expect(screen.getByRole("img")).toBe(current);
  act(() => vi.advanceTimersByTime(450));
  expect(screen.getByRole("img")).toBe(previous);
  expect(previous).toHaveAttribute("src", page.urls.a);
  expect(current).toHaveAttribute("src", page.urls.b);
  expect(previous).toHaveAttribute("style", previousSize);
  expect(current).toHaveAttribute("style", currentSize);
  expect(screen.getByText("115%")).toBeInTheDocument();
});
