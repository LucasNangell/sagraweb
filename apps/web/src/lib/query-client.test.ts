import { describe, expect, it } from "vitest";

import { shouldRetryQuery } from "@/lib/query-client";
import { NETWORK_ERROR_CODE } from "@/lib/sessionEvents";

function apiError(status: number, code?: string) {
  return Object.assign(new Error("x"), { status, apiDetail: code ? { code } : undefined });
}

describe("shouldRetryQuery", () => {
  it("insiste em 502/503/504 (troca de release / Nginx reiniciando)", () => {
    for (const status of [502, 503, 504]) {
      expect(shouldRetryQuery(0, apiError(status))).toBe(true);
      expect(shouldRetryQuery(2, apiError(status))).toBe(true);
      expect(shouldRetryQuery(3, apiError(status))).toBe(false);
    }
  });

  it("rede caída: 3 tentativas", () => {
    const err = apiError(0, NETWORK_ERROR_CODE);
    expect(shouldRetryQuery(2, err)).toBe(true);
    expect(shouldRetryQuery(3, err)).toBe(false);
  });

  it("erro comum: só uma nova tentativa", () => {
    expect(shouldRetryQuery(0, apiError(500))).toBe(true);
    expect(shouldRetryQuery(1, apiError(500))).toBe(false);
    expect(shouldRetryQuery(0, apiError(404))).toBe(true);
    expect(shouldRetryQuery(1, apiError(404))).toBe(false);
  });
});
