"""Protocolo de lotes da Análise Lab."""
import hashlib
import logging
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from database import db
from routers.admin_system_routes import require_admin_config_access
from services import analise_lab_fleet as fleet

router = APIRouter()
logger = logging.getLogger(__name__)
ADMIN = "/admin/system/analise-workers"
NAME = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$"
HEX = r"^[a-f0-9]{64}$"


class Page(BaseModel):
    page: int = Field(ge=1, le=1600)
    widthPt: float = Field(gt=0, le=100000, allow_inf_nan=False)
    heightPt: float = Field(gt=0, le=100000, allow_inf_nan=False)
    trim: dict[Literal["top", "bottom", "left", "right"], float] | None = None
    rotation: Literal[0, 90, 180, 270] = 0


class Packet(BaseModel):
    name: str = Field(pattern=NAME)
    version: str = Field(pattern=r"^\d{1,5}\.\d{1,5}\.\d{1,5}$")
    cpu: float = Field(ge=0, le=100)
    ram: float = Field(ge=0, le=100)
    action: Literal["heartbeat", "claim", "renew", "finish", "fail"]
    job: int = 0
    token: str = Field(default="", max_length=32)
    digest: str | None = Field(default=None, pattern=HEX)
    engine: str = Field(default="", max_length=48)
    pages: list[Page] = Field(default_factory=list, max_length=1600)
    hashes: dict[str, str] = Field(default_factory=dict, max_length=150)
    error: Literal["PDF", "IO", "Timeout", "Engine", "Memory"] = "IO"


def result(body, row):
    if not row["Inicio"]:
        if not body.engine or not body.digest or not body.pages or any(
            p.page != i or p.heightPt*p.widthPt*1.25**2 > 20_000_000
            for i, p in enumerate(body.pages, 1)
        ):
            raise HTTPException(422, "Índice inválido.")
        return body.model_dump(include={"engine", "digest", "pages"})
    expected = {f"{k}/{n}.png" for k in fleet.KINDS for n in range(row["Inicio"], row["Fim"]+1)}
    if set(body.hashes) != expected or any(len(v) != 64 for v in body.hashes.values()):
        raise HTTPException(422, "Lote incompleto.")
    return {"hashes": body.hashes}


@router.post("/analise-worker/exchange")
def exchange(body: Packet, x_lab_key: str = Header(min_length=43, max_length=64)):
    if not fleet.enabled():
        raise HTTPException(503, "Frota desativada.")

    def run(c):
        c.execute("SELECT *,HOUR(NOW()) AS Hora FROM tabLabWorker WHERE Nome=%s FOR UPDATE", (body.name,))
        worker = c.fetchone()
        if (not worker or worker["Nome"] != body.name or worker["Estado"] == "revoked"
                or not secrets.compare_digest(worker["Chave"], hashlib.sha256(x_lab_key.encode()).hexdigest())):
            raise HTTPException(401, "Identidade inválida.")
        c.execute("UPDATE tabLabWorker SET Visto=NOW(6),Versao=%s,Cpu=%s,Ram=%s WHERE Nome=%s",
                  (body.version, body.cpu, body.ram, body.name))
        active = worker["Estado"] == "active" and worker["Inicio"] <= worker["Hora"] < worker["Fim"]
        response = {"profile": worker["Perfil"], "update": bool(worker["Atualizar"]), "active": active}
        if body.action == "claim" and active:
            response["task"] = fleet.claim(c, body.name, worker["Perfil"])
        elif body.action in ("renew", "finish", "fail"):
            c.execute("""SELECT Inicio,Fim,Tentativas FROM tabLabLote WHERE Id=%s AND Maquina=%s
                AND Reserva=%s AND Estado='running' AND Prazo>NOW(6) FOR UPDATE""",
                      (body.job, body.name, body.token))
            row = c.fetchone()
            if not row:
                raise HTTPException(409, "Reserva vencida.")
            if body.action == "renew":
                c.execute("UPDATE tabLabLote SET Prazo=TIMESTAMPADD(SECOND,120,NOW(6)) WHERE Id=%s", (body.job,))
            elif body.action == "finish":
                c.execute("UPDATE tabLabLote SET Estado='done',Erro=NULL,Resultado=%s WHERE Id=%s",
                          (fleet.json.dumps(result(body, row), allow_nan=False), body.job))
            else:
                status = "error" if row["Tentativas"] >= 3 or body.error == "PDF" else "pending"
                c.execute("""UPDATE tabLabLote SET Estado=%s,Reserva=NULL,Erro=%s,
                    Prazo=TIMESTAMPADD(SECOND,15*Tentativas,NOW(6)) WHERE Id=%s""", (status, body.error, body.job))
        return response
    return db.execute_transaction([run])[0]


@router.get(ADMIN)
def snapshot(session=Depends(require_admin_config_access)):
    if not fleet.enabled():
        return {"enabled": False}
    return {
        "enabled": True,
        "workers": db.execute_query("""SELECT Nome,Estado,Perfil,Visto,Versao,Cpu,Ram,Atualizar,Inicio,Fim,
            TIMESTAMPDIFF(SECOND,Visto,NOW()) AS Atraso FROM tabLabWorker ORDER BY Nome"""),
        "jobs": db.execute_query("""SELECT Id,Ano,Os,Inicio,Fim,Estado,Maquina,Prioridade,Erro,Tentativas,Criado
            FROM tabLabLote ORDER BY Estado IN ('running','pending','error') DESC, Id DESC LIMIT 150"""),
        "control": db.execute_query("SELECT * FROM tabLabControle WHERE Id=1")[0],
        "volume": db.execute_query("SELECT Ambiente,Nivel,Livre,Total FROM tabAnaliseLabVolume"),
    }


class Command(BaseModel):
    action: Literal["register", "pause", "resume", "revoke", "profile", "update", "stopUpdate",
                    "pauseAll", "resumeAll", "retry", "cancel", "urgent", "regenerate", "limit"]
    name: str = Field(default="fleet", pattern=NAME)
    profile: Literal["eco", "balanced", "dedicated"] = "balanced"
    start: int = Field(default=0, ge=0, le=23)
    end: int = Field(default=24, ge=1, le=24)
    job: int = Field(default=0, ge=0)
    limit: int = Field(default=12, ge=1, le=128)


@router.post(ADMIN)
def manage(body: Command, session=Depends(require_admin_config_access)):
    if not fleet.enabled():
        raise HTTPException(503, "Frota desativada.")
    action, name = body.action, body.name

    def run(c):
        if action == "register":
            key = secrets.token_urlsafe(32)
            c.execute("INSERT IGNORE INTO tabLabWorker(Nome,Chave) VALUES (%s,%s)",
                      (name, hashlib.sha256(key.encode()).hexdigest()))
            if not c.rowcount:
                raise HTTPException(409, "Nome já cadastrado.")
            return {"key": key}
        if action in ("pauseAll", "resumeAll"):
            c.execute("UPDATE tabLabControle SET Pausa=%s WHERE Id=1", (action == "pauseAll",))
        elif action == "limit":
            c.execute("UPDATE tabLabControle SET Limite=%s WHERE Id=1", (body.limit,))
        elif action in ("pause", "resume", "revoke"):
            state = {"pause": "paused", "resume": "active", "revoke": "revoked"}[action]
            c.execute("UPDATE tabLabWorker SET Estado=%s WHERE Nome=%s AND Estado<>'revoked'", (state, name))
            if action == "revoke":
                c.execute("""UPDATE tabLabLote SET Estado='pending',Reserva=NULL,Prazo=NOW(),Tentativas=0
                    WHERE Maquina=%s AND Estado='running'""", (name,))
        elif action == "profile":
            if body.start >= body.end:
                raise HTTPException(422, "Horário inválido.")
            c.execute("UPDATE tabLabWorker SET Perfil=%s,Inicio=%s,Fim=%s WHERE Nome=%s",
                      (body.profile, body.start, body.end, name))
        elif action in ("update", "stopUpdate"):
            c.execute("UPDATE tabLabWorker SET Atualizar=%s WHERE Nome=%s", (action == "update", name))
        else:
            c.execute("""SELECT l.Ano,l.Os,l.Evento,p.Versao FROM tabLabLote l
                JOIN tabAnaliseLabPreparacao p USING(Ano,Os,Evento) WHERE l.Id=%s FOR UPDATE""", (body.job,))
            row = c.fetchone()
            if not row:
                raise HTTPException(404, "Lote inexistente.")
            ident = row["Ano"], row["Os"], row["Evento"]
            if action == "regenerate":
                fleet.request_revision(c, *ident[:2], row["Versao"], True)
            elif action == "urgent":
                c.execute("UPDATE tabLabLote SET Prioridade=5 WHERE Ano=%s AND Os=%s AND Evento=%s", ident)
            elif action == "cancel":
                c.execute("""UPDATE tabLabLote SET Estado='cancelled',Reserva=NULL WHERE Ano=%s AND Os=%s
                    AND Evento=%s AND Estado IN ('running','pending')""", ident)
            else:
                c.execute("""UPDATE tabLabLote SET Estado='pending',Tentativas=0,Prazo=NOW(),Erro=NULL
                    WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado IN ('error','cancelled')""", ident)
                c.execute("""UPDATE tabAnaliseLabPreparacao SET Estado='pending',Erro=NULL
                    WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado='error'""", ident)
        return {"ok": True}
    response = db.execute_transaction([run])[0]
    logger.info("Frota Lab operador=%s ação=%s máquina=%s lote=%s", session.ponto, action, name, body.job)
    return response
