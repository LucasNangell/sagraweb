"""Avisa as telas quando uma OS muda direto no MySQL, sem passar pela API.

Os triggers do banco (deploy/sql/create_sync_triggers.sql) gravam uma linha em ``sync_eventos``
a cada alteração em Protocolos, Detalhes e Andamentos. Este ciclo lê as linhas novas e emite o
mesmo ``system_update`` das gravações da web. As gravações do sync não geram evento: ele próprio
avisa a API. Eventos ``cliente_mdb`` ficam de fora porque chegam antes de o MySQL mudar.

Roda em todos os processos da API (não só no líder): cada um avisa os seus próprios clientes.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict, Optional, Set, Tuple

from database import db

logger = logging.getLogger(__name__)

INTERVALO_S = 1.0
INTERVALO_ERRO_S = 30.0
# Transações podem confirmar fora da ordem dos ids: relê os últimos a cada ciclo.
JANELA_IDS = 200
LOTE = 1000
# Acima disso (carga/script no banco), um aviso único em vez de um por OS.
MAX_AVISOS = 20
_MYSQL_SEM_TABELA_OU_COLUNA = {1146, 1054}

_SQL = (
    "SELECT id, nro, ano, tabela, "
    "TIMESTAMPDIFF(MICROSECOND, recebido_em, NOW(6)) / 1000000 AS idade_s "
    "FROM sync_eventos WHERE id > %s AND origem = 'mysql_trigger' ORDER BY id LIMIT %s"
)

_task: Optional[asyncio.Task] = None


class LeitorAlteracoes:
    def __init__(self) -> None:
        self.ultimo: Optional[int] = None
        self.vistos: Set[int] = set()
        # (nro, ano) -> (instante da alteração, mudou andamento)
        self.pendentes: Dict[Tuple[int, int], Tuple[float, bool]] = {}

    def ciclo(self) -> None:
        if self.ultimo is None:
            rows = db.execute_query("SELECT COALESCE(MAX(id), 0) AS id FROM sync_eventos")
            ultimo = int(rows[0]["id"])
            rows = db.execute_query(_SQL, (ultimo - JANELA_IDS, LOTE)) or []
            self.vistos = {int(r["id"]) for r in rows}
            self.ultimo = max([ultimo, *self.vistos])
            return

        agora = time.monotonic()
        rows = db.execute_query(_SQL, (self.ultimo - JANELA_IDS, LOTE)) or []
        # Espera um ciclo antes de avisar: se foi a web que gravou, o aviso dela sai nesse meio-tempo.
        prontos, self.pendentes = self.pendentes, {}
        for r in rows:
            if int(r["id"]) in self.vistos or not r["nro"] or not r["ano"]:
                continue
            chave = (int(r["nro"]), int(r["ano"]))
            mudou_em = agora - min(max(float(r["idade_s"] or 0), 0.0), INTERVALO_ERRO_S)
            antes = self.pendentes.get(chave, (mudou_em, False))
            self.pendentes[chave] = (
                max(antes[0], mudou_em),
                antes[1] or r["tabela"] == "tabAndamento",
            )
        ids = {int(r["id"]) for r in rows}
        self.ultimo = max([self.ultimo, *ids])
        self.vistos = {i for i in self.vistos | ids if i > self.ultimo - JANELA_IDS}
        self._avisar(prontos)

    @staticmethod
    def _avisar(prontos: Dict[Tuple[int, int], Tuple[float, bool]]) -> None:
        from routers.realtime import last_os_broadcast_at, schedule_broadcast
        from services.os_andamento_post_change_service import (
            after_andamento_changed,
            emit_force_refresh_home,
        )

        faltam = {
            chave: andamento
            for chave, (mudou_em, andamento) in prontos.items()
            if last_os_broadcast_at(*chave) < mudou_em
        }
        if len(faltam) > MAX_AVISOS:
            # A situação atual dessas OSs é refeita pela reconciliação da materializada.
            emit_force_refresh_home(reason="db_change", count=len(faltam))
            return
        for (nro, ano), andamento in faltam.items():
            if andamento:
                # notify=False: atualiza a situação da lista sem notificar pessoas (push).
                after_andamento_changed(nro, ano, "db_change", source="banco", notify=False)
            schedule_broadcast(
                {
                    "type": "system_update",
                    "id": nro,
                    "ano": ano,
                    "action": "db_change",
                    "origem": "banco",
                }
            )


def _sem_estrutura(exc: BaseException) -> bool:
    args = getattr(exc.__cause__, "args", None) or ()
    return bool(args) and args[0] in _MYSQL_SEM_TABELA_OU_COLUNA


async def _loop() -> None:
    leitor = LeitorAlteracoes()
    while True:
        espera = INTERVALO_S
        try:
            await asyncio.to_thread(leitor.ciclo)
        except Exception as exc:
            if _sem_estrutura(exc):
                logger.warning(
                    "Alterações diretas no banco não atualizam as telas: "
                    "sync_eventos ausente ou incompleta (%s)",
                    exc,
                )
                return
            logger.warning("Leitura de sync_eventos falhou: %s", exc)
            espera = INTERVALO_ERRO_S
        await asyncio.sleep(espera)


def start_os_db_change_watcher() -> None:
    global _task
    if _task is None or _task.done():
        _task = asyncio.get_running_loop().create_task(_loop())
