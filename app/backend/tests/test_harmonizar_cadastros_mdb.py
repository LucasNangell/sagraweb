"""Fase 1 (scripts/harmonizar_cadastros_mdb.py) — planejamento e verificação, sem MDB."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("harmonizar_cadastros_mdb", ROOT / "scripts" / "harmonizar_cadastros_mdb.py")
h = importlib.util.module_from_spec(_spec)
sys.modules["harmonizar_cadastros_mdb"] = h
_spec.loader.exec_module(h)

BASES = [b for b, _ in h.rel.BASES]


def _vazio():
    return {lst.tabela: [] for lst in h.rel.LISTAS}


def _bases(**por_tabela):
    """por_tabela: tabela -> {base: [linhas]}"""
    out = {b: _vazio() for b in BASES}
    for tabela, por_base in por_tabela.items():
        for b, linhas in por_base.items():
            out[b][tabela] = linhas
    return out


def test_inclui_so_onde_falta_e_copia_da_antigacore():
    dados = _bases(tabSetor={
        "os_atual": [{"Setor": "Correspondência", "SetorSeq": 2, "ProxSetor": 0}],
        "papelaria": [{"Setor": "Correspondência", "SetorSeq": 2, "ProxSetor": 0}],
        "papelaria_antiga": [{"Setor": "Arquivo", "SetorSeq": 1, "ProxSetor": 3}],
        "os_antiga": [{"Setor": "Correspondência", "SetorSeq": 2, "ProxSetor": 5},
                      {"Setor": "Arquivo", "SetorSeq": 1, "ProxSetor": 3}],
    })
    plano = h.planejar(dados)
    assert [(i["nome"], i["origem"]) for i in plano["papelaria_antiga"]] == [("Correspondência", "os_antiga")]
    assert [i["nome"] for i in plano["os_atual"]] == ["Arquivo"]
    assert plano["os_antiga"] == []


def test_variacao_de_maiuscula_nao_e_incluida():
    dados = _bases(tabMaquinas={b: [{"Maquina": "Komori" if b != "papelaria" else "KOMORI ", "Seq": 2}] for b in BASES})
    plano = h.planejar(dados)
    assert all(plano[b] == [] for b in BASES)


def test_renomeacao_em_texto_livre_nao_e_ressuscitada():
    dados = _bases(tabPapel={
        "os_atual": [{"CodPapel": 1, "Papel": "ap 75gr"}],
        "papelaria": [{"CodPapel": 1, "Papel": "ap 75gr"}],
        "papelaria_antiga": [{"CodPapel": 1, "Papel": "ap 75gr"}],
        "os_antiga": [{"CodPapel": 1, "Papel": "ap 75gr AA"}, {"CodPapel": 37, "Papel": "ap 75gr BB"}],
    })
    plano = h.planejar(dados)
    nomes = {b: [i["nome"] for i in plano[b]] for b in BASES}
    assert nomes["os_antiga"] == []                      # 'ap 75gr' não volta
    assert nomes["os_atual"] == ["ap 75gr BB"]           # 'ap 75gr AA' (renomeação) não vai
    assert {p["nome"] for p in plano["_pulados"]} == {"ap 75gr", "ap 75gr AA"}


def test_codigos_que_coexistem_nao_sao_renomeacao():
    # Cores: numeração diferente entre OS e Papelaria, mas os nomes coexistem nas bases.
    os_ = [{"Cod": 0, "Cor": "Azul"}, {"Cod": 6, "Cor": "Relev Seco"}, {"Cod": 7, "Cor": "Pantone"}]
    pap = [{"Cod": 0, "Cor": "Sem Cor"}, {"Cod": 2, "Cor": "Azul"}, {"Cod": 6, "Cor": "Pantone"}]
    dados = _bases(tabCores={"os_atual": os_, "os_antiga": os_, "papelaria": pap, "papelaria_antiga": pap})
    plano = h.planejar(dados)
    assert [i["nome"] for i in plano["papelaria"]] == ["Relev Seco"]
    assert [i["nome"] for i in plano["os_atual"]] == ["Sem Cor"]


def test_montar_linha_codigo_proprio_e_proxsetor_zerado():
    origem = {"Setor": "Correspondência", "SetorSeq": 2, "ProxSetor": 5, "Extra": 1}
    nova = h.montar_linha("tabSetor", origem, ["Setor", "SetorSeq", "ProxSetor"], 22)
    assert nova == {"Setor": "Correspondência", "SetorSeq": 22, "ProxSetor": 0}
    sit = {"Situacao": "Gravação Ext. Concluída", "Seq": 2, "ProxSit": 3, "Ocultar": False}
    assert h.montar_linha("tabSituacao", sit, list(sit), None) == sit


def test_verificar_detecta_alteracao_e_aceita_inclusao():
    antes = {b: _vazio() for b in BASES}
    antes["papelaria"]["tabMaquinas"] = [{"Maquina": "Komori", "Seq": 2}]
    depois = {b: _vazio() for b in BASES}
    depois["papelaria"]["tabMaquinas"] = [{"Maquina": "Komori", "Seq": 2}, {"Maquina": "Komori/PM52", "Seq": 2}]
    ins = {"papelaria": [{"tabela": "tabMaquinas", "linha": {"Maquina": "Komori/PM52", "Seq": 2}}]}
    assert h.verificar(antes, depois, ins) == []
    depois["papelaria"]["tabMaquinas"][0] = {"Maquina": "Komori", "Seq": 1}
    assert any("linha antiga alterada" in p for p in h.verificar(antes, depois, ins))


def test_consultas_do_access_so_ganham_itens():
    antes = {k: ["A", "B"] for k in h.CONSULTAS_ACCESS}
    depois = {k: ["A", "B", "C"] for k in h.CONSULTAS_ACCESS}
    assert h.comparar_consultas(antes, depois) == []
    depois["comboSetor"] = ["C", "A", "B"]
    assert h.comparar_consultas(antes, depois) == ["comboSetor: posições dos setores existentes mudaram"]
