-- E3 do plano de sync orientado a eventos (docs/PLANO_SYNC_ORIENTADO_A_EVENTOS.md, seção 3.1):
-- colunas novas em sync_eventos e as tabelas do consumidor em modo sombra.
--
-- O SAGRA-SyncAndamentos 0.141.0+ aplica o mesmo conteúdo sozinho ao iniciar o consumidor
-- (sync_eventos_consumidor.garantir_schema, espera de lock de 5 s, só o que faltar).
-- Este script serve para aplicar à mão ou conferir. Rode cada bloco 1 vez.
-- sync_eventos é pequena: os ALTER levam frações de segundo. As colunas novas são anuláveis
-- e os valores novos de ENUM vão ao final, então a API em produção continua igual.
-- Depende de create_sync_eventos.sql.

SET SESSION lock_wait_timeout = 5;

-- 1) sync_eventos (rode só se SHOW COLUMNS FROM sync_eventos LIKE 'proxima_tentativa' vier vazio)
ALTER TABLE sync_eventos
    MODIFY COLUMN origem ENUM('cliente_mdb','mysql_trigger','web','varredura') NOT NULL DEFAULT 'cliente_mdb',
    MODIFY COLUMN status ENUM('pendente','processado','ignorado','erro','sombra') NOT NULL DEFAULT 'pendente',
    ADD COLUMN nro INT NULL AFTER chave_anterior,
    ADD COLUMN ano SMALLINT NULL AFTER nro,
    ADD COLUMN proxima_tentativa DATETIME(6) NULL AFTER tentativas;

ALTER TABLE sync_eventos ADD INDEX idx_sync_eventos_os (nro, ano, id);

-- 2) Decisões do consumidor em sombra: 1 linha por OS processada, com a verificação posterior
CREATE TABLE IF NOT EXISTS sync_sombra (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    banco VARCHAR(12) NOT NULL,
    nro INT NOT NULL,
    ano SMALLINT NOT NULL,
    eventos VARCHAR(255) NOT NULL,
    evento_max_id BIGINT NOT NULL,
    n_eventos INT NOT NULL,
    n_acoes INT NOT NULL,
    acoes VARCHAR(255) NULL,
    decisoes LONGTEXT NULL,
    duracao_ms INT NOT NULL DEFAULT 0,
    verificar_em DATETIME(6) NULL,
    verificado_em DATETIME(6) NULL,
    resultado ENUM('pendente','sem_acao','igual','substituido','diferente','nao_convergiu','erro')
        NOT NULL DEFAULT 'pendente',
    detalhe LONGTEXT NULL,
    KEY idx_sync_sombra_verificar (resultado, verificar_em),
    KEY idx_sync_sombra_os (nro, ano, id),
    KEY idx_sync_sombra_criado (criado_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3) Conflitos reais (os dois lados mudaram o mesmo campo): regra atual, MDB vence
CREATE TABLE IF NOT EXISTS sync_conflitos (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    criado_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    modo VARCHAR(10) NOT NULL,
    banco VARCHAR(12) NULL,
    nro INT NULL,
    ano SMALLINT NULL,
    tabela VARCHAR(40) NOT NULL,
    chave VARCHAR(40) NOT NULL,
    campo VARCHAR(64) NULL,
    valor_mdb TEXT NULL,
    valor_mysql TEXT NULL,
    valor_baseline TEXT NULL,
    regra VARCHAR(40) NOT NULL,
    vencedor VARCHAR(10) NOT NULL,
    evento_id BIGINT NULL,
    sombra_id BIGINT NULL,
    KEY idx_sync_conflitos_os (nro, ano),
    KEY idx_sync_conflitos_criado (criado_em)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4) Heartbeat do consumidor (o monitor passa a ler daqui)
CREATE TABLE IF NOT EXISTS sync_consumidor_estado (
    instancia VARCHAR(80) NOT NULL PRIMARY KEY,
    modo VARCHAR(10) NOT NULL,
    versao VARCHAR(20) NOT NULL,
    iniciado_em DATETIME(6) NOT NULL,
    heartbeat DATETIME(6) NOT NULL,
    ultimo_id BIGINT NULL,
    pendentes INT NOT NULL DEFAULT 0,
    idade_pendente_s INT NOT NULL DEFAULT 0,
    em_erro INT NOT NULL DEFAULT 0,
    os_processadas BIGINT NOT NULL DEFAULT 0,
    eventos_processados BIGINT NOT NULL DEFAULT 0,
    verificacoes BIGINT NOT NULL DEFAULT 0,
    divergencias BIGINT NOT NULL DEFAULT 0,
    cobertura_sem_evento BIGINT NOT NULL DEFAULT 0,
    erros BIGINT NOT NULL DEFAULT 0,
    ultimo_erro VARCHAR(255) NULL,
    ultimo_erro_em DATETIME(6) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5) Cobertura: cada gravação do sync antigo, com ou sem evento correspondente
CREATE TABLE IF NOT EXISTS sync_cobertura (
    id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    gravado_em DATETIME(6) NOT NULL,
    conferido_em DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    tabela VARCHAR(40) NOT NULL,
    acao VARCHAR(20) NOT NULL,
    sentido VARCHAR(16) NOT NULL,
    chave VARCHAR(40) NOT NULL,
    campos VARCHAR(500) NULL,
    nro INT NOT NULL,
    ano SMALLINT NOT NULL,
    banco VARCHAR(12) NULL,
    resultado ENUM('com_evento','sem_evento','web') NOT NULL,
    evento_id BIGINT NULL,
    sombra_id BIGINT NULL,
    sombra_acao VARCHAR(60) NULL,
    concorda TINYINT NULL,
    KEY idx_sync_cobertura_gravado (gravado_em),
    KEY idx_sync_cobertura_resultado (resultado, gravado_em),
    KEY idx_sync_cobertura_os (nro, ano)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
