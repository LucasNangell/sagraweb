"""Teste local do protocolo de atualização sem iniciar o worker nem mudar o login."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def worker(monkeypatch):
    for directory in (ROOT, ROOT.parent / "papelaria_worker", ROOT.parents[1] / "app/backend"):
        monkeypatch.syspath_prepend(str(directory))
    import agent
    return agent


def test_network_package(worker, tmp_path):
    share, home = tmp_path / "share", tmp_path / "home"
    share.mkdir()
    home.mkdir()
    data = b"new release"
    digest = hashlib.sha256(data).hexdigest()
    manifest = share / "release.json"
    for version in ("0.9.0", worker.VERSION):
        manifest.write_text(json.dumps(dict(version=version, sha256=digest)))
        assert not worker.stage_update(share, home)
    manifest.write_text(json.dumps(dict(version="9.0.0", sha256=digest)))
    source = share / "AnaliseAgent.exe"
    source.write_bytes(b"incomplete")
    with pytest.raises(ValueError, match="SHA-256"):
        worker.stage_update(share, home)
    assert not (home / "candidate.exe").exists()
    source.write_bytes(data)
    assert worker.stage_update(share, home)
    assert (home / "candidate.exe").read_bytes() == data
    (home / "failed.sha256").write_text(digest)
    assert not worker.stage_update(share, home)


@pytest.mark.skipif(sys.platform != "win32", reason="Requer o compilador do .NET Framework")
def test_windows_upgrade_and_restore(tmp_path):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    if not compiler.exists():
        pytest.skip("Compilador ausente")
    def compile_exe(name, *args):
        subprocess.run([compiler, "/nologo", "/codepage:65001", "/out:"+name, *args], cwd=tmp_path, check=True)
    current = tmp_path / "AnaliseAgent.exe"
    candidate = tmp_path / "candidate.exe"
    for file, version in ((current, "1.0.0"), (candidate, "1.1.0")):
        (tmp_path / "sample.cs").write_text(
            'using System.Reflection; [assembly:AssemblyProduct("SagraAnaliseWorker")]'
            f'[assembly:AssemblyFileVersion("{version}")] class Sample {{static void Main() {{}}}}')
        compile_exe(file.name, "sample.cs")
    original = current.read_bytes()
    expected = candidate.read_bytes()
    digest = hashlib.sha256(expected).hexdigest()
    (tmp_path / "candidate.json").write_text(json.dumps(dict(version="1.1.0", sha256=digest)))
    (tmp_path / "check.cs").write_text("""
    class Check {
        public static void Main(string[] args) {
            if(args[0]=="restore") Launcher.Restore(".");
            else try { Launcher.Apply("."); } catch(System.IO.InvalidDataException) { System.Environment.Exit(2); }
        }
    }""")
    compile_exe("check.exe", "/main:Check", "/reference:System.Windows.Forms.dll",
                "/reference:System.Web.Extensions.dll", ROOT / "Launcher.cs", "check.cs")
    def run(action):
        return subprocess.run([tmp_path / "check.exe", action], cwd=tmp_path).returncode
    candidate.write_bytes(expected + b"changed")
    assert run("apply") == 2
    assert current.read_bytes() == original
    candidate.write_bytes(expected)
    assert run("apply") == 0
    assert current.read_bytes() == expected
    assert run("restore") == 0
    assert current.read_bytes() == original
    assert (tmp_path / "failed.sha256").read_text() == digest
