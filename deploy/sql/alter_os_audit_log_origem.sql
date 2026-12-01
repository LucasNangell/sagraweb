-- Histórico da OS: origem das alterações feitas no Access (1.153.0).
-- O serviço SAGRA-SyncAndamentos cria estas colunas sozinho na primeira gravação
-- (ADD COLUMN instantâneo no MySQL 8). Este script é a alternativa manual.
-- Idempotente na prática: rode só as linhas cujas colunas ainda não existem
-- (SELECT COLUMN_NAME FROM information_schema.COLUMNS
--   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tab_os_audit_log').

ALTER TABLE tab_os_audit_log ADD COLUMN maquina VARCHAR(64) NULL;
ALTER TABLE tab_os_audit_log ADD COLUMN usuario_rede VARCHAR(64) NULL;
ALTER TABLE tab_os_audit_log ADD COLUMN rotina VARCHAR(60) NULL;
