"""Testes do servidor /arquivo — sobe o servidor real numa porta livre.

Rodar: python -m pytest arquivo/tests -q
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

import arquivo_server as srv  # noqa: E402

KB = 1024
WEB_DIR = Path(__file__).resolve().parents[1] / "web"


@pytest.fixture()
def server(tmp_path):
    cfg = srv.Config.load(tmp_path, {
        "ARQUIVO_WEB_DIR": str(WEB_DIR),
        "ARQUIVO_BLOCO_MB": "1",
        "ARQUIVO_ESPACO_MINIMO_GB": "0",
        "ARQUIVO_MAX_ARQUIVO_GB": "0.01",
    })
    app = srv.App(cfg)
    app.users.set_password("lucas", "senha-forte-1", create=True)
    httpd = srv.ArquivoServer(app, ("127.0.0.1", 0))
    thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()


class Client:
    def __init__(self, httpd):
        self.port = httpd.server_address[1]
        self.token = None

    def request(self, method, path, body=None, headers=None, raw=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        if self.token:
            hdrs.setdefault("Authorization", f"Bearer {self.token}")
        if body is not None and not isinstance(body, (bytes, bytearray)):
            body = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=body, headers=hdrs)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        if raw:
            return resp, data
        return resp.status, (json.loads(data) if data else None)

    def login(self, user="lucas", password="senha-forte-1"):
        status, data = self.request("POST", "/api/login", {"usuario": user, "senha": password})
        assert status == 200, data
        self.token = data["token"]
        return data

    def upload(self, content: bytes, name="foto.heic", pasta="", chave="k1", chunk=KB * KB):
        status, info = self.request("POST", "/api/uploads", {
            "nome": name, "tamanho": len(content), "tipo": "image/heic",
            "modificado": 1700000000000, "pasta": pasta, "chave": chave,
        })
        assert status == 201, info
        offset = info["recebido"]
        while offset < len(content):
            piece = content[offset:offset + chunk]
            status, data = self.request(
                "PUT", f"/api/uploads/{info['id']}?offset={offset}", piece,
                {"Content-Type": "application/octet-stream", "X-Chunk-SHA256": hashlib.sha256(piece).hexdigest()},
            )
            assert status == 200, data
            offset = data["recebido"]
        status, done = self.request("POST", f"/api/uploads/{info['id']}/concluir", {})
        assert status == 200, done
        return info, done


def test_login_e_autorizacao(server):
    c = Client(server)
    assert c.request("GET", "/api/me")[0] == 401
    assert c.request("POST", "/api/login", {"usuario": "lucas", "senha": "errada"})[0] == 401
    assert c.request("POST", "/api/login", {"usuario": "ninguem", "senha": "senha-forte-1"})[0] == 401
    c.login("LUCAS")
    status, me = c.request("GET", "/api/me")
    assert status == 200 and me["usuario"] == "lucas" and me["bloco"] == KB * KB


def test_token_adulterado_e_troca_de_senha(server):
    c = Client(server)
    c.login()
    good = c.token
    c.token = good[:-2] + ("AA" if not good.endswith("AA") else "BB")
    assert c.request("GET", "/api/me")[0] == 401
    c.token = good
    server.app.users.set_password("lucas", "outra-senha-2", create=False)
    assert c.request("GET", "/api/me")[0] == 401
    server.app.users.set_active("lucas", False)
    assert c.request("POST", "/api/login", {"usuario": "lucas", "senha": "outra-senha-2"})[0] == 401


def test_bloqueio_por_tentativas(server):
    c = Client(server)
    for _ in range(10):
        assert c.request("POST", "/api/login", {"usuario": "lucas", "senha": "x"})[0] == 401
    assert c.request("POST", "/api/login", {"usuario": "lucas", "senha": "senha-forte-1"})[0] == 429


def test_envio_em_blocos_preserva_bytes(server):
    c = Client(server)
    c.login()
    content = os.urandom(2 * KB * KB + 12345)
    _, done = c.upload(content, name="IMG_0001.HEIC", pasta="OS 1234/2026")
    assert done["concluido"] is True
    dest = server.app.cfg.upload_dir / done["caminho"]
    assert done["caminho"].startswith("lucas/") and "/OS 1234-2026/" in done["caminho"]
    assert dest.read_bytes() == content
    assert abs(dest.stat().st_mtime - 1700000000) < 2  # data original do aparelho
    # Repetir o concluir (resposta perdida) devolve o mesmo resultado, sem duplicar.
    status, again = c.request("POST", f"/api/uploads/{done['id']}/concluir", {})
    assert status == 200 and again["caminho"] == done["caminho"]
    status, rec = c.request("GET", "/api/recentes")
    assert status == 200 and rec["itens"][0]["caminho"] == done["caminho"]
    assert rec["itens"][0]["tamanho"] == len(content)


def test_nomes_repetidos_nao_sobrescrevem(server):
    c = Client(server)
    c.login()
    _, a = c.upload(b"primeiro", name="image.jpg", chave="a")
    _, b = c.upload(b"segundo", name="image.jpg", chave="b")
    assert a["arquivo"] == "image.jpg" and b["arquivo"] == "image (2).jpg"
    up = server.app.cfg.upload_dir
    assert (up / a["caminho"]).read_bytes() == b"primeiro"
    assert (up / b["caminho"]).read_bytes() == b"segundo"


def test_arquivo_vazio(server):
    c = Client(server)
    c.login()
    _, done = c.upload(b"", name="vazio.txt")
    assert (server.app.cfg.upload_dir / done["caminho"]).read_bytes() == b""


def test_retomada_offset_e_integridade(server):
    c = Client(server)
    c.login()
    content = os.urandom(3 * KB * KB)
    meta = {"nome": "video.mov", "tamanho": len(content), "tipo": "video/quicktime", "chave": "mov-1"}
    status, info = c.request("POST", "/api/uploads", meta)
    assert status == 201 and info["recebido"] == 0
    first = content[: KB * KB]
    hdr = {"Content-Type": "application/octet-stream"}
    assert c.request("PUT", f"/api/uploads/{info['id']}?offset=0", first, hdr)[0] == 200
    # Bloco repetido (resposta perdida): 409 com a posição real.
    status, data = c.request("PUT", f"/api/uploads/{info['id']}?offset=0", first, hdr)
    assert status == 409 and data["recebido"] == KB * KB
    # SHA-256 errado não grava.
    bad = dict(hdr, **{"X-Chunk-SHA256": "0" * 64})
    status, data = c.request("PUT", f"/api/uploads/{info['id']}?offset={KB * KB}", content[KB * KB: 2 * KB * KB], bad)
    assert status == 400 and data["recebido"] == KB * KB
    # Concluir antes da hora.
    status, data = c.request("POST", f"/api/uploads/{info['id']}/concluir", {})
    assert status == 409 and data["recebido"] == KB * KB
    # Novo "início" do mesmo arquivo retoma o envio existente.
    status, again = c.request("POST", "/api/uploads", meta)
    assert again["id"] == info["id"] and again["recebido"] == KB * KB
    # Bloco maior que o permitido.
    status, _ = c.request("PUT", f"/api/uploads/{info['id']}?offset={KB * KB}", content[KB * KB:], hdr)
    assert status == 413
    # Termina e confere.
    for off in (KB * KB, 2 * KB * KB):
        assert c.request("PUT", f"/api/uploads/{info['id']}?offset={off}", content[off: off + KB * KB], hdr)[0] == 200
    status, done = c.request("POST", f"/api/uploads/{info['id']}/concluir", {})
    assert status == 200
    assert (server.app.cfg.upload_dir / done["caminho"]).read_bytes() == content


def test_cancelar_e_isolamento_entre_usuarios(server):
    server.app.users.set_password("outro", "senha-forte-3", create=True)
    a, b = Client(server), Client(server)
    a.login()
    b.login("outro", "senha-forte-3")
    status, info = a.request("POST", "/api/uploads", {"nome": "x.bin", "tamanho": 10, "chave": "x"})
    assert b.request("GET", f"/api/uploads/{info['id']}")[0] == 404
    assert b.request("DELETE", f"/api/uploads/{info['id']}")[0] == 404
    assert a.request("DELETE", f"/api/uploads/{info['id']}")[0] == 200
    assert a.request("GET", f"/api/uploads/{info['id']}")[0] == 404


def test_limites(server):
    c = Client(server)
    c.login()
    too_big = int(0.01 * srv.GiB) + 1
    assert c.request("POST", "/api/uploads", {"nome": "g.bin", "tamanho": too_big})[0] == 413
    assert c.request("POST", "/api/uploads", {"nome": "g.bin", "tamanho": -1})[0] == 400
    assert c.request("POST", "/api/uploads", {"nome": "g.bin", "tamanho": "10"})[0] == 400
    status, info = c.request("POST", "/api/uploads", {"nome": "g.bin", "tamanho": 4})
    status, data = c.request("PUT", f"/api/uploads/{info['id']}?offset=0", b"12345", {"Content-Type": "application/octet-stream"})
    assert status == 400


def test_erro_descarta_corpo_e_mantem_conexao(server):
    """401 num PUT de bloco deve ler o corpo: senão o Nginx devolve 502 ao celular."""
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    body = os.urandom(KB * KB)
    conn.request("PUT", "/api/uploads/" + "0" * 32 + "?offset=0", body=body,
                 headers={"Content-Type": "application/octet-stream", "Authorization": "Bearer invalido"})
    resp = conn.getresponse()
    assert resp.status == 401 and json.loads(resp.read())["erro"]
    assert resp.getheader("Connection") != "close"
    # Mesma conexão continua utilizável (corpo foi consumido).
    conn.request("GET", "/api/health")
    resp = conn.getresponse()
    assert resp.status == 200 and json.loads(resp.read())["ok"] is True
    conn.close()


@pytest.mark.parametrize("raw, expected", [
    ("../../etc/passwd", "passwd"),
    ("C:\\Windows\\win.ini", "win.ini"),
    ("CON.txt", "_CON.txt"),
    ("a<b>c:d.jpg", "a_b_c_d.jpg"),
    ("  .  ", "arquivo"),
    ("foto.", "foto"),
    ("x" * 300 + ".jpeg", "x" * 145 + ".jpeg"),
    ("Café São Paulo.HEIC", "Café São Paulo.HEIC"),
])
def test_sanitize_component(raw, expected):
    assert srv.sanitize_component(raw, fallback="arquivo") == expected


def test_sanitize_folder():
    assert srv.sanitize_folder("../..") == ""
    assert srv.sanitize_folder("OS 1234/2026") == "OS 1234-2026"
    assert srv.sanitize_folder("   ") == ""


def test_estaticos_e_cabecalhos(server):
    c = Client(server)
    resp, body = c.request("GET", "/", raw=True)
    assert resp.status == 200 and b"manifest.webmanifest" in body
    assert resp.getheader("Content-Security-Policy")
    etag = resp.getheader("ETag")
    resp, _ = c.request("GET", "/index.html", headers={"If-None-Match": etag}, raw=True)
    assert resp.status == 304
    resp, body = c.request("GET", "/manifest.webmanifest", raw=True)
    assert resp.getheader("Content-Type").startswith("application/manifest+json")
    assert json.loads(body)["scope"] == "./"
    assert c.request("GET", "/../server/arquivo_server.py", raw=True)[0].status == 404
    assert c.request("GET", "/%2e%2e/server/arquivo_server.py", raw=True)[0].status == 404
    resp, _ = c.request("POST", "/compartilhar", b"x", {"Content-Type": "multipart/form-data; boundary=x"}, raw=True)
    assert resp.status == 303 and resp.getheader("Location") == "./?compartilhado=0"


def test_limpeza_de_parciais(server):
    c = Client(server)
    c.login()
    status, info = c.request("POST", "/api/uploads", {"nome": "velho.bin", "tamanho": 10, "chave": "v"})
    meta_path = server.app.cfg.partial_dir / f"{info['id']}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["atualizado"] = time.time() - 100 * 3600
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert server.app.uploads.cleanup() >= 2
    assert not list(server.app.cfg.partial_dir.glob(f"{info['id']}*"))


SENHA_ACENTUADA = "Açaí-ção-2026"
SERVER_PY = Path(__file__).resolve().parents[1] / "server" / "arquivo_server.py"


def _cli(tmp_path, *args, stdin=None, env_extra=None):
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith("ARQUIVO_")}
    env.update(env_extra or {})
    return subprocess.run([sys.executable, str(SERVER_PY), "--raiz", str(tmp_path), "usuario", *args],
                          input=stdin, capture_output=True, env=env)


def test_cli_senha_por_variavel_preserva_acentos(tmp_path):
    r = _cli(tmp_path, "adicionar", "sefoc", "--senha-env", env_extra={"ARQUIVO_NOVA_SENHA": SENHA_ACENTUADA})
    assert r.returncode == 0, r.stderr
    store = srv.UserStore(tmp_path / "config" / "usuarios.json")
    assert store.authenticate("sefoc", SENHA_ACENTUADA)


def test_cli_senha_stdin_ignora_bom_e_crlf(tmp_path):
    data = "﻿".encode("utf-8") + SENHA_ACENTUADA.encode("utf-8") + b"\r\n"
    r = _cli(tmp_path, "adicionar", "sefoc", "--senha-stdin", stdin=data)
    assert r.returncode == 0, r.stderr
    store = srv.UserStore(tmp_path / "config" / "usuarios.json")
    assert store.authenticate("sefoc", SENHA_ACENTUADA)


def test_cli_testar_senha(tmp_path):
    assert _cli(tmp_path, "adicionar", "sefoc", "--senha-env", env_extra={"ARQUIVO_NOVA_SENHA": "simples123"}).returncode == 0
    ok = _cli(tmp_path, "testar", "sefoc", "--senha-env", env_extra={"ARQUIVO_NOVA_SENHA": "simples123"})
    bad = _cli(tmp_path, "testar", "sefoc", "--senha-env", env_extra={"ARQUIVO_NOVA_SENHA": "simples124"})
    assert ok.returncode == 0 and bad.returncode == 1
