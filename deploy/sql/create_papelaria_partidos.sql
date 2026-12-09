-- Logos de partidos políticos da Papelaria (arquivos em Modelos/papelaria/partidos/<CHAVE>).
-- A API também cria as tabelas e faz a carga inicial uma única vez, copiando as
-- logos de app/backend/assets/papelaria_partidos (pastas NN_SIGLA).
-- Na prova, a logo entra como campo extra «partido» (dados.__campos_extras).
CREATE TABLE IF NOT EXISTS tabPapelariaPartidos (
    Chave VARCHAR(20) NOT NULL PRIMARY KEY,      -- sigla normalizada (UNIAO, PCDOB)
    Sigla VARCHAR(30) NOT NULL,                  -- sigla de exibição (UNIÃO, PCdoB)
    Nome VARCHAR(120) NULL,
    AliasesJson JSON NULL,                       -- siglas alternativas: ["UNIÃO BRASIL"]
    Ativo TINYINT(1) NOT NULL DEFAULT 1,
    Ordem INT NOT NULL DEFAULT 0,
    AtualizadoEm TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS tabPapelariaPartidosLogos (
    Id VARCHAR(32) NOT NULL PRIMARY KEY,
    Chave VARCHAR(20) NOT NULL,
    Arquivo VARCHAR(160) NOT NULL,
    Rotulo VARCHAR(80) NULL,
    Padrao TINYINT(1) NOT NULL DEFAULT 0,
    Ordem INT NOT NULL DEFAULT 0,
    AtualizadoEm TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_partido (Chave)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
