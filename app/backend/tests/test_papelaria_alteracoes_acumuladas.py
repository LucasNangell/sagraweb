"""
Alterações do cliente acumuladas até a aprovação da prova: o que ele pediu na
prova 1 não se perde quando pede outra coisa na prova 2, e o andamento
«Alterar Prova N» descreve o texto correto de cada campo.
"""
from __future__ import annotations

import json


def _token(id_, aprovado, campos=None, versao="1", job_id=None, obs=None):
    return {
        "ID": id_,
        "Aprovado": aprovado,
        "AlteracoesJson": (
            json.dumps(
                {"campos": campos, "observacao_cliente": obs or "", "versao": versao, "job_id": job_id, "modelo_id": 7}
            )
            if campos is not None
            else None
        ),
        "Versao": versao,
        "Observacao": obs,
        "JobIdPapelaria": job_id,
        "DataResposta": None,
    }


def test_ciclo_os_depende_do_produto_de_papelaria(monkeypatch):
    from services import proof_papelaria_service as svc

    monkeypatch.setattr("services.papelaria_models_service.is_papelaria_os_by_product", lambda ano, nro: nro == 123)
    monkeypatch.setattr(svc.db, "execute_query", lambda *_: [_token(1, 0, {"nome": "Ana"})])
    assert svc.load_cliente_alteracoes_ciclo(2026, 123)[0]["campos"] == {"nome": "Ana"}
    assert svc.load_cliente_alteracoes_ciclo(2026, 124) == []


def test_ciclo_comeca_depois_da_ultima_aprovacao(monkeypatch):
    from services import proof_papelaria_service as svc

    rows = [
        _token(1, 0, {"nome": "Velho"}, versao="1", job_id=10),
        _token(2, 1, None, versao="2"),
        _token(3, 0, {"nome": "Ana"}, versao="3", job_id=30),
        _token(4, 0, {"fone": "3215"}, versao="4", job_id=40, obs="Trocar fone"),
    ]
    monkeypatch.setattr(svc.db, "execute_query", lambda sql, params=None: rows)

    rodadas = svc.load_cliente_alteracoes_ciclo(2026, 6100)
    assert [r["versao"] for r in rodadas] == ["3", "4"]

    alt = svc.load_cliente_alteracao_prova(2026, 6100)
    # Campos de todas as rodadas; dados de controle da última.
    assert alt["campos"] == {"nome": "Ana", "fone": "3215"}
    assert alt["versao"] == "4" and alt["job_id"] == 40
    assert alt["observacao_cliente"] == "Trocar fone"
    assert len(alt["rodadas"]) == 2


def test_aprovacao_encerra_o_ciclo(monkeypatch):
    from services import proof_papelaria_service as svc

    rows = [_token(1, 0, {"nome": "Ana"}, job_id=10), _token(2, 1, None, versao="2")]
    monkeypatch.setattr(svc.db, "execute_query", lambda sql, params=None: rows)
    assert svc.load_cliente_alteracao_prova(2026, 6100) is None


def _jobs(monkeypatch, jobs):
    from services import papelaria_models_service as svc

    monkeypatch.setattr(svc, "_dados_do_job", lambda job_id: {"id": job_id, "dados": jobs.get(job_id, {})})


def test_acumula_rodadas_mantendo_o_valor_original(monkeypatch):
    from services import papelaria_models_service as svc

    _jobs(
        monkeypatch,
        {
            10: {"nome": "Ana", "fone": "1111"},
            20: {"nome": "Ana Maria", "fone": "1111"},
        },
    )
    rodadas = [
        {"versao": "1", "job_id": 10, "campos": {"nome": "Ana Maria"}},
        {"versao": "2", "job_id": 20, "campos": {"nome": "Ana Maria", "fone": "2222"}},
    ]
    acum = svc.acumular_alteracoes_cliente(rodadas)
    assert {c["key"]: (c["antes"], c["depois"], c["versao"]) for c in acum["campos"]} == {
        "nome": ("Ana", "Ana Maria", "1"),
        "fone": ("1111", "2222", "2"),
    }
    assert [len(r["campos_alterados"]) for r in acum["rodadas"]] == [1, 1]


def test_mesma_informacao_alterada_de_novo_vale_a_mais_nova(monkeypatch):
    from services import papelaria_models_service as svc

    _jobs(monkeypatch, {10: {"nome": "Ana"}, 20: {"nome": "Ana Maria"}})
    acum = svc.acumular_alteracoes_cliente(
        [
            {"versao": "1", "job_id": 10, "campos": {"nome": "Ana Maria"}},
            {"versao": "2", "job_id": 20, "campos": {"nome": "Ana M. Souza"}},
        ]
    )
    assert acum["campos"] == [{"key": "nome", "antes": "Ana", "depois": "Ana M. Souza", "versao": "2"}]


def test_cliente_voltou_ao_original_sai_da_lista(monkeypatch):
    from services import papelaria_models_service as svc

    _jobs(monkeypatch, {10: {"nome": "Ana"}, 20: {"nome": "Ana Maria"}})
    acum = svc.acumular_alteracoes_cliente(
        [
            {"versao": "1", "job_id": 10, "campos": {"nome": "Ana Maria"}},
            {"versao": "2", "job_id": 20, "campos": {"nome": "Ana"}},
        ]
    )
    assert acum["campos"] == []


def test_aplicar_recupera_o_que_se_perdeu_e_respeita_o_operador():
    from services import papelaria_models_service as svc

    acum = {
        "campos": [
            {"key": "nome", "antes": "Ana", "depois": "Ana Maria", "versao": "1"},
            {"key": "cargo", "antes": "Deputada", "depois": "Líder", "versao": "1"},
        ],
        "textos": [{"chave": "7:1:FONE", "marcador": "FONE", "antes": "1111", "depois": "2222", "versao": "1"}],
    }
    # Prova 2 voltou o nome ao original (perdido) e o operador mudou o cargo.
    base = {"nome": "Ana", "cargo": "Vice-líder", "__textos": json.dumps({})}
    out = svc.aplicar_alteracoes_acumuladas(base, acum)
    assert out["nome"] == "Ana Maria"
    assert out["cargo"] == "Vice-líder"
    assert json.loads(out["__textos"]) == {"7:1:FONE": "2222"}


def test_aplicar_com_pedido_em_aberto_usa_a_ultima_rodada_inteira():
    from services import papelaria_models_service as svc

    acum = {"campos": [{"key": "nome", "antes": "Ana", "depois": "Ana M.", "versao": "2"}], "textos": []}
    out = svc.aplicar_alteracoes_acumuladas(
        {"nome": "Ana Maria"}, acum, ultima_rodada={"nome": "Ana M."}
    )
    assert out["nome"] == "Ana M."


def test_descricao_do_andamento_lista_o_texto_correto_de_cada_campo():
    from services.proof_papelaria_service import descrever_alteracao_cliente

    texto = descrever_alteracao_cliente(
        versao="2",
        resumo={
            "campos": [{"key": "nome_deputado", "antes": "Ana", "depois": "Ana Maria"}],
            "textos": [
                {"chave": "7:1:FONE", "marcador": "FONE", "antes": "**Tel.:** 1111", "depois": "**Tel.:** 2222"},
                {"chave": "7:1:SITE", "marcador": "SITE", "antes": "ana.com", "depois": ""},
            ],
            "redes": [{"chave": "instagram", "rede": "Instagram", "antes": "", "depois": "@ana"}],
        },
        observacao="Aumentar a logo",
        rotulos={"nome_deputado": "Nome"},
    )
    linhas = texto.split("\n")
    assert linhas[0] == "Alterar Prova 2"
    assert '- Nome: de "Ana" para "Ana Maria"' in linhas
    assert '- FONE: de "Tel.: 1111" para "Tel.: 2222"' in linhas
    assert '- SITE: remover "ana.com"' in linhas
    assert '- Instagram: incluir "@ana"' in linhas
    assert linhas[-1] == "Observação do cliente: Aumentar a logo"


def test_descricao_longa_e_cortada():
    from services.proof_papelaria_service import _OBS_ANDAMENTO_MAX, descrever_alteracao_cliente

    campos = [{"key": f"c{i}", "antes": "x" * 80, "depois": "y" * 80} for i in range(60)]
    texto = descrever_alteracao_cliente(versao="1", resumo={"campos": campos})
    assert len(texto) <= _OBS_ANDAMENTO_MAX
    assert texto.endswith("(lista completa na página Papelaria)")


def test_texto_livre_que_virou_campo_sai_da_soma(monkeypatch):
    from services import papelaria_models_service as svc

    _jobs(
        monkeypatch,
        {
            10: {"fone": "1111"},
            # A prova 2 recebeu o texto livre da rodada 1.
            20: {"fone": "1111", "__textos": json.dumps({"7:1:FONE": "Fone 2222"})},
        },
    )
    acum = svc.acumular_alteracoes_cliente(
        [
            {"versao": "1", "job_id": 10, "campos": {"__textos": json.dumps({"7:1:FONE": "Fone 2222"})}},
            # Na prova 2 o cliente refez a edição como valor do campo.
            {"versao": "2", "job_id": 20, "campos": {"fone": "3333", "__textos": "{}"}},
        ]
    )
    assert acum["textos"] == []
    assert acum["campos"] == [{"key": "fone", "antes": "1111", "depois": "3333", "versao": "2"}]


def test_texto_livre_perdido_pela_prova_seguinte_continua(monkeypatch):
    from services import papelaria_models_service as svc

    _jobs(monkeypatch, {10: {}, 20: {}})
    acum = svc.acumular_alteracoes_cliente(
        [
            {"versao": "1", "job_id": 10, "campos": {"__textos": json.dumps({"7:1:FONE": "Fone 2222"})}},
            {"versao": "2", "job_id": 20, "campos": {"__textos": "{}", "nome": "Ana"}},
        ]
    )
    assert [t["chave"] for t in acum["textos"]] == ["7:1:FONE"]


def test_descricao_sem_rotulo_do_modelo_usa_nome_legivel():
    from services.proof_papelaria_service import descrever_alteracao_cliente

    texto = descrever_alteracao_cliente(
        versao="1",
        resumo={"campos": [{"key": "uf", "antes": "CE", "depois": "MG"}, {"key": "gabinete", "antes": "597", "depois": "697"}]},
    )
    assert '- UF: de "CE" para "MG"' in texto
    assert '- Gabinete: de "597" para "697"' in texto
