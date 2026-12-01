-- Excluir OS (botão "Excluir OP" no modal da OS): permissão exclusiva + log.
-- A API também aplica via ip_permissions_schema / user_auth_schema e cria o log
-- (services/os_exclusao_service.py) no primeiro uso.
-- Ignore "Duplicate column" se a coluna já existir.

USE sagrafulldb;

ALTER TABLE ip_permissions
  ADD COLUMN ctx_excluir_os TINYINT(1) NOT NULL DEFAULT 0;

ALTER TABLE user_permissions
  ADD COLUMN ctx_excluir_os TINYINT(1) DEFAULT 0;

CREATE TABLE IF NOT EXISTS tab_os_exclusao_log (
    id INT AUTO_INCREMENT PRIMARY KEY,
    nro INT NOT NULL,
    ano INT NOT NULL,
    faixa VARCHAR(20) NOT NULL,
    ponto VARCHAR(20) NULL,
    usuario VARCHAR(120) NULL,
    client_ip VARCHAR(64) NULL,
    excluido_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    andamentos INT NOT NULL DEFAULT 0,
    mdb VARCHAR(20) NOT NULL,
    dados_json LONGTEXT NULL,
    KEY idx_os_exclusao_log_os (ano, nro),
    KEY idx_os_exclusao_log_em (excluido_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
