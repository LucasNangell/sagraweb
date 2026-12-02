-- Snapshot dos campos legados (tabDetalhesServico) gravados pela Web para OS com componentes.
-- Permite detectar quando o Access alterou papel/cores/acabamentos/páginas depois da Web.
-- Aditiva e idempotente; também é criada no startup da API (os_sub_os_schema.ensure_os_sub_os_schema).
CREATE TABLE IF NOT EXISTS tab_os_componentes_legado (
    nro_protocolo INT NOT NULL,
    ano_protocolo INT NOT NULL,
    hash_legado CHAR(64) NOT NULL,
    campos_json JSON NULL,
    gerado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    gerado_por VARCHAR(32) NULL,
    PRIMARY KEY (ano_protocolo, nro_protocolo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
