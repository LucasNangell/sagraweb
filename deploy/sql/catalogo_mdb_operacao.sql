-- Fase 2 — cadastros da aba Sistema -> Access (docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md).
-- Criado automaticamente pela API (services/catalog_mdb_sync_service.ensure_schema); este
-- script é só referência/execução manual. Idempotente no MySQL 8 (ignore o erro 1060 se a
-- coluna já existir em versões sem IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS tabCatalogoMdbOperacao (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    CatalogID INT NULL,
    Categoria VARCHAR(32) NOT NULL,
    Rotulo VARCHAR(255) NOT NULL,
    Acao VARCHAR(16) NOT NULL DEFAULT 'incluir',
    Modo VARCHAR(16) NOT NULL,
    Estado VARCHAR(16) NOT NULL,
    EstadoPorMdb MEDIUMTEXT NULL,
    Tentativas INT NOT NULL DEFAULT 0,
    ProximaTentativaEm DATETIME NULL,
    UltimoErro TEXT NULL,
    AlertaEnviado TINYINT(1) NOT NULL DEFAULT 0,
    CriadoPorPonto VARCHAR(32) NULL,
    CriadoEm TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    AtualizadoEm TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_catmdb_estado (Estado, ProximaTentativaEm),
    KEY idx_catmdb_catalog (CatalogID)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Tudo que já existe no catálogo vira 'legado' (nunca é enviado ao Access).
ALTER TABLE tabSystemCatalog
    ADD COLUMN EstadoAccess VARCHAR(16) NOT NULL DEFAULT 'legado';
