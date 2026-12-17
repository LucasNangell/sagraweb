"""Agente Windows da Análise Lab. O subprocesso de renderização não usa a API."""
import hashlib
import json
import logging
import multiprocessing as mp
import os
import re
import shutil
import sys
import tempfile
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import urlparse

import psutil
import requests
from services.analise_lab_archive import _within
from services.analise_lab_preprocess import (
    _file_hash, _require_pdf_end, _signature, _PDF_LIMIT, _PAGE_LIMIT,
    _SCALE, _PIXEL_LIMIT, inspection_page_meta,
)
from system_load import collect_system_load, is_local_load_acceptable

VERSION = "1.2.0"
PROFILES = {"eco": (1, 55, 70, 1), "balanced": (2, 75, 82, 2), "dedicated": (4, 95, 90, 8)}
HOME_DIR = Path(os.getenv("LOCALAPPDATA", ".")) / "SagraAnaliseWorker"


def stage_update(folder, home):
    """Copia para o perfil local antes de permitir a troca pelo supervisor."""
    manifest = folder / "release.json"
    with manifest.open("rb") as stream:
        info = json.loads(stream.read(4097).decode("utf-8-sig"))
    version, digest = info["version"], info["sha256"].lower()
    if not re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", version):
        raise ValueError("Versão inválida")
    if tuple(map(int, version.split("."))) <= tuple(map(int, VERSION.split("."))):
        return False
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("SHA-256 inválido")
    failed = home / "failed.sha256"
    if failed.exists() and failed.read_text().strip() == digest:
        return False
    temp = home / "agent.part"
    try:
        with (folder / "AnaliseAgent.exe").open("rb") as source, temp.open("wb") as dest:
            while block := source.read(1024**2):
                if dest.tell() + len(block) > 256 * 1024**2:
                    raise ValueError("Pacote excessivo")
                dest.write(block)
        if _file_hash(temp) != digest:
            raise ValueError("SHA-256 divergente")
        os.replace(temp, home / "candidate.exe")
        (home / "candidate.json").write_text(json.dumps({"version": version, "sha256": digest}))
        return True
    finally:
        temp.unlink(missing_ok=True)


def check_share(folder, home):
    try:
        if stage_update(Path(folder), home):
            raise SystemExit(42)
    except Exception as exc:
        raise SystemExit(2 if isinstance(exc, OSError) else 3)


def update_available(folder):
    check = mp.Process(target=check_share, args=(folder, HOME_DIR))
    check.start()
    check.join(120)
    if check.is_alive():
        check.terminate()
        check.join(5)
    if check.exitcode not in (0, 42):
        logging.warning("Atualização indisponível ou inválida (%s)", check.exitcode)
    return check.exitcode == 42


def transfer(source, target, mbps):
    target.parent.mkdir(exist_ok=True, parents=True)
    start = time.monotonic()
    total = 0
    with source.open("rb") as src, target.open("xb") as dest:
        while chunk := src.read(1024**2):
            dest.write(chunk)
            total += len(chunk)
            time.sleep(max(0, total / (mbps * 1024**2) - (time.monotonic() - start)))


def cached(source, cache, task, rate):
    signature = tuple(task["signature"])
    if _signature(source) != signature or signature[0] > _PDF_LIMIT:
        raise OSError("Origem incompatível")
    cache.mkdir(exist_ok=True, parents=True)
    expected = task.get("digest")
    if expected:
        local = _within(cache, expected + ".pdf")
        if local.exists() and _file_hash(local) == expected:
            local.touch()
            return local, expected
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        copied = Path(folder) / "input.pdf"
        transfer(source, copied, rate)
        digest = _file_hash(copied)
        if (expected and expected != digest) or _signature(source) != signature:
            raise OSError("O original mudou")
        _require_pdf_end(copied, signature[0])
        local = cache / (digest + ".pdf")
        if not local.exists():
            try:
                os.rename(copied, local)
            except FileExistsError:
                pass
        if _file_hash(local) != digest:
            raise OSError("Cache inválido")
        return local, digest


def render(task, config, cache):
    import fitz
    from PIL import Image

    engine = f"{fitz.VersionBind}-{_SCALE}-3"
    if task.get("engine", engine) != engine:
        return {"error": "Engine"}
    source = _within(Path(config["source"]), *task["path"].split("/"))
    rate = max(1, int(config.get("mbps", 20)))
    local, digest = cached(source, cache, task, rate)
    with fitz.open(local) as pdf:
        if not pdf.is_pdf or pdf.needs_pass or not 0 < pdf.page_count <= _PAGE_LIMIT:
            return {"error": "PDF"}
        if not task["Inicio"]:
            pages = [{**inspection_page_meta(page, i), "rotation": page.rotation}
                     for i, page in enumerate(pdf, 1)]
            if any(p["widthPt"]*p["heightPt"]*_SCALE**2 > _PIXEL_LIMIT for p in pages):
                return {"error": "PDF"}
            return {"digest": digest, "engine": engine, "pages": pages}
        staging = _within(Path(config["incoming"]), config["name"], task["token"])
        hashes = {}
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            for number in range(task["Inicio"], task["Fim"] + 1):
                page = pdf[number-1]
                page.set_cropbox(page.mediabox)
                if page.rect.width * page.rect.height * _SCALE**2 > _PIXEL_LIMIT:
                    return {"error": "PDF"}
                pixels = page.get_pixmap(matrix=fitz.Matrix(_SCALE, _SCALE), alpha=False, colorspace=fitz.csRGB)
                image = Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)
                del pixels
                for kind, size in (("masters", None), ("previews", 900), ("thumbnails", 220)):
                    name = f"{number}.png"
                    output = Path(tmp) / name
                    if size:
                        image.thumbnail((size, size), Image.Resampling.LANCZOS)
                    image.save(output, compress_level=3)
                    hashes[f"{kind}/{name}"] = _file_hash(output)
                    transfer(output, _within(staging, kind, name), rate)
                    output.unlink()
        return {"hashes": hashes}


def child(task, config, pipe):
    try:
        if os.name == "nt":
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        pipe.send(render(task, config, HOME_DIR / "cache"))
    except Exception as exc:
        pipe.send({"error": "PDF" if isinstance(exc, ValueError) else "IO"})
    finally:
        pipe.close()


def prune(cache):
    files = sorted(cache.glob("*.pdf"), key=lambda p: p.stat().st_mtime, reverse=True)
    size = 0
    for file in files:
        stat = file.stat()
        size += stat.st_size
        if time.time() - stat.st_mtime > 86400 or size > 8*1024**3:
            file.unlink(missing_ok=True)


def request_enrollment(config, key):
    # A pasta de entrada é a fronteira de autorização. Apenas o hash sai do perfil.
    directory = _within(Path(config["incoming"]), config["name"])
    directory.mkdir(exist_ok=True)
    request = _within(directory, "enroll.sha256")
    digest = hashlib.sha256(key.encode("ascii")).hexdigest()
    if request.exists():
        return
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
        temp.write(digest.encode("ascii"))
    try:
        os.rename(temp.name, request)
    finally:
        Path(temp.name).unlink(missing_ok=True)


def main():
    log = RotatingFileHandler(HOME_DIR / "agent.log", maxBytes=1024**2, backupCount=3)
    logging.basicConfig(level=logging.INFO, handlers=[log], format="%(asctime)s %(message)s")
    config = json.loads((HOME_DIR / "config.json").read_text(encoding="utf-8-sig"))
    key = config.pop("key")
    if urlparse(config["api"]).scheme != "https":
        raise ValueError("HTTPS obrigatório")
    url = config["api"].rstrip("/") + "/analise-worker/exchange"
    session = requests.Session()
    session.trust_env = False
    session.headers["X-Lab-Key"] = key
    active = {}
    renewed = {}
    last_update = 0
    enrolled = not config.get("autoEnroll") or (HOME_DIR / "registered").exists()
    delay = 5

    def send(action, **data):
        response = session.post(url, json={"action": action, "name": config["name"],
            "version": VERSION, "cpu": load["cpu_percent"], "ram": load["memory_percent"], **data},
            timeout=(3, 8), allow_redirects=False, verify=config.get("ca") or True)
        response.raise_for_status()
        return response.json()

    while True:
        try:
            load = collect_system_load()
            if not enrolled:
                request_enrollment(config, key)
            status = send("heartbeat")
            if not enrolled:
                (HOME_DIR / "registered").touch()
                enrolled = True
            (HOME_DIR / "healthy").touch()
            slots, cpu, ram, memory = PROFILES[status["profile"]]
            for job, (process, pipe, token, started) in list(active.items()):
                details = {"job": job, "token": token}
                if pipe.poll() or not process.is_alive():
                    try:
                        result = pipe.recv() if pipe.poll() else {"error": "IO"}
                    except EOFError:
                        result = {"error": "IO"}
                elif time.monotonic() - started > 1800:
                    result = {"error": "Timeout"}
                elif psutil.Process(process.pid).memory_info().rss > memory * 1024**3 / slots:
                    result = {"error": "Memory"}
                else:
                    try:
                        send("renew", **details)
                        renewed[job] = time.monotonic()
                        continue
                    except requests.HTTPError as exc:
                        if exc.response.status_code != 409:
                            raise
                        result = None
                if process.is_alive():
                    process.terminate()
                process.join(3)
                pipe.close()
                del active[job]
                renewed.pop(job, None)
                if result:
                    send("fail" if "error" in result else "finish", **details, **result)
                    logging.info("Lote %s: %s", job, result.get("error", "enviado"))
            if not active:
                prune(HOME_DIR / "cache")
            if status["update"] and time.time() - last_update >= 900:
                if active:
                    time.sleep(3)
                    continue
                last_update = time.time()
                if update_available(config["updateFolder"]):
                    logging.info("Pacote conferido. Reiniciando para atualizar.")
                    raise SystemExit(42)
            battery = psutil.sensors_battery()
            allowed = is_local_load_acceptable(load, max_cpu_percent=cpu, max_memory_percent=ram)[0]
            if (status["active"] and allowed and (not battery or battery.power_plugged)
                    and shutil.disk_usage(HOME_DIR).free > 3*1024**3 and len(active) < slots):
                task = send("claim").get("task")
                if task:
                    reader, writer = mp.Pipe(False)
                    process = mp.Process(target=child, args=(task, config, writer), daemon=True)
                    process.start()
                    writer.close()
                    renewed[task["Id"]] = time.monotonic()
                    active[task["Id"]] = process, reader, task["token"], time.monotonic()
            delay = 3 if active else min(15, delay+2)
        except Exception as exc:
            denied = isinstance(exc, requests.HTTPError) and exc.response.status_code in (401, 403)
            for job, (process, pipe, _, _) in list(active.items()):
                if denied or time.monotonic() - renewed[job] > 85:
                    if process.is_alive():
                        process.terminate()
                    process.join(3)
                    pipe.close()
                    del active[job], renewed[job]
            logging.warning("Comunicação ou execução interrompida: %s", type(exc).__name__)
            delay = min(15, delay*2)
        time.sleep(delay)


def self_test():
    import fitz
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        with fitz.open() as pdf:
            pdf.new_page(width=210, height=297)
            pdf.save(base/"sample.pdf")
        config = {"name": "test", "source": temp, "incoming": temp}
        task = {"path": "sample.pdf", "signature": _signature(base/"sample.pdf"), "Inicio": 0}
        meta = render(task, config, base/"cache")
        result = render(dict(task, Inicio=1, Fim=1, token="batch", digest=meta["digest"]), config, base/"cache")
        if len(result["hashes"]) != 3:
            raise RuntimeError("Falha na geração local")
        print("OK", VERSION, meta["engine"])


if __name__ == "__main__":
    mp.freeze_support()
    if sys.argv[1:] == ["--self-test"]:
        self_test()
    else:
        main()
