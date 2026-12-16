import { describe, expect, it } from "vitest";
import { calcularMedias, estimarOrdem, formatarTempo, percentual } from "./estimativaGravacao";
import { buildGravacaoOrdens } from "./ordens";
import { order, ticket } from "./testFixtures";
import type { PrintqTicket } from "./types";

function sample(start: string, end: string, name: string, machine = "123"): PrintqTicket {
  return { ...ticket, name, machine, created_at: name, paths: [{ ...ticket.paths[0]!, name, status: "Printed", started_at: start, printed_at: end }] };
}
const a = sample("2026-12-01T12:00:00Z", "2026-12-01T12:06:30Z", "a");
const b = sample("2026-12-01T12:07:00Z", "2026-12-01T12:13:30Z", "b");

describe("previsão de gravação", () => {
  it("calcula a média de chapas e pausas entre trabalhos, deduplicando as fontes", () => {
    expect(calcularMedias([b, a], [a]).get("123")).toEqual({ gravacao: 390000, pausa: 30000 });
    expect(calcularMedias([], []).size).toBe(0);
    expect(calcularMedias([a], []).get("123")).toEqual({ gravacao: 390000, pausa: 0 });
  });
  it("mantém somente as 15 últimas chapas e separa equipamentos", () => {
    const items = Array.from({ length: 16 }, (_, i) => sample(new Date(Date.UTC(2026, 11, 1, 12, i * 2)).toISOString(), new Date(Date.UTC(2026, 11, 1, 12, i * 2, i === 0 ? 10 : 60)).toISOString(), String(i)));
    const other = sample("2026-12-01T12:00:00Z", "2026-12-01T12:02:00Z", "other", "456");
    expect(calcularMedias(items.reverse(), [other]).get("123")?.gravacao).toBe(60000);
    expect(calcularMedias(items, [other]).get("456")?.gravacao).toBe(120000);
  });
  it("ignora intervalos entre datas de Brasília e durações inválidas", () => {
    const before = sample("2026-12-02T02:50:00Z", "2026-12-02T02:59:00Z", "before");
    const after = sample("2026-12-01T21:01:00-06:00", "2026-12-01T21:06:00-06:00", "after");
    const invalid = sample("2026-12-02T04:00:00Z", "2026-12-02T03:00:00Z", "invalid");
    expect(calcularMedias([before, after, invalid], []).get("123")).toEqual({ gravacao: 420000, pausa: 0 });
  });
  it("reproduz o exemplo de 53min30s", () => {
    const paths = Array.from({ length: 20 }, (_, i) => ({ ...ticket.paths[0]!, name: String(i), status: i < 12 ? "Printed" : i === 12 ? "Printing" : "Ready", started_at: i === 12 ? "2026-12-01T13:00:00Z" : null }));
    const row = buildGravacaoOrdens([order], [{ ...ticket, paths }])[0]!;
    const result = estimarOrdem(row, new Map([["123", { gravacao: 390000, pausa: 30000 }]]), "2026-12-01T13:02:00Z");
    expect(result).toBe(3210000);
    expect(formatarTempo(result!)).toBe("54min");
    expect(percentual(row.gravadas, row.total)).toBe(60);
  });
  it.each([[45000, "1min"], [480000, "8min"], [2700000, "45min"], [3600000, "1h00min"], [3900000, "1h05min"], [7500000, "2h05min"], [45000000, "12h30min"], [86400000, "1d00h00min"], [93900000, "1d02h05min"], [259200000, "3d00h00min"]])("formata %i", (ms, expected) => expect(formatarTempo(ms)).toBe(expected));
  it("não indica 100% antes da conclusão e não divide por zero", () => {
    expect(percentual(0, 4)).toBe(0);
    expect(percentual(1, 4)).toBe(25);
    expect(percentual(2, 4)).toBe(50);
    expect(percentual(999, 1000)).toBe(99);
    expect(percentual(4, 4)).toBe(100);
    expect(percentual(0, 0)).toBeNull();
  });
  it("descarta início ausente, datas inválidas, durações nulas e chapas não concluídas", () => {
    const invalid = [
      sample("2026-02-30T12:00:00Z", "2026-03-02T12:01:00Z", "data"),
      sample("2026-12-01T12:00:00Z", "2026-12-01T12:00:00Z", "zero"),
      sample("2026-12-01T12:00:00Z", "2026-12-01T11:59:00Z", "negativa"),
      { ...a, name: "sem inicio", paths: [{ ...a.paths[0]!, started_at: null }] },
      { ...b, name: "em andamento", paths: [{ ...b.paths[0]!, status: "Printing" }] },
    ];
    expect(calcularMedias(invalid, []).size).toBe(0);
  });
  it("inclui pausa zero e pausa de almoço no denominador", () => {
    const x = sample("2026-12-01T12:06:30Z", "2026-12-01T12:13:00Z", "x");
    const y = sample("2026-12-01T13:13:00Z", "2026-12-01T13:19:30Z", "y");
    expect(calcularMedias([a, x, y], []).get("123")).toEqual({ gravacao: 390000, pausa: 1800000 });
  });
  it("não usa intervalo com registro intermediário inválido como pausa", () => {
    const invalid = { ...a, name: "intermediaria", created_at: "intermediaria", paths: [{ ...a.paths[0]!, started_at: null, printed_at: "2026-12-01T12:06:45Z" }] };
    expect(calcularMedias([a, invalid, b], []).get("123")?.pausa).toBe(0);
  });
  it("calcula chapa atual sem início e limita previsão ultrapassada", () => {
    const row = buildGravacaoOrdens([order], [{ ...ticket, paths: [{ ...ticket.paths[1]!, started_at: null }] }])[0]!;
    const media = new Map([["123", { gravacao: 390000, pausa: 30000 }]]);
    expect(estimarOrdem(row, media, "2026-12-01T13:02:00Z")).toBe(390000);
    row.tickets[0]!.paths[0]!.started_at = "2026-12-01T12:00:00Z";
    expect(formatarTempo(estimarOrdem(row, media, "2026-12-01T13:02:00Z")!)).toBe("1min");
    expect(estimarOrdem(row, new Map(), "2026-12-01T13:02:00Z")).toBeNull();
  });
  it("em intervalo desconta pausa transcorrida sem somar pausa depois da última chapa", () => {
    const waiting = { ...ticket, status: "Ready", paths: [{ ...a.paths[0]!, printed_at: "2026-12-01T12:06:30Z" }, { ...ticket.paths[1]!, status: "Ready" }] };
    const row = buildGravacaoOrdens([order], [waiting])[0]!;
    expect(estimarOrdem(row, new Map([["123", { gravacao: 390000, pausa: 30000 }]]), "2026-12-01T12:06:40Z")).toBe(410000);
  });
  it("usa o maior tempo entre equipamentos trabalhando em paralelo", () => {
    const slow = { ...ticket, machine: "456", name: "2026_OS 1234 outro", paths: [ticket.paths[1]!] };
    const row = buildGravacaoOrdens([order], [{ ...ticket, paths: [ticket.paths[1]!] }, slow])[0]!;
    expect(estimarOrdem(row, new Map([["123", { gravacao: 390000, pausa: 0 }], ["456", { gravacao: 720000, pausa: 0 }]]), "2026-12-01T13:02:00Z")).toBe(720000);
  });

  it("complementa início ausente da fila com a mesma chapa do histórico", () => {
    const noStart = { ...a, paths: [{ ...a.paths[0]!, started_at: null }] };
    expect(calcularMedias([noStart], [a]).get("123")?.gravacao).toBe(390000);
  });
  it("desconta a pausa após chapa de arquivo diferente da mesma OS", () => {
    const completed = { ...a, name: "2026_OS 1234 concluido", status: "Printed" };
    const next = { ...ticket, name: "2026_OS 1234 seguinte", status: "Ready", paths: [{ ...ticket.paths[1]!, status: "Ready" }] };
    const row = buildGravacaoOrdens([order], [completed, next])[0]!;
    expect(estimarOrdem(row, new Map([["123", { gravacao: 390000, pausa: 30000 }]]), "2026-12-01T12:06:40Z")).toBe(410000);
  });

});
