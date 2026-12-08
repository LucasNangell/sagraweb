#Requires -Version 5.1
<#
.SYNOPSIS
  Deploy por release versionada - copia para releases/{nome} sem sobrescrever producao legada.

.USAGE
  # Na estacao DEV - nova release:
  powershell -File deploy/scripts/deploy_release.ps1 -ReleaseName "20260611_180000"

  # NO SERVIDOR - ativar release existente (nao exige C:\dev\SagraWeb):
  powershell -File deploy\scripts\publicar-release-prod.ps1 -ReleaseName "staging_20260611_193049" -ConfirmProductionSwitch

  # Ou via deploy_release (modo ativar):
  powershell -File deploy\scripts\deploy_release.ps1 -ReleaseName "staging_..." -ActivateOnly -ConfirmProductionSwitch

  -Activate/-ActivateOnly publicam pelo fluxo completo SEM QUEDA (ponte 8051 + Nginx + dreno +
  rollback; tradicional se nao der): no DEV via publicar-ultimo-release-remoto.ps1 (WinRM), no
  servidor via publicar-release-prod.ps1. Nao apenas trocam o current.
#>
param(
    [string]$DevPath = "",
    [string]$ProdPath = "",
    [string]$ReleaseName = "",
    [string]$NginxConfPath = "",
    [switch]$SkipBuild,
    [switch]$FromProduction,
    [switch]$Activate,
    [switch]$ActivateOnly,
    [switch]$ConfirmProductionSwitch,
    [switch]$RestartApi,
    [switch]$ReloadNginx,
    [switch]$Cleanup,
    [switch]$ExcludeDevModels,
    [switch]$WhatIf,
    [string]$LegacyBaseCommit = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

. "$PSScriptRoot\deploy-common.ps1"

if ($ActivateOnly) { $Activate = $true }

if ($Activate -or $RestartApi -or $ReloadNginx) {
    if (-not $ConfirmProductionSwitch) {
        throw @(
            "Operacao bloqueada: -Activate/-ActivateOnly, -RestartApi ou -ReloadNginx exigem -ConfirmProductionSwitch."
        ) -join " "
    }
}

if (-not $ReleaseName) {
    $ReleaseName = Get-DeployTimestamp
}
Assert-SafeReleaseName -ReleaseName $ReleaseName

$ProdPath = Resolve-DeployProdPath -ProdPath $ProdPath
$NginxConfPath = Resolve-DeployNginxConf -NginxConfPath $NginxConfPath
$layout = Get-ReleaseLayoutPaths $ProdPath
$targetRelease = Join-Path $layout.Releases $ReleaseName
$releaseExists = Test-Path -LiteralPath $targetRelease
$activateExisting = $Activate -and $releaseExists -and ($ActivateOnly -or $SkipBuild)

function Invoke-ReleasePublishNoDowntime {
    <# Publica pelo fluxo oficial (troca sem queda quando possivel). Lanca excecao se falhar. #>
    param([string]$Name)
    Write-DeployStep "Publicar release $Name (troca sem queda quando possivel)"
    if ($ProdPath.StartsWith('\')) {   # UNC = rodando no DEV
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "publicar-ultimo-release-remoto.ps1") -ReleaseName $Name
    } else {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "publicar-release-prod.ps1") -ReleaseName $Name -ProdPath $ProdPath -ConfirmProductionSwitch
    }
    if ($LASTEXITCODE -ne 0) { throw "Publicacao da release $Name falhou (codigo $LASTEXITCODE)" }
    Write-DeployLog -ProdPath $ProdPath -Message "Release $Name publicada (fluxo sem queda)"
}

Write-DeployStep "Deploy release - SAGRA Web"
Write-Host "Release:     $ReleaseName"
Write-Host "Producao:    $ProdPath"
Write-Host "Destino:     $targetRelease"
if ($activateExisting) {
    Write-Host "Modo:        ATIVAR release existente (sem DEV)" -ForegroundColor Yellow
}
if ($WhatIf) { Write-Host "Modo:        WHAT IF" -ForegroundColor Yellow }

if (-not (Test-Path -LiteralPath $ProdPath)) {
    throw "Producao inacessivel: $ProdPath"
}
if (-not $WhatIf -and -not (Test-DeployPathWritable $ProdPath)) {
    throw "Sem permissao de escrita em producao"
}

if ($activateExisting) {
    if (-not $WhatIf) {
        Assert-PublishReleasePolicy -ProdPath $ProdPath -ReleaseName $ReleaseName
        Write-DeployStep "Validar e reconectar shared"
        $junctionsOk = Connect-ReleaseToShared -ReleasePath $targetRelease -SharedRoot $layout.Shared -ProdLocalPath $ProdPath
        Test-ReleaseIntegrity -ReleasePath $targetRelease -RequireSharedLinks:$junctionsOk
        if (-not $junctionsOk) {
            Write-DeployWarn "Junctions pendentes - execute finish-release-junctions.ps1"
        }

        Invoke-ReleasePublishNoDowntime -Name $ReleaseName
    }

    Write-DeployStep "Concluido"
    Write-Host "Release ativa: $(Join-Path $ProdPath 'current')" -ForegroundColor Green
    exit 0
}

# --- Modo deploy completo (requer DEV ou FromProduction) ---
if (-not $DevPath -and -not $FromProduction) {
    $DevPath = Join-Path $PSScriptRoot '..\..'
}
$Root = $null
if ($DevPath -and (Test-Path -LiteralPath $DevPath)) {
    $Root = Normalize-DeployPath $DevPath
} elseif (-not $FromProduction) {
    throw "DEV inacessivel: $DevPath. Use -FromProduction, -ActivateOnly ou activate-release.ps1 no servidor."
}

Write-Host "DEV:         $(if ($Root) { $Root } else { '(nao usado)' })"

if ($releaseExists) {
    throw "Release ja existe: $targetRelease (use -ActivateOnly para ativar)"
}

$ReleasePackage = if ($Root) { Join-Path $Root "deploy\release" } else { "" }
if (-not $FromProduction) {
    $source = Get-ReleaseSource $Root
    Assert-ReleaseOnRemoteMain $Root $source.commit
    $history = Get-ReleaseHistory -Root $Root -ProdPath $ProdPath -Source $source -LegacyBaseCommit $LegacyBaseCommit
    Write-Host "Commit: $($source.commit) | Versao: $($source.version) | Desde a base: $(@($history.commits).Count) commit(s)"
}
if ($WhatIf) {
    Write-DeployStep "WhatIf concluido"
    exit 0
}

if (-not $FromProduction) {
    if (-not $SkipBuild) {
        Write-DeployStep "Gerar pacote a partir do DEV"
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'deploy\scripts\package-release.ps1')
        if ($LASTEXITCODE -ne 0) { throw 'Empacotamento da release falhou.' }
    }
    $packageManifestPath = Join-Path $ReleasePackage 'RELEASE-INTEGRITY.json'
    $originalHash = (Get-FileHash -LiteralPath $packageManifestPath).Hash
    $packagedSource = Read-ReleaseJson (Join-Path $ReleasePackage 'RELEASE-SOURCE.json')
    $packageManifest = Read-ReleaseJson $packageManifestPath
    if ($packagedSource.commit -ne $source.commit -or $packagedSource.version -ne $source.version -or
        $packagedSource.tests -ne 'ok' -or -not $packageManifest.files.PSObject.Properties['RELEASE-SOURCE.json']) {
        throw 'O pacote precisa corresponder ao checkout atual e ter passado no gate completo. Gere um pacote novo.'
    }
    Test-ReleaseIntegrity -ReleasePath $ReleasePackage
    if ((Get-ReleaseSource $Root).commit -ne $source.commit) { throw 'Checkout mudou durante a preparacao.' }
    Assert-ReleaseOnRemoteMain $Root $source.commit
}

if (Test-Path -LiteralPath $NginxConfPath) {
    $ngx = Test-NginxConfigReadable -NginxConfPath $NginxConfPath
    if ($ngx.Ok) {
        Write-DeployOk "NGINX: $($ngx.Message) (porta $($ngx.Port))"
    }
} else {
    Write-DeployWarn "nginx.conf nao encontrado"
}

Initialize-ReleaseLayout -ProdPath $ProdPath | Out-Null
Initialize-SharedLayout -ProdPath $ProdPath -SeedFromLegacyRoot | Out-Null
if ($Root) {
    Copy-DeployScriptsToProd -ProdPath $ProdPath -DevRoot $Root
} else {
    Copy-DeployScriptsToProd -ProdPath $ProdPath
}

$backupName = "backup_pre_release_{0}" -f (Get-DeployTimestamp)
$backupDir = Join-Path $layout.DeployBackups $backupName
if (-not $WhatIf) {
    Write-DeployStep "Backup configs criticas"
    New-Item -ItemType Directory -Path $backupDir -Force | Out-Null
    foreach ($rel in @("config\.env", "config\config.json", "VERSION.txt", "deploy\current-release.txt")) {
        $src = Join-Path $ProdPath $rel
        if (Test-Path -LiteralPath $src) {
            $destParent = Join-Path $backupDir (Split-Path $rel -Parent)
            if ($destParent -and -not (Test-Path $destParent)) {
                New-Item -ItemType Directory -Path $destParent -Force | Out-Null
            }
            Copy-Item -LiteralPath $src -Destination (Join-Path $backupDir $rel) -Force
            Write-DeployOk "Backup: $rel"
        }
    }
}

if ($FromProduction) {
    Write-DeployStep ("Snapshot da producao legada para releases\" + $ReleaseName)
    if (-not $WhatIf) {
        New-Item -ItemType Directory -Path $targetRelease -Force | Out-Null
        Invoke-SafeRobocopy -Source $ProdPath -Dest $targetRelease -Mirror
        foreach ($sub in @("releases", "current", "shared", "deploy")) {
            $accidental = Join-Path $targetRelease $sub
            if (Test-Path -LiteralPath $accidental) {
                Remove-Item -LiteralPath $accidental -Recurse -Force
            }
        }
        Set-ReleaseMetadata -ReleasePath $targetRelease -ReleaseName $ReleaseName -SourceDescription "snapshot_producao_legada"
    }
} else {
    Write-DeployStep ("Copiar pacote para releases\" + $ReleaseName)
    New-Item -ItemType Directory -Path $targetRelease | Out-Null
    Invoke-SafeRobocopy -Source $ReleasePackage -Dest $targetRelease -Mirror -ExtraExcludeFiles @('RELEASE.txt')
    # Verifica a copia com o manifesto lido antes da transferencia.
    $copiedHash = (Get-FileHash -LiteralPath (Join-Path $targetRelease 'RELEASE-INTEGRITY.json')).Hash
    if ($copiedHash -ne $originalHash -or
        (Read-ReleaseJson (Join-Path $targetRelease 'RELEASE-SOURCE.json')).commit -ne $source.commit) {
        throw 'O pacote mudou durante a copia. Gere outra release.'
    }
    $history | Select-Object baseRelease, baseCommit, previousPreparedCommit, commits | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath (Join-Path $targetRelease 'RELEASE-HISTORY.json') -Encoding UTF8
    $changes = if ($history.changes.Count) { $history.changes -join [Environment]::NewLine } else { "Base Git: $($history.baseCommit) (sem commits novos)" }
    Set-ReleaseMetadata -ReleasePath $targetRelease -ReleaseName $ReleaseName -SourceDescription 'dev_package' `
        -Commit $source.commit -Version $source.version -Branch 'main' -DirtyFiles 0 -Tests 'ok' -ChangesText $changes
    foreach ($path in @('RELEASE-HISTORY.json', 'RELEASE.txt', 'CHANGES.txt', 'app/frontend/version.json')) {
        $hash = (Get-FileHash -LiteralPath (Join-Path $targetRelease $path)).Hash
        $packageManifest.files | Add-Member -NotePropertyName $path -NotePropertyValue $hash
    }
    $packageManifest | ConvertTo-Json -Depth 5 |
        Set-Content -LiteralPath (Join-Path $targetRelease 'RELEASE-INTEGRITY.json') -Encoding UTF8
}

if ($Root -and -not $ExcludeDevModels) {
    $devModelos = Join-Path $Root "Modelos"
    if (Test-Path -LiteralPath $devModelos) {
        Write-DeployStep "Sincronizar Modelos DEV -> shared"
        Merge-MutableDirIntoShared -Source $devModelos -Dest (Join-Path $layout.Shared "Modelos") | Out-Null
    }
}

Write-DeployStep "Conectar release a shared/ (junctions)"
$junctionsOk = Connect-ReleaseToShared -ReleasePath $targetRelease -SharedRoot $layout.Shared -ProdLocalPath $ProdPath

Write-DeployStep "Validar release"
Test-ReleaseIntegrity -ReleasePath $targetRelease -RequireSharedLinks:$junctionsOk
if (-not $FromProduction) { Assert-PublishReleasePolicy -ProdPath $ProdPath -ReleaseName $ReleaseName -Preparing }

$prepLogs = Join-Path $targetRelease "preparar-logs.ps1"
if (Test-Path -LiteralPath $prepLogs) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $prepLogs -Root $targetRelease -Quiet
}

Write-DeployLog -ProdPath $ProdPath -Message "Release $ReleaseName criada em releases\$ReleaseName"
if (-not $FromProduction) {
    Set-Content -LiteralPath (Join-Path $targetRelease 'RELEASE-READY.txt') -Value $source.commit -Encoding ASCII
}

if ($Activate -and -not $WhatIf) {
    Invoke-ReleasePublishNoDowntime -Name $ReleaseName
} else {
    Write-DeployWarn "Release criada mas NAO ativada."
}

Remove-OldReleases -ProdPath $ProdPath -Cleanup:$Cleanup -ActiveRelease (Get-ActiveReleaseName $ProdPath) -PreviousRelease (Get-Content $layout.PreviousReleaseFile -ErrorAction SilentlyContinue)

Write-DeployStep "Concluido"
Write-Host "Release pronta: $targetRelease" -ForegroundColor Green
