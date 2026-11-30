"""Testes — tamanho da chapa (Plate) separado do tamanho da folha no JDF."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from services import papelaria_imposicao_config_service as cfg_svc
from services import papelaria_imposicao_perfil_service as perfil_svc
from services import papelaria_jdf_service as jdf

NS = {"j": "http://www.CIP4.org/JDFSchema_1_1"}


def _base_pdf(tmp_path: Path) -> Path:
    import fitz

    base = tmp_path / "base.pdf"
    doc = fitz.open()
    doc.new_page(width=420, height=595)
    doc.save(str(base))
    doc.close()
    return base


def _config(**over):
    cfg = {
        "folha_mm": {"largura": 660, "altura": 480},
        "pagina": {"origem": "fixixa", "largura_mm": 148, "altura_mm": 210},
        "grid": {"colunas": 2, "linhas": 1},
        "espacamento_mm": {"horizontal": 0, "vertical": 0},
        "sangria_mm": 0,
        "marcas_corte": False,
        "centralizar_na_folha": True,
        "work_style": "Simplex",
    }
    cfg.update(over)
    return cfg_svc.validate_imposicao_config_payload(cfg)


def _xml(tmp_path: Path, config: dict) -> str:
    return jdf.build_apogee_jdf_xml(
        ano=2026,
        nro=5000,
        descriptive_name="05000 - Teste",
        comment="c",
        export_folder=str(tmp_path),
        export_filename="x.pdf",
        base_pdf_path=str(_base_pdf(tmp_path)),
        base_pdf_user_name="base",
        config=config,
        page_w_mm=148,
        page_h_mm=210,
    )


def _pt(mm: float) -> str:
    return f"{jdf.mm_to_pt(mm):.3f}"


def test_sem_chapa_jdf_igual_ao_de_antes(tmp_path: Path):
    cfg = _config()
    assert cfg["chapa_mm"] is None
    xml = _xml(tmp_path, cfg)
    assert "<Media " not in xml
    assert "MediaRef" not in xml
    assert "TransferCurve" not in xml


def test_chapa_centralizada_vira_media_plate_e_transfer_curve(tmp_path: Path):
    cfg = _config(chapa_mm={"largura": 745, "altura": 605})
    xml = _xml(tmp_path, cfg)
    root = ET.fromstring(xml.encode("utf-8"))

    medias = root.findall(".//j:Media", NS)
    assert len(medias) == 1
    plate = medias[0]
    # Só a chapa vira Media; a folha continua sem Media Paper (Apogee escolhe).
    assert plate.get("MediaType") == "Plate"
    assert plate.get("Dimension") == f"{_pt(745)} {_pt(605)}"
    assert plate.get("Brand")

    sheet = root.find(".//j:Layout/j:Signature/j:Sheet", NS)
    assert sheet.find("j:MediaRef", NS).get("rRef") == plate.get("ID")
    tcp_id = sheet.find("j:TransferCurvePoolRef", NS).get("rRef")
    tcp = root.find(f".//j:TransferCurvePool[@ID='{tcp_id}']", NS)
    sets = {s.get("Name"): s.get("CTM") for s in tcp.findall("j:TransferCurveSet", NS)}
    assert sets["Plate"] == "1 0 0 1 0 0"
    # Folha 660×480 centralizada na chapa 745×605 → (42,5; 62,5) mm.
    assert sets["Paper"] == f"1 0 0 1 {_pt(42.5)} {_pt(62.5)}"

    # A folha continua sendo o espaço do Layout (SurfaceContentsBox).
    surface = sheet.find("j:Surface", NS)
    assert surface.get("SurfaceContentsBox") == f"0 0 {_pt(660)} {_pt(480)}"


def test_chapa_com_posicao_da_folha_manual(tmp_path: Path):
    cfg = _config(chapa_mm={"largura": 745, "altura": 605, "folha_x": 42.5, "folha_y": 20})
    xml = _xml(tmp_path, cfg)
    m = re.search(r'TransferCurveSet Name="Paper" CTM="([^"]+)"', xml)
    assert m and m.group(1) == f"1 0 0 1 {_pt(42.5)} {_pt(20)}"


@pytest.mark.parametrize(
    "chapa",
    [
        {"largura": 600, "altura": 605},  # mais estreita que a folha
        {"largura": 745, "altura": 605, "folha_y": 200},  # folha passa da borda
        {"largura": 745},  # falta altura
    ],
)
def test_config_rejeita_chapa_invalida(chapa):
    with pytest.raises(ValueError):
        _config(chapa_mm=chapa)


def _perfil(**chapa):
    p = perfil_svc.perfil_vazio()
    p["folha"] = {"largura_mm": 660, "altura_mm": 480}
    p["pagina"] = {"fonte": "fixa", "largura_mm": 148, "altura_mm": 210}
    p["grade"] = {"colunas": 2, "linhas": 1, "espaco_h_mm": 0, "espaco_v_mm": 0, "alinhamento": "centro"}
    p["slots"]["frente"] = perfil_svc.gerar_slots_pela_grade(p)
    p["chapa"].update(chapa)
    return p


def test_perfil_sem_chapa_continua_valido_e_compila_sem_chapa():
    val = perfil_svc.validar_perfil(_perfil(), verificar_arquivos=False)
    assert val["erros"] == []
    assert perfil_svc.compilar_config_jdf(val["perfil"])["chapa_mm"] is None


def test_perfil_antigo_sem_campo_chapa_normaliza():
    p = _perfil()
    del p["chapa"]
    val = perfil_svc.validar_perfil(p, verificar_arquivos=False)
    assert val["erros"] == []
    assert val["perfil"]["chapa"]["largura_mm"] is None


def test_perfil_com_chapa_compila_e_resume():
    val = perfil_svc.validar_perfil(
        _perfil(largura_mm=745, altura_mm=605, folha_y_mm=20), verificar_arquivos=False
    )
    assert val["erros"] == []
    cfg = perfil_svc.compilar_config_jdf(val["perfil"])
    assert cfg["chapa_mm"] == {"largura": 745.0, "altura": 605.0, "folha_x": None, "folha_y": 20.0}
    # Passa pelo validador do gerador sem perder a chapa.
    assert cfg_svc.validate_imposicao_config_payload(cfg)["chapa_mm"] == cfg["chapa_mm"]
    assert "chapa 745×605" in perfil_svc.resumo_perfil(val["perfil"])


@pytest.mark.parametrize(
    "chapa",
    [
        {"largura_mm": 745},
        {"folha_x_mm": 10},
        {"largura_mm": 500, "altura_mm": 605},
        {"largura_mm": 745, "altura_mm": 605, "folha_x_mm": -1},
    ],
)
def test_perfil_chapa_invalida_da_erro_no_campo_chapa(chapa):
    val = perfil_svc.validar_perfil(_perfil(**chapa), verificar_arquivos=False)
    assert "chapa" in {e["campo"] for e in val["erros"]}


def test_perfil_from_v1_traz_chapa():
    cfg = _config(chapa_mm={"largura": 745, "altura": 605, "folha_x": 42.5})
    perfil = perfil_svc.perfil_from_v1(cfg)
    assert perfil["chapa"] == {
        "largura_mm": 745.0,
        "altura_mm": 605.0,
        "folha_x_mm": 42.5,
        "folha_y_mm": None,
    }
