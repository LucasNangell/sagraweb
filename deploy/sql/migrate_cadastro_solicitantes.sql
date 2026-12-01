-- Cadastro de solicitantes (Configurações > Sistema > Cadastros > Clientes).
-- Espelho no MySQL das tabelas do MDB "OS AntigaCore", com os tipos/tamanhos do Access:
--   tabDeputados, tabOrgaos, tabMesa, tabMotivoAfastamento.
-- Com o dual-write ligado o MDB continua sendo a fonte; a API regrava o espelho ao listar/salvar.
-- A API cria/ajusta essas tabelas sozinha (solicitantes_cadastro_service.ensure_mysql_schema);
-- este script é opcional. Os ALTER só servem para tabelas VAZIAS criadas antes como TEXT
-- (ignore o erro se a coluna já tiver o tipo certo).

USE sagrafulldb;

CREATE TABLE IF NOT EXISTS tabDeputados (
    CodDep VARCHAR(10) NULL,
    NomeDep VARCHAR(51) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    NroGab VARCHAR(5) NULL,
    Andar VARCHAR(7) NULL,
    Ramal VARCHAR(5) NULL,
    Anexo VARCHAR(9) NULL,
    SiglaPartido VARCHAR(10) NULL,
    EstadoDep VARCHAR(2) NULL,
    CotaInicial INT NULL,
    CotaSaldo INT NULL,
    MotivoAfastamento VARCHAR(20) NULL,
    Inativo TINYINT(1) NOT NULL DEFAULT 0,
    NomeCivil VARCHAR(90) NULL,
    LegUlt FLOAT NULL,
    LegAtual FLOAT NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    KEY idx_tabdeputados_coddep (CodDep),
    KEY idx_tabdeputados_nomecivil (NomeCivil)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS tabOrgaos (
    CodOrgao VARCHAR(10) NULL,
    NomeOrgao VARCHAR(90) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    SiglaOrgao VARCHAR(10) NULL,
    TitularOrgao VARCHAR(50) NULL,
    NroSala VARCHAR(7) NULL,
    Andar VARCHAR(7) NULL,
    Anexo VARCHAR(9) NULL,
    Ramal VARCHAR(5) NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    LogoOrgao VARCHAR(20) NULL,
    KEY idx_taborgaos_codorgao (CodOrgao)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS tabMesa (
    CodMesa VARCHAR(9) NULL,
    NomeMesa VARCHAR(50) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    TitularMesa VARCHAR(50) NULL,
    NroSala VARCHAR(50) NULL,
    Anexo VARCHAR(9) NULL,
    Andar VARCHAR(7) NULL,
    Ramal VARCHAR(5) NULL,
    NomeCivil VARCHAR(90) NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    KEY idx_tabmesa_codmesa (CodMesa)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS tabMotivoAfastamento (
    Seq VARCHAR(50) NULL,
    MotivoAfastamento VARCHAR(30) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Tabelas que já existiam vazias com colunas TEXT (migração antiga do MDB):
ALTER TABLE tabOrgaos
  MODIFY CodOrgao VARCHAR(10) NULL,
  MODIFY NomeOrgao VARCHAR(90) NULL,
  MODIFY CodigoRequisic VARCHAR(10) NULL,
  MODIFY SiglaOrgao VARCHAR(10) NULL,
  MODIFY TitularOrgao VARCHAR(50) NULL,
  MODIFY NroSala VARCHAR(7) NULL,
  MODIFY Andar VARCHAR(7) NULL,
  MODIFY Anexo VARCHAR(9) NULL,
  MODIFY Ramal VARCHAR(5) NULL,
  MODIFY Foto TINYINT(1) NOT NULL DEFAULT 0,
  MODIFY LogoOrgao VARCHAR(20) NULL;

ALTER TABLE tabMesa
  MODIFY CodMesa VARCHAR(9) NULL,
  MODIFY NomeMesa VARCHAR(50) NULL,
  MODIFY CodigoRequisic VARCHAR(10) NULL,
  MODIFY TitularMesa VARCHAR(50) NULL,
  MODIFY NroSala VARCHAR(50) NULL,
  MODIFY Anexo VARCHAR(9) NULL,
  MODIFY Andar VARCHAR(7) NULL,
  MODIFY Ramal VARCHAR(5) NULL,
  MODIFY NomeCivil VARCHAR(90) NULL,
  MODIFY Foto TINYINT(1) NOT NULL DEFAULT 0;

ALTER TABLE tabMotivoAfastamento
  MODIFY Seq VARCHAR(50) NULL,
  MODIFY MotivoAfastamento VARCHAR(30) NULL;
