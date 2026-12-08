import { getApiErrorDetail } from "@/lib/api";
import type { OsSearchRow } from "./types";
import { toMainOsSelection } from "./osTableRows";

export const MAQUINA_OBRIGATORIA_OBS = "Definir máquina que irá rodar o trabalho";

export interface MaquinaObrigatoriaWarning {
  row: OsSearchRow;
  message: string;
  usuario: string;
  subOsId?: number | null;
}

export function maquinaObrigatoriaWarning(
  error: unknown,
  context: { row: OsSearchRow; usuario: string; subOsId?: number | null },
): MaquinaObrigatoriaWarning | null {
  const detail = getApiErrorDetail(error);
  if (detail?.code !== "MAQUINA_OBRIGATORIA") return null;
  const original = toMainOsSelection(context.row);
  const nr = detail.nr_os ?? original.nr_os;
  const ano = detail.ano ?? original.ano;
  const sameOs = nr === original.nr_os && ano === original.ano;
  return {
    row: sameOs ? original : { nr_os: nr, ano, titulo: detail.produto ?? "" },
    message: detail.message ?? (error instanceof Error ? error.message : "Defina a máquina de impressão."),
    usuario: context.usuario,
    subOsId: sameOs ? context.subOsId : null,
  };
}
