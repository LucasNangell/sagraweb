-- Eventos de alteração para o sync MDB <-> MySQL (plano: docs/PLANO_OTIMIZACAO_SYNC_MDB_MYSQL.md, seção 5).
-- Gravada pelo endpoint POST /api/sync/eventos (clients Access, módulo tools/access/modSagraSync.bas)
-- e, numa fase seguinte, pelos triggers do MySQL. O consumidor (sincronizador) ainda não existe:
-- até lá os eventos ficam com status 'pendente' e servem de auditoria.
-- Script idempotente; rodar em DEV e PROD.

CREATE TABLE IF NOT EXISTS sync_eventos (
    id BIGINT NOT NULL AUTO_INCREMENT,
    guid CHAR(36) NOT NULL,
    origem ENUM('cliente_mdb','mysql_trigger','web') NOT NULL DEFAULT 'cliente_mdb',
    banco ENUM('OS_Atual','Papelaria') NOT NULL,
    tabela VARCHAR(40) NOT NULL,
    operacao CHAR(1) NOT NULL COMMENT 'I inserção, U alteração, D exclusão, O reler a OS inteira',
    chave VARCHAR(40) NOT NULL COMMENT 'CodStatus ou Nro/Ano',
    chave_anterior VARCHAR(40) NULL,
    campos TEXT NULL,
    rotina VARCHAR(60) NULL COMMENT 'rotina do client que gerou o evento',
    alterado_em_cliente DATETIME(3) NULL COMMENT 'relógio do PC (só informativo)',
    recebido_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) COMMENT 'relógio do servidor: ordem e conflitos',
    usuario VARCHAR(64) NULL COMMENT 'usuário do Windows no momento da alteração',
    maquina VARCHAR(64) NULL COMMENT 'computador no momento da alteração',
    versao_cliente VARCHAR(20) NULL,
    ip_origem VARCHAR(45) NULL,
    status ENUM('pendente','processado','ignorado','erro') NOT NULL DEFAULT 'pendente',
    tentativas INT NOT NULL DEFAULT 0,
    processado_em DATETIME(6) NULL,
    erro VARCHAR(255) NULL,
    PRIMARY KEY (id),
    UNIQUE KEY uq_sync_eventos_guid (guid),
    KEY idx_sync_eventos_status (status, id),
    KEY idx_sync_eventos_chave (tabela, chave, recebido_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
