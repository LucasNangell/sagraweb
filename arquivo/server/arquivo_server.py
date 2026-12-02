#!/usr/bin/env python3
"""Servidor do PWA "/arquivo" — recebe arquivos de celulares sem alterar os bytes.

Independente do SAGRA Web: usa só a biblioteca padrão do Python (3.10+), roda
na própria porta (padrão 127.0.0.1:8060) atrás do Nginx, que repassa
``https://cgrafsysvm.camara.leg.br/arquivo/`` removendo o prefixo.

O envio é feito em blocos (padrão 8 MB): cada bloco chega num PUT com a
posição esperada e, opcionalmente, o SHA-256 do bloco. Assim arquivos grandes
passam pelo limite de corpo do Nginx e uma queda de rede no celular só repete
o bloco que estava em trânsito. Ao concluir, o arquivo é movido para
``uploads/<usuario>/<AAAA-MM-DD>[/<pasta>]/<nome original>``.

Uso:
    python arquivo_server.py serve
    python arquivo_server.py usuario adicionar <nome>
    python arquivo_server.py usuario senha <nome>
    python arquivo_server.py usuario desativar|ativar|remover <nome>
    python arquivo_server.py usuario listar
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import getpass
import hashlib
import hmac
import json
import logging
import logging.handlers
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlsplit

VERSION = "1.0.0"
MiB = 1024 * 1024
GiB = 1024 * MiB

log = logging.getLogger("arquivo")


# ---------------------------------------------------------------------------
# Configuração
# ---------------------------------------------------------------------------

def _read_env_file(path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


@dataclass
class Config:
    root: Path
    web_dir: Path
    config_dir: Path
    data_dir: Path
    upload_dir: Path
    partial_dir: Path
    log_dir: Path
    host: str = "127.0.0.1"
    port: int = 8060
    chunk_size: int = 8 * MiB
    max_file_size: int = 20 * GiB
    min_free_bytes: int = 2 * GiB
    token_days: int = 90
    partial_ttl_hours: int = 72
    trust_proxy: bool = True

    @classmethod
    def load(cls, root: Optional[Path] = None, overrides: Optional[Dict[str, str]] = None) -> "Config":
        base = Path(root or os.environ.get("ARQUIVO_ROOT") or Path(__file__).resolve().parents[1]).resolve()
        config_dir = base / "config"
        env = _read_env_file(config_dir / "arquivo.env")
        env.update({k: v for k, v in os.environ.items() if k.startswith("ARQUIVO_")})
        if overrides:
            env.update(overrides)

        def text(name: str, default: str) -> str:
            return (env.get(name) or "").strip() or default

        def number(name: str, default: float) -> float:
            raw = text(name, str(default))
            try:
                value = float(raw)
            except ValueError:
                raise SystemExit(f"Valor inválido para {name}: {raw!r}")
            if value < 0:
                raise SystemExit(f"Valor negativo para {name}: {raw!r}")
            return value

        data_dir = Path(text("ARQUIVO_DATA_DIR", str(base / "dados")))
        upload_dir = Path(text("ARQUIVO_UPLOAD_DIR", str(data_dir / "uploads")))
        chunk_mb = number("ARQUIVO_BLOCO_MB", 8)
        if not 1 <= chunk_mb <= 64:
            raise SystemExit("ARQUIVO_BLOCO_MB deve ficar entre 1 e 64 (e abaixo do client_max_body_size do Nginx).")
        return cls(
            root=base,
            web_dir=Path(text("ARQUIVO_WEB_DIR", str(base / "web"))).resolve(),
            config_dir=config_dir,
            data_dir=data_dir,
            upload_dir=upload_dir,
            partial_dir=data_dir / "parciais",
            log_dir=Path(text("ARQUIVO_LOG_DIR", str(base / "logs"))),
            host=text("ARQUIVO_HOST", "127.0.0.1"),
            port=int(number("ARQUIVO_PORTA", 8060)),
            chunk_size=int(chunk_mb * MiB),
            max_file_size=int(number("ARQUIVO_MAX_ARQUIVO_GB", 20) * GiB),
            min_free_bytes=int(number("ARQUIVO_ESPACO_MINIMO_GB", 2) * GiB),
            token_days=max(1, int(number("ARQUIVO_SESSAO_DIAS", 90))),
            partial_ttl_hours=max(1, int(number("ARQUIVO_PARCIAL_HORAS", 72))),
            trust_proxy=text("ARQUIVO_CONFIAR_PROXY", "1").lower() not in ("0", "false", "nao", "não", "no"),
        )

    def ensure_dirs(self) -> None:
        for path in (self.config_dir, self.data_dir, self.upload_dir, self.partial_dir, self.log_dir):
            path.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Nomes de arquivo
# ---------------------------------------------------------------------------

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
MAX_NAME = 150


def sanitize_component(value: Any, fallback: str, max_len: int = MAX_NAME) -> str:
    """Nome seguro para um único componente de caminho no Windows (sem pastas)."""
    name = unicodedata.normalize("NFC", str(value or ""))
    name = name.replace("\\", "/").split("/")[-1]
    name = _INVALID_CHARS.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name or set(name) <= {"_"}:
        name = fallback
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    ext = ext[:16]
    if stem.split(".")[0].upper() in _RESERVED_NAMES:
        stem = "_" + stem
    room = max_len - (len(ext) + 1 if ext else 0)
    stem = stem[: max(1, room)].rstrip(" .") or fallback
    return f"{stem}.{ext}" if ext else stem


def sanitize_folder(value: Any) -> str:
    """Pasta opcional informada no celular — um único nível, ou vazio."""
    raw = unicodedata.normalize("NFC", str(value or "")).strip()
    if not raw:
        return ""
    # Barras viram traço: "OS 1234/2026" -> "OS 1234-2026" (sem subpastas nem "..").
    raw = raw.replace("/", "-").replace("\\", "-")
    name = sanitize_component(raw, fallback="", max_len=80).strip(" .-_")
    return name if re.search(r"\w", name) else ""


def _reserve_unique(directory: Path, name: str) -> Path:
    """Cria um arquivo vazio com nome livre (nome, nome (2), ...) e devolve o caminho."""
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    for n in range(1, 10000):
        candidate = name if n == 1 else (f"{stem} ({n}).{ext}" if ext else f"{stem} ({n})")
        path = directory / candidate
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            continue
        os.close(fd)
        return path
    raise UploadError(409, "Não há nome livre para este arquivo na pasta de destino.")


# ---------------------------------------------------------------------------
# Usuários e sessões
# ---------------------------------------------------------------------------

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,39}$")
PBKDF2_ITERATIONS = 390_000
MIN_PASSWORD = 8


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "pbkdf2_sha256${}${}${}".format(
        iterations, base64.b64encode(salt).decode(), base64.b64encode(digest).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_b64, digest_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest, expected)


_DUMMY_HASH = hash_password(secrets.token_hex(8), iterations=PBKDF2_ITERATIONS)


def normalize_username(name: str) -> str:
    value = (name or "").strip().lower()
    if not USERNAME_RE.match(value):
        raise ValueError("Usuário deve ter 2 a 40 caracteres: letras minúsculas, números, ponto, hífen ou sublinhado.")
    return value


class UserStore:
    """Arquivo JSON ``config/usuarios.json`` com hash PBKDF2 por usuário."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._cache: Optional[Tuple[int, Dict[str, Any]]] = None

    def _load(self) -> Dict[str, Any]:
        try:
            mtime = self.path.stat().st_mtime_ns
        except FileNotFoundError:
            return {"usuarios": {}}
        if self._cache and self._cache[0] == mtime:
            return self._cache[1]
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data.get("usuarios"), dict):
            data["usuarios"] = {}
        self._cache = (mtime, data)
        return data

    def _save(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
        self._cache = None

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            user = self._load()["usuarios"].get(name)
            return dict(user) if isinstance(user, dict) else None

    def authenticate(self, name: str, password: str) -> Optional[Dict[str, Any]]:
        try:
            key = normalize_username(name)
        except ValueError:
            key = ""
        user = self.get(key) if key else None
        stored = user.get("senha") if user else None
        ok = verify_password(password, stored or _DUMMY_HASH)
        if not user or not stored or not ok or not user.get("ativo", True):
            return None
        user["nome"] = key
        return user

    def set_password(self, name: str, password: str, create: bool) -> None:
        key = normalize_username(name)
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"A senha precisa ter pelo menos {MIN_PASSWORD} caracteres.")
        with self._lock:
            data = self._load()
            users = data["usuarios"]
            if create and key in users:
                raise ValueError(f"Usuário {key} já existe.")
            if not create and key not in users:
                raise ValueError(f"Usuário {key} não existe.")
            user = users.setdefault(key, {"ativo": True, "geracao": 0, "criado": _now_iso()})
            user["senha"] = hash_password(password)
            # Trocar a senha encerra as sessões abertas nos celulares.
            user["geracao"] = int(user.get("geracao", 0)) + (0 if create else 1)
            user["atualizado"] = _now_iso()
            self._save(data)

    def set_active(self, name: str, active: bool) -> None:
        key = normalize_username(name)
        with self._lock:
            data = self._load()
            user = data["usuarios"].get(key)
            if not user:
                raise ValueError(f"Usuário {key} não existe.")
            user["ativo"] = active
            user["geracao"] = int(user.get("geracao", 0)) + 1
            user["atualizado"] = _now_iso()
            self._save(data)

    def remove(self, name: str) -> None:
        key = normalize_username(name)
        with self._lock:
            data = self._load()
            if key not in data["usuarios"]:
                raise ValueError(f"Usuário {key} não existe.")
            del data["usuarios"][key]
            self._save(data)

    def list(self) -> List[Tuple[str, bool]]:
        with self._lock:
            return sorted((k, bool(v.get("ativo", True))) for k, v in self._load()["usuarios"].items())


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Tokens:
    """Token assinado (HMAC-SHA256): ``usuario|expira|geracao``."""

    def __init__(self, secret: bytes, days: int):
        self.secret = secret
        self.days = days

    def _sign(self, payload: bytes) -> bytes:
        return hmac.new(self.secret, payload, hashlib.sha256).digest()

    def issue(self, user: str, generation: int) -> Tuple[str, int]:
        expires = int(time.time()) + self.days * 86400
        payload = f"{user}|{expires}|{generation}".encode("utf-8")
        return f"{_b64url(payload)}.{_b64url(self._sign(payload))}", expires

    def verify(self, token: str) -> Optional[Tuple[str, int]]:
        try:
            payload_b64, sig_b64 = token.split(".", 1)
            payload = _b64url_decode(payload_b64)
            if not hmac.compare_digest(self._sign(payload), _b64url_decode(sig_b64)):
                return None
            user, expires, generation = payload.decode("utf-8").split("|")
            if int(expires) < time.time():
                return None
            return user, int(generation)
        except (ValueError, TypeError, UnicodeDecodeError):
            return None


def load_secret(config_dir: Path) -> bytes:
    path = config_dir / "secret.key"
    if not path.is_file():
        config_dir.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w", encoding="ascii") as fh:
                fh.write(secrets.token_hex(32))
        except FileExistsError:
            pass
    secret = path.read_text(encoding="ascii").strip()
    if len(secret) < 32:
        raise SystemExit(f"{path} inválido: apague-o para gerar outro (isso encerra todas as sessões).")
    return secret.encode("ascii")


class LoginLimiter:
    """Bloqueia o IP após várias senhas erradas seguidas."""

    def __init__(self, max_failures: int = 10, window_s: int = 900):
        self.max_failures = max_failures
        self.window_s = window_s
        self._lock = threading.Lock()
        self._failures: Dict[str, List[float]] = {}

    def _recent(self, ip: str, now: float) -> List[float]:
        items = [t for t in self._failures.get(ip, []) if now - t < self.window_s]
        if items:
            self._failures[ip] = items
        else:
            self._failures.pop(ip, None)
        return items

    def blocked(self, ip: str) -> bool:
        with self._lock:
            return len(self._recent(ip, time.time())) >= self.max_failures

    def fail(self, ip: str) -> None:
        with self._lock:
            now = time.time()
            self._failures[ip] = self._recent(ip, now) + [now]

    def reset(self, ip: str) -> None:
        with self._lock:
            self._failures.pop(ip, None)


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# Envios em blocos
# ---------------------------------------------------------------------------

class UploadError(Exception):
    def __init__(self, status: int, message: str, extra: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra or {}


_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class UploadManager:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._lock = threading.Lock()
        self._locks: Dict[str, threading.Lock] = {}
        self._journal_lock = threading.Lock()

    # -- arquivos de controle ------------------------------------------------
    def _meta_path(self, upload_id: str) -> Path:
        return self.cfg.partial_dir / f"{upload_id}.json"

    def _part_path(self, upload_id: str) -> Path:
        return self.cfg.partial_dir / f"{upload_id}.part"

    def _lock_for(self, upload_id: str) -> threading.Lock:
        with self._lock:
            return self._locks.setdefault(upload_id, threading.Lock())

    def _read_meta(self, upload_id: str) -> Optional[Dict[str, Any]]:
        if not _ID_RE.match(upload_id or ""):
            return None
        try:
            return json.loads(self._meta_path(upload_id).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return None

    def _write_meta(self, meta: Dict[str, Any]) -> None:
        path = self._meta_path(meta["id"])
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def _require(self, user: str, upload_id: str) -> Dict[str, Any]:
        meta = self._read_meta(upload_id)
        if not meta or meta.get("usuario") != user:
            raise UploadError(404, "Envio não encontrado (expirou ou foi cancelado).")
        return meta

    def _received(self, upload_id: str) -> int:
        try:
            return self._part_path(upload_id).stat().st_size
        except FileNotFoundError:
            return 0

    def _public(self, meta: Dict[str, Any]) -> Dict[str, Any]:
        done = bool(meta.get("concluido"))
        result = {
            "id": meta["id"],
            "nome": meta["nome"],
            "tamanho": meta["tamanho"],
            "recebido": meta["tamanho"] if done else self._received(meta["id"]),
            "bloco": self.cfg.chunk_size,
            "concluido": done,
        }
        if done:
            result.update(meta.get("resultado") or {})
        return result

    # -- operações -----------------------------------------------------------
    def start(self, user: str, payload: Dict[str, Any], ip: str) -> Dict[str, Any]:
        name = sanitize_component(payload.get("nome"), fallback="arquivo")
        folder = sanitize_folder(payload.get("pasta"))
        size = payload.get("tamanho")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise UploadError(400, "Tamanho do arquivo inválido.")
        if size > self.cfg.max_file_size:
            raise UploadError(413, f"Arquivo maior que o limite de {self.cfg.max_file_size / GiB:.0f} GB.")
        key = str(payload.get("chave") or "")[:400]
        modified = payload.get("modificado")
        if not isinstance(modified, (int, float)) or isinstance(modified, bool):
            modified = None
        mime = str(payload.get("tipo") or "")[:120]

        # Retomada: mesmo arquivo (chave do aparelho) ainda incompleto deste usuário.
        if key:
            for meta_path in self.cfg.partial_dir.glob("*.json"):
                meta = self._read_meta(meta_path.stem)
                if (
                    meta
                    and not meta.get("concluido")
                    and meta.get("usuario") == user
                    and meta.get("chave") == key
                    and meta.get("tamanho") == size
                    and meta.get("nome") == name
                    and meta.get("pasta", "") == folder
                ):
                    log.info("Retomando envio %s (%s, %s) de %s", meta["id"], name, _fmt_size(size), user)
                    return self._public(meta)

        self._check_space(size)
        upload_id = uuid.uuid4().hex
        meta = {
            "id": upload_id,
            "usuario": user,
            "nome": name,
            "pasta": folder,
            "tamanho": size,
            "tipo": mime,
            "modificado": modified,
            "chave": key,
            "ip": ip,
            "criado": _now_iso(),
            "atualizado": time.time(),
        }
        self._part_path(upload_id).touch()
        self._write_meta(meta)
        log.info("Novo envio %s: %s (%s) de %s [%s]", upload_id, name, _fmt_size(size), user, ip)
        return self._public(meta)

    def _check_space(self, size: int) -> None:
        needed = size + self.cfg.min_free_bytes
        for directory in {self.cfg.partial_dir, self.cfg.upload_dir}:
            try:
                free = shutil.disk_usage(directory).free
            except OSError:
                continue
            if free < needed:
                log.warning("Espaço insuficiente em %s: livre %s, necessário %s", directory, _fmt_size(free), _fmt_size(needed))
                raise UploadError(507, "Espaço insuficiente no servidor para este arquivo.")

    def status(self, user: str, upload_id: str) -> Dict[str, Any]:
        return self._public(self._require(user, upload_id))

    def write_chunk(self, user: str, upload_id: str, offset: int, data: bytes, sha256: Optional[str]) -> Dict[str, Any]:
        with self._lock_for(upload_id):
            meta = self._require(user, upload_id)
            if meta.get("concluido"):
                raise UploadError(409, "Envio já concluído.", {"recebido": meta["tamanho"]})
            current = self._received(upload_id)
            if offset != current:
                raise UploadError(409, "Posição do bloco diverge do servidor.", {"recebido": current})
            if not data:
                raise UploadError(400, "Bloco vazio.")
            if current + len(data) > meta["tamanho"]:
                raise UploadError(400, "O bloco ultrapassa o tamanho declarado do arquivo.", {"recebido": current})
            if sha256 and not hmac.compare_digest(hashlib.sha256(data).hexdigest(), sha256.lower()):
                raise UploadError(400, "Bloco corrompido na transmissão (SHA-256 não confere).", {"recebido": current})
            with open(self._part_path(upload_id), "r+b") as fh:
                fh.seek(offset)
                fh.write(data)
                fh.truncate()
                fh.flush()
                os.fsync(fh.fileno())
            meta["atualizado"] = time.time()
            self._write_meta(meta)
            return self._public(meta)

    def finish(self, user: str, upload_id: str, ip: str) -> Dict[str, Any]:
        with self._lock_for(upload_id):
            meta = self._require(user, upload_id)
            if meta.get("concluido"):
                # Resposta anterior se perdeu na rede: devolve o mesmo resultado.
                return self._public(meta)
            received = self._received(upload_id)
            if received != meta["tamanho"]:
                raise UploadError(409, "O arquivo ainda não chegou inteiro.", {"recebido": received})

            day = dt.date.today().isoformat()
            dest_dir = self.cfg.upload_dir / user / day
            if meta.get("pasta"):
                dest_dir = dest_dir / meta["pasta"]
            dest_dir.mkdir(parents=True, exist_ok=True)
            dest = _reserve_unique(dest_dir, meta["nome"])
            part = self._part_path(upload_id)
            try:
                try:
                    os.replace(part, dest)
                except OSError:
                    shutil.move(str(part), str(dest))  # outro volume (ex.: compartilhamento de rede)
            except Exception:
                try:
                    if dest.stat().st_size == 0:
                        dest.unlink()
                except OSError:
                    pass
                raise
            if meta.get("modificado"):
                try:
                    stamp = float(meta["modificado"]) / 1000.0
                    if 0 < stamp < time.time() + 86400:
                        os.utime(dest, (time.time(), stamp))
                except (OSError, ValueError, OverflowError):
                    pass

            relative = dest.relative_to(self.cfg.upload_dir).as_posix()
            meta["concluido"] = True
            meta["atualizado"] = time.time()
            meta["resultado"] = {"arquivo": dest.name, "caminho": relative}
            self._write_meta(meta)
            self._journal({
                "quando": _now_iso(),
                "usuario": user,
                "ip": ip,
                "nome_original": meta["nome"],
                "arquivo": dest.name,
                "caminho": relative,
                "tamanho": meta["tamanho"],
                "tipo": meta.get("tipo", ""),
            })
            log.info("Concluído %s: %s (%s) de %s -> %s", upload_id, meta["nome"], _fmt_size(meta["tamanho"]), user, relative)
            return self._public(meta)

    def cancel(self, user: str, upload_id: str) -> None:
        with self._lock_for(upload_id):
            meta = self._require(user, upload_id)
            if meta.get("concluido"):
                return
            for path in (self._part_path(upload_id), self._meta_path(upload_id)):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            log.info("Cancelado %s (%s) por %s", upload_id, meta.get("nome"), user)
        with self._lock:
            self._locks.pop(upload_id, None)

    def cleanup(self) -> int:
        """Apaga parciais abandonados e registros de concluídos mais velhos que o prazo."""
        limit = time.time() - self.cfg.partial_ttl_hours * 3600
        removed = 0
        for path in list(self.cfg.partial_dir.glob("*")):
            upload_id = path.stem
            if path.suffix == ".json":
                meta = self._read_meta(upload_id)
                stamp = float(meta.get("atualizado", 0)) if meta else 0.0
            else:
                if self._meta_path(upload_id).exists():
                    continue
                try:
                    stamp = path.stat().st_mtime
                except OSError:
                    continue
            if stamp >= limit:
                continue
            lock = self._lock_for(upload_id)
            with lock:
                for victim in (self._part_path(upload_id), self._meta_path(upload_id), path):
                    try:
                        victim.unlink()
                        removed += 1
                    except FileNotFoundError:
                        pass
            with self._lock:
                self._locks.pop(upload_id, None)
        if removed:
            log.info("Limpeza: %d arquivo(s) de controle removido(s)", removed)
        return removed

    # -- registro ------------------------------------------------------------
    @property
    def journal_path(self) -> Path:
        return self.cfg.data_dir / "registro.jsonl"

    def _journal(self, entry: Dict[str, Any]) -> None:
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._journal_lock:
            with open(self.journal_path, "a", encoding="utf-8") as fh:
                fh.write(line)

    def recent(self, user: str, limit: int = 20) -> List[Dict[str, Any]]:
        path = self.journal_path
        try:
            with open(path, "rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                fh.seek(max(0, size - 512 * 1024))
                chunk = fh.read()
        except FileNotFoundError:
            return []
        items: List[Dict[str, Any]] = []
        for raw in reversed(chunk.splitlines()):
            try:
                entry = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if entry.get("usuario") != user:
                continue
            items.append({k: entry.get(k) for k in ("quando", "arquivo", "caminho", "tamanho", "tipo")})
            if len(items) >= limit:
                break
        return items


def _fmt_size(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".txt": "text/plain; charset=utf-8",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(self)",
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; "
        "connect-src 'self'; manifest-src 'self'; worker-src 'self'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    ),
}

MAX_JSON_BODY = 64 * 1024
MAX_DRAIN = 64 * MiB  # acima do client_max_body_size (20m) da location do Nginx


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        cfg.ensure_dirs()
        self.users = UserStore(cfg.config_dir / "usuarios.json")
        self.tokens = Tokens(load_secret(cfg.config_dir), cfg.token_days)
        self.uploads = UploadManager(cfg)
        self.limiter = LoginLimiter()


class ArquivoServer(ThreadingHTTPServer):
    daemon_threads = True
    # No Windows SO_REUSEADDR deixa dois processos escutarem a mesma porta.
    allow_reuse_address = False
    request_queue_size = 64

    def __init__(self, app: App, address: Optional[Tuple[str, int]] = None):
        self.app = app
        super().__init__(address or (app.cfg.host, app.cfg.port), ArquivoHandler)


class ArquivoHandler(BaseHTTPRequestHandler):
    server_version = f"Arquivo/{VERSION}"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 120

    # -- utilidades ----------------------------------------------------------
    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: D401 - formato do http.server
        log.debug("%s %s", self.client_ip(), fmt % args)

    def client_ip(self) -> str:
        remote = self.client_address[0] if self.client_address else ""
        if self.app.cfg.trust_proxy and remote in ("127.0.0.1", "::1"):
            forwarded = (self.headers.get("X-Real-IP") or "").strip()
            if forwarded:
                return forwarded[:64]
        return remote

    def _content_length(self) -> int:
        raw = self.headers.get("Content-Length")
        if raw is None:
            if self.headers.get("Transfer-Encoding"):
                self._body_pending = True
                raise UploadError(411, "Envie o corpo com Content-Length.")
            return 0
        try:
            value = int(raw)
        except ValueError:
            raise UploadError(400, "Content-Length inválido.")
        if value < 0:
            raise UploadError(400, "Content-Length inválido.")
        return value

    def _read_body(self, limit: int) -> bytes:
        length = self._content_length()
        if length > limit:
            raise UploadError(413, "Corpo da requisição grande demais.")
        buf = bytearray(length)
        view = memoryview(buf)
        got = 0
        while got < length:
            n = self.rfile.readinto(view[got:])
            if not n:
                raise ConnectionError("conexão encerrada no meio do corpo")
            got += n
        self._body_pending = False
        return bytes(buf)

    def _drain_body(self) -> None:
        """Descarta o corpo não lido antes de responder com erro.

        Sem isso, responder 401/400 a um PUT de 8 MB e fechar a conexão faz o
        Nginx (ainda enviando o corpo) devolver 502 ao celular, que tentaria de
        novo em vez de pedir login.
        """
        if not self._body_pending:
            return
        try:
            remaining = int(self.headers.get("Content-Length") or "")
        except ValueError:
            return
        if remaining < 0 or remaining > MAX_DRAIN:
            return  # grande demais: fecha a conexão (já marcado em _send)
        try:
            while remaining > 0:
                data = self.rfile.read(min(remaining, 256 * 1024))
                if not data:
                    return
                remaining -= len(data)
            self._body_pending = False
        except (OSError, ValueError):
            return

    def _read_json(self) -> Dict[str, Any]:
        body = self._read_body(MAX_JSON_BODY)
        if not body:
            return {}
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise UploadError(400, "JSON inválido.")
        if not isinstance(data, dict):
            raise UploadError(400, "JSON inválido.")
        return data

    def _send(self, status: int, body: bytes, content_type: str, headers: Optional[Dict[str, str]] = None) -> None:
        if self._body_pending:
            # Corpo não lido: a conexão não pode ser reaproveitada.
            self.close_connection = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _auth(self) -> str:
        header = self.headers.get("Authorization") or ""
        token = header[7:].strip() if header[:7].lower() == "bearer " else ""
        verified = self.app.tokens.verify(token) if token else None
        if verified:
            name, generation = verified
            user = self.app.users.get(name)
            if user and user.get("ativo", True) and int(user.get("geracao", 0)) == generation:
                return name
        raise UploadError(401, "Sessão expirada. Entre novamente.")

    # -- despacho ------------------------------------------------------------
    def do_GET(self) -> None:
        self._dispatch()

    def do_HEAD(self) -> None:
        self._dispatch()

    def do_POST(self) -> None:
        self._dispatch()

    def do_PUT(self) -> None:
        self._dispatch()

    def do_DELETE(self) -> None:
        self._dispatch()

    def _dispatch(self) -> None:
        self._body_pending = bool(self.headers.get("Content-Length", "0") not in ("", "0") or self.headers.get("Transfer-Encoding"))
        try:
            parts = urlsplit(self.path)
            path = parts.path
            if path.startswith("/api/"):
                self._api(path[len("/api/"):], parse_qs(parts.query))
            elif self.command in ("GET", "HEAD"):
                self._static(path)
            elif self.command == "POST" and path == "/compartilhar":
                # Compartilhamento do Android sem service worker ativo: volta ao app.
                self._send(303, b"", "text/plain; charset=utf-8", {"Location": "./?compartilhado=0"})
            else:
                self._json(405, {"erro": "Método não permitido."})
        except UploadError as exc:
            self._drain_body()
            self._json(exc.status, {"erro": exc.message, **exc.extra})
        except (ConnectionError, TimeoutError, socket.timeout):
            self.close_connection = True
        except Exception:
            log.exception("Erro em %s %s", self.command, self.path)
            try:
                self._json(500, {"erro": "Erro interno no servidor."})
            except OSError:
                self.close_connection = True

    def _api(self, route: str, query: Dict[str, List[str]]) -> None:
        method = self.command
        segments = [s for s in route.split("/") if s]
        ip = self.client_ip()
        uploads = self.app.uploads

        if segments == ["health"] and method in ("GET", "HEAD"):
            return self._json(200, {"ok": True, "versao": VERSION})

        if segments == ["login"] and method == "POST":
            if self.app.limiter.blocked(ip):
                raise UploadError(429, "Muitas tentativas. Aguarde alguns minutos.")
            data = self._read_json()
            user = self.app.users.authenticate(str(data.get("usuario") or ""), str(data.get("senha") or ""))
            if not user:
                self.app.limiter.fail(ip)
                typed = str(data.get("usuario") or "")
                try:
                    known = self.app.users.get(normalize_username(typed))
                except ValueError:
                    known = None
                motivo = "usuário inexistente" if not known else ("usuário desativado" if not known.get("ativo", True) else "senha incorreta")
                log.warning("Login recusado para %r (%s) [%s]", typed[:40], motivo, ip)
                raise UploadError(401, "Usuário ou senha incorretos.")
            self.app.limiter.reset(ip)
            token, expires = self.app.tokens.issue(user["nome"], int(user.get("geracao", 0)))
            log.info("Login de %s [%s]", user["nome"], ip)
            return self._json(200, {"token": token, "usuario": user["nome"], "expira": expires})

        user = self._auth()

        if segments == ["me"] and method == "GET":
            return self._json(200, {
                "usuario": user,
                "bloco": self.app.cfg.chunk_size,
                "max_arquivo": self.app.cfg.max_file_size,
                "versao": VERSION,
            })

        if segments == ["recentes"] and method == "GET":
            return self._json(200, {"itens": uploads.recent(user)})

        if segments == ["uploads"] and method == "POST":
            return self._json(201, uploads.start(user, self._read_json(), ip))

        if len(segments) >= 2 and segments[0] == "uploads":
            upload_id = segments[1]
            if len(segments) == 2 and method == "GET":
                return self._json(200, uploads.status(user, upload_id))
            if len(segments) == 2 and method == "PUT":
                try:
                    offset = int((query.get("offset") or [""])[0])
                except ValueError:
                    raise UploadError(400, "Parâmetro offset inválido.")
                sha = (self.headers.get("X-Chunk-SHA256") or "").strip()
                if sha and not _SHA_RE.match(sha):
                    raise UploadError(400, "Cabeçalho X-Chunk-SHA256 inválido.")
                data = self._read_body(self.app.cfg.chunk_size)
                return self._json(200, uploads.write_chunk(user, upload_id, offset, data, sha or None))
            if len(segments) == 2 and method == "DELETE":
                uploads.cancel(user, upload_id)
                return self._json(200, {"ok": True})
            if segments[2:] == ["concluir"] and method == "POST":
                self._read_body(MAX_JSON_BODY)
                return self._json(200, uploads.finish(user, upload_id, ip))

        raise UploadError(404, "Rota não encontrada.")

    def _static(self, path: str) -> None:
        web_dir = self.app.cfg.web_dir
        rel = unquote(path).lstrip("/")
        if not rel or rel.endswith("/"):
            rel += "index.html"
        target = (web_dir / rel).resolve()
        if web_dir not in target.parents or not target.is_file():
            return self._send(404, "Não encontrado".encode("utf-8"), "text/plain; charset=utf-8")
        ctype = STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream")
        stat = target.stat()
        etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
        headers = {"ETag": etag, "Cache-Control": "no-cache"}
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._send(200, target.read_bytes(), ctype, headers)


# ---------------------------------------------------------------------------
# Execução
# ---------------------------------------------------------------------------

def setup_logging(cfg: Config, verbose: bool = False) -> None:
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    file_handler = logging.handlers.RotatingFileHandler(
        cfg.log_dir / "arquivo.log", maxBytes=5 * MiB, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)
    log.handlers[:] = [file_handler, console]
    log.setLevel(logging.DEBUG if verbose else logging.INFO)
    log.propagate = False


def _cleanup_loop(app: App, stop: threading.Event) -> None:
    while not stop.wait(1800):
        try:
            app.uploads.cleanup()
        except Exception:
            log.exception("Falha na limpeza de envios parciais")


def serve(cfg: Config, verbose: bool = False) -> None:
    setup_logging(cfg, verbose)
    app = App(cfg)
    if not app.users.list():
        log.warning("Nenhum usuário cadastrado. Use: python arquivo_server.py usuario adicionar <nome>")
    if not (cfg.web_dir / "index.html").is_file():
        log.warning("index.html não encontrado em %s", cfg.web_dir)
    app.uploads.cleanup()
    server = ArquivoServer(app)
    stop = threading.Event()
    threading.Thread(target=_cleanup_loop, args=(app, stop), name="limpeza", daemon=True).start()
    log.info(
        "Arquivo %s em http://%s:%d — uploads em %s (bloco %s, máx. %s)",
        VERSION, cfg.host, cfg.port, cfg.upload_dir, _fmt_size(cfg.chunk_size), _fmt_size(cfg.max_file_size),
    )
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        log.info("Servidor encerrado")


PASSWORD_ENV = "ARQUIVO_NOVA_SENHA"


def _ask_password(from_stdin: bool, from_env: bool = False, confirm: bool = True) -> str:
    if from_env:
        # Variável de ambiente é Unicode no Windows: preserva acentos e "ç",
        # ao contrário do pipe do PowerShell 5.1 (ASCII remoto, BOM local).
        value = os.environ.pop(PASSWORD_ENV, None)
        if value is None:
            raise ValueError(f"Variável {PASSWORD_ENV} não definida.")
        return value
    if from_stdin:
        raw = sys.stdin.buffer.readline()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode(sys.stdin.encoding or "cp1252", errors="strict")
        return text.lstrip("﻿").rstrip("\r\n")
    first = getpass.getpass("Senha: ")
    if confirm and first != getpass.getpass("Repita a senha: "):
        raise ValueError("As senhas não conferem.")
    return first


def manage_users(cfg: Config, action: str, name: Optional[str], from_stdin: bool, from_env: bool = False) -> int:
    store = UserStore(cfg.config_dir / "usuarios.json")
    if action == "listar":
        users = store.list()
        if not users:
            print("Nenhum usuário cadastrado.")
        for user, active in users:
            print(f"{user}{'' if active else '  (desativado)'}")
        return 0
    if not name:
        print("Informe o nome do usuário.", file=sys.stderr)
        return 2
    try:
        if action == "adicionar":
            store.set_password(name, _ask_password(from_stdin, from_env), create=True)
            print(f"Usuário {normalize_username(name)} criado.")
        elif action == "senha":
            store.set_password(name, _ask_password(from_stdin, from_env), create=False)
            print("Senha alterada; sessões anteriores encerradas.")
        elif action == "testar":
            key = normalize_username(name)
            if not store.get(key):
                print(f"Usuário {key} não existe.")
                return 1
            ok = store.authenticate(key, _ask_password(from_stdin, from_env, confirm=False)) is not None
            print("Senha CONFERE." if ok else "Senha NÃO confere.")
            return 0 if ok else 1
        elif action in ("ativar", "desativar"):
            store.set_active(name, action == "ativar")
            print(f"Usuário {normalize_username(name)} {'ativado' if action == 'ativar' else 'desativado'}.")
        elif action == "remover":
            store.remove(name)
            print(f"Usuário {normalize_username(name)} removido.")
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Servidor do PWA /arquivo")
    parser.add_argument("--raiz", help="Pasta raiz (padrão: pasta acima de server/ ou ARQUIVO_ROOT)")
    sub = parser.add_subparsers(dest="comando")
    p_serve = sub.add_parser("serve", help="Inicia o servidor HTTP")
    p_serve.add_argument("--host")
    p_serve.add_argument("--porta", type=int)
    p_serve.add_argument("-v", "--verbose", action="store_true")
    p_user = sub.add_parser("usuario", help="Gerencia usuários")
    p_user.add_argument("acao", choices=["adicionar", "senha", "testar", "ativar", "desativar", "remover", "listar"])
    p_user.add_argument("nome", nargs="?")
    p_user.add_argument("--senha-stdin", action="store_true", help="Lê a senha da entrada padrão (UTF-8)")
    p_user.add_argument("--senha-env", action="store_true", help=f"Lê a senha da variável {PASSWORD_ENV} (use em sessão remota)")
    args = parser.parse_args(argv)

    overrides: Dict[str, str] = {}
    if getattr(args, "host", None):
        overrides["ARQUIVO_HOST"] = args.host
    if getattr(args, "porta", None):
        overrides["ARQUIVO_PORTA"] = str(args.porta)
    cfg = Config.load(Path(args.raiz) if args.raiz else None, overrides)

    if args.comando == "usuario":
        return manage_users(cfg, args.acao, args.nome, args.senha_stdin, args.senha_env)
    serve(cfg, verbose=getattr(args, "verbose", False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
