import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useSyncedTextareaHeight } from "./useSyncedTextareaHeight";

function linhas(texto: string) {
  return texto.split("\n").length;
}

function Par({ a, b }: { a: string; b: string }) {
  const [refA, refB] = useSyncedTextareaHeight(2, [a, b]);
  return (
    <>
      <textarea aria-label="a" style={{ border: 0 }} ref={refA} value={a} readOnly />
      <textarea aria-label="b" style={{ border: 0 }} ref={refB} value={b} readOnly />
    </>
  );
}

describe("useSyncedTextareaHeight", () => {
  afterEach(() => vi.restoreAllMocks());

  it("usa a altura do campo com mais conteúdo nos dois", () => {
    // jsdom não faz layout: 20px por linha
    vi.spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get").mockImplementation(
      function (this: HTMLTextAreaElement) {
        return linhas(this.value) * 20;
      },
    );
    const { getByLabelText, rerender } = render(<Par a={"1\n2\n3\n4"} b="1" />);
    expect(getByLabelText("a").style.height).toBe("80px");
    expect(getByLabelText("b").style.height).toBe("80px");

    rerender(<Par a="1" b={"1\n2\n3\n4\n5\n6"} />);
    expect(getByLabelText("a").style.height).toBe("120px");
    expect(getByLabelText("b").style.height).toBe("120px");

    rerender(<Par a="1" b="1\n2" />);
    expect(getByLabelText("a").style.height).toBe("20px");
    expect(getByLabelText("b").style.height).toBe("20px");
  });

  it("não fixa altura zero quando o campo está oculto", () => {
    vi.spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get").mockReturnValue(0);
    const { getByLabelText } = render(<Par a="x" b="y" />);
    expect(getByLabelText("a").style.height).toBe("");
    expect(getByLabelText("b").style.height).toBe("");
  });
});
