"""Leitura somente de consulta da fila XML do PrintQ."""
import datetime
import os
import re
import xml.etree.ElementTree as ET


DEFAULT_QUEUE_PATH = r"\\cgrafsysvm\ApogeeFiles\3- PrintQ\PrintQ Jobs\Tickets.Xml"
DEFAULT_PRINTED_PATH = r"\\cgrafsysvm\ApogeeFiles\3- PrintQ\PrintQ PrintedJobs\Tickets.Xml"
MAX_XML_BYTES = 20 * 1024 * 1024


def _value(element, name, namespace):
    text = element.findtext(f"{namespace}{name}")
    return text.strip() if text and text.strip() else None


def read_printq_queue(path=None):
    path = path or os.getenv("SAGRA_CTP_JOBS_XML") or DEFAULT_QUEUE_PATH
    with open(path, "rb") as source:
        data = source.read(MAX_XML_BYTES + 1)
    if len(data) > MAX_XML_BYTES:
        raise ValueError("O XML da fila excede o tamanho permitido")
    root = ET.fromstring(data)
    namespace = root.tag.rsplit("}", 1)[0] + "}" if root.tag.startswith("{") else ""
    if root.tag != f"{namespace}XPoseTicketsDS":
        raise ValueError("Formato de XML da fila não reconhecido")

    tickets = []
    for ticket in root.findall(f"{namespace}XPoseTicket"):
        get = lambda name: _value(ticket, name, namespace)
        name = get("Name")
        match = re.search(r"(?<!\d)(?P<ano>20\d{2})[ _-]*(?:OS|SP)[ _-]*(?P<numero>\d+)(?!\d)", name or "", re.I)
        paths = []
        for plate in ticket.findall(f"{namespace}Path"):
            plate_get = lambda name: _value(plate, name, namespace)
            paths.append({
                "name": plate_get("Name"),
                "status": plate_get("Status"),
                "colour": plate_get("Colour"),
                "printed_at": plate_get("Printed"),
                "hold": plate_get("Hold"),
                "print": plate_get("Print"),
            })
        starts = []
        plate_starts = {}
        for event in ticket.findall(f"{namespace}History/{namespace}Event"):
            text = _value(event, "Text", namespace) or ""
            event_time = _value(event, "Time", namespace)
            started = re.fullmatch(r"\((.*)\) Started", text)
            if event_time and re.search(r"\) Started$", text):
                starts.append(event_time)
            if event_time and started:
                plate_starts.setdefault(started.group(1), []).append(event_time)
        for plate in paths:
            plate_name = plate["name"]
            matches = plate_starts.get(plate_name, [])
            plate["started_at"] = min(matches) if matches and sum(p["name"] == plate_name for p in paths) == 1 else None
        tickets.append({
            "name": name,
            "status": get("Status"),
            "priority": get("Priority"),
            "template": get("Template"),
            "media": get("MediaName"),
            "machine": get("MachineSerialNumber"),
            "created_at": get("Created"),
            "nr_os": match.group("numero") if match else None,
            "ano": match.group("ano") if match else None,
            "paths": paths,
            "source_started_at": min(starts) if starts else None,
        })
    return {"tickets": tickets, "meta": {"read_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "error": None}}


def printq_snapshot():
    try:
        return read_printq_queue()
    except (OSError, ET.ParseError, ValueError):
        return {"tickets": [], "meta": {"read_at": None, "error": "Não foi possível ler a fila PrintQ. Verifique o arquivo e o acesso do servidor."}}
