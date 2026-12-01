export const PRODUTOS_COM_CAPA = new Set([
  "Livro",
  "Apostila",
  "Livreto c/ capa",
  "Revista c/ capa",
]);

export const PRIORIDADE_GERENCIA = [
  "Normal",
  "Solicitado p/",
  "Prometido p/",
] as const;

export const TURNO_GERENCIA = ["Manhã", "Tarde", "Noite"] as const;

/** Tipos de mídia oferecidos (tabTipoMidiaDigital, sem CD/Dvd e ocultos). */
export const MIDIA_TIPOS_PADRAO = [
  "Arquivo Sefoc",
  "Criação Sefoc",
  "eDoc",
  "E-mail",
  "Pasta Publica",
  "Pen Drive",
] as const;
