"""Gerador dos triggers do sync (deploy/scripts/gerar_sync_triggers.py) — funções puras.

O teste com banco de verdade é ``gerar_sync_triggers.py --testar`` (tabelas zz_trgteste_*).
"""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "gerar_sync_triggers", ROOT / "deploy" / "scripts" / "gerar_sync_triggers.py"
)
gt = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gt)


def _colunas():
    allow = gt.ler_allowlists()
    return {
        "tabandamento": gt.colunas_comparadas(
            ["CodStatus", "NroProtocoloLink", "AnoProtocoloLink", "SituacaoLink", "SetorLink",
             "Data", "UltimoStatus", "Observaçao", "Ponto"], allow["tabandamento"])[0],
        "tabprotocolos": gt.colunas_comparadas(
            ["NroProtocolo", "AnoProtocolo", "NomeUsuario", "ReqLançada", "email_pt_data"],
            allow["tabprotocolos"])[0],
        "tabdetalhesservico": gt.colunas_comparadas(
            ["NroProtocoloLinkDet", "AnoProtocoloLinkDet", "Titulo", "CalcPgs1"],
            allow["tabdetalhesservico"])[0],
    }


def test_allowlists_lidas_do_core_sem_executar():
    allow = gt.ler_allowlists()
    assert "NomeUsuario" in allow["tabprotocolos"]
    assert "ReqLançada" in allow["tabprotocolos"]
    assert "CalcPgs1" in allow["tabdetalhesservico"]
    assert "email_pt_data" not in allow["tabprotocolos"]
    assert "UltimoStatus" not in allow["tabandamento"]


def test_colunas_comparadas_usa_grafia_da_tabela_e_ignora_caixa():
    usadas, faltando = gt.colunas_comparadas(["nomeusuario", "email_pt_data", "Titular"],
                                             ["NomeUsuario", "Titular", "Funcionário"])
    assert usadas == ["nomeusuario", "Titular"]
    assert faltando == ["Funcionário"]


def test_nove_triggers_com_nomes_do_drop():
    trig = gt.gerar_triggers(_colunas())
    assert [n for n, _ in trig] == gt.nomes_triggers()
    assert len(trig) == 9
    drop = gt.script_drop()
    for nome in gt.nomes_triggers():
        assert f"DROP TRIGGER IF EXISTS `{nome}`;" in drop


def test_update_compara_so_colunas_da_lista():
    sql = dict(gt.gerar_triggers(_colunas()))
    au_and = sql["trg_sync_andamento_au"]
    assert "OLD.`Observaçao` <=> NEW.`Observaçao`" in au_and
    assert "UltimoStatus" not in au_and
    au_prot = sql["trg_sync_protocolos_au"]
    assert "OLD.`ReqLançada` <=> NEW.`ReqLançada`" in au_prot
    assert "email_pt_data" not in au_prot


def test_guarda_de_origem_e_ano_em_todos():
    for nome, sql in gt.gerar_triggers(_colunas()):
        assert "COALESCE(@sagra_origem, '') NOT IN ('sync', 'manutencao')" in sql, nome
        assert ">= 2024" in sql, nome
        assert "'mysql_trigger'" in sql, nome
        # nada de consultar outras tabelas: só o INSERT no sync_eventos
        assert "SELECT" not in sql.upper(), nome


def test_colunas_not_null_do_evento_nunca_recebem_null():
    sql = dict(gt.gerar_triggers(_colunas()))
    assert "LEFT(COALESCE(NEW.`CodStatus`, ''), 40)" in sql["trg_sync_andamento_ai"]
    assert "LEFT(COALESCE(OLD.`CodStatus`, ''), 40)" in sql["trg_sync_andamento_ad"]
    assert "CONCAT(COALESCE(NEW.`NroProtocolo`, ''), '/', COALESCE(NEW.`AnoProtocolo`, ''))" in sql[
        "trg_sync_protocolos_ai"]
    for texto in sql.values():
        assert "IF(COALESCE(" in texto  # banco sempre definido
        assert "UUID()" in texto


def test_alvos_de_teste_nao_tocam_tabelas_reais():
    alvo = {t: gt.PREFIXO_TESTE + t for t in gt.TABELAS}
    trig = gt.gerar_triggers(_colunas(), tabelas_alvo=alvo,
                             tabela_eventos=gt.PREFIXO_TESTE + "sync_eventos", prefixo=gt.PREFIXO_TESTE)
    for nome, sql in trig:
        assert nome.startswith(gt.PREFIXO_TESTE)
        assert " ON `zz_trgteste_" in sql
        assert "INSERT INTO `zz_trgteste_sync_eventos`" in sql
        assert "`sync_eventos`" not in sql


def test_script_create_usa_delimiter():
    texto = gt.script_create(gt.gerar_triggers(_colunas()))
    assert texto.count("CREATE TRIGGER") == 9
    assert "DELIMITER $$" in texto and texto.rstrip().endswith("DELIMITER ;")


def test_sem_colunas_falha():
    with pytest.raises(ValueError):
        gt.gerar_triggers({"tabandamento": [], "tabprotocolos": ["x"], "tabdetalhesservico": ["y"]})


def test_arquivos_gerados_batem_com_o_gerador():
    """deploy/sql/drop_sync_triggers.sql commitado = o que o gerador produz."""
    gerado = (ROOT / "deploy" / "sql" / "drop_sync_triggers.sql").read_text(encoding="utf-8")
    assert gerado.replace("\r\n", "\n") == gt.script_drop()
