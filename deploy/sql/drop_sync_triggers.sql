-- Desligamento de emergência dos triggers do sync (plano 3.2). Leva segundos.
-- A web continua gravando normalmente; o sync antigo e o dual-write cobrem o MDB.
-- Gerado por deploy/scripts/gerar_sync_triggers.py.

SET SESSION lock_wait_timeout = 10;

DROP TRIGGER IF EXISTS `trg_sync_andamento_ai`;
DROP TRIGGER IF EXISTS `trg_sync_andamento_au`;
DROP TRIGGER IF EXISTS `trg_sync_andamento_ad`;
DROP TRIGGER IF EXISTS `trg_sync_protocolos_ai`;
DROP TRIGGER IF EXISTS `trg_sync_protocolos_au`;
DROP TRIGGER IF EXISTS `trg_sync_protocolos_ad`;
DROP TRIGGER IF EXISTS `trg_sync_detalhes_ai`;
DROP TRIGGER IF EXISTS `trg_sync_detalhes_au`;
DROP TRIGGER IF EXISTS `trg_sync_detalhes_ad`;
