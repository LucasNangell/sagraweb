import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { buildFileReview } from "../analiseItemsTree";
import type { AnaliseSelectedItem } from "../types";
import { classifyVersionPdfFiles } from "../versionPdfClassify";
import { AnaliseItemsTree } from "./AnaliseItemsTree";

const versions = [
  { version: 1, label: "v1 (Original)", path: "os/Original" },
  { version: 2, label: "v2 (Original V2)", path: "os/Original V2" },
  { version: 3, label: "v3 (Original V3)", path: "os/Original V3" },
];
const files = (folder: string) => [
  { name: "Capa.pdf", path: `os/${folder}/Capa.pdf`, pages: 4 },
  { name: "Miolo.pdf", path: `os/${folder}/Miolo.pdf`, pages: 20 },
];
const v1 = files("Original");
const v2 = files("Original V2");
const v3 = files("Original V3").slice(1);
const problem: AnaliseSelectedItem = {
  uniqueId: 1,
  titulo: "Sangria",
  html: "",
  obs: "",
  componenteOrigem: "Miolo",
  versaoOrigem: "v1",
};
const warning = "Novo arquivo detectado, requer nova análise.";

describe("avisos de nova análise na lista de arquivos", () => {
  it("destaca apenas o novo PDF do componente que estava sem problemas, até a nova conclusão", () => {
    const firstReview = buildFileReview(
      versions[0]!.path,
      classifyVersionPdfFiles(v1, { produto: "Livro" }),
      [problem],
    )!;
    const secondReview = buildFileReview(
      versions[1]!.path,
      classifyVersionPdfFiles(v2, { produto: "Livro" }),
      [{ ...problem, versaoOrigem: "v2" }],
    )!;
    const noop = () => {};
    const props = {
      versions,
      items: [problem],
      versionPdfPerFile: { v1, v2, v3 },
      produto: "Livro",
      activeVersaoKey: "v2",
      selectedItemId: null,
      preAnaliseSelected: false,
      onSelectItem: noop,
      onSelectPreAnalise: noop,
      onToggleResolucao: noop,
      onDeleteItem: noop,
      onObsChange: noop,
    };
    const { rerender } = render(<AnaliseItemsTree {...props} fileReviews={[]} />);
    expect(screen.queryByText(warning)).toBeNull();

    rerender(<AnaliseItemsTree {...props} fileReviews={[firstReview]} />);
    expect(screen.getByText(warning)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /v2 \(Original V2\)/ }));
    expect(screen.getByText(warning)).toBeVisible();
    expect(screen.getByText("Capa.pdf")).toBeVisible();
    expect(screen.queryByText("Miolo.pdf")).toBeNull();

    rerender(<AnaliseItemsTree {...props} fileReviews={[firstReview, secondReview]} />);
    expect(screen.queryByText(warning)).toBeNull();
  });
});
