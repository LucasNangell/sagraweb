const inteiro = new Intl.NumberFormat("pt-BR");
const compacto = new Intl.NumberFormat("pt-BR", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const percentual = new Intl.NumberFormat("pt-BR", {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});

export const formatInteiro = (valor: number) => inteiro.format(valor);
export const formatCompacto = (valor: number) => compacto.format(valor);
export const formatPct = (valor: number) => `${percentual.format(valor)}%`;

/** Diferença em pontos percentuais com sinal ("+1,2 p.p."). */
export function formatDeltaPp(atual: number, anterior: number): string {
  const delta = atual - anterior;
  const sinal = delta > 0 ? "+" : delta < 0 ? "−" : "";
  return `${sinal}${percentual.format(Math.abs(delta))} p.p.`;
}

export function formatDataCurta(iso: string): string {
  const [ano, mes, dia] = iso.split("-");
  return ano && mes && dia ? `${dia}/${mes}/${ano}` : iso;
}
