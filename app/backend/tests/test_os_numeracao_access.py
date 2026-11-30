"""OS nova/duplicada como o Access: numeração MySQL+MDB, colisão no MDB, padrões e CalcCor."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from os_calc_fields import CALC_COR_MAX, compute_detalhes_calc_fields
from routers import mdb_writer
from routers.os_routes import SaveOSRequest, aplicar_padroes_access
from services import os_numeracao
from services.os_duplicate_service import nota_repeticao
from services.os_numeracao import proximo_numero_os


def _consulta(max_id=None, ocupados=()):
    """Simula o MySQL: MAX da faixa e números já usados."""
    chamadas = []

    def consultar(sql, params):
        chamadas.append((sql, params))
        if "MAX(NroProtocolo)" in sql:
            return {"max_id": max_id}
        if "SELECT 1" in sql:
            return {"ok": 1} if params[0] in ocupados else None
        raise AssertionError(sql)

    consultar.chamadas = chamadas
    return consultar


class TestProximoNumero:
    def test_usa_o_maior_entre_mysql_e_mdb(self):
        assert proximo_numero_os(_consulta(120), 2026, False, mdb=(130, False)) == (131, False)
        assert proximo_numero_os(_consulta(140), 2026, False, mdb=(130, False)) == (141, False)

    def test_mdb_indisponivel_segue_so_com_mysql(self):
        assert proximo_numero_os(_consulta(120), 2026, False, mdb=None) == (121, False)

    def test_papelaria_comeca_em_5001(self):
        assert proximo_numero_os(_consulta(None), 2026, True, mdb=(0, False)) == (5001, False)
        # OS 5000 antiga da Web não puxa a faixa para baixo
        assert proximo_numero_os(_consulta(5000), 2026, True, mdb=None) == (5001, False)
        assert proximo_numero_os(_consulta(5010), 2026, True, mdb=(5020, False)) == (5021, False)

    def test_normal_comeca_em_1(self):
        assert proximo_numero_os(_consulta(None), 2027, False, mdb=(0, False)) == (1, False)

    def test_faixa_normal_filtra_menor_que_5000(self):
        consultar = _consulta(10)
        proximo_numero_os(consultar, 2026, False, mdb=None)
        assert "NroProtocolo < 5000" in consultar.chamadas[0][0]
        consultar = _consulta(5010)
        proximo_numero_os(consultar, 2026, True, mdb=None)
        assert "NroProtocolo >= 5000" in consultar.chamadas[0][0]

    def test_sugestao_livre_nos_dois_e_aceita(self):
        assert proximo_numero_os(_consulta(120), 2026, False, 121, mdb=(120, False)) == (121, True)

    def test_sugestao_ja_usada_no_access_e_trocada(self):
        assert proximo_numero_os(_consulta(120), 2026, False, 121, mdb=(121, True)) == (122, False)

    def test_sugestao_ja_usada_no_mysql_e_trocada(self):
        assert proximo_numero_os(
            _consulta(121, ocupados=(121,)), 2026, False, 121, mdb=(120, False)
        ) == (122, False)

    def test_sugestao_5000_na_papelaria_nao_e_aceita(self):
        assert proximo_numero_os(_consulta(None), 2026, True, 5000, mdb=(0, False)) == (5001, False)

    def test_consulta_mdb_quando_nao_informado(self, monkeypatch):
        monkeypatch.setattr(os_numeracao, "consultar_mdb", lambda ano, pap, sug=None: (300, False))
        assert proximo_numero_os(_consulta(120), 2026, False) == (301, False)


class TestMdbNumeracao:
    def test_escrita_desligada_retorna_none(self, monkeypatch):
        monkeypatch.setattr(mdb_writer.config_manager, "is_mdb_write_enabled", lambda: False)
        assert mdb_writer.mdb_numeracao_os(2026, False) is None

    def test_erro_de_conexao_retorna_none(self, monkeypatch):
        monkeypatch.setattr(mdb_writer.config_manager, "is_mdb_write_enabled", lambda: True)

        def _falha(_nro):
            raise RuntimeError("MDB indisponível")

        monkeypatch.setattr(mdb_writer, "get_connection", _falha)
        assert mdb_writer.mdb_numeracao_os(2026, True, 5001) is None

    def test_le_maximo_e_existencia(self, monkeypatch):
        monkeypatch.setattr(mdb_writer.config_manager, "is_mdb_write_enabled", lambda: True)
        usados = []

        class _Cur:
            def execute(self, sql, params):
                self.sql = sql

            def fetchone(self):
                return (5020,) if "MAX" in self.sql else (1,)

        class _Conn:
            def cursor(self):
                return _Cur()

            def close(self):
                pass

        def _conn(nro):
            usados.append(nro)
            return _Conn()

        monkeypatch.setattr(mdb_writer, "get_connection", _conn)
        assert mdb_writer.mdb_numeracao_os(2026, True, 5020) == (5020, True)
        assert usados == [5001]


class TestColisaoNoMdb:
    def _rodar(self, monkeypatch, existente):
        gravados = []
        monkeypatch.setattr(mdb_writer, "get_mdb_path", lambda nro: "x.mdb")
        monkeypatch.setattr(mdb_writer, "_fetch_protocolo_row", lambda cur, nro, ano: existente)
        monkeypatch.setattr(mdb_writer, "_ensure_os_lookups", lambda *a, **k: None)
        monkeypatch.setattr(mdb_writer, "prepare_os_protocol_params", lambda row: row)
        monkeypatch.setattr(mdb_writer, "prepare_os_detalhes_params", lambda row: row)
        monkeypatch.setattr(mdb_writer, "_write_protocolo", lambda *a, **k: gravados.append("proto"))
        monkeypatch.setattr(mdb_writer, "_write_detalhes", lambda *a, **k: gravados.append("det"))
        web = {"NomeUsuario": "Fulano", "CategoriaLink": "Deputado", "DataEntrada": date(2026, 11, 30)}
        mdb_writer._write_os_to_mdb_cursor(
            object(), 121, 2026, [web], {}, sync_andamentos=False, cod_statuses=None, nova_os=True
        )
        return gravados

    def test_outra_os_no_access_nao_e_tocada(self, monkeypatch):
        outra = {"NomeUsuario": "Beltrano", "CategoriaLink": "Órgão", "DataEntrada": date(2026, 11, 29)}
        assert self._rodar(monkeypatch, outra) == []

    def test_mesma_os_regravada(self, monkeypatch):
        mesma = {
            "NomeUsuario": " fulano ",
            "CategoriaLink": "Deputado",
            "DataEntrada": datetime(2026, 11, 30, 0, 0),
        }
        assert self._rodar(monkeypatch, mesma) == ["proto", "det"]

    def test_numero_livre_grava(self, monkeypatch):
        assert self._rodar(monkeypatch, None) == ["proto", "det"]


class TestPadroesAccess:
    def test_os_nova_recebe_padroes(self):
        data = SaveOSRequest()
        aplicar_padroes_access(data, nova_os=True)
        assert data.EntregaFormaLink == "Entreg. na SEDIR IV"
        assert data.TipoPublicacaoLink == "Ignorado"
        assert data.MaquinaLink == "Ignorada"
        assert data.ModelosArq == "1"

    def test_valores_informados_sao_mantidos(self):
        data = SaveOSRequest(
            EntregaFormaLink="Retirada", TipoPublicacaoLink="Livro", MaquinaLink="Xerox", ModelosArq="3"
        )
        aplicar_padroes_access(data, nova_os=True)
        assert (data.EntregaFormaLink, data.TipoPublicacaoLink, data.MaquinaLink, data.ModelosArq) == (
            "Retirada", "Livro", "Xerox", "3",
        )

    def test_edicao_nao_preenche_listas_mas_corrige_modelos(self):
        data = SaveOSRequest(ModelosArq="0")
        aplicar_padroes_access(data, nova_os=False)
        assert data.EntregaFormaLink is None and data.MaquinaLink is None
        assert data.ModelosArq == "1"


def test_nota_repeticao_como_access():
    assert nota_repeticao(123, 2026) == "Repetição da OS 123/26\r\n-------"


def test_calc_cor_cortado_em_10():
    """CalcCor é Texto(10) no Access: corta como o driver cortaria."""
    fields = compute_detalhes_calc_fields(
        calculos={"coef_a4": 1, "altura_mm": 210, "largura_mm": 297},
        techspec={"version": 1, "componentes": [{"nome": "Arquivo", "lotes": [{"paginas": 12}]}]},
        cores="ABCDEFGHIJKLMNOP",
    )
    assert fields["CalcPgs2"] == 12
    assert fields["CalcCor2"] == "ABCDEFGHIJ"
    assert CALC_COR_MAX == 10
