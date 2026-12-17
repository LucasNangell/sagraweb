"""Supervisiona o coordenador junto à API principal em produção."""
import asyncio
import logging
import os
import subprocess
import sys
from pathlib import Path

from config_manager import config_manager
from services.analise_lab_fleet import enabled

logger = logging.getLogger(__name__)
_task = None
_process = None


def should_run():
    return (os.name == "nt" and not config_manager.is_development() and enabled()
            and os.getenv("SAGRA_SCHEDULERS_DISABLED") != "1")


async def supervise():
    global _process
    backend = Path(__file__).resolve().parents[1]
    while True:
        try:
            if _process is None or _process.poll() is not None:
                _process = subprocess.Popen(
                    [sys.executable, str(backend / "analise_lab_worker.py"), "--descobrir"],
                    cwd=str(backend), creationflags=subprocess.CREATE_NO_WINDOW,
                )
                logger.info("Coordenador Análise Lab iniciado pid=%s", _process.pid)
        except OSError:
            logger.exception("Não foi possível iniciar o coordenador da Análise Lab")
        await asyncio.sleep(15)


def start():
    global _task
    if should_run() and (_task is None or _task.done()):
        _task = asyncio.create_task(supervise())


async def stop():
    global _task, _process
    if _task:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
    if _process and _process.poll() is None:
        _process.terminate()
        try:
            await asyncio.to_thread(_process.wait, 10)
        except subprocess.TimeoutExpired:
            _process.kill()
            await asyncio.to_thread(_process.wait)
    _process = None
