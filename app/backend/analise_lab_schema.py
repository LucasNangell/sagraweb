"""
Schema do Análise Lab — laboratório técnico com marcas em mm.

Tabelas isoladas de tabProvaWeb / tabAnalises; não afeta o portal do cliente.
"""
from __future__ import annotations

import logging

from database import Database
from services.analise_lab_queue import ensure_queue_schema

logger = logging.getLogger(__name__)

_CREATE_TAB_SESSAO_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabSessao (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    NroProtocolo INT NOT NULL,
    AnoProtocolo INT NOT NULL,
    VersaoLabel VARCHAR(128) NOT NULL DEFAULT '',
    Modo VARCHAR(16) NOT NULL DEFAULT 'unico',
    ArquivoUnico VARCHAR(512) NULL,
    ArquivoCapa VARCHAR(512) NULL,
    ArquivoMiolo VARCHAR(512) NULL,
    FontesJson JSON NULL,
    CropJson JSON NULL,
    PastaRender VARCHAR(64) NOT NULL DEFAULT 'AnaliseLab',
    RenderStatus VARCHAR(16) NOT NULL DEFAULT 'pending',
    RenderError VARCHAR(512) NULL,
    RenderProgress JSON NULL,
    RenderStartedAt DATETIME NULL,
    RenderFinishedAt DATETIME NULL,
    CropVersao INT NOT NULL DEFAULT 1,
    FolhearModo VARCHAR(16) NOT NULL DEFAULT 'flipbook',
    PontoRegistro INT NULL,
    DataRegistro DATETIME DEFAULT CURRENT_TIMESTAMP,
    DataAtualizacao DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_analise_lab_os (NroProtocolo, AnoProtocolo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_MARCA_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabMarca (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    SessaoID INT NOT NULL,
    Pagina INT NOT NULL DEFAULT 0,
    Paginas VARCHAR(255) NULL,
    Tipo VARCHAR(32) NOT NULL,
    GeometriaJson JSON NOT NULL,
    Rotulo VARCHAR(120) NULL,
    Cor VARCHAR(32) NOT NULL DEFAULT 'red',
    Espelhar TINYINT(1) NOT NULL DEFAULT 0,
    PaginaOrigem INT NOT NULL DEFAULT 0,
    CropVersao INT NOT NULL DEFAULT 1,
    ItemID INT NULL,
    PontoRegistro INT NULL,
    DataRegistro DATETIME DEFAULT CURRENT_TIMESTAMP,
    DataAtualizacao DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_analise_lab_marca_sessao_pagina (SessaoID, Pagina),
    CONSTRAINT fk_analise_lab_marca_sessao
        FOREIGN KEY (SessaoID) REFERENCES tabAnaliseLabSessao(ID)
        ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_ITEM_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabItem (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    SessaoID INT NOT NULL,
    ID_ProblemaPadrao INT NULL,
    Titulo VARCHAR(255) NOT NULL,
    HtmlSnapshot LONGTEXT NOT NULL,
    Obs TEXT NULL,
    Componente VARCHAR(24) NOT NULL,
    Escopo VARCHAR(16) NOT NULL,
    Pagina INT NOT NULL DEFAULT 0,
    Paginas VARCHAR(255) NULL,
    VersaoLabel VARCHAR(128) NOT NULL DEFAULT '',
    Ordem INT NOT NULL DEFAULT 0,
    ResolucaoObrigatoria TINYINT(1) NOT NULL DEFAULT 0,
    CorrigidoSefoc TINYINT(1) NOT NULL DEFAULT 0,
    ObsCorrecaoSefoc TEXT NULL,
    EdicaoVersao BIGINT NOT NULL DEFAULT 1,
    ItemAnaliseID INT NULL,
    PontoRegistro INT NULL,
    DataRegistro DATETIME DEFAULT CURRENT_TIMESTAMP,
    DataAtualizacao DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_lab_item_sessao (SessaoID, VersaoLabel, Componente),
    UNIQUE KEY uq_lab_item_analise_id (ItemAnaliseID),
    CONSTRAINT fk_lab_item_sessao FOREIGN KEY (SessaoID)
        REFERENCES tabAnaliseLabSessao(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_PROVIDENCIA_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabItemProvidencia (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    LabItemID INT NOT NULL,
    Texto TEXT NOT NULL,
    Tipo VARCHAR(64) NOT NULL DEFAULT 'livre',
    Ordem INT NOT NULL DEFAULT 0,
    Selecionada TINYINT(1) NOT NULL DEFAULT 1,
    Origem VARCHAR(16) NOT NULL DEFAULT 'manual',
    DataRegistro DATETIME DEFAULT CURRENT_TIMESTAMP,
    DataAtualizacao DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_lab_prov_item (LabItemID, Ordem),
    CONSTRAINT fk_lab_prov_item FOREIGN KEY (LabItemID)
        REFERENCES tabAnaliseLabItem(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

# Biblioteca própria do Lab (independente de tabProblemasPadrao, usada pela Análise).
# Importada uma vez por scripts/migrar_problemas_padrao.py; OrigemProblemaPadraoID guarda
# o ID da Análise para o espelho em tabAnaliseItens.
_CREATE_TAB_PROBLEMA_CATEGORIA_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabProblemaCategoria (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    Nome VARCHAR(100) NOT NULL,
    Ordem INT NOT NULL DEFAULT 0,
    Ativo TINYINT(1) NOT NULL DEFAULT 1,
    UNIQUE KEY uq_lab_problema_categoria_nome (Nome)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_PROBLEMA_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabProblema (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    Titulo VARCHAR(255) NOT NULL,
    CategoriaID INT NULL,
    Descricao TEXT NULL,
    Observacoes TEXT NULL,
    NotaInterna TEXT NULL,
    Ativo TINYINT(1) NOT NULL DEFAULT 1,
    SubstituidoPorID INT NULL,
    Ordem INT NOT NULL DEFAULT 0,
    OrigemProblemaPadraoID INT NULL,
    DataRegistro DATETIME DEFAULT CURRENT_TIMESTAMP,
    DataAtualizacao DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_lab_problema_origem (OrigemProblemaPadraoID),
    KEY idx_lab_problema_categoria (CategoriaID, Ativo, Ordem),
    CONSTRAINT fk_lab_problema_categoria FOREIGN KEY (CategoriaID)
        REFERENCES tabAnaliseLabProblemaCategoria(ID)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

# Uma linha por opção («ou» entre linhas); sub-passos da mesma opção no mesmo Texto.
_CREATE_TAB_PROBLEMA_PROVIDENCIA_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabProblemaProvidencia (
    ID INT AUTO_INCREMENT PRIMARY KEY,
    ProblemaID INT NOT NULL,
    Ordem INT NOT NULL DEFAULT 0,
    Texto TEXT NOT NULL,
    Tipo VARCHAR(32) NOT NULL DEFAULT 'cliente_corrige',
    SelecionadaPadrao TINYINT(1) NOT NULL DEFAULT 1,
    KEY idx_lab_problema_prov (ProblemaID, Ordem),
    CONSTRAINT fk_lab_problema_prov FOREIGN KEY (ProblemaID)
        REFERENCES tabAnaliseLabProblema(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_ITEM_EXCLUIDO_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabItemExcluido (
    SessaoID INT NOT NULL,
    ItemAnaliseID INT NOT NULL,
    DataExclusao DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (SessaoID, ItemAnaliseID),
    CONSTRAINT fk_lab_excluido_sessao FOREIGN KEY (SessaoID)
        REFERENCES tabAnaliseLabSessao(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def _column_exists(cursor, table: str, column: str) -> bool:
    cursor.execute(
        """
        SELECT COUNT(*) AS c FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND COLUMN_NAME = %s
        """,
        (table, column),
    )
    row = cursor.fetchone()
    return bool(row and int(row.get("c") or 0) > 0)


def _index_exists(cursor, table: str, index_name: str) -> bool:
    cursor.execute(
        """
        SELECT COUNT(*) AS c FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = %s
          AND INDEX_NAME = %s
        """,
        (table, index_name),
    )
    row = cursor.fetchone()
    return bool(row and int(row.get("c") or 0) > 0)


def _ensure_column(cursor, table: str, column: str, ddl: str) -> None:
    if _column_exists(cursor, table, column):
        return
    cursor.execute(f"ALTER TABLE {table} ADD COLUMN {ddl}")
    logger.info("Análise Lab: coluna %s.%s adicionada.", table, column)


def _ensure_unique_index(cursor, table: str, index_name: str, columns_sql: str) -> None:
    if _index_exists(cursor, table, index_name):
        return
    cursor.execute(
        f"ALTER TABLE {table} ADD UNIQUE KEY {index_name} ({columns_sql})"
    )
    logger.info("Análise Lab: índice %s.%s adicionado.", table, index_name)


_CREATE_TAB_REGISTRO_OPERACAO_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabRegistroOperacao (
    SessaoID INT NOT NULL,
    Chave CHAR(36) NOT NULL,
    ConteudoHash CHAR(64) NOT NULL,
    ItensJson JSON NOT NULL,
    DataRegistro DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (SessaoID, Chave),
    CONSTRAINT fk_lab_registro_sessao FOREIGN KEY (SessaoID)
        REFERENCES tabAnaliseLabSessao(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_CREATE_TAB_CROP_HISTORICO_SQL = """
CREATE TABLE IF NOT EXISTS tabAnaliseLabCropHistorico (
    SessaoID INT NOT NULL,
    CropVersao INT NOT NULL,
    VersaoLabel VARCHAR(128) NOT NULL,
    ConfigAnterior JSON NULL,
    ConfigNova JSON NOT NULL,
    PontoRegistro INT NULL,
    DataRegistro DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (SessaoID, CropVersao),
    CONSTRAINT fk_lab_crop_historico_sessao FOREIGN KEY (SessaoID)
        REFERENCES tabAnaliseLabSessao(ID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def ensure_analise_lab_schema() -> None:
    """Cria/atualiza tabelas do Análise Lab (idempotente)."""
    db = Database()
    try:
        with db.cursor() as cursor:
            cursor.execute(_CREATE_TAB_SESSAO_SQL)
            cursor.execute(_CREATE_TAB_MARCA_SQL)
            cursor.execute(_CREATE_TAB_ITEM_SQL)
            cursor.execute(_CREATE_TAB_PROVIDENCIA_SQL)
            cursor.execute(_CREATE_TAB_PROBLEMA_CATEGORIA_SQL)
            cursor.execute(_CREATE_TAB_PROBLEMA_SQL)
            cursor.execute(_CREATE_TAB_PROBLEMA_PROVIDENCIA_SQL)
            cursor.execute(_CREATE_TAB_ITEM_EXCLUIDO_SQL)
            cursor.execute(_CREATE_TAB_REGISTRO_OPERACAO_SQL)
            cursor.execute(_CREATE_TAB_CROP_HISTORICO_SQL)
            ensure_queue_schema(cursor)
            _ensure_column(
                cursor,
                "tabAnaliseLabSessao",
                "FontesJson",
                "FontesJson JSON NULL",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabSessao",
                "CropVersao",
                "CropVersao INT NOT NULL DEFAULT 1",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabSessao",
                "FolhearModo",
                "FolhearModo VARCHAR(16) NOT NULL DEFAULT 'flipbook'",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabMarca",
                "Espelhar",
                "Espelhar TINYINT(1) NOT NULL DEFAULT 0",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabMarca",
                "PaginaOrigem",
                "PaginaOrigem INT NOT NULL DEFAULT 0",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabMarca",
                "CropVersao",
                "CropVersao INT NOT NULL DEFAULT 1",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabMarca",
                "Paginas",
                "Paginas VARCHAR(255) NULL",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabMarca",
                "ItemID",
                "ItemID INT NULL",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabItem",
                "CorrigidoSefoc",
                "CorrigidoSefoc TINYINT(1) NOT NULL DEFAULT 0",
            )
            _ensure_column(
                cursor,
                "tabAnaliseLabItem",
                "ObsCorrecaoSefoc",
                "ObsCorrecaoSefoc TEXT NULL",
            )
            _ensure_column(cursor, "tabAnaliseLabItem", "EdicaoVersao", "EdicaoVersao BIGINT NOT NULL DEFAULT 1")
            # Problema da biblioteca do Lab; ID_ProblemaPadrao segue com o ID da Análise (espelho).
            _ensure_column(cursor, "tabAnaliseLabItem", "ID_ProblemaLab", "ID_ProblemaLab INT NULL")
            _ensure_column(
                cursor,
                "tabAnaliseLabProblema",
                "ResolucaoObrigatoriaPadrao",
                "ResolucaoObrigatoriaPadrao TINYINT(1) NOT NULL DEFAULT 0",
            )
            _ensure_unique_index(
                cursor,
                "tabAnaliseLabItem",
                "uq_lab_item_analise_id",
                "ItemAnaliseID",
            )
        logger.info("Schema Análise Lab garantido (Sessao/Marca/Item/Providencia).")
    except Exception as exc:
        logger.error("Erro ao garantir schema Análise Lab: %s", exc)
        raise
