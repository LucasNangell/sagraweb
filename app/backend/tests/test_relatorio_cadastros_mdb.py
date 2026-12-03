"""Relatório da Fase 0 (scripts/relatorio_cadastros_mdb.py) — funções puras, sem MDB nem MySQL."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "relatorio_cadastros_mdb", ROOT / "scripts" / "relatorio_cadastros_mdb.py"
)
rel = importlib.util.module_from_spec(_spec)
sys.modules["relatorio_cadastros_mdb"] = rel
_spec.loader.exec_module(rel)


def _lista(categoria):
    return next(lst for lst in rel.LISTAS if lst.categoria == categoria)


def test_chave_compara_como_o_access():
    assert rel.chave("  SEDIR ") == rel.chave("sedir")
    assert rel.chave("Grav.  Externa") == "grav. externa"


def test_problemas_texto():
    assert rel.problemas_texto("Komori", 20) == []
    assert "espaço nas pontas" in rel.problemas_texto("SEDIR ", 20)
    assert any("passa de 16" in p for p in rel.problemas_texto("Policromia/Pantone X", 16))
    assert any("VBA" in p for p in rel.problemas_texto("D'Ávila", 50))
    assert "caractere fora do cp1252" in rel.problemas_texto("≥ 90gr", 20)


def test_presenca_aponta_faltas_e_grafias():
    nomes = {
        "os_atual": ["Arquivo", "Correspondência", "SEDIR"],
        "papelaria_antiga": ["Arquivo", "sedir"],
        "os_antiga": ["Arquivo", "Correspondência", "SEDIR"],
    }
    res = {p["valor"]: p for p in rel.presenca(nomes)}
    assert "Arquivo" not in res
    assert res["Correspondência"]["falta"] == ["papelaria_antiga"]
    sedir = res["SEDIR"]
    assert sedir["falta"] == []
    assert sedir["grafias"] == {"SEDIR": ["os_atual", "os_antiga"], "sedir": ["papelaria_antiga"]}


def test_conflitos_codigo_ignora_mesmo_nome():
    linhas = {
        "os_atual": [{"Cod": 0, "Cor": "Azul"}, {"Cod": 1, "Cor": "Preto"}],
        "papelaria": [{"Cod": 0, "Cor": "Sem Cor"}, {"Cod": 1.0, "Cor": "preto "}],
    }
    res = rel.conflitos_codigo(linhas, "Cod", "Cor")
    assert [c["codigo"] for c in res] == ["0"]
    assert res[0]["nomes"] == {"Azul": ["os_atual"], "Sem Cor": ["papelaria"]}


def test_catalogo_vs_mdb():
    nomes = {"os_atual": ["Recebido"], "os_antiga": ["Recebido"]}
    catalogo = [
        {"Rotulo": "Recebido", "Ativo": 1, "Origem": "catalog"},
        {"Rotulo": "Grav. Concluída", "Ativo": 1, "Origem": "catalog"},
    ]
    res = rel.catalogo_vs_mdb(catalogo, nomes, 50)
    assert [c["rotulo"] for c in res] == ["Grav. Concluída"]
    assert res[0]["falta"] == ["os_atual", "os_antiga"]


def test_uso_fora_do_mdb_sugere_grafia():
    nomes = {"os_atual": ["SEDIR", "SEFOC"]}
    usados = [
        {"valor": "SEFOC", "qtd": 900, "ultimo_ano": 2026},
        {"valor": "SEDIR ", "qtd": 3, "ultimo_ano": 2024},
        {"valor": "SEFOC/GRAV", "qtd": 40, "ultimo_ano": 2025},
        {"valor": None, "qtd": 5},
    ]
    res = rel.uso_fora_do_mdb(usados, nomes)
    assert [u["valor"] for u in res] == ["SEFOC/GRAV", "SEDIR "]
    assert res[1]["proximo"] == "SEDIR"
    assert res[0]["proximo"] is None


def test_analisar_e_markdown_completo():
    setor = _lista("setor")
    linhas = {
        "os_atual": [{"Setor": "Arquivo", "SetorSeq": 1}, {"Setor": "Correspondência", "SetorSeq": 2}],
        "papelaria_antiga": [{"Setor": "Arquivo", "SetorSeq": 1}],
        "os_antiga": [{"Setor": "Arquivo", "SetorSeq": 1}, {"Setor": "Correspondência", "SetorSeq": 2}],
    }
    r = rel.analisar(
        setor, linhas,
        [{"Rotulo": "Gravação Externa", "Ativo": 0, "Origem": "catalog"}],
        [{"valor": "SEFOC/GRAV", "qtd": 40, "ultimo_ano": 2025}],
    )
    assert r["presenca"][0]["falta"] == ["papelaria_antiga"]
    assert r["conflitos_codigo"] == []

    meta = {"gerado_em": "03/12/2026 10:00", "mysql": True,
            "bases": {b: {"copia": f"{b}.mdb"} for b in linhas}}
    relacoes = {b: [{"pai": "tabSetor", "filho": "tabAndamento", "campos": [["Setor", "SetorLink"]],
                     "impoe_ri": True, "cascata_update": True, "cascata_delete": False}] for b in linhas}
    md = rel.montar_markdown(meta, [r], relacoes)
    assert "## Decisões pendentes" in md
    assert "| `Correspondência` | OS Atual, OS AntigaCore | Papelaria Antiga |" in md
    assert "RI + cascata update" in md
    assert "`SEFOC/GRAV` | 40 | 2025" in md
    assert "Gravação Externa" in md


def test_decisoes_nao_pede_nada_quando_tudo_igual():
    lst = _lista("categoria")
    linhas = {b: [{"Categoria": "Deputado"}] for b, _ in rel.BASES}
    r = rel.analisar(lst, linhas, [], [{"valor": "Deputado", "qtd": 10, "ultimo_ano": 2026}])
    assert rel.decisoes([r]) == []


def test_variacao_de_grafia_nao_vira_decisao():
    setor = _lista("setor")
    linhas = {b: [{"Setor": "SEDIR", "SetorSeq": 13}] for b, _ in rel.BASES}
    r = rel.analisar(setor, linhas, [], [{"valor": "SEDIR ", "qtd": 3005, "ultimo_ano": 2026},
                                         {"valor": "SEFOC/GRAV", "qtd": 1, "ultimo_ano": 2012}])
    itens = rel.decisoes([r])
    assert len(itens) == 1 and "1 valor(es)" in itens[0]
    md = rel.montar_markdown({"gerado_em": "x", "bases": {}}, [r], None)
    assert "Variações de maiúscula/espaço" in md and "`'SEDIR '` | 3005 | 2026 | `SEDIR`" in md


def test_renomeacao_nao_vira_sugestao_de_incluir():
    papel = _lista("papel")
    linhas = {
        "os_atual": [{"CodPapel": 1, "Papel": "ap 75gr"}],
        "os_antiga": [{"CodPapel": 1, "Papel": "ap 75gr AA"}],
    }
    r = rel.analisar(papel, linhas, None, None)
    assert all(p["renomeacao"] for p in r["presenca"])
    assert not any("incluir" in i for i in rel.decisoes([r]))
    md = rel.montar_markdown({"gerado_em": "x", "bases": {}}, [r], None)
    assert "Renomeações no Access" in md and "Faltando em alguma base" not in md
