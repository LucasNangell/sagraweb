-- 0.139.0 — índices de tabAndamento para o sync (plano docs/PLANO_SYNC_ORIENTADO_A_EVENTOS.md, seção 4).
-- DEV: aplicado em 2026-11-30. PROD: rodar deploy/scripts/apply_sync_tabandamento_indexes.py depois do
-- deploy da 0.139.0 (o sync antigo segura uma transação de ~30 s e o DDL não consegue o lock).
-- O ensure da API (os_search_indexes_schema.py) também tenta criar idx_andamento_data no startup.

-- 1) Índice em Data: janela de 15 dias do sync, formatação de Observação/Ponto e monitor.
--    Online no MySQL 9.7 / MariaDB 10.4 (a tabela continua aceitando leitura e gravação).
ALTER TABLE tabAndamento ADD INDEX idx_andamento_data (`Data`), ALGORITHM=INPLACE, LOCK=NONE;

-- 2) Índice duplicado: idx_andamento_os_ultimo_data tem exatamente as mesmas colunas de
--    idx_andamento_os_operacional (NroProtocoloLink, AnoProtocoloLink, UltimoStatus, Data, CodStatus).
--    Só remover depois de conferir que o outro existe com as mesmas colunas.
ALTER TABLE tabAndamento DROP INDEX idx_andamento_os_ultimo_data, ALGORITHM=INPLACE, LOCK=NONE;

-- Volta (se necessário):
-- ALTER TABLE tabAndamento DROP INDEX idx_andamento_data;
-- CREATE INDEX idx_andamento_os_ultimo_data ON tabAndamento (NroProtocoloLink, AnoProtocoloLink, UltimoStatus, `Data`, CodStatus);
