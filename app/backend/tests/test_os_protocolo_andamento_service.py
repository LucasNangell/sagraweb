"""Testes de gravação em tabProtocolos ao lançar andamento Entregue/Cancelado (como o Access)."""

from datetime import date, datetime
from unittest.mock import MagicMock

import pytest

from services.os_protocolo_andamento_service import (
    CRLF,
    ProtocoloEntregaInput,
    apply_protocolo_on_andamento,
    is_protocolo_andamento_situacao,
    obs_andamento,
    requires_protocolo_entrega_payload,
    texto_andamento_entregue,
)


def test_is_protocolo_andamento_situacao():
    assert is_protocolo_andamento_situacao("Entregue")
    assert is_protocolo_andamento_situacao("Cancelado")
    assert is_protocolo_andamento_situacao("Cancelada")
    assert not is_protocolo_andamento_situacao("Em Execução")


def test_requires_protocolo_entrega_payload():
    assert requires_protocolo_entrega_payload("Entregue")
    assert not requires_protocolo_entrega_payload("Cancelado")


def test_apply_cancelamento_updates_protocolo_com_data():
    cursor = MagicMock()
    apply_protocolo_on_andamento(
        cursor,
        123,
        2026,
        "Cancelado",
        obs="Motivo teste",
        ponto="918.713",
        setor="Expedição",
    )
    cursor.execute.assert_called_once()
    sql = cursor.execute.call_args[0][0]
    for col in ("CancelamentoMotivo", "CancelamentoPonto", "CancelamentoSetor", "CancelamentoData"):
        assert col in sql
    params = cursor.execute.call_args[0][1]
    assert params[0] == "Motivo teste"
    assert params[1] == "918.713"
    assert params[2] == "Expedição"
    assert params[3] == date.today()


def test_apply_cancelamento_corta_no_tamanho_do_mdb():
    cursor = MagicMock()
    apply_protocolo_on_andamento(
        cursor, 1, 2026, "Cancelado", obs="x", ponto="1234567890123", setor="S" * 30
    )
    params = cursor.execute.call_args[0][1]
    assert len(params[1]) == 9
    assert len(params[2]) == 20


def test_apply_entregue_requires_payload():
    with pytest.raises(ValueError, match="protocolo_entrega"):
        apply_protocolo_on_andamento(
            MagicMock(),
            1,
            2026,
            "Entregue",
        )


def _entrega(**kw):
    base = dict(
        data="2026-06-12",
        armazenado_em="Armário A",
        recado_com="Maria",
        entregue_para="João Silva",
        nr_ponto="918713",
        data_entrega="2026-06-13",
        entregue_por="123456",
        setor="Gabinete",
    )
    base.update(kw)
    return ProtocoloEntregaInput(**base)


def test_apply_entregue_maps_fields_sem_data_conclusao():
    cursor = MagicMock()
    apply_protocolo_on_andamento(
        cursor, 50, 2026, "Entregue", setor="Expedição", entrega=_entrega()
    )
    sql = cursor.execute.call_args[0][0]
    assert "DataConclusao" not in sql
    params = cursor.execute.call_args[0][1]
    assert params[:7] == (
        "João Silva",
        "918.713",
        date(2026, 6, 13),
        "123.456",
        "Gabinete",
        "Armário A",
        "Maria",
    )
    assert "COALESCE(%s, ArmazenadoEm)" in sql
    assert "COALESCE(%s, ContatoRecebim)" in sql


def test_apply_entregue_vazios_viram_null_e_data_padrao_hoje():
    cursor = MagicMock()
    apply_protocolo_on_andamento(
        cursor,
        50,
        2026,
        "Entregue",
        setor="Expedição",
        entrega=ProtocoloEntregaInput(entregue_por="918713"),
    )
    params = cursor.execute.call_args[0][1]
    assert params[0] is None  # RetiradaNome
    assert params[1] is None  # RetiradaPonto
    assert params[2] == date.today()  # RecebimData
    assert params[4] == "Expedição"  # setor do andamento
    assert params[5] is None and params[6] is None  # não apaga Armazenado/Recado


def test_texto_andamento_entregue_formato_access():
    texto = texto_andamento_entregue(
        _entrega(),
        "Levou as duas caixas",
        agora=datetime(2026, 11, 28, 13, 20),
    )
    assert texto == CRLF.join(
        [
            "Entregue para: João Silva",
            "Ponto: 918.713",
            "Em: 13/06/2026    13h20",
            "Entregue por: 123.456",
            "Setor: Gabinete",
            "Levou as duas caixas",
        ]
    )


def test_texto_andamento_entregue_sem_obs_termina_com_crlf():
    texto = texto_andamento_entregue(
        ProtocoloEntregaInput(entregue_por="915318", nr_ponto="921531", entregue_para="rodolfo",
                              data_entrega="2026-11-28", setor="Expedição"),
        "",
        agora=datetime(2026, 11, 28, 13, 20),
    )
    # igual ao gravado pelo Access em PROD (OS 1973/26)
    assert texto == (
        "Entregue para: rodolfo" + CRLF + "Ponto: 921.531" + CRLF + "Em: 28/11/2026    13h20"
        + CRLF + "Entregue por: 915.318" + CRLF + "Setor: Expedição" + CRLF
    )


def test_obs_andamento_outras_situacoes_mantem_hora():
    texto = obs_andamento("Em Execução", "teste")
    assert texto.endswith("teste")
    assert texto[2] == "h"


def test_obs_andamento_entregue_aceita_payload_pydantic():
    from routers.os_routes import ProtocoloEntregaPayload

    texto = obs_andamento(
        "Entregue",
        "",
        setor="SEFOC",
        entrega=ProtocoloEntregaPayload(entregue_por="881481"),
    )
    assert texto.startswith("Entregue para: " + CRLF + "Ponto: " + CRLF + "Em: ")
    assert "Entregue por: 881.481" + CRLF + "Setor: SEFOC" in texto


def test_cancelamento_data_e_motivo_vao_para_o_mdb():
    from mdb_helpers import to_mdb_field
    from routers.mdb_writer import _PROTO_ANDAMENTO_EXTRA_COLS

    assert "CancelamentoData" in _PROTO_ANDAMENTO_EXTRA_COLS
    assert to_mdb_field("CancelamentoMotivo", "linha 1\nlinha 2") == "linha 1" + CRLF + "linha 2"
