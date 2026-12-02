"""Valida a escolha de credenciais sem instalar serviços nem usar senhas reais."""
import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[3]
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell.exe")


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell indisponível")
def test_installer_uses_ews_only_when_a_credential_is_needed(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text('EWS_USERNAME=DOMINIO\\conta_ews\nEWS_PASSWORD="senha-de-teste"\n', encoding="utf-8")
    script = r'''
$ErrorActionPreference = 'Stop'
$errorsFound = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($env:PRINTQ_TEST_INSTALLER, [ref]$null, [ref]$errorsFound)
if ($errorsFound) { throw 'Erro de sintaxe do instalador' }
foreach ($name in @('Read-EnvValue', 'Resolve-PrintqCredential', 'Normalize-NssmPath')) {
    $node = $ast.Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq $name }, $true)
    if (-not $node) { throw 'Função ausente' }
    . ([ScriptBlock]::Create($node.Extent.Text))
}
$nssmOutput = ('"C:\Program Files\Python310\python.exe"' -split '' | ForEach-Object { $_ + [char]0 }) -join ''
if ((Normalize-NssmPath $nssmOutput) -ne 'C:\Program Files\Python310\python.exe') { throw 'Saida Unicode do NSSM nao normalizada' }
$newCredential = Resolve-PrintqCredential -NeedsCredential $true -Provided $null -EnvFile $env:PRINTQ_TEST_ENV
if ($newCredential.UserName -ne 'DOMINIO\conta_ews' -or $newCredential.GetNetworkCredential().Password -ne 'senha-de-teste') { throw 'Credencial EWS incorreta' }
if ($null -ne (Resolve-PrintqCredential -NeedsCredential $false -Provided $null -EnvFile 'arquivo-inexistente')) { throw 'Conta existente foi alterada' }
$provided = New-Object System.Management.Automation.PSCredential('DOMINIO\explicita', (ConvertTo-SecureString 'teste' -AsPlainText -Force))
$result = Resolve-PrintqCredential -NeedsCredential $true -Provided $provided -EnvFile 'arquivo-inexistente'
if ($result.UserName -ne 'DOMINIO\explicita') { throw 'Credencial explícita ignorada' }
$withoutPassword = Join-Path (Split-Path $env:PRINTQ_TEST_ENV -Parent) 'sem-senha.env'
Set-Content -LiteralPath $withoutPassword -Value 'EWS_USERNAME=DOMINIO\conta_ews' -Encoding UTF8
$rejected = $false
try { $null = Resolve-PrintqCredential -NeedsCredential $true -Provided $null -EnvFile $withoutPassword } catch { $rejected = $true }
if (-not $rejected) { throw 'Ausência de senha não foi detectada' }
'''
    env = os.environ.copy()
    env.update(PRINTQ_TEST_INSTALLER=str(ROOT / "deploy/templates/instalar-servico-printq.ps1"), PRINTQ_TEST_ENV=str(env_file))
    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_publisher_passes_api_python_to_printq_before_and_after_switch():
    publisher = (ROOT / "deploy/scripts/publicar-release-prod.ps1").read_text(encoding="utf-8")
    resolve = publisher.index("$prodPython = Resolve-SagraApiPythonExe")
    preflight = publisher.index("& $printqInstaller -Root $ProdPath -RuntimeRoot $targetRelease -PythonExe $prodPython -CheckOnly")
    start = publisher.index('-Root $ProdPath -PythonExe $prodPython -Start')
    assert resolve < preflight < start


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell indisponível")
def test_installer_waits_for_service_after_nssm_start_pending():
    script = r'''
$ErrorActionPreference = 'Stop'
$errorsFound = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($env:PRINTQ_TEST_INSTALLER, [ref]$null, [ref]$errorsFound)
if ($errorsFound) { throw 'Erro de sintaxe do instalador' }
$node = $ast.Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Start-PrintqService' }, $true)
if (-not $node) { throw 'Função ausente' }
. ([ScriptBlock]::Create($node.Extent.Text))
function Invoke-FakeNssm { Write-Error 'SERVICE_START_PENDING' }
function Get-Service {
    param([string]$Name)
    $service = [pscustomobject]@{ Status = 'StartPending' }
    $service | Add-Member ScriptMethod WaitForStatus { param($expected, $timeout) if ($script:shouldStart) { $this.Status = 'Running' } }
    $service | Add-Member ScriptMethod Refresh { }
    return $service
}
$script:nssm = 'Invoke-FakeNssm'
$script:shouldStart = $true
Start-PrintqService -Name 'teste' -LogDir 'logs'
if ($ErrorActionPreference -ne 'Stop') { throw 'Preferência de erros não foi preservada' }
$script:shouldStart = $false
$failed = $false
try { Start-PrintqService -Name 'teste' -LogDir 'logs' } catch { $failed = $true }
if (-not $failed) { throw 'Falha real do serviço não foi detectada' }
'''
    env = os.environ.copy()
    env["PRINTQ_TEST_INSTALLER"] = str(ROOT / "deploy/templates/instalar-servico-printq.ps1")
    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.skipif(not POWERSHELL, reason="PowerShell indisponível")
def test_installer_rechecks_service_after_stop_before_reinstalling():
    script = r'''
$ErrorActionPreference = 'Stop'
$errorsFound = $null
$ast = [Management.Automation.Language.Parser]::ParseFile($env:PRINTQ_TEST_INSTALLER, [ref]$null, [ref]$errorsFound)
if ($errorsFound) { throw 'Erro de sintaxe do instalador' }
$node = $ast.Find({ param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst] -and $n.Name -eq 'Ensure-PrintqServicePresent' }, $true)
if (-not $node) { throw 'Função ausente' }
. ([ScriptBlock]::Create($node.Extent.Text))
function Get-CimInstance { param($ClassName, $Filter, $ErrorAction) if ($script:exists) { [pscustomobject]@{ StartName = 'conta-existente' } } }
function Resolve-PrintqCredential { param($NeedsCredential, $Provided, $EnvFile) $script:resolved = $true; return $script:credential }
function Invoke-Nssm { param([string[]]$Arguments) $script:installed = $Arguments }
$script:credential = New-Object System.Management.Automation.PSCredential('DOMINIO\teste', (ConvertTo-SecureString 'teste' -AsPlainText -Force))
$script:exists = $false
$script:resolved = $false
$script:installed = $null
$result = Ensure-PrintqServicePresent -Name 'teste' -Python 'python.exe' -Credential $null -EnvFile 'config.env'
if ($result.Existing -or -not $script:resolved -or $result.Credential.UserName -ne 'DOMINIO\teste') { throw 'Serviço removido não foi preparado para reinstalação' }
if (($script:installed -join '|') -ne 'install|teste|python.exe') { throw 'Serviço removido não foi reinstalado' }
$script:exists = $true
$script:resolved = $false
$script:installed = $null
$result = Ensure-PrintqServicePresent -Name 'teste' -Python 'python.exe' -Credential $null -EnvFile 'config.env'
if (-not $result.Existing -or $script:resolved -or $script:installed) { throw 'Serviço existente foi reinstalado indevidamente' }
'''
    env = os.environ.copy()
    env["PRINTQ_TEST_INSTALLER"] = str(ROOT / "deploy/templates/instalar-servico-printq.ps1")
    result = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script], env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
