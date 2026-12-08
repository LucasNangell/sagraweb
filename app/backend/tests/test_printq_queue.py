import pytest
from fastapi import HTTPException, Request

from routers.gravacao_routes import gravacao_printq
from services import printq_queue_service as queue


XML = b'''<?xml version="1.0" encoding="utf-8"?>
<XPoseTicketsDS xmlns="http://Luscher.co.uk/jobticket.xsd">
  <XPoseTicket><Name>2026_OS 01234-Trabalho</Name><Status>Printing</Status><Priority>5</Priority>
    <MachineSerialNumber>123</MachineSerialNumber>
    <Path><Name>chapa-1.tif</Name><Status>Printed</Status><Colour>K</Colour><Printed>2026-11-30T10:00:00-03:00</Printed></Path>
    <Path><Name>chapa-2.tif</Name><Status>Printing</Status><Colour>C</Colour></Path>
    <History><Event><Time>2026-11-30T09:55:00-03:00</Time><Text>(chapa-1.tif) Started</Text></Event>
      <Event><Time>2026-11-30T09:56:00-03:00</Time><Text>(chapa-1.tif) Plot Started</Text></Event></History>
  </XPoseTicket>
  <XPoseTicket><Name>outro</Name><Status>Ready</Status><Path><Name>chapa-3</Name><Status>Ready</Status></Path></XPoseTicket>
</XPoseTicketsDS>'''


def test_reads_namespaced_element_values_and_preserves_order(tmp_path):
    path = tmp_path / "Tickets.Xml"
    path.write_bytes(XML)
    data = queue.read_printq_queue(str(path))
    first, second = data["tickets"]
    assert (first["nr_os"], first["ano"], first["status"], first["machine"]) == ("01234", "2026", "Printing", "123")
    assert [(p["name"], p["status"], p["colour"]) for p in first["paths"]] == [
        ("chapa-1.tif", "Printed", "K"), ("chapa-2.tif", "Printing", "C")
    ]
    assert first["paths"][0]["printed_at"] == "2026-11-30T10:00:00-03:00"
    assert first["paths"][0]["started_at"] == "2026-11-30T09:55:00-03:00"
    assert first["paths"][1]["started_at"] is None
    assert first["source_started_at"] == "2026-11-30T09:55:00-03:00"
    assert second["status"] == "Ready"
    assert data["meta"]["read_at"]


def test_missing_and_invalid_xml_report_error_instead_of_empty_queue(tmp_path, monkeypatch):
    path = tmp_path / "Tickets.Xml"
    monkeypatch.setenv("SAGRA_CTP_JOBS_XML", str(path))
    assert queue.printq_snapshot()["meta"]["error"]
    path.write_bytes(b"<XPoseTicketsDS>")
    assert queue.printq_snapshot()["meta"]["error"]
    path.write_bytes(b"<unexpected />")
    assert queue.printq_snapshot()["meta"]["error"]
    path.write_bytes(b"<XPoseTicketsDS />")
    assert queue.printq_snapshot()["meta"]["error"] is None
    assert queue.printq_snapshot()["tickets"] == []


@pytest.mark.parametrize("name", ["2026_SP 05123-Capa", "2026_OS 05123-Capa", "2026-SP-05123-Capa"])
def test_os_and_sp_share_the_same_year_and_number(tmp_path, name):
    path = tmp_path / "Tickets.Xml"
    path.write_text(f"<XPoseTicketsDS><XPoseTicket><Name>{name}</Name></XPoseTicket></XPoseTicketsDS>", encoding="utf-8")
    ticket = queue.read_printq_queue(str(path))["tickets"][0]
    assert (ticket["nr_os"], ticket["ano"]) == ("05123", "2026")


def test_endpoint_requires_gravacao_permission(tmp_path, monkeypatch):
    path = tmp_path / "Tickets.Xml"
    path.write_bytes(XML)
    monkeypatch.setenv("SAGRA_CTP_JOBS_XML", str(path))
    request = Request({"type": "http", "method": "GET", "path": "/api/gravacao/printq", "headers": []})
    with pytest.raises(HTTPException) as exc:
        gravacao_printq(request)
    assert exc.value.status_code == 403
    request.state.sagra_permissions = {"sb_gravacao": True}
    monkeypatch.setattr("routers.gravacao_routes.database_snapshot", lambda: queue.read_printq_queue(str(path)))
    assert gravacao_printq(request)["tickets"][0]["paths"][1]["status"] == "Printing"
