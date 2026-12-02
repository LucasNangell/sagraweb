"""Especificação da OS: snapshot legado, detecção de edição no Access e mescla."""
from __future__ import annotations

from unittest.mock import MagicMock

from services.os_especificacao_service import (
    diff_legacy_fields,
    legacy_hash,
    resolve_especificacao,
    save_legacy_snapshot,
)
from services.os_legacy_format import build_legacy_detalhes
from services.os_legacy_parse import DEFAULT_CATALOGS


def lote(**kw):
    base = dict(
        id="l1", paginas=0, maquina_link="Komori", papel_link="", cores_link="", papel_desc="",
        cores_desc="", impressao="", frente_verso=False, acabamentos=[],
    )
    base.update(kw)
    return base


def rows_capa_miolo():
    return [
        {
            "id": 10, "nome": "Capa", "tipo": "CAPA", "ordem": 0,
            "lotes": [lote(id="c1", paginas=4, papel_link="Couché Fosco 250gr", cores_link="Policromia",
                           impressao="4/0")],
            "acabamentos": [{"catalog_id": 5, "label": "Laminação Brilho"}],
            "acabamentos_gerais": [{"catalog_id": 1, "label": "Refile"}],
        },
        {
            "id": 11, "nome": "Miolo", "tipo": "MIOLO", "ordem": 1,
            "lotes": [lote(id="m1", paginas=100, papel_link="ap 90gr", cores_link="Preto", impressao="1/1",
                           frente_verso=True)],
            "acabamentos": [],
            "acabamentos_gerais": [{"catalog_id": 1, "label": "Refile"}],
        },
    ]


def det_gravado_pela_web():
    from services.os_especificacao_service import _techspec_from_rows

    spec = _techspec_from_rows(rows_capa_miolo())
    campos = build_legacy_detalhes(spec, catalogs=DEFAULT_CATALOGS)
    campos["Pags"] = 104
    campos["MaquinaLink"] = "Komori"
    return campos


def resolve(det, snapshot=None, rows=None):
    return resolve_especificacao(
        1, 2026, rows=rows if rows is not None else rows_capa_miolo(), det=det, snapshot=snapshot,
        catalogs=DEFAULT_CATALOGS, fetch=False,
    )


def snap_de(det):
    return {"hash": legacy_hash(det), "campos": dict(det)}


class TestHash:
    def test_hash_ignora_quebras_espacos_e_caixa(self):
        a = {"PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g", "Pags": "104", "FrenteVerso": True}
        b = {"PapelDescricao": "capa: cf 250g \nMiolo:  AP 90g\n", "Pags": 104, "FrenteVerso": 1}
        assert legacy_hash(a) == legacy_hash(b)

    def test_diff_lista_campos(self):
        assert diff_legacy_fields({"Cores": "Preto"}, {"Cores": "Policromia"}) == ["Cores"]

    def test_snapshot_upsert(self):
        cur = MagicMock()
        save_legacy_snapshot(cur, nro=1, ano=2026, campos={"PapelLink": "Diversos"}, ponto="1234")
        sql, params = cur.execute.call_args[0]
        assert "ON DUPLICATE KEY UPDATE" in sql
        assert params[0:2] == (1, 2026) and len(params[2]) == 64


class TestOrigem:
    def test_sem_alteracao_no_access_vale_a_web(self):
        det = det_gravado_pela_web()
        res = resolve(det, snap_de(det))
        assert res["origem"] == "web"
        capa = res["techspec"]["componentes"][0]
        # Acabamentos do componente não se perdem na leitura (antes o endpoint os descartava).
        assert capa["acabamentos"] == [{"catalog_id": 5, "label": "Laminação Brilho"}]
        assert capa["componente_id"] == 10

    def test_access_trocou_o_papel_do_miolo(self):
        det = det_gravado_pela_web()
        snap = snap_de(det)
        det["PapelDescricao"] = "Capa: Couché Fosco 250gr\r\nMiolo: ap 120gr"
        res = resolve(det, snap)
        assert res["origem"] == "access"
        assert res["diferencas"] == ["PapelDescricao"]
        capa, miolo = res["techspec"]["componentes"]
        assert miolo["componente_id"] == 11 and miolo["lotes"][0]["id"] == "m1"
        assert miolo["lotes"][0]["papel_link"] == "ap 120gr"
        assert miolo["lotes"][0]["paginas"] == 100
        assert capa["lotes"][0]["papel_link"] == "Couché Fosco 250gr"
        assert res["techspec_web"]["componentes"][1]["lotes"][0]["papel_link"] == "ap 90gr"

    def test_access_mudou_cor_unica(self):
        det = det_gravado_pela_web()
        snap = snap_de(det)
        det["Cores"] = "Preto"
        det["CoresDescricao"] = ""
        res = resolve(det, snap)
        assert res["origem"] == "access"
        for comp in res["techspec"]["componentes"]:
            assert comp["lotes"][0]["cores_link"] == "Preto"

    def test_access_editou_acabamentos(self):
        det = det_gravado_pela_web()
        snap = snap_de(det)
        det["DescAcabamento"] = "- Refile\r\n- Capa: Laminação Brilho\r\n- Furo para wire-o"
        res = resolve(det, snap)
        spec = res["techspec"]
        assert res["origem"] == "access"
        assert spec["componentes"][0]["acabamentos"] == [{"catalog_id": 5, "label": "Laminação Brilho"}]
        assert {"label": "- Furo para wire-o"} in spec["acabamentosGerais"]
        assert {"catalog_id": 1, "label": "Refile"} in spec["acabamentosGerais"]

    def test_access_removeu_acabamento(self):
        det = det_gravado_pela_web()
        snap = snap_de(det)
        det["DescAcabamento"] = "- Refile"
        spec = resolve(det, snap)["techspec"]
        assert spec["componentes"][0]["acabamentos"] == []

    def test_sem_snapshot_compativel(self):
        det = det_gravado_pela_web()
        det["PapelDescricao"] = "texto antigo qualquer"  # a Web antiga não regenerava descrições
        assert resolve(det, None)["origem"] == "web"

    def test_sem_snapshot_access_reescreveu_tudo(self):
        # Caso real 1396/2026: componentes Capa+Miolo (104 pág.) x Access "ap 240gr" com 2 páginas.
        det = {"PapelLink": "ap 240gr", "PapelDescricao": "", "Cores": "Preto", "CoresDescricao": "",
               "Pags": 2, "DescAcabamento": "", "FrenteVerso": False, "MaquinaLink": "Komori"}
        res = resolve(det, None)
        assert res["origem"] == "access"
        assert set(res["diferencas"]) == {"PapelLink", "Cores", "Pags"}
        (comp,) = res["techspec"]["componentes"]
        assert comp["nome"] == "Arquivo"
        assert comp["lotes"][0]["papel_link"] == "ap 240gr"
        assert comp["lotes"][0]["paginas"] == 2

    def test_mesmo_conteudo_com_outras_palavras_nao_avisa(self):
        det = det_gravado_pela_web()
        snap = snap_de(det)
        det["PapelDescricao"] = "Capa CF 250g\r\nMiolo AP 90g"
        assert resolve(det, snap)["origem"] == "web"

    def test_os_sem_componentes_le_do_access(self):
        det = {"PapelLink": "Diversos", "PapelDescricao": "Capa: CF 250g\r\nMiolo: AP 90g",
               "Cores": "Policromia", "Pags": 52}
        res = resolve(det, None, rows=[])
        assert res["origem"] == "access"
        assert [c["nome"] for c in res["techspec"]["componentes"]] == ["Capa", "Miolo"]

    def test_os_vazia(self):
        assert resolve({}, None, rows=[])["origem"] == "vazio"
