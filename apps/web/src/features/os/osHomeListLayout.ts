import { cn } from "@sagra/ui";

export type OsHomeMobileView = "list" | "details" | "history";

export function osHomeListPaneClassName(
  listExpanded: boolean,
  mobileView: OsHomeMobileView,
): string {
  return cn(
    // A lista é o objeto principal; no desktop divide 13:12 com detalhes/histórico (Especificação com ~4 linhas).
    "min-h-[min(50vh,360px)] flex-none md:min-h-[clamp(160px,32vh,360px)] md:flex-[3] md:overflow-hidden lg:flex-[13] lg:min-h-[clamp(180px,40vh,300px)]",
    listExpanded && "lg:min-h-0 lg:flex-1",
    mobileView !== "list" ? "hidden lg:block" : "block",
  );
}

export function osHomeDetailsPaneClassName(
  listExpanded: boolean,
  mobileView: OsHomeMobileView,
): string {
  if (listExpanded) {
    if (mobileView === "list") {
      return "hidden";
    }
    return "flex min-h-0 flex-1 flex-col gap-2 overflow-hidden lg:hidden";
  }
  const base = cn(
    "flex min-h-0 flex-col gap-2 md:grid md:grid-cols-1 md:gap-2 lg:grid-cols-2 lg:gap-3",
    // Retrato: histórico um pouco mais largo que detalhes (lista de andamentos).
    "portrait:lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]",
  );
  if (mobileView === "list") {
    return cn(
      base,
      "hidden lg:grid lg:flex-[12] lg:min-h-[220px] lg:overflow-hidden md:min-h-[clamp(200px,38vh,420px)] md:flex-[2]",
    );
  }
  return cn(
    base,
    "min-h-0 flex-1 overflow-hidden md:flex-none md:min-h-[clamp(200px,38vh,420px)] md:flex-[2] lg:flex-[12] lg:min-h-[220px] lg:overflow-hidden",
  );
}
