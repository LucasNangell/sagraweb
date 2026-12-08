#Requires -Version 5.1
<#
.SYNOPSIS
  Ativa release existente no servidor (sem exigir C:\dev\SagraWeb).

.USAGE
  cd "C:\Sistemas CGraf\Sagra Web"
  powershell -File deploy\scripts\activate-release.ps1 -ReleaseName "staging_20260611_193049"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ReleaseName,
    [string]$ProdPath = "",
    [switch]$ConfirmProductionSwitch,
    [switch]$SkipHealthCheck
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

. "$PSScriptRoot\deploy-common.ps1"

if (-not $ConfirmProductionSwitch) {
    throw "Ativacao bloqueada. Use -ConfirmProductionSwitch."
}

$publishArgs = @{
    ReleaseName = $ReleaseName
    ProdPath = $ProdPath
    ConfirmProductionSwitch = $ConfirmProductionSwitch
}
& (Join-Path $PSScriptRoot "publicar-release-prod.ps1") @publishArgs
exit $LASTEXITCODE
