"""Coordenação da frota. Apenas o coordenador publica arquivos no catálogo."""
import hashlib
import json
import os
import shutil
import re
import time
from pathlib import Path
from uuid import uuid4

from services.analise_lab_archive import _within, os_path
from services.analise_lab_preprocess import _file_hash, _install, _write_json

KINDS = ("masters", "previews", "thumbnails")


def enabled():
    raw = os.getenv("SAGRA_LAB_DISTRIBUTED")
    if raw is not None:
        return raw == "1"
    from config_manager import config_manager
    return os.name == "nt" and not config_manager.is_development()


def migrate(c):
    c.execute("""CREATE TABLE IF NOT EXISTS tabLabWorker (
        Nome VARCHAR(64) PRIMARY KEY, Chave CHAR(64) NOT NULL, Estado VARCHAR(16) DEFAULT 'active',
        Perfil VARCHAR(16) DEFAULT 'balanced', Visto DATETIME(6), Versao VARCHAR(24),
        Cpu FLOAT, Ram FLOAT, Atualizar BOOLEAN DEFAULT TRUE, Inicio INT DEFAULT 0, Fim INT DEFAULT 24
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    c.execute("""CREATE TABLE IF NOT EXISTS tabLabLote (
        Id BIGINT AUTO_INCREMENT PRIMARY KEY, Ano INT NOT NULL, Os INT NOT NULL,
        Evento VARCHAR(100) NOT NULL, Arquivo INT NOT NULL, Inicio INT NOT NULL, Fim INT NOT NULL,
        Dados JSON NOT NULL, Resultado JSON, Estado VARCHAR(16) DEFAULT 'pending',
        Maquina VARCHAR(64), Reserva CHAR(32), Prazo DATETIME(6) DEFAULT CURRENT_TIMESTAMP(6),
        Tentativas INT DEFAULT 0, Prioridade INT DEFAULT 1, Erro VARCHAR(100),
        Criado DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY lote (Ano,Os,Evento,Arquivo,Inicio), KEY fila (Estado,Prazo), KEY maquina (Maquina,Estado)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    c.execute("""CREATE TABLE IF NOT EXISTS tabLabDemanda (
        Ano INT NOT NULL, Os INT NOT NULL, Revisao INT NOT NULL, Prioridade INT NOT NULL,
        Geracao INT DEFAULT 0, PRIMARY KEY (Ano,Os,Revisao)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    c.execute("""CREATE TABLE IF NOT EXISTS tabLabControle (
        Id INT PRIMARY KEY, Pausa BOOLEAN DEFAULT FALSE, Limite INT DEFAULT 12
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    c.execute("INSERT IGNORE INTO tabLabControle (Id) VALUES (1)")


def decode(value):
    return json.loads(value) if isinstance(value, str) else value


def ranges(count):
    size = 32 if count <= 32 else 25 if count <= 100 else 32 if count <= 500 else 50
    for start in range(1, count + 1, size):
        yield start, min(start + size - 1, count)


def request_revision(c, year, order, revision, regenerate=False):
    c.execute("""INSERT INTO tabLabDemanda (Ano,Os,Revisao,Prioridade,Geracao) VALUES (%s,%s,%s,5,%s)
        ON DUPLICATE KEY UPDATE Prioridade=5, Geracao=Geracao+%s""",
              (year, order, revision, int(regenerate), int(regenerate)))
    c.execute("""UPDATE tabLabLote l JOIN tabAnaliseLabPreparacao p USING (Ano,Os,Evento)
        SET l.Prioridade=5 WHERE l.Ano=%s AND l.Os=%s AND p.Versao=%s AND l.Estado='pending'""",
              (year, order, revision))


def retire(c, year, order, current=None, revision=None, automatic=False):
    # Mantém as revisões solicitadas explicitamente para montagens mistas.
    c.execute("""SELECT p.Evento,p.Versao,d.Prioridade FROM tabAnaliseLabPreparacao p
        LEFT JOIN tabLabDemanda d ON d.Ano=p.Ano AND d.Os=p.Os AND d.Revisao=p.Versao
        WHERE p.Ano=%s AND p.Os=%s AND p.Tipo='prepare' AND p.Estado='pending' AND p.Evento LIKE 'fleet%%'""",
              (year, order))
    for item in c.fetchall():
        if not current and item["Prioridade"]:
            continue
        if current and (current == item["Evento"] or (
                item["Versao"] != revision and (not automatic or item["Prioridade"]))):
            continue
        ident = year, order, item["Evento"]
        c.execute("""UPDATE tabLabLote SET Estado='replaced',Reserva=NULL
            WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado IN ('pending','running','done')""", ident)
        c.execute("""UPDATE tabAnaliseLabPreparacao SET Estado='closed'
            WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado='pending'""", ident)


def claim(c, name, profile):
    # Uma transação curta serializa a verificação do limite global e a reserva.
    c.execute("SELECT * FROM tabLabControle WHERE Id=1 FOR UPDATE")
    control = c.fetchone()
    if control["Pausa"]:
        return None
    from config_manager import config_manager
    environment = "development" if config_manager.is_development() else "production"
    c.execute("SELECT Nivel FROM tabAnaliseLabVolume WHERE Ambiente=%s", (environment,))
    volume = c.fetchone()
    if volume and volume["Nivel"] >= 3:
        return None
    c.execute("""SELECT COUNT(*) AS n, COALESCE(SUM(Maquina=%s),0) AS local_count
        FROM tabLabLote WHERE Estado='running' AND Prazo>NOW(6)""", (name,))
    counts = c.fetchone()
    if counts["n"] >= control["Limite"] or counts["local_count"] >= {"eco":1,"balanced":2,"dedicated":4}[profile]:
        return None
    c.execute("""SELECT Id,Dados,Inicio,Fim,Ano,Os FROM tabLabLote
        WHERE Estado IN ('pending','running') AND Prazo<=NOW(6) AND Tentativas<3
        ORDER BY Prioridade*15+TIMESTAMPDIFF(MINUTE,Criado,NOW()) DESC,
        (Maquina=%s) DESC, Id LIMIT 1 FOR UPDATE""", (name,))
    row = c.fetchone()
    if not row:
        return None
    token = uuid4().hex
    c.execute("""UPDATE tabLabLote SET Estado='running',Maquina=%s,Reserva=%s,
        Prazo=TIMESTAMPADD(SECOND,120,NOW(6)),Tentativas=Tentativas+1 WHERE Id=%s""",
              (name, token, row["Id"]))
    return {**decode(row.pop("Dados")), **row, "token": token}


def enroll_workers(c, root):
    """Aceita a primeira chave por nome somente pela área protegida de entrada."""
    incoming = _within(root, "incoming")
    if not incoming.is_dir():
        return
    for directory in incoming.iterdir():
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9_-]{0,62}", directory.name):
            continue
        try:
            request = _within(incoming, directory.name, "enroll.sha256")
            if not request.is_file():
                continue
            with request.open("rb") as file:
                digest = file.read(65)
            if not re.fullmatch(b"[a-f0-9]{64}", digest):
                continue
            c.execute("""INSERT INTO tabLabWorker(Nome,Chave) VALUES (%s,%s)
                ON DUPLICATE KEY UPDATE Nome=Nome""", (directory.name, digest.decode("ascii")))
            request.unlink(missing_ok=True)
        except (OSError, ValueError):
            continue


def clean_incoming(c, root):
    """Remove apenas pastas temporárias abandonadas por mais de um dia."""
    c.execute("SELECT Nome FROM tabLabWorker")
    for machine in c.fetchall():
        directory = _within(root, "incoming", machine["Nome"])
        if not directory.is_dir():
            continue
        for entry in directory.iterdir():
            if not re.fullmatch("[a-f0-9]{32}", entry.name):
                continue
            target = _within(directory, entry.name)
            if not target.is_dir() or target.stat().st_mtime > time.time() - 86400:
                continue
            c.execute("""SELECT Id FROM tabLabLote WHERE Maquina=%s AND Reserva=%s
                AND Estado IN ('running','done') LIMIT 1""", (machine["Nome"], entry.name))
            if not c.fetchone():
                shutil.rmtree(target)


def expire(c):
    c.execute("""UPDATE tabLabLote SET Estado='error',Erro='Reserva expirada',Reserva=NULL
        WHERE Estado='running' AND Prazo<=NOW(6) AND Tentativas>=3""")


def publish(root, year, order, row, key, pages):
    from PIL import Image
    from services.analise_lab_preprocess import _SCALE
    source = _within(root, "incoming", row["Maquina"], row["Reserva"])
    sums = decode(row["Resultado"])["hashes"]
    for number in range(row["Inicio"], row["Fim"] + 1):
        for kind, limit in zip(KINDS, (20_000_000, 900**2, 220**2)):
            name = f"{number}.png"
            src = _within(source, kind, name)
            target = os_path(root, year, order, kind, key, name)

            def validated(temp):
                if src.stat().st_size > 96 * 1024**2:
                    raise ValueError("Imagem excessiva")
                shutil.copyfile(src, temp)
                if _file_hash(temp) != sums[f"{kind}/{name}"]:
                    raise ValueError("Imagem divergente")
                try:
                    with Image.open(temp, formats=["PNG"]) as image:
                        if image.width * image.height > limit or image.mode != "RGB":
                            raise ValueError("Resolução inválida")
                        if kind == "masters":
                            meta = pages[number-1]
                            if (abs(image.width-meta["widthPt"]*_SCALE) > 1 or
                                    abs(image.height-meta["heightPt"]*_SCALE) > 1):
                                raise ValueError("Dimensões incompatíveis com o PDF")
                        elif max(image.size)**2 > limit:
                            raise ValueError("Prévia acima do limite")
                        image.verify()
                except (Image.DecompressionBombError, EOFError) as exc:
                    raise ValueError("Imagem inválida") from exc

            _install(target, validated)


def schedule(c, root, year, order, event, original, inventory, revision, priority, generation):
    ident = (year, order, event)
    c.execute("""SELECT Id,Arquivo,Inicio,Fim,Estado,Maquina,Reserva,Resultado,Erro FROM tabLabLote
        WHERE Ano=%s AND Os=%s AND Evento=%s""", ident)
    rows = {(r["Arquivo"], r["Inicio"]): r for r in c.fetchall()}
    if any(r["Estado"] in ("error", "cancelled") for r in rows.values()):
        raise ValueError("Lote cancelado ou com erro. Consulte os workers de análise.")

    def add(index, start, end, data, preferred=None):
        c.execute("""INSERT IGNORE INTO tabLabLote
            (Ano,Os,Evento,Arquivo,Inicio,Fim,Dados,Prioridade,Maquina)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                  (*ident, index, start, end, json.dumps(data), priority, preferred))

    files = []
    partial = []
    base = Path(os.getenv("SAGRA_LAB_SOURCE_ROOT", r"\\redecamara\DfsData\CGraf\Sefoc\Deputados"))
    folder = original.relative_to(base)
    for index, (relative, signature) in enumerate(inventory.items()):
        data = {"path": (folder / relative).as_posix(), "signature": signature}
        probe = rows.get((index, 0))
        if not probe:
            add(index, 0, 0, data)
            continue
        if probe["Estado"] != "done":
            continue
        meta = decode(probe["Resultado"])
        pages = meta["pages"]
        profile = f"{meta['digest']}:{meta['engine']}:{generation}"
        key = hashlib.sha256(profile.encode()).hexdigest()
        index_file = os_path(root, year, order, "masters", key, "index.json")
        complete = True
        available = 0
        for start, end in ranges(len(pages)):
            row = rows.get((index, start))
            if not row:
                if index_file.is_file() and all(
                    os_path(root, year, order, k, key, f"{n}.png").is_file()
                    for n in range(start, end+1) for k in KINDS
                ):
                    if complete:
                        available = end
                    continue
                add(index, start, end, {**data, "digest": meta["digest"], "engine": meta["engine"]}, probe["Maquina"])
                complete = False
            elif row["Estado"] == "done":
                try:
                    publish(root, year, order, row, key, pages)
                except (OSError, ValueError, KeyError, SyntaxError):
                    c.execute("""UPDATE tabLabLote SET Estado=IF(Tentativas>=3,'error','pending'),
                        Erro='Falha ao validar imagens',Reserva=NULL,Prazo=NOW() WHERE Id=%s""", (row["Id"],))
                    complete = False
                    continue
                c.execute("UPDATE tabLabLote SET Estado='published',Resultado=NULL WHERE Id=%s", (row["Id"],))
                shutil.rmtree(_within(root, "incoming", row["Maquina"], row["Reserva"]), ignore_errors=True)
            elif row["Estado"] != "published":
                complete = False
            if complete:
                available = end
        info = {"path": relative, "sourcePath": f"{original.name}/{relative}",
                "key": key, "size": signature[0], "modifiedNs": signature[1]}
        if available:
            partial.append({**info, "pages": pages[:available]})
        if complete:
            if not index_file.exists():
                _write_json(index_file, {"pages": pages})
            files.append({**info, "pages": pages})
    if files and len(files) == len(inventory):
        return {"files": files, "revision": revision}
    if partial:
        catalog = json.dumps({"files": partial, "revision": revision, "partial": True})
        c.execute("""UPDATE tabAnaliseLabPreparacao SET Catalogo=%s
            WHERE Ano=%s AND Os=%s AND Evento=%s AND Estado='pending' AND NOT (Catalogo <=> %s)""",
                  (catalog, *ident, catalog))
    return None


def original_versions(folder, registered):
    from services.portal_pt_uploads import number_original_folders

    names = sorted(
        child.name for child in folder.iterdir()
        if child.name.lower().startswith(("original", "orignal"))
        and _within(folder, child.name).is_dir()
    )
    for name in names:
        explicit = re.fullmatch(r"(?:original|orignal)\s+v?\s*(\d+)", name.casefold())
        if explicit:
            registered.setdefault(name.casefold(), int(explicit[1]))
    return number_original_folders(names, registered)


def progress(db, year, order, revisions):
    with db.cursor() as c:
        c.execute("""SELECT COUNT(*) AS n FROM tabLabWorker
            WHERE Estado='active' AND Visto>TIMESTAMPADD(SECOND,-60,NOW())""")
        online = c.fetchone()["n"]
        c.execute("""SELECT p.Estado,p.Versao,p.Evento,
            SUM(CASE WHEN l.Inicio>0 THEN l.Fim-l.Inicio+1 ELSE 0 END) AS Total,
            SUM(CASE WHEN l.Estado='published' THEN l.Fim-l.Inicio+1 ELSE 0 END) AS Feitas
            FROM tabAnaliseLabPreparacao p LEFT JOIN tabLabLote l USING(Ano,Os,Evento)
            WHERE p.Ano=%s AND p.Os=%s AND p.Tipo='prepare' AND p.Estado NOT IN ('closed','closing')
            GROUP BY p.Estado,p.Versao,p.Evento,p.Proxima
            ORDER BY CAST(SUBSTRING_INDEX(p.Evento,'-',-1) AS UNSIGNED) DESC,p.Proxima DESC,p.Evento DESC""",
                  (year, order))
        latest = {}
        for row in c.fetchall():
            if row["Versao"] in revisions:
                latest.setdefault(row["Versao"], row)
    rows = latest.values()
    return {"done": sum(int(r["Feitas"]) for r in rows), "total": sum(int(r["Total"]) for r in rows),
            "online": online, "failed": any(r["Estado"] == "error" for r in rows),
            "ready": len(latest) == len(revisions) and all(r["Estado"] == "ready" for r in rows)}
