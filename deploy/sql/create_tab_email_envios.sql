-- Registro de envios de e-mail pelo SAGRA (EWS).
-- EnvioUid também vai no cabeçalho X-Sagra-Envio-Id da mensagem, para
-- correlacionar avisos de não entrega (NDR) com o envio original.
-- A API cria a tabela sob demanda (services/email_envio_log_service.py);
-- este script existe para criação manual/antecipada.

CREATE TABLE IF NOT EXISTS `tabEmailEnvios` (
  `Id` bigint NOT NULL AUTO_INCREMENT PRIMARY KEY,
  `EnvioUid` char(32) NOT NULL,
  `Tipo` varchar(40) NULL,
  `Ponto` varchar(16) NULL,
  `NroOS` int NULL,
  `AnoOS` int NULL,
  `FromMailbox` varchar(255) NULL,
  `Destinatarios` text NOT NULL,
  `Assunto` varchar(500) NULL,
  `InternetMessageId` varchar(500) NULL,
  `RastreioCabecalho` tinyint(1) NOT NULL DEFAULT 0,
  `Status` varchar(24) NOT NULL COMMENT 'enviando | enviado | falha_envio | nao_entregue | entrega_atrasada',
  `CodigoErro` varchar(80) NULL,
  `MotivoFalha` varchar(500) NULL,
  `DestinatariosFalhos` text NULL,
  `CriadoEm` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `EnviadoEm` datetime NULL,
  `NdrRecebidoEm` datetime NULL,
  `AtualizadoEm` datetime NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY `uq_email_envios_uid` (`EnvioUid`),
  KEY `idx_email_envios_os` (`NroOS`, `AnoOS`),
  KEY `idx_email_envios_status` (`Status`, `CriadoEm`),
  KEY `idx_email_envios_mailbox` (`FromMailbox`, `CriadoEm`),
  KEY `idx_email_envios_ponto` (`Ponto`, `CriadoEm`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
