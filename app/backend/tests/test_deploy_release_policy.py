import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


REPO = Path(__file__).resolve().parents[3]
POWERSHELL = shutil.which("powershell.exe") or shutil.which("pwsh")
pytestmark = pytest.mark.skipif(
    os.name != "nt" or not POWERSHELL or not shutil.which("git"),
    reason="O fluxo de release usa PowerShell e Git no Windows.",
)


def git_environment():
    return {
        name: value for name, value in os.environ.items()
        if name != "GIT_CONFIG_COUNT" and not name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    }


def git(root, *args):
    return subprocess.check_output(
        ["git", "-C", str(root), *args], text=True, env=git_environment(),
    ).strip()


def write_version(root, version):
    (root / "package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    lock = {"version": version, "packages": {"": {"version": version}}}
    (root / "package-lock.json").write_text(json.dumps(lock), encoding="utf-8")


def commit(root, version, description):
    write_version(root, version)
    git(root, "add", ".")
    git(root, "-c", "user.name=Release Test", "-c", "user.email=release@example.test", "commit", "-qm", description)
    return git(root, "rev-parse", "HEAD")


def powershell(root, prod, command, **variables):
    env = {
        **git_environment(),
        "SAGRA_POLICY_TEST_ROOT": str(root),
        "SAGRA_POLICY_TEST_PROD": str(prod),
        "SAGRA_POLICY_TEST_SCRIPT": str(REPO / "deploy/scripts/deploy-common.ps1"),
        **variables,
    }
    script = f"""
        $ErrorActionPreference = 'Stop'
        . $env:SAGRA_POLICY_TEST_SCRIPT
        $repo = $env:SAGRA_POLICY_TEST_ROOT
        $prod = $env:SAGRA_POLICY_TEST_PROD
        {command}
    """
    return subprocess.run([POWERSHELL, "-NoProfile", "-Command", script], env=env, capture_output=True, text=True)


@pytest.fixture
def histories(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    (root / "deploy").mkdir()
    (root / "deploy/test-baseline-failures.txt").write_text("# Known\n", encoding="utf-8")
    (root / "deploy/test-baseline-typecheck.txt").write_text("# Known\n", encoding="utf-8")
    base = commit(root, "1.160.0", "Base")
    change = commit(root, "1.160.1", "Implementacao anterior")
    tip = commit(root, "1.160.2", "Mudanca intencional")
    prod = tmp_path / "prod"
    (prod / "deploy").mkdir(parents=True)
    (prod / "deploy/current-release.txt").write_text("legacy", encoding="ascii")
    (prod / "releases/legacy").mkdir(parents=True)
    return root, prod, base, change, tip


def test_history_contains_every_commit_even_when_behavior_changes(histories):
    root, prod, base, change, tip = histories
    result = powershell(
        root, prod,
        "$source = Get-ReleaseSource $repo; "
        "Get-ReleaseHistory -Root $repo -ProdPath $prod -Source $source "
        "-LegacyBaseCommit $env:SAGRA_POLICY_TEST_BASE | ConvertTo-Json -Compress",
        SAGRA_POLICY_TEST_BASE=base,
    )
    assert result.returncode == 0, result.stderr
    history = json.loads(result.stdout)
    assert history["baseRelease"] == "legacy"
    assert history["commits"] == [change, tip]
    assert history["changes"] == [f"{change} Implementacao anterior", f"{tip} Mudanca intencional"]


def test_missing_prepared_commit_and_dirty_source_are_rejected(histories):
    root, prod, base, _, tip = histories
    previous = prod / "releases/prepared"
    previous.mkdir()
    (previous / "RELEASE-READY.txt").write_text(tip, encoding="ascii")
    (previous / "RELEASE-SOURCE.json").write_text(json.dumps({"commit": tip}), encoding="ascii")

    git(root, "checkout", "-q", "--detach", base)
    commit(root, "1.161.0", "Branch que deixou a implementacao anterior de fora")
    result = powershell(
        root, prod,
        "$source = Get-ReleaseSource $repo; "
        "Get-ReleaseHistory -Root $repo -ProdPath $prod -Source $source -LegacyBaseCommit $env:SAGRA_POLICY_TEST_BASE",
        SAGRA_POLICY_TEST_BASE=base,
    )
    assert result.returncode != 0
    assert "ultimo pacote concluido" in result.stderr

    (root / "uncommitted.py").write_text("# implementation\n", encoding="utf-8")
    result = powershell(root, prod, "Get-ReleaseSource $repo")
    assert result.returncode != 0
    assert "Checkout com alteracoes" in result.stderr


def test_publish_rejects_an_older_candidate_and_requires_rehearsal(histories):
    root, prod, base, change, tip = histories
    candidate = prod / "releases/candidate"
    candidate.mkdir()
    (candidate / "RELEASE-READY.txt").write_text(change, encoding="ascii")
    (candidate / "RELEASE-SOURCE.json").write_text(
        json.dumps({"commit": change, "version": "1.160.1", "tests": "ok"}), encoding="ascii"
    )
    (candidate / "RELEASE-HISTORY.json").write_text(
        json.dumps({"baseRelease": "legacy", "baseCommit": base, "commits": [change]}), encoding="ascii"
    )
    manifest_entries = ["RELEASE-SOURCE.json", "RELEASE-HISTORY.json", "CHANGES.txt", "RELEASE.txt", "app/frontend/version.json"]
    (candidate / "RELEASE-INTEGRITY.json").write_text(
        json.dumps({"files": dict.fromkeys(manifest_entries, "hash")}), encoding="ascii"
    )
    assert powershell(root, prod, "Assert-PublishReleasePolicy $prod 'candidate'").returncode == 0
    result = powershell(root, prod, "Assert-ReleaseRehearsal (Join-Path $prod 'releases/candidate') 'legacy' 'candidate'")
    assert result.returncode != 0
    assert "RELEASE-REHEARSAL.json" in result.stderr

    active = prod / "releases/active"
    active.mkdir()
    (active / "RELEASE-SOURCE.json").write_text(
        json.dumps({"commit": tip, "version": "1.160.2"}), encoding="ascii"
    )
    (prod / "deploy/current-release.txt").write_text("active", encoding="ascii")
    result = powershell(root, prod, "Assert-PublishReleasePolicy $prod 'candidate'")
    assert result.returncode != 0
    assert "conter o commit da release ativa" in result.stderr
