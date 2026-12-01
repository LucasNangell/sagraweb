import { describe, expect, it } from "vitest";

import { createEmptyGerenciaForm } from "./defaults";
import { formToSavePayload } from "./mappers";
import {
  midiaCheckboxId,
  normalizarQuebrasMidia,
  ordenarMidiaTipos,
  toggleMidiaTipo,
} from "./midiaDigital";

describe("mídia digital", () => {
  it("ordena pela lista exibida e mantém legados no fim", () => {
    expect(ordenarMidiaTipos(["Pen Drive", "CD", "eDoc"])).toEqual([
      "eDoc",
      "Pen Drive",
      "CD",
    ]);
  });

  it("toggle não duplica e respeita a ordem", () => {
    expect(toggleMidiaTipo(["eDoc"], "eDoc", true)).toEqual(["eDoc"]);
    expect(toggleMidiaTipo(["eDoc", "E-mail"], "eDoc", false)).toEqual(["E-mail"]);
    expect(toggleMidiaTipo(["Pen Drive"], "Arquivo Sefoc", true)).toEqual([
      "Arquivo Sefoc",
      "Pen Drive",
    ]);
  });

  it("id do checkbox sem acento", () => {
    expect(midiaCheckboxId("Criação Sefoc")).toBe("midia_criacao_sefoc");
    expect(midiaCheckboxId("E-mail")).toBe("midia_e_mail");
  });

  it("memorando CRLF vira LF na textarea", () => {
    expect(normalizarQuebrasMidia("a\r\nb\rc")).toBe("a\nb\nc");
    expect(normalizarQuebrasMidia(null)).toBe("");
  });

  it("payload só leva MidiaDigital quando a mídia foi carregada", () => {
    const form = {
      ...createEmptyGerenciaForm(),
      midia_tipos: ["eDoc", "E-mail"],
      midia_obs: "  ",
    };
    const sem = formToSavePayload(form, { ano: "2026", id: "10" }, "1");
    expect(sem).not.toHaveProperty("MidiaDigital");

    const com = formToSavePayload(form, { ano: "2026", id: "10" }, "1", undefined, null, {
      includeMidia: true,
    });
    expect(com.MidiaDigital).toEqual({ tipos: ["eDoc", "E-mail"], descricao: null });

    const comObs = formToSavePayload(
      { ...form, midia_obs: "Pdf" },
      { ano: "2026", id: "10" },
      "1",
      undefined,
      null,
      { includeMidia: true },
    );
    expect(comObs.MidiaDigital?.descricao).toBe("Pdf");
  });
});
