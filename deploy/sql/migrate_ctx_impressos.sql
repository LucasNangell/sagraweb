-- Impressos do Access no SAGRA Web (categoria "Impressos" em Acesso):
--   ctx_imprimir_guia          Guia SECOG/SEDIR — relatProtEncaminhamento
--   ctx_imprimir_checklist     Checklist (A4)    — relatChecklist
--   ctx_imprimir_boneca_ficha  Boneca - Ficha    — relatFichaOSboneca
--   ctx_imprimir_boneca_rs     Boneca - RS       — relatRScgrafBoneca
-- "Imprimir Ficha da OS" (ctx_imprimir_ficha) mantém a coluna; só muda de categoria na tela.
-- A API também cria as colunas via ip_permissions_schema / user_auth_schema.
-- Ignore "Duplicate column" se a coluna já existir.

USE sagrafulldb;

ALTER TABLE ip_permissions
  ADD COLUMN ctx_imprimir_guia TINYINT(1) NOT NULL DEFAULT 0,
  ADD COLUMN ctx_imprimir_checklist TINYINT(1) NOT NULL DEFAULT 0,
  ADD COLUMN ctx_imprimir_boneca_ficha TINYINT(1) NOT NULL DEFAULT 0,
  ADD COLUMN ctx_imprimir_boneca_rs TINYINT(1) NOT NULL DEFAULT 0;

ALTER TABLE user_permissions
  ADD COLUMN ctx_imprimir_guia TINYINT(1) DEFAULT 0,
  ADD COLUMN ctx_imprimir_checklist TINYINT(1) DEFAULT 0,
  ADD COLUMN ctx_imprimir_boneca_ficha TINYINT(1) DEFAULT 0,
  ADD COLUMN ctx_imprimir_boneca_rs TINYINT(1) DEFAULT 0;

-- OPCIONAL (rodar uma única vez, logo após criar as colunas): liberar os novos
-- impressos para quem já imprime a Ficha da OS. Sobrescreve ajustes manuais.
-- UPDATE ip_permissions SET
--   ctx_imprimir_guia = ctx_imprimir_ficha,
--   ctx_imprimir_checklist = ctx_imprimir_ficha,
--   ctx_imprimir_boneca_ficha = ctx_imprimir_ficha,
--   ctx_imprimir_boneca_rs = ctx_imprimir_ficha;
-- UPDATE user_permissions SET
--   ctx_imprimir_guia = ctx_imprimir_ficha,
--   ctx_imprimir_checklist = ctx_imprimir_ficha,
--   ctx_imprimir_boneca_ficha = ctx_imprimir_ficha,
--   ctx_imprimir_boneca_rs = ctx_imprimir_ficha
--   WHERE ctx_imprimir_ficha IS NOT NULL;
