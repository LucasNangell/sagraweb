import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AnaliseLabInspector } from "./AnaliseLabInspector";
import { DEFAULT_VIEW_PREFS } from "./analiseLabViewPrefs";
import { projectLabPages } from "./analiseLabCut";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("ajusta a mestra à janela e permite ocultar as linhas sem alterar o recorte", () => {
  class Observer {
    observe() {}
    disconnect() {}
  }
  vi.stubGlobal("ResizeObserver", Observer);
  vi.stubGlobal("IntersectionObserver", Observer);
  vi.spyOn(Element.prototype, "clientWidth", "get").mockReturnValue(900);
  vi.spyOn(Element.prototype, "clientHeight", "get").mockReturnValue(600);
  const pages = projectLabPages([{
    page: 1, file: "", url: "", role: "page", width: 1200, height: 1800,
    widthPt: 600, heightPt: 900,
    specialTreatment: {
      id: "1", label: "Dobra", sourceComponent: "unico", sourcePageStart: 1, sourcePageEnd: 1,
      kind: "foldout", widthMm: 180, heightMm: 280, foldLines: [{ axis: "vertical", positionMm: 80 }] },
  }], null, "unico", { width: 180, height: 280 });
  const crop = pages[0]!.visualCrop;
  const noop = vi.fn();
  const inspector = (
    <AnaliseLabInspector inspection={{ settings: null }} componentTitles={new Map([[1, "Miolo v1"]])}
      pages={pages} marks={[]} onPageChange={noop} resolveUrl={() => "/original.png"}
      tool="select" edge="all" applyAllPages={false} cor="red" rotulo="" espessura={1}
      prefs={{ ...DEFAULT_VIEW_PREFS, offset: true, offsetMm: 7, offsetColor: "#ab1234" }} onPrefsChange={noop} onCreateGeometryMark={noop} onCreateFaixaDrag={noop}
      markTools={{
        tool: "select", edge: "all", cor: "red", rotulo: "", espessura: 1, offsetMm: 0, fromMm: 0,
        sangriaMm: 0, applyAllPages: false, pageSpec: "", pagePickActive: false, espelhar: false,
        onToolChange: noop, onEdgeChange: noop, onOffsetMmChange: noop, onFromMmChange: noop,
        onSangriaMmChange: noop, onApplyAllPagesChange: noop, onPageSpecChange: noop,
        onTogglePagePick: noop, onEspelharChange: noop, onCorChange: noop, onRotuloChange: noop,
        onEspessuraChange: noop, onAddFaixa: noop, onAddSangriaAll: noop,
      }}
    />
  );
  const { container, unmount } = render(inspector);
  const image = screen.getByAltText("Página 1");
  const page = image.closest<HTMLElement>("[data-lab-page]")!;
  const height = parseFloat(page.style.height);
  expect(height).toBe(600 - 48 - 32);
  expect(page.querySelector('rect[stroke="#dc2626"]')).toBeTruthy();
  expect(page.querySelector('g[stroke-dasharray] line')).toBeTruthy();
  fireEvent.click(screen.getByRole("switch", { name: "Corte e dobras", checked: true }));
  expect(container.querySelector('rect[stroke="#dc2626"]')).toBeNull();
  expect(page.querySelector('g[stroke-dasharray] line')).toBeNull();
  const offsetLines = page.querySelectorAll('line[stroke="#ab1234"]');
  expect(offsetLines).toHaveLength(4);
  const leftMm = Number(offsetLines[2]!.getAttribute("x1")) * (600 * 25.4 / 72) / parseFloat(page.style.width);
  expect(leftMm).toBeCloseTo(pages[0]!.crop!.left! + 7);
  expect(image).toHaveAttribute("src", "/original.png");
  expect(pages[0]!.visualCrop).toEqual(crop);
  fireEvent.click(screen.getByLabelText("Aumentar zoom"));
  expect(parseFloat(page.style.height)).toBeGreaterThan(height);
  unmount();
  render(inspector);
  expect(screen.getByRole("switch", { name: "Corte e dobras" })).toBeChecked();
});
