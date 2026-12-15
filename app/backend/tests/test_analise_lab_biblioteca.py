"""Biblioteca própria do Análise Lab (independente de tabProblemasPadrao)."""
from __future__ import annotations

import pytest

from services import analise_lab_biblioteca_service as bib
from services import analise_lab_providencias_service as prov


class _Cursor:
    def __init__(self, existentes=(1,), categorias=(3,)):
        self.sql: list[tuple[str, tuple]] = []
        self.lastrowid = 50
        self._existentes = set(existentes)
        self._categorias = set(categorias)
        self._ultimo = ""
        self._params: tuple = ()

    def execute(self, sql, params=()):
        self._ultimo, self._params = sql, tuple(params or ())
        self.sql.append((sql, self._params))

    def fetchone(self):
        if "FROM tabAnaliseLabProblemaCategoria" in self._ultimo:
            return {"ID": self._params[0]} if self._params[0] in self._categorias else None
        if "FROM tabAnaliseLabProblema WHERE ID" in self._ultimo:
            return {"ID": self._params[0]} if self._params[0] in self._existentes else None
        return None


@pytest.fixture
def cursor(monkeypatch):
    cur = _Cursor()
    monkeypatch.setattr(bib.db, "execute_transaction", lambda ops: [op(cur) for op in ops])
    monkeypatch.setattr(bib, "get_problema", lambda pid: {"ID": pid})
    return cur


def test_salvar_cria_problema_e_providencias_sem_tocar_na_analise(cursor):
    out = bib.salvar_problema(
        None,
        {
            "titulo": "  Sangria ausente ",
            "categoria_id": 3,
            "descricao": "<p>Sem sangria</p><script>x</script>",
            "nota_interna": "Zoom 150%",
            "resolucao_obrigatoria_padrao": True,
            "providencias": [
                {"texto": "Enviar PDF\nCom 5mm", "tipo": "cliente_corrige"},
                {"texto": "   ", "tipo": "cliente_corrige"},
                {"texto": "Autorizar a impressão", "tipo": "imprimir_como_esta", "selecionada_padrao": False},
            ],
        },
    )
    assert out == {"ID": 50}
    assert not any("tabProblemasPadrao" in s for s, _ in cursor.sql)
    insert = next(p for s, p in cursor.sql if s.startswith("INSERT INTO tabAnaliseLabProblema "))
    assert insert[0] == "Sangria ausente" and "<script>" not in (insert[2] or "")
    assert insert[5] == 1  # ResolucaoObrigatoriaPadrao
    provs = [p for s, p in cursor.sql if "INSERT INTO tabAnaliseLabProblemaProvidencia" in s]
    assert provs == [
        (50, 0, "Enviar PDF\nCom 5mm", "cliente_corrige", 1),
        (50, 1, "Autorizar a impressão", "imprimir_como_esta", 0),
    ]


def test_salvar_valida_tipo_titulo_categoria_e_existencia(cursor):
    with pytest.raises(ValueError, match="Título"):
        bib.salvar_problema(None, {"titulo": " "})
    with pytest.raises(ValueError, match="Tipo"):
        bib.salvar_problema(None, {"titulo": "X", "providencias": [{"texto": "a", "tipo": "livre"}]})
    with pytest.raises(ValueError, match="Categoria"):
        bib.salvar_problema(None, {"titulo": "X", "categoria_id": 99})
    with pytest.raises(LookupError):
        bib.salvar_problema(404, {"titulo": "X"})


def test_desativar_nunca_apaga(monkeypatch):
    chamadas = []

    def fake(sql, params=None):
        chamadas.append(sql)
        return [{"ID": 1}] if sql.startswith("SELECT") else None

    monkeypatch.setattr(bib.db, "execute_query", fake)
    bib.desativar_problema(1)
    assert any("SET Ativo = 0" in s for s in chamadas)
    assert not any(s.lstrip().upper().startswith("DELETE") for s in chamadas)


def test_projecao_do_item_gera_ou_entre_opcoes_e_mantem_tipo():
    html = prov.build_providencias_html(
        [
            {"texto": "Enviar PDF\nCom sangria; ou", "selecionada": True},
            {"texto": "Não usar", "selecionada": False},
            {"texto": "Autorizar a impressão", "selecionada": True},
        ]
    )
    assert html.count('class="action-item"') == 2
    assert "Enviar PDF<br>\nCom sangria; ou</li>" in html  # sem «; ou» duplicado
    assert html.endswith("Autorizar a impressão</li></ul>")
    assert prov._tipo_valido("grafica_ajusta") == "grafica_ajusta"
    assert prov._tipo_valido("qualquer") == prov.TIPO_LIVRE
    # O parser do item lê de volta as mesmas opções, com os passos em linhas.
    assert [prov.sem_ou_final(t) for t in prov.parse_providencias_from_html(html)] == [
        "Enviar PDF\nCom sangria",
        "Autorizar a impressão",
    ]
