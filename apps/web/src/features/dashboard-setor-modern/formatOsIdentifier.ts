export function formatOsIdentifier(nrOs: number | string, ano: number): string {
  return `${String(nrOs).padStart(4, "0")}/${String(ano).slice(-2)}`;
}
