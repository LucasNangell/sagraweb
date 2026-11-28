"""Schema: chaves dos terminais de painel (TV sem login), pedidos e eventos."""
from __future__ import annotations

import logging

from database import Database

logger = logging.getLogger(__name__)

CREATE_TAB_PAINEL_TERMINAL_CHAVE = """
CREATE TABLE IF NOT EXISTS tabPainelTerminalChave (
    Id INT NOT NULL AUTO_INCREMENT,
    ClientId VARCHAR(64) NOT NULL,
    KeyHash CHAR(64) NOT NULL,
    PrevKeyHash CHAR(64) NULL,
    RotatedAt DATETIME NULL,
    IpPermissionId INT NOT NULL,
    IpAtual VARCHAR(45) NOT NULL DEFAULT '',
    UserAgent VARCHAR(255) NOT NULL DEFAULT '',
    Origem VARCHAR(16) NOT NULL DEFAULT '',
    AprovadoPor VARCHAR(32) NOT NULL DEFAULT '',
    Status VARCHAR(16) NOT NULL DEFAULT 'ativa',
    Motivo VARCHAR(64) NOT NULL DEFAULT '',
    CriadaEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UltimoUsoEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    RevogadaEm DATETIME NULL,
    PRIMARY KEY (Id),
    UNIQUE KEY uq_painel_terminal_key (KeyHash),
    KEY idx_painel_terminal_prev (PrevKeyHash),
    KEY idx_painel_terminal_ipperm (IpPermissionId, Status),
    KEY idx_painel_terminal_client (ClientId)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

CREATE_TAB_PAINEL_TERMINAL_PEDIDO = """
CREATE TABLE IF NOT EXISTS tabPainelTerminalPedido (
    Id INT NOT NULL AUTO_INCREMENT,
    ClientId VARCHAR(64) NOT NULL,
    PedidoHash CHAR(64) NOT NULL,
    Codigo VARCHAR(16) NOT NULL,
    Ip VARCHAR(45) NOT NULL DEFAULT '',
    UserAgent VARCHAR(255) NOT NULL DEFAULT '',
    Status VARCHAR(16) NOT NULL DEFAULT 'pendente',
    IpPermissionId INT NULL,
    ChaveId INT NULL,
    AprovadoPor VARCHAR(32) NOT NULL DEFAULT '',
    CriadoEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    AtualizadoEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    ExpiraEm DATETIME NOT NULL,
    PRIMARY KEY (Id),
    UNIQUE KEY uq_painel_terminal_pedido (PedidoHash),
    KEY idx_painel_terminal_pedido_status (Status, ExpiraEm),
    KEY idx_painel_terminal_pedido_ip (Ip, Status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""

CREATE_TAB_PAINEL_TERMINAL_EVENTO = """
CREATE TABLE IF NOT EXISTS tabPainelTerminalEvento (
    Id INT NOT NULL AUTO_INCREMENT,
    ChaveId INT NULL,
    PedidoId INT NULL,
    Tipo VARCHAR(32) NOT NULL,
    IpAnterior VARCHAR(45) NOT NULL DEFAULT '',
    IpNovo VARCHAR(45) NOT NULL DEFAULT '',
    Detalhe VARCHAR(255) NOT NULL DEFAULT '',
    Por VARCHAR(32) NOT NULL DEFAULT '',
    CriadoEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (Id),
    KEY idx_painel_terminal_evento_chave (ChaveId, Tipo, CriadoEm),
    KEY idx_painel_terminal_evento_criado (CriadoEm)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci
"""


def ensure_painel_terminal_schema() -> None:
    db = Database()
    try:
        with db.cursor() as cursor:
            cursor.execute(CREATE_TAB_PAINEL_TERMINAL_CHAVE)
            cursor.execute(CREATE_TAB_PAINEL_TERMINAL_PEDIDO)
            cursor.execute(CREATE_TAB_PAINEL_TERMINAL_EVENTO)
        logger.info("Schema chave de terminal de painel verificado")
    except Exception as exc:
        logger.error("Erro ao garantir schema de terminal de painel: %s", exc)
        raise
