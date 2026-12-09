-- 1.167.0 — Letreiro sem execução remota de comandos e sem captura de tela.
-- Rodar SOMENTE depois de publicar a release 1.167.0 (a API nova não usa mais estas tabelas).
-- Faça backup antes: os jobs guardam saídas de comandos e capturas de tela das estações.
--
--   mysqldump sagrafulldb tabLetreiroComando tabLetreiroComandoJob tabLetreiroAjuste > letreiro_comandos_backup.sql
--
-- A tabela tabLetreiroDispositivo (tokens por instalação) é criada pela própria API no startup
-- (letreiro_schema.ensure_letreiro_schema).

-- 1) Conferência antes de remover.
SELECT Status, COUNT(*) AS Total FROM tabLetreiroComandoJob GROUP BY Status;
SELECT COUNT(*) AS Comandos FROM tabLetreiroComando;

-- 2) Remoção (a tabela de jobs referencia a de comandos: remover primeiro os jobs).
DROP TABLE IF EXISTS tabLetreiroComandoJob;
DROP TABLE IF EXISTS tabLetreiroComando;
DROP TABLE IF EXISTS tabLetreiroAjuste;

-- 3) Configurações remotas antigas podiam carregar URL da API, ponto e senha.
--    A API nova ignora esses campos ao ler e ao gravar; esta limpeza remove o resíduo salvo.
UPDATE tabLetreiroConfig
SET Payload = JSON_REMOVE(Payload, '$.apiBaseUrl', '$.sslVerify', '$.ponto', '$.nome', '$.password')
WHERE JSON_CONTAINS_PATH(Payload, 'one', '$.apiBaseUrl', '$.sslVerify', '$.ponto', '$.nome', '$.password');
