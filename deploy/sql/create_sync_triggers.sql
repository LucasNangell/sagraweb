-- Triggers do sync orientado a eventos (plano 3.2). GERADO: não editar à mão,
-- rode de novo deploy/scripts/gerar_sync_triggers.py --gerar.
-- Pré-requisitos: sync_eventos com as colunas da E3 (nro, ano) — o consumidor 0.141.0+
-- aplica sozinho, ou deploy/sql/sync_eventos_e3_sombra.sql.
-- Para remover: deploy/sql/drop_sync_triggers.sql.
-- Colunas lidas de 9.7.0.
-- tabandamento: 8 colunas comparadas
-- tabprotocolos: 41 colunas comparadas
--   da lista, sem coluna na tabela: DataRecebimento, Funcionario, Funcionário
-- tabdetalhesservico: 39 colunas comparadas

SET SESSION lock_wait_timeout = 10;

DELIMITER $$

DROP TRIGGER IF EXISTS `trg_sync_andamento_ai`$$
CREATE TRIGGER `trg_sync_andamento_ai` AFTER INSERT ON `tabandamento` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND NEW.`AnoProtocoloLink` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocoloLink`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabAndamento', 'I', LEFT(COALESCE(NEW.`CodStatus`, ''), 40), NULL,
            NEW.`NroProtocoloLink`, IF(NEW.`AnoProtocoloLink` BETWEEN 0 AND 32767, NEW.`AnoProtocoloLink`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_andamento_au`$$
CREATE TRIGGER `trg_sync_andamento_au` AFTER UPDATE ON `tabandamento` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND (
         NOT (OLD.`CodStatus` <=> NEW.`CodStatus`)
      OR NOT (OLD.`NroProtocoloLink` <=> NEW.`NroProtocoloLink`)
      OR NOT (OLD.`AnoProtocoloLink` <=> NEW.`AnoProtocoloLink`)
      OR NOT (OLD.`SituacaoLink` <=> NEW.`SituacaoLink`)
      OR NOT (OLD.`SetorLink` <=> NEW.`SetorLink`)
      OR NOT (OLD.`Data` <=> NEW.`Data`)
      OR NOT (OLD.`Observaçao` <=> NEW.`Observaçao`)
      OR NOT (OLD.`Ponto` <=> NEW.`Ponto`)
  ) THEN
    IF NEW.`AnoProtocoloLink` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocoloLink`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabAndamento', 'U', LEFT(COALESCE(NEW.`CodStatus`, ''), 40), IF(LEFT(COALESCE(OLD.`CodStatus`, ''), 40) <=> LEFT(COALESCE(NEW.`CodStatus`, ''), 40), NULL, LEFT(COALESCE(OLD.`CodStatus`, ''), 40)),
              NEW.`NroProtocoloLink`, IF(NEW.`AnoProtocoloLink` BETWEEN 0 AND 32767, NEW.`AnoProtocoloLink`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
    -- mudou de OS: a OS antiga também precisa ser reconciliada
    IF (NOT (OLD.`NroProtocoloLink` <=> NEW.`NroProtocoloLink`) OR NOT (OLD.`AnoProtocoloLink` <=> NEW.`AnoProtocoloLink`)) AND OLD.`AnoProtocoloLink` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocoloLink`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabAndamento', 'U', LEFT(COALESCE(OLD.`CodStatus`, ''), 40), NULL,
              OLD.`NroProtocoloLink`, IF(OLD.`AnoProtocoloLink` BETWEEN 0 AND 32767, OLD.`AnoProtocoloLink`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_andamento_ad`$$
CREATE TRIGGER `trg_sync_andamento_ad` AFTER DELETE ON `tabandamento` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND OLD.`AnoProtocoloLink` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocoloLink`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabAndamento', 'D', LEFT(COALESCE(OLD.`CodStatus`, ''), 40), NULL,
            OLD.`NroProtocoloLink`, IF(OLD.`AnoProtocoloLink` BETWEEN 0 AND 32767, OLD.`AnoProtocoloLink`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_protocolos_ai`$$
CREATE TRIGGER `trg_sync_protocolos_ai` AFTER INSERT ON `tabprotocolos` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND NEW.`AnoProtocolo` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocolo`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabProtocolos', 'I', LEFT(CONCAT(COALESCE(NEW.`NroProtocolo`, ''), '/', COALESCE(NEW.`AnoProtocolo`, '')), 40), NULL,
            NEW.`NroProtocolo`, IF(NEW.`AnoProtocolo` BETWEEN 0 AND 32767, NEW.`AnoProtocolo`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_protocolos_au`$$
CREATE TRIGGER `trg_sync_protocolos_au` AFTER UPDATE ON `tabprotocolos` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND (
         NOT (OLD.`NroProtocolo` <=> NEW.`NroProtocolo`)
      OR NOT (OLD.`AnoProtocolo` <=> NEW.`AnoProtocolo`)
      OR NOT (OLD.`DataEntrada` <=> NEW.`DataEntrada`)
      OR NOT (OLD.`ProcessoSolicit` <=> NEW.`ProcessoSolicit`)
      OR NOT (OLD.`CSnro` <=> NEW.`CSnro`)
      OR NOT (OLD.`CategoriaLink` <=> NEW.`CategoriaLink`)
      OR NOT (OLD.`CodUsuarioLink` <=> NEW.`CodUsuarioLink`)
      OR NOT (OLD.`CodigoRequisic` <=> NEW.`CodigoRequisic`)
      OR NOT (OLD.`NomeUsuario` <=> NEW.`NomeUsuario`)
      OR NOT (OLD.`Solicitante` <=> NEW.`Solicitante`)
      OR NOT (OLD.`OrgInteressado` <=> NEW.`OrgInteressado`)
      OR NOT (OLD.`SiglaOrgao` <=> NEW.`SiglaOrgao`)
      OR NOT (OLD.`Titular` <=> NEW.`Titular`)
      OR NOT (OLD.`GabSalaUsuario` <=> NEW.`GabSalaUsuario`)
      OR NOT (OLD.`Localizacao` <=> NEW.`Localizacao`)
      OR NOT (OLD.`Andar` <=> NEW.`Andar`)
      OR NOT (OLD.`RamalUsuario` <=> NEW.`RamalUsuario`)
      OR NOT (OLD.`ContatoTrab` <=> NEW.`ContatoTrab`)
      OR NOT (OLD.`ResponsavelGrafLink` <=> NEW.`ResponsavelGrafLink`)
      OR NOT (OLD.`EntregaFormaLink` <=> NEW.`EntregaFormaLink`)
      OR NOT (OLD.`EntregPrazoLink` <=> NEW.`EntregPrazoLink`)
      OR NOT (OLD.`EntregData` <=> NEW.`EntregData`)
      OR NOT (OLD.`EntregPeriodo` <=> NEW.`EntregPeriodo`)
      OR NOT (OLD.`ReqLançada` <=> NEW.`ReqLançada`)
      OR NOT (OLD.`ReqEntregue` <=> NEW.`ReqEntregue`)
      OR NOT (OLD.`DataConclusao` <=> NEW.`DataConclusao`)
      OR NOT (OLD.`ArmazenadoEm` <=> NEW.`ArmazenadoEm`)
      OR NOT (OLD.`ContatoRecebim` <=> NEW.`ContatoRecebim`)
      OR NOT (OLD.`RetiradaNome` <=> NEW.`RetiradaNome`)
      OR NOT (OLD.`RetiradaPonto` <=> NEW.`RetiradaPonto`)
      OR NOT (OLD.`RecebimData` <=> NEW.`RecebimData`)
      OR NOT (OLD.`PontoEntrega` <=> NEW.`PontoEntrega`)
      OR NOT (OLD.`SetorEntrega` <=> NEW.`SetorEntrega`)
      OR NOT (OLD.`CancelamentoMotivo` <=> NEW.`CancelamentoMotivo`)
      OR NOT (OLD.`CancelamentoPonto` <=> NEW.`CancelamentoPonto`)
      OR NOT (OLD.`CancelamentoData` <=> NEW.`CancelamentoData`)
      OR NOT (OLD.`CancelamentoSetor` <=> NEW.`CancelamentoSetor`)
      OR NOT (OLD.`CotaRepro` <=> NEW.`CotaRepro`)
      OR NOT (OLD.`CotaCartao` <=> NEW.`CotaCartao`)
      OR NOT (OLD.`ReimprimirOS` <=> NEW.`ReimprimirOS`)
      OR NOT (OLD.`DebitarCGRAF` <=> NEW.`DebitarCGRAF`)
  ) THEN
    IF NEW.`AnoProtocolo` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocolo`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabProtocolos', 'U', LEFT(CONCAT(COALESCE(NEW.`NroProtocolo`, ''), '/', COALESCE(NEW.`AnoProtocolo`, '')), 40), IF(LEFT(CONCAT(COALESCE(OLD.`NroProtocolo`, ''), '/', COALESCE(OLD.`AnoProtocolo`, '')), 40) <=> LEFT(CONCAT(COALESCE(NEW.`NroProtocolo`, ''), '/', COALESCE(NEW.`AnoProtocolo`, '')), 40), NULL, LEFT(CONCAT(COALESCE(OLD.`NroProtocolo`, ''), '/', COALESCE(OLD.`AnoProtocolo`, '')), 40)),
              NEW.`NroProtocolo`, IF(NEW.`AnoProtocolo` BETWEEN 0 AND 32767, NEW.`AnoProtocolo`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
    -- mudou de OS: a OS antiga também precisa ser reconciliada
    IF (NOT (OLD.`NroProtocolo` <=> NEW.`NroProtocolo`) OR NOT (OLD.`AnoProtocolo` <=> NEW.`AnoProtocolo`)) AND OLD.`AnoProtocolo` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocolo`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabProtocolos', 'U', LEFT(CONCAT(COALESCE(OLD.`NroProtocolo`, ''), '/', COALESCE(OLD.`AnoProtocolo`, '')), 40), NULL,
              OLD.`NroProtocolo`, IF(OLD.`AnoProtocolo` BETWEEN 0 AND 32767, OLD.`AnoProtocolo`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_protocolos_ad`$$
CREATE TRIGGER `trg_sync_protocolos_ad` AFTER DELETE ON `tabprotocolos` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND OLD.`AnoProtocolo` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocolo`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabProtocolos', 'D', LEFT(CONCAT(COALESCE(OLD.`NroProtocolo`, ''), '/', COALESCE(OLD.`AnoProtocolo`, '')), 40), NULL,
            OLD.`NroProtocolo`, IF(OLD.`AnoProtocolo` BETWEEN 0 AND 32767, OLD.`AnoProtocolo`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_detalhes_ai`$$
CREATE TRIGGER `trg_sync_detalhes_ai` AFTER INSERT ON `tabdetalhesservico` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND NEW.`AnoProtocoloLinkDet` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocoloLinkDet`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabDetalhesServico', 'I', LEFT(CONCAT(COALESCE(NEW.`NroProtocoloLinkDet`, ''), '/', COALESCE(NEW.`AnoProtocoloLinkDet`, '')), 40), NULL,
            NEW.`NroProtocoloLinkDet`, IF(NEW.`AnoProtocoloLinkDet` BETWEEN 0 AND 32767, NEW.`AnoProtocoloLinkDet`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_detalhes_au`$$
CREATE TRIGGER `trg_sync_detalhes_au` AFTER UPDATE ON `tabdetalhesservico` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND (
         NOT (OLD.`NroProtocoloLinkDet` <=> NEW.`NroProtocoloLinkDet`)
      OR NOT (OLD.`AnoProtocoloLinkDet` <=> NEW.`AnoProtocoloLinkDet`)
      OR NOT (OLD.`ElemGrafBrasao` <=> NEW.`ElemGrafBrasao`)
      OR NOT (OLD.`ElemGrafTimbre` <=> NEW.`ElemGrafTimbre`)
      OR NOT (OLD.`ElemGrafArteGab` <=> NEW.`ElemGrafArteGab`)
      OR NOT (OLD.`ElemGrafAssinatura` <=> NEW.`ElemGrafAssinatura`)
      OR NOT (OLD.`ElemGrafCarimbo` <=> NEW.`ElemGrafCarimbo`)
      OR NOT (OLD.`InsumosFornecidos` <=> NEW.`InsumosFornecidos`)
      OR NOT (OLD.`MaterialFornecido` <=> NEW.`MaterialFornecido`)
      OR NOT (OLD.`ModeloDobra` <=> NEW.`ModeloDobra`)
      OR NOT (OLD.`Fotolito` <=> NEW.`Fotolito`)
      OR NOT (OLD.`ProvaImpressa` <=> NEW.`ProvaImpressa`)
      OR NOT (OLD.`TipoPublicacaoLink` <=> NEW.`TipoPublicacaoLink`)
      OR NOT (OLD.`MaquinaLink` <=> NEW.`MaquinaLink`)
      OR NOT (OLD.`Pags` <=> NEW.`Pags`)
      OR NOT (OLD.`Mult4` <=> NEW.`Mult4`)
      OR NOT (OLD.`Tiragem` <=> NEW.`Tiragem`)
      OR NOT (OLD.`CotaTotal` <=> NEW.`CotaTotal`)
      OR NOT (OLD.`Titulo` <=> NEW.`Titulo`)
      OR NOT (OLD.`FormatoLink` <=> NEW.`FormatoLink`)
      OR NOT (OLD.`CoeficienteA4` <=> NEW.`CoeficienteA4`)
      OR NOT (OLD.`PapelLink` <=> NEW.`PapelLink`)
      OR NOT (OLD.`PapelDescricao` <=> NEW.`PapelDescricao`)
      OR NOT (OLD.`FrenteVerso` <=> NEW.`FrenteVerso`)
      OR NOT (OLD.`Cores` <=> NEW.`Cores`)
      OR NOT (OLD.`CoresDescricao` <=> NEW.`CoresDescricao`)
      OR NOT (OLD.`DescAcabamento` <=> NEW.`DescAcabamento`)
      OR NOT (OLD.`Observ` <=> NEW.`Observ`)
      OR NOT (OLD.`CalcPgs1` <=> NEW.`CalcPgs1`)
      OR NOT (OLD.`CalcQtdCores1` <=> NEW.`CalcQtdCores1`)
      OR NOT (OLD.`CalcCor1` <=> NEW.`CalcCor1`)
      OR NOT (OLD.`CalcPgs2` <=> NEW.`CalcPgs2`)
      OR NOT (OLD.`CalcQtdCores2` <=> NEW.`CalcQtdCores2`)
      OR NOT (OLD.`CalcCor2` <=> NEW.`CalcCor2`)
      OR NOT (OLD.`CalcPgs3` <=> NEW.`CalcPgs3`)
      OR NOT (OLD.`CalcQtdCores3` <=> NEW.`CalcQtdCores3`)
      OR NOT (OLD.`CalcCor3` <=> NEW.`CalcCor3`)
      OR NOT (OLD.`TiragemSolicitada` <=> NEW.`TiragemSolicitada`)
      OR NOT (OLD.`ModelosArq` <=> NEW.`ModelosArq`)
  ) THEN
    IF NEW.`AnoProtocoloLinkDet` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(NEW.`NroProtocoloLinkDet`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabDetalhesServico', 'U', LEFT(CONCAT(COALESCE(NEW.`NroProtocoloLinkDet`, ''), '/', COALESCE(NEW.`AnoProtocoloLinkDet`, '')), 40), IF(LEFT(CONCAT(COALESCE(OLD.`NroProtocoloLinkDet`, ''), '/', COALESCE(OLD.`AnoProtocoloLinkDet`, '')), 40) <=> LEFT(CONCAT(COALESCE(NEW.`NroProtocoloLinkDet`, ''), '/', COALESCE(NEW.`AnoProtocoloLinkDet`, '')), 40), NULL, LEFT(CONCAT(COALESCE(OLD.`NroProtocoloLinkDet`, ''), '/', COALESCE(OLD.`AnoProtocoloLinkDet`, '')), 40)),
              NEW.`NroProtocoloLinkDet`, IF(NEW.`AnoProtocoloLinkDet` BETWEEN 0 AND 32767, NEW.`AnoProtocoloLinkDet`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
    -- mudou de OS: a OS antiga também precisa ser reconciliada
    IF (NOT (OLD.`NroProtocoloLinkDet` <=> NEW.`NroProtocoloLinkDet`) OR NOT (OLD.`AnoProtocoloLinkDet` <=> NEW.`AnoProtocoloLinkDet`)) AND OLD.`AnoProtocoloLinkDet` >= 2024 THEN
      INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
      VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocoloLinkDet`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabDetalhesServico', 'U', LEFT(CONCAT(COALESCE(OLD.`NroProtocoloLinkDet`, ''), '/', COALESCE(OLD.`AnoProtocoloLinkDet`, '')), 40), NULL,
              OLD.`NroProtocoloLinkDet`, IF(OLD.`AnoProtocoloLinkDet` BETWEEN 0 AND 32767, OLD.`AnoProtocoloLinkDet`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
    END IF;
  END IF;
END$$

DROP TRIGGER IF EXISTS `trg_sync_detalhes_ad`$$
CREATE TRIGGER `trg_sync_detalhes_ad` AFTER DELETE ON `tabdetalhesservico` FOR EACH ROW
BEGIN
  IF COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao') AND OLD.`AnoProtocoloLinkDet` >= 2024 THEN
    INSERT INTO `sync_eventos` (guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)
    VALUES (UUID(), 'mysql_trigger', IF(COALESCE(OLD.`NroProtocoloLinkDet`, 0) < 5000, 'OS_Atual', 'Papelaria'), 'tabDetalhesServico', 'D', LEFT(CONCAT(COALESCE(OLD.`NroProtocoloLinkDet`, ''), '/', COALESCE(OLD.`AnoProtocoloLinkDet`, '')), 40), NULL,
            OLD.`NroProtocoloLinkDet`, IF(OLD.`AnoProtocoloLinkDet` BETWEEN 0 AND 32767, OLD.`AnoProtocoloLinkDet`, NULL), LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));
  END IF;
END$$

DELIMITER ;
