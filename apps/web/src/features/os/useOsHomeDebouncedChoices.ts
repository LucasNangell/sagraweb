import { useMemo } from "react";

import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { canUseOsHomeLocalView } from "./osHomeViewFilters";
import type { OsSearchFilters } from "./types";

function sameValues<T>(a: readonly T[] | undefined, b: readonly T[] | undefined) {
  return (
    a === b ||
    (a != null &&
      b != null &&
      a.length === b.length &&
      a.every((value, index) => value === b[index]))
  );
}

export function useOsHomeDebouncedChoices(filters: OsSearchFilters) {
  const choices = useDebouncedValue(
    {
      situacao: filters.situacao,
      setor: filters.setor,
      prioridade: filters.prioridade,
      categorias: filters.categorias,
      maquinas: filters.maquinas,
      anos: filters.anos,
    },
    200,
  );
  const localViewPending = canUseOsHomeLocalView({ ...filters, anos: choices.anos });
  const isChoiceFilterPending = useMemo(
    () =>
      !sameValues(filters.categorias, choices.categorias) ||
      !sameValues(filters.maquinas, choices.maquinas) ||
      !sameValues(filters.anos, choices.anos) ||
      (!localViewPending &&
        (!sameValues(filters.situacao, choices.situacao) ||
          !sameValues(filters.setor, choices.setor) ||
          !sameValues(filters.prioridade, choices.prioridade))),
    [choices, filters, localViewPending],
  );
  return { choices, localViewPending, isChoiceFilterPending };
}
