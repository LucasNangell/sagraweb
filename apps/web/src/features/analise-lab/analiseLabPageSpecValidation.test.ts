import { expect, it } from "vitest";
import { parsePageSpec } from "./analiseLabPageSpec";

it("rejeita intervalos malformados e excessivos antes de expandi-los", () => {
  for (const value of ["1-2-3", "1e2", "1-1000000000", "1-401"]) {
    expect(() => parsePageSpec(value)).toThrow();
  }
  expect(parsePageSpec("1-3,2,5")).toEqual([1, 2, 3, 5]);
});
