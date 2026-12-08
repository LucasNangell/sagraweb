#Requires -Version 5.1
<#
.SYNOPSIS
  Deploy DEV: build (opcional) + copia release para \\cgrafsysvm\...\releases\{nome}.

.USAGE
  powershell -File deploy\scripts\deploy-release-dev.ps1
  powershell -File deploy\scripts\deploy-release-dev.ps1 -SkipBuild
  powershell -File deploy\scripts\deploy-release-dev.ps1 -ReleaseName "20260612_153000"
#>
param(
    [string]$ReleaseName = "",
    [switch]$SkipBuild,
    [string]$ProdPath = "",
    [switch]$WhatIf,
    [switch]$SkipBackup,
    [string]$ReleaseDescription = "",
    [switch]$ForceFullBackup,
    [switch]$SkipTests,
    [switch]$SkipFrontend,
    [switch]$UpdateBaseline,
    [string]$LegacyBaseCommit = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = $PSScriptRoot
. (Join-Path $ScriptDir "deploy-common.ps1")

$DevRoot = Normalize-DeployPath (Join-Path $ScriptDir "..\..")
if (-not $ReleaseName) {
    $ReleaseName = Get-DeployTimestamp
}

Write-DeployStep "Deploy DEV - SAGRA Web"
Write-Host "Maquina:   DEV"
Write-Host "Repo:      $DevRoot"
Write-Host "Release:   $ReleaseName"
Write-Host ""

if (-not (Test-Path -LiteralPath $DevRoot)) {
    throw "Repo DEV nao encontrado: $DevRoot"
}

if ($SkipTests -or $SkipFrontend -or $UpdateBaseline) {
    throw 'O deploy exige gate completo e baseline versionada. Rode run-release-tests.ps1 separadamente para diagnostico.'
}
$deployArgs = @{
    DevPath = $DevRoot
    ReleaseName = $ReleaseName
    SkipBuild = $SkipBuild
    WhatIf = $WhatIf
    LegacyBaseCommit = $LegacyBaseCommit
}
if ($ProdPath) { $deployArgs.ProdPath = $ProdPath }
if ($WhatIf) {
    & (Join-Path $ScriptDir "deploy_release.ps1") @deployArgs
    exit $LASTEXITCODE
}

$null = Get-ReleaseSource $DevRoot
if (-not $SkipBackup) {
    Write-DeployStep "Backup incremental do DEV"
    $pyArgs = @("deploy\scripts\backup_incremental_release.py", "--release-name", $ReleaseName)
    if ($ReleaseDescription) {
        $pyArgs += @("--description", $ReleaseDescription)
    }
    if ($ForceFullBackup) {
        $pyArgs += @("--force-full")
    }
    Write-Host "Executando: python $($pyArgs -join ' ')"
    & python @pyArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Backup incremental falhou (codigo $LASTEXITCODE). Release abortado."
    }
    Write-DeployOk "Backup incremental concluido com sucesso."
}

& (Join-Path $ScriptDir "deploy_release.ps1") @deployArgs

Write-Host ""
Write-DeployStep "Proximo passo - NO SERVIDOR (10.1.1.73)"
Write-Host @"

  cd "C:\Sistemas CGraf\Sagra Web"
  publicar-release.bat -ReleaseName "$ReleaseName" -ConfirmProductionSwitch

  (Script completo: deploy\scripts\publicar-release-prod.ps1)

  Ou, daqui mesmo (DEV, via WinRM) - recomendado:
  publicar-ultimo-release-remoto.bat -ReleaseName "$ReleaseName"

  Ambos fazem a troca SEM QUEDA (ponte 8051 + Nginx) quando possivel.
  Ensaio antes (nao afeta usuarios):
  publicar-ultimo-release-remoto.bat -ReleaseName "$ReleaseName" -PublisherFileName ensaio-zero-downtime.ps1

"@ -ForegroundColor Yellow
