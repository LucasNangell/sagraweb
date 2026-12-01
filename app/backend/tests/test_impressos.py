"""Impressos do Access (Guia SECOG/SEDIR, Checklist, Bonecas Ficha/RS)."""

import datetime as dt
import re
from unittest.mock import MagicMock, patch

import pytest

from services import impressos_service as svc
from services.impressos_service import (
    ImpressoError,
    Texto,
    as_bool,
    cota_ficha_boneca,
    cota_rs_boneca,
    fmt_cs,
    fmt_decimal,
    fmt_milhar,
    fmt_ramal,
    gerar_impresso,
    observ_com_insumos,
    pagina_boneca_ficha,
    pagina_boneca_rs,
    pagina_checklist,
    paginas_guia,
    paginas_rs_boneca,
    parse_lista_os,
)

AGORA = dt.datetime(2026, 12, 1, 14, 5, 9)


def os_row(**over):
    row = {
        "NroProtocolo": 1926, "AnoProtocolo": 2026, "DataEntrada": dt.date(2026, 11, 24),
        "ProcessoSolicit": None, "CSnro": None, "CategoriaLink": "Deputado",
        "CodigoRequisic": "31272", "NomeUsuario": "ZE ADRIANO", "OrgInteressado": None,
        "SiglaOrgao": "LID", "Titular": "Titular X", "GabSalaUsuario": "301",
        "RamalUsuario": 55301, "ContatoTrab": "Evaldo", "ResponsavelGrafLink": None,
        "EntregaFormaLink": "Entreg. na SEDIR IV", "EntregPrazoLink": "Normal",
        "EntregData": None, "EntregPeriodo": None, "CotaRepro": 30000, "CotaCartao": None,
        "DebitarCGRAF": "0", "ElemGrafBrasao": "0", "ElemGrafTimbre": "1",
        "ElemGrafArteGab": "0", "ElemGrafAssinatura": "0", "ElemGrafCarimbo": None,
        "InsumosFornecidos": None, "MaterialFornecido": "0", "ModeloDobra": "1",
        "Fotolito": "0", "ProvaImpressa": "0", "TipoPublicacaoLink": "Informativo",
        "Titulo": "REAPROVEITAR", "MaquinaLink": "Ignorada", "Pags": 8, "Tiragem": 3750,
        "CotaTotal": 30000, "FormatoLink": "A4", "PapelLink": "ap 90gr",
        "PapelDescricao": None, "FrenteVerso": "1", "Cores": "Policromia",
        "CoresDescricao": None, "DescAcabamento": "- Refile", "Observ": None, "ModelosArq": 1,
    }
    row.update(over)
    return row


def textos(pagina):
    return [e.valor for e in pagina.elementos if isinstance(e, Texto)]


def texto_em(pagina, left, top):
    return [e.valor for e in pagina.elementos if isinstance(e, Texto) and (e.left, e.top) == (left, top)]


class FakeDb:
    def __init__(self, protocolos, midias=(), andamentos=()):
        self.protocolos = protocolos
        self.midias = list(midias)
        self.andamentos = list(andamentos)
        self.queries = []

    def execute_query(self, sql, params=()):
        self.queries.append((sql, params))
        pares = [(params[i], params[i + 1]) for i in range(0, len(params), 2)]
        if "FROM tabMidiaDigital" in sql:
            return [m for m in self.midias if (m["nro"], m["ano"]) in pares]
        if "FROM tabProtocolos p LEFT JOIN tabAndamento" in sql:
            out = []
            for r in sorted(self.protocolos, key=lambda r: (r["AnoProtocolo"], r["NroProtocolo"])):
                if (r["NroProtocolo"], r["AnoProtocolo"]) in pares:
                    setor = next((a["SetorLink"] for a in self.andamentos
                                  if (a["nro"], a["ano"]) == (r["NroProtocolo"], r["AnoProtocolo"])), None)
                    out.append({**r, "SetorLink": setor})
            return out
        return [r for r in self.protocolos if (r["NroProtocolo"], r["AnoProtocolo"]) in pares]


class TestFormatos:
    def test_milhar_como_access(self):
        assert fmt_milhar(3750) == "3.750"
        assert fmt_milhar(0) == "" and fmt_milhar(None) == ""
        assert fmt_milhar(2.5) == "3"
        assert fmt_milhar(0.25) == ""

    def test_decimal(self):
        assert fmt_decimal(12.5) == "12,5"
        assert fmt_decimal(1234.567) == "1.234,57"
        assert fmt_decimal(8) == "8"

    def test_cs_e_ramal(self):
        assert fmt_cs("008432026", zeros_esquerda=False) == "843/2026"
        assert fmt_cs("008432026", zeros_esquerda=True) == "00843/2026"
        assert fmt_cs("843/2026", zeros_esquerda=True) == "843/2026"
        assert fmt_cs(None, zeros_esquerda=True) == ""
        assert fmt_ramal(55301) == "5-5301"
        assert fmt_ramal("3215") == "3215"

    def test_bool_do_mysql(self):
        assert as_bool("1") and as_bool(-1) and as_bool(True)
        assert not as_bool("0") and not as_bool(None) and not as_bool("")


class TestParse:
    def test_lista_sem_repetir(self):
        assert parse_lista_os(["2026-1932,2026-1933", "2026/1932"]) == [(1932, 2026), (1933, 2026)]

    @pytest.mark.parametrize("valor", [[], ["x"], ["2026-"], ["12-5"]])
    def test_invalidas(self, valor):
        with pytest.raises(ImpressoError) as exc:
            parse_lista_os(valor)
        assert exc.value.status_code == 400

    def test_limite(self):
        with pytest.raises(ImpressoError):
            parse_lista_os([f"2026-{i}" for i in range(1, svc.MAX_OS_POR_IMPRESSO + 2)])


class TestRegrasRsBoneca:
    def test_cota_por_exemplar(self):
        assert cota_rs_boneca(os_row(CotaRepro=30000, Tiragem=3750)) == 8
        assert paginas_rs_boneca(8.0) == "8"
        assert paginas_rs_boneca(2.5) == "2,5"

    def test_cota_de_cartao(self):
        # Round(CotaTotal - CotaRepro) / 4, depois / Tiragem
        r = os_row(CotaCartao=100, CotaTotal=1000, CotaRepro=200, Tiragem=50)
        assert cota_rs_boneca(r) == 4.0
        assert cota_rs_boneca(os_row(CotaRepro=None)) is None
        assert cota_rs_boneca(os_row(Tiragem=0)) is None

    def test_deputado_sem_debitar(self):
        p = pagina_boneca_rs(os_row())
        t = textos(p)
        assert "Dep.:" in t and "Gab.:" in t
        assert "ZE ADRIANO" in t and "31272" in t  # rotNomeUsuario / rotCodRS
        assert "Contador CGRAF" not in t and "Solicitante:" not in t and "Dep." not in t
        assert texto_em(p, 1288, 5865) == ["1926"] and texto_em(p, 2128, 5865) == ["26"]
        assert texto_em(p, 2068, 2805) == ["1"]
        assert texto_em(p, 853, 2805) == ["8"] and texto_em(p, 3798, 2834) == ["8"]

    def test_debitar_cgraf_usa_contador(self):
        t = textos(pagina_boneca_rs(os_row(DebitarCGRAF="1")))
        assert "Contador CGRAF" in t and "30272" in t and "Solicitante:" in t
        assert "Órgão:" in t and "Sigla:" in t and "Dep." in t
        assert "31272" not in t

    def test_processo_e_cs(self):
        t = textos(pagina_boneca_rs(os_row(ProcessoSolicit="017578552026")))
        assert "Processo:" in t and "017578552026" in t
        p = pagina_boneca_rs(os_row(CSnro="008432026"))
        assert "CS:" in textos(p)
        assert texto_em(p, 3015, 5430) == ["00843/2026"]

    def test_papelaria_oculta_numero(self):
        p = pagina_boneca_rs(os_row(NroProtocolo=6292))
        t = textos(p)
        assert "PAPELARIA OFICIAL" in t and "6292" not in t
        assert texto_em(p, 3853, 1380) == []

    def test_categorias(self):
        assert "Órgão:" in textos(pagina_boneca_rs(os_row(CategoriaLink="Mesa")))
        t = textos(pagina_boneca_rs(os_row(CategoriaLink="Orgao")))
        assert "Sigla:" in t and "Órgão:" in t


class TestRegrasFichaBoneca:
    def test_campos_basicos(self):
        p = pagina_boneca_ficha(os_row())
        t = textos(p)
        assert texto_em(p, 6225, 555) == ["01926"] and texto_em(p, 7110, 555) == ["26"]
        assert texto_em(p, 6120, 1215) == ["1"]  # tiragem fixa
        assert texto_em(p, 3405, 690) == ["8"]  # cota por exemplar
        assert "Usuário" in t and "Sim" in t
        assert "Gabinete" in t and "301" in t and "LID" not in t and "Titular X" not in t
        assert "- Timbre" in t and "- Modelo de Dobra" in t
        assert "- Brasão" not in t and "- Mídia Digital" not in t

    def test_regras_visibilidade(self):
        p = pagina_boneca_ficha(os_row(
            DebitarCGRAF="1", CategoriaLink="Orgao", ElemGrafCarimbo="Diretoria",
            CSnro="008432026", _midias=2, InsumosFornecidos="Papel do cliente", Observ="Obs",
        ))
        t = textos(p)
        assert "Contador\nCGRAF" in t and "Sigla" in t and "LID" in t and "301" not in t
        assert "- Carimbo:" in t and "Diretoria" in t and "843/2026" in t
        assert "- Mídia Digital" in t
        assert "Obs\n------Insumos:------\nPapel do cliente" in t

    def test_papelaria_mostra_cs(self):
        p = pagina_boneca_ficha(os_row(NroProtocolo=6292))
        t = textos(p)
        assert "CS" in t and "OS" not in t and "06292" not in t

    def test_cota_sem_valor(self):
        assert cota_ficha_boneca(os_row(CotaRepro=None)) == "0"
        assert observ_com_insumos(os_row(Observ="A")) == "A"


class TestChecklist:
    def test_campos_e_originais(self):
        p = pagina_checklist(os_row(ProvaImpressa="1", _midias=1), AGORA)
        t = textos(p)
        assert "24/11/26" in t and "01926" in t and "OS" in t and "3.750" in t
        assert "Original Impresso" in t and "Midia Digital" in t and "Modelo de Dobra" in t
        assert "Amostra do Papel" not in t
        assert "Impresso em 01/12/2026 14:05:09" in t
        assert "5-5301" in t and "Sim" in t

    def test_papelaria_usa_sp(self):
        t = textos(pagina_checklist(os_row(NroProtocolo=6292), AGORA))
        assert "SP" in t and "OS" not in t


class TestGuia:
    def _rows(self, n):
        return [{"NroProtocolo": i, "AnoProtocolo": 2026, "NomeUsuario": f"U{i}", "SetorLink": "SECOG"}
                for i in range(1, n + 1)]

    def test_uma_pagina(self):
        pgs = paginas_guia(self._rows(3), "SEFOC", "SECOG", AGORA)
        assert len(pgs) == 1
        t = textos(pgs[0])
        assert "Página 1/1" in t and "SEFOC" in t and "01/12/2026" in t and "14:05" in t
        assert "0001" in t and "2026" in t and "Total de Envelopes:" in t

    def test_paginacao_do_access(self):
        # 1ª página: (16317 - 340 - 2325 - 345) / 394 = 33 OS; demais: 39.
        pgs = paginas_guia(self._rows(34), "", "", AGORA)
        assert len(pgs) == 2
        assert "Página 1/2" in textos(pgs[0])
        assert "0033" in textos(pgs[0]) and "0034" in textos(pgs[1])
        assert "Total de Envelopes:" in textos(pgs[1])
        assert "Transporte de Trabalhos" not in textos(pgs[1])

    def test_rodape_sem_espaco_vai_para_nova_pagina(self):
        pgs = paginas_guia(self._rows(30), "", "", AGORA)
        assert len(pgs) == 2
        assert "Total de Envelopes:" not in textos(pgs[0])
        assert "Total de Envelopes:" in textos(pgs[1])


class TestGerar:
    def test_html_com_fundo_unico_e_escape(self):
        db = FakeDb([os_row(), os_row(NroProtocolo=1927, Titulo="<b>x</b>")],
                    midias=[{"nro": 1927, "ano": 2026, "n": 1}])
        out = gerar_impresso("boneca_ficha", [(1926, 2026), (1927, 2026)], db_obj=db, agora=AGORA)
        assert out.count('class="pg"') == 2
        assert out.count("data:image/png;base64,") == 1  # fundo embutido uma vez
        assert "&lt;b&gt;x&lt;/b&gt;" in out and "<b>x</b>" not in out
        assert "size: A5" in out
        assert "- Mídia Digital" in out

    def test_ordem_pedida(self):
        db = FakeDb([os_row(NroProtocolo=1), os_row(NroProtocolo=2)])
        out = gerar_impresso("checklist", [(2, 2026), (1, 2026)], db_obj=db, agora=AGORA)
        assert out.index("00002") < out.index("00001")
        assert "size: A4" in out

    def test_os_inexistente_404(self):
        with pytest.raises(ImpressoError) as exc:
            gerar_impresso("boneca_rs", [(9, 2026)], db_obj=FakeDb([]))
        assert exc.value.status_code == 404

    def test_guia_destino_do_ultimo_andamento(self):
        db = FakeDb([os_row(NroProtocolo=5), os_row(NroProtocolo=4)],
                    andamentos=[{"nro": 5, "ano": 2026, "SetorLink": "SIELT"}])
        out = gerar_impresso("guia", [(5, 2026), (4, 2026)], encaminhado_por="A<b>",
                             para="SECOG", db_obj=db, agora=AGORA)
        assert out.index(">0004<") < out.index(">0005<")
        assert "SIELT" in out and "A&lt;b&gt;" in out
        sql = next(q for q, _ in db.queries if "tabAndamento" in q)
        assert "UltimoStatus = 1" in sql

    def test_tipo_desconhecido(self):
        with pytest.raises(ImpressoError) as exc:
            gerar_impresso("xpto", [(1, 2026)], db_obj=FakeDb([]))
        assert exc.value.status_code == 404


class TestRota:
    def _req(self, perms):
        req = MagicMock()
        req.state.sagra_permissions = perms
        return req

    def test_cada_impresso_exige_sua_permissao(self):
        from routers import impressos_routes as r

        for tipo, info in svc.TIPOS.items():
            outras = {i.permissao: True for t, i in svc.TIPOS.items() if t != tipo}
            resp = r.gerar_impresso_endpoint(tipo, self._req({**outras, "ctx_imprimir_ficha": True}),
                                             os=["2026-1"], encaminhado_por=None, para=None,
                                             _session=MagicMock())
            assert resp.status_code == 403
            assert b"data-sagra-erro" in resp.body

    def test_gera_com_permissao(self):
        from routers import impressos_routes as r

        with patch.object(r, "gerar_impresso", return_value="<html>ok</html>") as g:
            resp = r.gerar_impresso_endpoint("guia", self._req({"ctx_imprimir_guia": True}),
                                             os=["2026-1932,2026-1933"], encaminhado_por="SEFOC",
                                             para="SECOG", _session=MagicMock())
        assert resp.status_code == 200 and resp.body == b"<html>ok</html>"
        args, kw = g.call_args
        assert args == ("guia", [(1932, 2026), (1933, 2026)])
        assert kw == {"encaminhado_por": "SEFOC", "para": "SECOG"}

    def test_erros_viram_html(self):
        from routers import impressos_routes as r

        req = self._req({"ctx_imprimir_checklist": True})
        resp = r.gerar_impresso_endpoint("checklist", req, os=[], encaminhado_por=None, para=None,
                                         _session=MagicMock())
        assert resp.status_code == 400
        with patch.object(r, "gerar_impresso", side_effect=RuntimeError("boom")):
            resp = r.gerar_impresso_endpoint("checklist", req, os=["2026-1"], encaminhado_por=None,
                                             para=None, _session=MagicMock())
        assert resp.status_code == 500 and b"boom" not in resp.body
        resp = r.gerar_impresso_endpoint("xpto", req, os=["2026-1"], encaminhado_por=None,
                                         para=None, _session=MagicMock())
        assert resp.status_code == 404

    def test_rota_registrada(self):
        from routers.api import app

        assert any(getattr(rt, "path", "") == "/api/reports/impressos/{tipo}" for rt in app.routes)


def test_fundos_existem():
    for nome in (svc.FUNDO_RS, svc.FUNDO_FICHA, svc.FUNDO_CHECKLIST_SUP):
        assert svc.imagem_data_uri(nome).startswith("data:image/png;base64,")


def test_textos_so_com_linhas_inteiras():
    html_txt = svc._render_elemento(Texto(0, 0, 1000, 315, "a b c", size=10), {})
    altura = float(re.search(r"height:([\d.]+)pt", html_txt).group(1))
    assert altura == pytest.approx(10 * 1.15)
