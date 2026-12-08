-- Vínculos de matéria-prima do orçamento (MySQL-only — não replicar para MDB).
-- Não alteram tabPapel nem o cadastro do Access: só ligam rótulos/itens a insumos.
-- Execute uma vez por ambiente ou confie no ensure_orcamento_schema() no startup.
-- Requer tab_orcamento_insumo (criada pelo mesmo ensure).

CREATE TABLE IF NOT EXISTS `tab_orcamento_vinculo_papel` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `papel_chave` VARCHAR(191) NOT NULL,
  `papel_rotulo` VARCHAR(255) NOT NULL,
  `cod_papel` INT NULL,
  `insumo_id` BIGINT NOT NULL,
  `origem` VARCHAR(16) NOT NULL DEFAULT 'manual',
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `criado_por` VARCHAR(32) NULL,
  `atualizado_em` DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  `atualizado_por` VARCHAR(32) NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_orc_vinc_papel_chave` (`papel_chave`),
  KEY `idx_orc_vinc_papel_insumo` (`insumo_id`),
  CONSTRAINT `fk_orc_vinc_papel_insumo` FOREIGN KEY (`insumo_id`)
    REFERENCES `tab_orcamento_insumo` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `tab_orcamento_vinculo_acabamento` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `catalog_id` INT NOT NULL,
  `variacao_id` INT NOT NULL DEFAULT 0,
  `insumo_id` BIGINT NOT NULL,
  `regra` VARCHAR(24) NOT NULL,
  `fator` DECIMAL(14,6) NOT NULL DEFAULT 1,
  `tecnologia` VARCHAR(16) NOT NULL DEFAULT 'qualquer',
  `ativo` TINYINT(1) NOT NULL DEFAULT 1,
  `criado_em` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `criado_por` VARCHAR(32) NULL,
  `atualizado_em` DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  `atualizado_por` VARCHAR(32) NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_orc_vinc_acab` (`catalog_id`, `variacao_id`, `insumo_id`),
  KEY `idx_orc_vinc_acab_catalog` (`catalog_id`, `ativo`),
  KEY `idx_orc_vinc_acab_insumo` (`insumo_id`),
  CONSTRAINT `fk_orc_vinc_acab_insumo` FOREIGN KEY (`insumo_id`)
    REFERENCES `tab_orcamento_insumo` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Chave liga/desliga do cálculo por vínculos (1 = usa vínculos; 0 = regra antiga).
INSERT IGNORE INTO `tab_orcamento_parametro` (`chave`, `valor`, `tipo`, `descricao`)
VALUES ('usar_vinculos_materia_prima', '1', 'bool',
        'Usar vínculos de papel/acabamento da aba Custos no cálculo (0 = regra antiga)');
