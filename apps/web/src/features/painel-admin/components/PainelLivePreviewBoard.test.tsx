import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DEFAULT_DASHBOARD_CONFIG } from "@/features/dashboard-setor/constants";
import { PainelCardStyleForm } from "./PainelCardStyleForm";
import { PainelLivePreviewBoard } from "./PainelLivePreviewBoard";

afterEach(cleanup);

describe("prévia de painéis", () => {
  it.each([true, false])("mostra o espaço entre etapas (compacto: %s)", (compact) => {
    const { container } = render(<PainelLivePreviewBoard compact={compact} config={{
      ...DEFAULT_DASHBOARD_CONFIG,
      columns: [
        { id: "a", title: "Triagem", statuses: [], displayColumns: 2, spaceAfter: 140 },
        { id: "b", title: "Execução", statuses: [] },
      ],
    }} />);
    const board = container.querySelector(".setor-modern-board") as HTMLElement;
    const lanes = board.querySelectorAll<HTMLElement>(".setor-modern-lane");
    expect(board).toHaveAttribute("data-spaced", "1");
    expect(board.style.getPropertyValue("--sm-board-tracks")).toContain("140px");
    expect(lanes).toHaveLength(2);
    expect(lanes[0]!.style.gridColumn).toBe("1 / span 3");
    expect(lanes[1]!.style.gridColumn).toBe("5 / span 1");
    expect(screen.getAllByRole("heading", { name: "Triagem" })).toHaveLength(1);
    expect(screen.getAllByRole("heading", { name: "Execução" })).toHaveLength(1);
  });
  it.each([true, false])(
    "mostra animações e colunas agrupadas (compacto: %s)",
    (compact) => {
      const { container } = render(
        <PainelLivePreviewBoard
          compact={compact}
          config={{
            ...DEFAULT_DASHBOARD_CONFIG,
            columns: [
              {
                id: "triagem",
                title: "Triagem",
                statuses: ["Saída p/"],
                displayColumns: 3,
              },
            ],
            cardStyle: {
              models: {
                high: { effect: "v79", highlight: "fx-tesla" },
                medium: { effect: "" },
                normal: { effect: "" },
              },
              entryAnimation: "fx-iris",
            },
          }}
        />,
      );
      expect(container.querySelector(".painel-live-preview")).toHaveAttribute(
        "data-preview-motion",
        "1",
      );
      expect(
        container.querySelectorAll(".setor-modern-lane-content"),
      ).toHaveLength(3);
      expect(screen.getAllByRole("heading", { name: "Triagem" })).toHaveLength(
        1,
      );
      expect(
        container.querySelectorAll(".setor-modern-lane-footer-grouped"),
      ).toHaveLength(1);
      expect(
        container.querySelector(".setor-modern-card-motion"),
      ).toHaveAttribute("data-entry", "fx-iris");
      expect(
        container.querySelector(".setor-modern-card[data-model='v79']"),
      ).toHaveAttribute("data-highlight", "fx-tesla");
    },
  );

  it("habilita movimento nas miniaturas da aba Visual", () => {
    const { container } = render(
      <PainelCardStyleForm
        section="visual"
        value={undefined}
        onChange={vi.fn()}
      />,
    );
    const thumbs = container.querySelectorAll(
      ".painel-card-model-thumb .setor-modern",
    );
    expect(thumbs.length).toBeGreaterThan(0);
    thumbs.forEach((thumb) =>
      expect(thumb).toHaveAttribute("data-preview-motion", "1"),
    );
  });
});
