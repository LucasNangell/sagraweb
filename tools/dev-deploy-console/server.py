"""Console operacional exclusivo do DEV, ligado apenas a 127.0.0.1."""
import json
import ctypes
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
TOKEN = secrets.token_urlsafe(32)
SERVICES = {"api", "watchdog", "sync", "monitor", "email"}
lock = threading.Lock()
state = {"running": False, "kind": None, "lines": [], "exit_code": None}
last_access = time.monotonic()
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def append(line):
    with lock:
        state["lines"].append(line.rstrip("\r\n"))
        del state["lines"][:-10000]


def run_job(kind, data):
    publisher_copy = None
    code = 1
    try:
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]
        credentials = None
        if kind == "deploy":
            release = "staging_" + datetime.now().strftime("%Y%m%d_%H%M%S")
            args += [str(HERE / "run-deploy.ps1"), "-ReleaseName", release]
            if data["worker"]:
                args.append("-BuildWorker")
            if data["folder"]:
                args.append("-BuildFolderOpener")
        else:
            if data["password"]:
                credentials = json.dumps({"user": data["user"], "password": data["password"]}, ensure_ascii=True) + "\n"
            else:
                cred = Path(os.environ.get("LOCALAPPDATA", "")) / "SagraWeb/publicar-remoto-cgrafsysvm.xml"
                if not cred.is_file():
                    raise ValueError("Credencial salva nao encontrada. Informe usuario e senha para a primeira publicacao.")
            # Uma copia com nome unico mantem compatibilidade com releases antigas
            # sem substituir o publicador operacional instalado no servidor.
            publisher_name = "publicar-release-selective-" + secrets.token_hex(16) + ".ps1"
            publisher_copy = Path(r"\\cgrafsysvm\Sistemas CGraf\Sagra Web\deploy\scripts") / publisher_name
            shutil.copyfile(ROOT / "deploy/scripts/publicar-release-prod.ps1", publisher_copy)
            # O publicador carrega deploy-zero-downtime.ps1 da mesma pasta (troca sem queda).
            shutil.copyfile(ROOT / "deploy/scripts/deploy-zero-downtime.ps1", publisher_copy.with_name("deploy-zero-downtime.ps1"))
            args += [str(ROOT / "deploy/scripts/publicar-ultimo-release-remoto.ps1"),
                     "-RestartServices", ",".join(data["services"]) or "none", "-PublisherFileName", publisher_name]
            if credentials:
                args.append("-CredentialFromStdin")
            if data["republish"]:
                args.append("-RepublishActive")
        env = os.environ.copy()
        env["PATH"] = str(Path(sys.executable).parent) + os.pathsep + env.get("PATH", "")
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW, env=env)
        if credentials:
            proc.stdin.write(credentials.encode("ascii"))
        proc.stdin.close()
        for line in iter(proc.stdout.readline, b""):
            append(line.decode("utf-8", errors="replace"))
        code = proc.wait()
    except Exception as exc:
        append(f"ERRO: {exc}")
        code = 1
    finally:
        # Em timeout/falha a tarefa remota pode continuar: preserve seu script.
        if publisher_copy and code == 0:
            try:
                publisher_copy.unlink(missing_ok=True)
            except OSError:
                append("Aviso: nao foi possivel remover a copia temporaria do publicador.")
        with lock:
            state["running"] = False
            state["exit_code"] = code


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def response(self, status, body, content_type="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def authorized(self):
        global last_access
        valid = (self.valid_host() and secrets.compare_digest(self.headers.get("X-Sagra-Token", ""), TOKEN)
                 and self.headers.get("Origin", f"http://127.0.0.1:{self.server.server_port}") == f"http://127.0.0.1:{self.server.server_port}")
        if valid:
            last_access = time.monotonic()
        return valid

    def do_GET(self):
        if not self.valid_host():
            return self.response(403, b'{}')
        files = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
        if self.path in files:
            name, mime = files[self.path]
            return self.response(200, (HERE / name).read_bytes(), mime)
        if self.path == "/api/status" and self.authorized():
            with lock:
                body = json.dumps(state, ensure_ascii=False).encode("utf-8")
            return self.response(200, body)
        self.response(403, b'{}')

    def do_POST(self):
        if self.path != "/api/start" or not self.authorized() or self.headers.get("Content-Type") != "application/json":
            return self.response(403, b'{}')
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 4096:
                raise ValueError("Solicitacao invalida.")
            data = json.loads(self.rfile.read(length))
            kind = data.get("kind")
            if kind == "deploy":
                if type(data.get("worker")) is not bool or type(data.get("folder")) is not bool:
                    raise ValueError("Opcoes de compilacao invalidas.")
            elif kind == "publish":
                services = data.get("services")
                if not isinstance(services, list) or any(not isinstance(x, str) or x not in SERVICES for x in services) or len(services) > len(SERVICES):
                    raise ValueError("Selecao de servicos invalida.")
                if not isinstance(data.get("user"), str) or not isinstance(data.get("password"), str) or (data["password"] and not data["user"]):
                    raise ValueError("Credenciais invalidas.")
                if type(data.get("republish")) is not bool:
                    raise ValueError("Opcao de republicacao invalida.")
            else:
                raise ValueError("Operacao invalida.")
            with lock:
                if state["running"]:
                    return self.response(409, b'{"error":"Ja existe uma operacao em andamento."}')
                state.update(running=True, kind=kind, lines=[], exit_code=None)
            threading.Thread(target=run_job, args=(kind, data), daemon=True).start()
            self.response(202, b'{"ok":true}')
        except (ValueError, TypeError, json.JSONDecodeError) as exc:
            self.response(400, json.dumps({"error": str(exc)}).encode())


def main():
    if os.name != "nt" or str(ROOT).lower() != r"c:\dev\sagraweb":
        raise RuntimeError("Console permitido apenas em C:\\dev\\SagraWeb no Windows.")
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p)
    mutex = kernel.CreateMutexW(None, False, 'Local\\SagraDevReleaseConsole')
    if not mutex:
        raise ctypes.WinError(ctypes.get_last_error())
    if ctypes.get_last_error() == 183:
        ctypes.windll.user32.MessageBoxW(None, 'O console já está aberto. Use a janela existente ou aguarde um minuto após fechá-la.', 'SAGRA · Central de releases', 0x40)
        return
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    webbrowser.open(f"http://127.0.0.1:{server.server_port}/#{TOKEN}")
    def stop_when_idle():
        while True:
            time.sleep(15)
            with lock:
                idle = not state['running'] and time.monotonic() - last_access > 90
            if idle:
                server.shutdown()
                break
    threading.Thread(target=stop_when_idle, daemon=True).start()
    server.serve_forever()
    server.server_close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        if os.name == 'nt':
            ctypes.windll.user32.MessageBoxW(None, f'Não foi possível abrir o console: {exc}', 'SAGRA · Central de releases', 0x10)
        else:
            raise
