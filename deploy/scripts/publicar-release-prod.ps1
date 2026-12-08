#Requires -Version 5.1
<#
.SYNOPSIS
  Script unico PROD: junctions, parar API (se necessario), ativar release, corrigir config, subir API, health check,
  reiniciar SystemWatchdog, Sync andamentos e Monitor (tudo com o lock de manutencao do watchdog ativo).

  Troca da API SEM QUEDA por padrao (-ApiSwitchMode Auto, ver deploy-zero-downtime.ps1): ponte da
  release nova em 127.0.0.1:8051, Nginx recarregado para ela (como SYSTEM se preciso), API antiga
  drenada e reiniciada, Nginx de volta para 8050. Sem pre-requisitos: troca tradicional (~30 s fora).

  Executar NO SERVIDOR 10.1.1.73:

    cd "C:\Sistemas CGraf\Sagra Web"
    .\publicar-release.bat -ReleaseName "20260611_201054" -ConfirmProductionSwitch

.USAGE
  powershell -File deploy\scripts\publicar-release-prod.ps1 `
    -ReleaseName "20260611_201054" -ConfirmProductionSwitch
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ReleaseName,
    [string]$ProdPath = "",
    [switch]$ConfirmProductionSwitch,
    [switch]$InteractiveApi,
    [switch]$AllowNoApiService,
    [string]$RestartServices = "api,watchdog,sync,monitor,email",
    [int]$HealthWaitSec = 60,
    # Auto: troca sem queda (ponte + Nginx) quando possivel; senao a tradicional.
    # ZeroDowntime: so sem queda (aborta sem mexer em nada se nao der). Legacy: tradicional.
    [ValidateSet("Auto", "ZeroDowntime", "Legacy")]
    [string]$ApiSwitchMode = "Auto",
    [int]$BridgePort = 8051,
    [string]$PublicHost = "cgrafsysvm.redecamara.camara.gov.br"
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$allowedServices = @('api', 'watchdog', 'sync', 'monitor', 'email')
$selectedServices = @($RestartServices -split ',' | Where-Object { $_ })
$restartApi = $selectedServices -contains 'api'
if ($RestartServices -ne 'none' -and (@($selectedServices | Where-Object { $allowedServices -notcontains $_ }).Count -gt 0 -or $selectedServices.Count -eq 0)) {
    throw 'Selecao de servicos invalida.'
}

. "$PSScriptRoot\deploy-common.ps1"
$zeroDowntimeScript = Join-Path $PSScriptRoot "deploy-zero-downtime.ps1"
$zeroDowntimeAvailable = Test-Path -LiteralPath $zeroDowntimeScript
if ($zeroDowntimeAvailable) { . $zeroDowntimeScript }

if (-not $ConfirmProductionSwitch) {
    throw "Use -ConfirmProductionSwitch (troca a release ativa em producao)."
}

$ProdPath = Resolve-DeployProdPath -ProdPath $ProdPath
Assert-SafeReleaseName -ReleaseName $ReleaseName
$layout = Get-ReleaseLayoutPaths $ProdPath
$targetRelease = Join-Path $layout.Releases $ReleaseName
$currentRoot = Join-Path $ProdPath "current"
$port = Get-SagraApiPort -ProdPath $ProdPath
$activeNow = Get-ActiveReleaseName $ProdPath

Write-DeployStep "Publicar release - SAGRA Web (PROD)"
Write-Host "Servidor:       $ProdPath"
Write-Host "Release alvo:   $ReleaseName"
Write-Host "Release ativa:  $(if ($activeNow) { $activeNow } else { '(nenhuma)' })"
Write-Host "Porta API:      $port"
Write-Host ""

if (-not (Test-Path -LiteralPath $targetRelease)) {
    throw "Release nao encontrada: $targetRelease`nRode deploy-release-dev.bat na maquina DEV primeiro."
}

Assert-PublishReleasePolicy -ProdPath $ProdPath -ReleaseName $ReleaseName
if ($activeNow -ne $ReleaseName -and @($allowedServices | Where-Object { $_ -notin $selectedServices }).Count) {
    throw 'A publicacao de uma release nova exige reiniciar todos os servicos do SAGRA. Selecione todos e repita.'
}

if (-not (Test-IsDeployAdmin)) {
    Write-Host "AVISO: PowerShell nao esta como Administrador." -ForegroundColor Yellow
    Write-Host "        Se parar-api falhar, abra PowerShell como Admin e repita." -ForegroundColor Yellow
    Write-Host ""
}

# Config persistente: falta aqui deixa a release com junctions pendentes. Falha antes
# de tocar na API atual.
$missingShared = @(".env", "config.json", "vapid.json") | Where-Object {
    -not (Test-Path -LiteralPath (Join-Path $layout.Shared "config\$_") -PathType Leaf)
}
if ($missingShared) {
    throw ("Ausente em $($layout.Shared)\config: $($missingShared -join ', '). API atual preservada. " +
        "Restaure os arquivos (vapid.json: copia do DEV config\vapid.json ou backups\releases) e repita.")
}

# 1) Junctions + validacao da release
Write-DeployStep "1/6 Junctions e validacao"
& (Join-Path $PSScriptRoot "finish-release-junctions.ps1") -ProdLocalPath $ProdPath -ReleaseName $ReleaseName
if ($LASTEXITCODE -ne 0) { throw "Junctions falharam" }
try {
    Assert-ReleaseRehearsal -ReleasePath $targetRelease -ActiveRelease $activeNow -ReleaseName $ReleaseName
} catch {
    Write-DeployStep "Ensaiar a candidata antes da troca"
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'ensaio-zero-downtime.ps1') `
        -ProdPath $ProdPath -ReleaseName $ReleaseName -BridgePort $BridgePort -PublicHost $PublicHost
    if ($LASTEXITCODE -ne 0) { throw 'Ensaio falhou. A release ativa foi preservada.' }
    Assert-ReleaseRehearsal -ReleasePath $targetRelease -ActiveRelease $activeNow -ReleaseName $ReleaseName
}

# Conta da API: sem SAGRA-Api a publicacao herda a conta do publicador (risco -1032).
Write-DeployStep "Gate conta da API (SAGRA-Api)"
$apiServicePresent = Assert-SagraApiServiceForPublish -AllowNoApiService:$AllowNoApiService
$prodPython = Resolve-SagraApiPythonExe

# Valida conta e runtime do monitor antes de alterar current ou interromper a API.
$printqInstaller = Join-Path $targetRelease "instalar-servico-printq.ps1"
if (Test-Path -LiteralPath $printqInstaller -PathType Leaf) {
    Write-DeployStep "Preflight do monitor PrintQ"
    & $printqInstaller -Root $ProdPath -RuntimeRoot $targetRelease -PythonExe $prodPython -CheckOnly
}

# Validacao funcional no MESMO python do servico / Python 3.10 de producao.
# Deve falhar antes de parar a API atual ou alterar current.
Write-DeployStep "Preflight TIFF + runtime no Python de producao"
$tiffCheck = Join-Path $targetRelease "check_tiff_runtime.py"
if (-not (Test-Path -LiteralPath $tiffCheck)) {
    throw "Release sem preflight TIFF. Gere novamente pelo deploy-release-dev.bat."
}
$runtimeCheck = Join-Path $targetRelease "check_release_runtime.py"
if (-not (Test-Path -LiteralPath $runtimeCheck)) {
    # Releases antigas: copie o script do DEV ou regenere o pacote.
    $runtimeCheckFallback = Join-Path $PSScriptRoot "check_release_runtime.py"
    if (Test-Path -LiteralPath $runtimeCheckFallback) {
        Write-DeployWarn "Release sem check_release_runtime.py -- usando deploy\scripts da producao"
        $runtimeCheck = $runtimeCheckFallback
    } else {
        throw "Release sem check_release_runtime.py. Gere novamente pelo deploy-release-dev.bat."
    }
}
Write-Host "Python de producao: $prodPython"
$previousPythonPath = $env:PYTHONPATH
$previousNoUserSite = $env:PYTHONNOUSERSITE
try {
    $env:PYTHONPATH = @(
        (Join-Path $targetRelease "python_pkgs"),
        (Join-Path $targetRelease "app\backend"),
        (Join-Path $targetRelease "app\services")
    ) -join ";"
    $env:PYTHONNOUSERSITE = "1"
    & $prodPython $tiffCheck --release-root $targetRelease
    if ($LASTEXITCODE -ne 0) { throw "Preflight TIFF falhou; API atual preservada. Verifique o erro acima." }
    & $prodPython $runtimeCheck --release-root $targetRelease
    if ($LASTEXITCODE -ne 0) { throw "Preflight runtime falhou; API atual preservada. Verifique deps/sintaxe acima." }
} finally {
    $env:PYTHONPATH = $previousPythonPath
    if ($null -eq $previousNoUserSite) { Remove-Item Env:\PYTHONNOUSERSITE -ErrorAction SilentlyContinue }
    else { $env:PYTHONNOUSERSITE = $previousNoUserSite }
}

function Invoke-PublishRollback {
    <# Volta current para a release anterior e sobe a API nela. Retorna $true se saudavel. #>
    if (-not $activeNow -or $activeNow -eq $ReleaseName) {
        Write-DeployWarn "Sem release anterior conhecida para rollback automatico."
        return $false
    }
    Write-DeployStep "Rollback automatico para $activeNow"
    try {
        if (Test-SagraPortListening -Port $port) {
            Stop-SagraApiForDeploy -ProdPath $ProdPath -FreePortTimeoutSec 10
        }
        $rollbackPath = Update-CurrentPointer -ProdPath $ProdPath -ReleaseName $activeNow -ConfirmProductionSwitch
        Connect-ReleaseToShared -ReleasePath $rollbackPath -SharedRoot $layout.Shared -ProdLocalPath $ProdPath | Out-Null
        Repair-DeployConfigBom -ProdPath $ProdPath -ReleaseName $activeNow
        Start-SagraApiForDeploy -CurrentRoot $currentRoot
        $rollbackHealth = Wait-SagraHealthCheck -ProdPath $ProdPath -TimeoutSec $HealthWaitSec
        if ($rollbackHealth.Ok) {
            Write-DeployLog -ProdPath $ProdPath -Level "WARN" -Message "Release $ReleaseName falhou health; rollback automatico para $activeNow OK"
            return $true
        }
        Write-DeployLog -ProdPath $ProdPath -Level "ERROR" -Message "Release $ReleaseName falhou e health do rollback $activeNow tambem falhou: $($rollbackHealth.Body)"
    } catch {
        Write-DeployLog -ProdPath $ProdPath -Level "ERROR" -Message "Falha no rollback automatico para ${activeNow}: $_"
    }
    return $false
}

# Troca sem queda: decide antes de entrar em manutencao (nada muda se nao der).
$useZeroDowntime = $false
$nginx = $null
$oldHealth = $null
if ($restartApi -and $ApiSwitchMode -ne "Legacy") {
    Write-DeployStep "Troca sem queda: pre-requisitos"
    $zdReason = $null
    if (-not $zeroDowntimeAvailable) { $zdReason = "deploy-zero-downtime.ps1 ausente em $PSScriptRoot" }
    if (-not $zdReason) {
        $nginx = Get-SagraNginxLayout
        if (-not $nginx) { $zdReason = "Nginx (nginx.exe/nginx.conf) nao encontrado" }
    }
    if (-not $zdReason -and -not $apiServicePresent) { $zdReason = "servico $SagraApiServiceName ausente" }
    if (-not $zdReason -and $BridgePort -eq $port) { $zdReason = "porta da ponte igual a da API ($port)" }
    if (-not $zdReason) {
        $oldHealth = Invoke-ReleaseHealthCheck -Port $port
        if (-not $oldHealth.Ok) { $zdReason = "API atual fora do ar em $port (nada a preservar)" }
    }
    if (-not $zdReason) {
        if (-not (Initialize-SagraNginxUpstreamInclude -Nginx $nginx -ApiPort $port -ProdPath $ProdPath)) {
            $zdReason = "nao foi possivel usar include no upstream do Nginx"
        }
    }
    if (-not $zdReason) {
        $activeUpstream = Get-SagraUpstreamActivePort -Nginx $nginx
        if ($activeUpstream -ne $port) {
            # Publicacao anterior deixou o Nginx na ponte; a API em $port esta saudavel.
            Write-DeployWarn "Nginx estava em 127.0.0.1:$activeUpstream; devolvendo para $port antes de comecar"
            if (-not (Switch-SagraNginxUpstream -Nginx $nginx -Port $port -ExpectedRelease ([string]$oldHealth.Release) -ProdPath $ProdPath -PublicHost $PublicHost)) {
                $zdReason = "nao foi possivel devolver o Nginx para $port"
            }
        }
    }
    if (-not $zdReason -and (Test-SagraPortListening -Port $BridgePort)) {
        if (-not (Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort)) {
            $zdReason = "porta da ponte $BridgePort ocupada por outro processo"
        }
    }
    if ($zdReason) {
        if ($ApiSwitchMode -eq "ZeroDowntime") {
            throw "Troca sem queda indisponivel: $zdReason. Nada foi alterado; API atual preservada."
        }
        Write-DeployWarn "Troca sem queda indisponivel ($zdReason): usando a troca tradicional (API fica fora ~30 s)."
    } else {
        $useZeroDowntime = $true
        Write-DeployOk "Troca sem queda: ponte em 127.0.0.1:$BridgePort, Nginx via $($nginx.Include)"
    }
}

$maintenanceEntered = $false
try {
    if ((Get-ActiveReleaseName $ProdPath) -ne $activeNow) {
        throw 'A release ativa mudou durante o preflight. Reexecute o ensaio e a publicacao.'
    }
    $null = Enter-SystemWatchdogMaintenance -ProdPath $ProdPath -Reason "publicar release $ReleaseName"
    $maintenanceEntered = $true

    $health = $null
    if ($useZeroDowntime) {
        $bridgeUp = $false
        $nginxOnBridge = $false
        try {
            # 2) Ponte com a release nova + Nginx para ela (reload gracioso, nada derrubado)
            Write-DeployStep "2/6 Ponte da release nova (127.0.0.1:$BridgePort)"
            Save-SagraFrontendAssetsArchive -ProdPath $ProdPath -ActiveRelease $activeNow
            $requireMdb = if ($oldHealth.Mdb -eq "ok") { "ok" } else { "" }
            $bridge = Start-SagraBridge -ProdPath $ProdPath -ReleaseName $ReleaseName -BridgePort $BridgePort -RequireMdb $requireMdb
            if (-not $bridge.Ok) {
                throw "Ponte da release nova nao ficou saudavel ($($bridge.Error)). Nada foi trocado; API atual preservada. Log: $($bridge.Log)"
            }
            $bridgeUp = $true
            Write-DeployStep "Nginx -> ponte ($BridgePort)"
            if (-not (Switch-SagraNginxUpstream -Nginx $nginx -Port $BridgePort -ExpectedRelease $ReleaseName -ExpectedInstance $bridge.Label -ProdPath $ProdPath -PublicHost $PublicHost)) {
                throw "Nginx nao passou para a ponte (continua em $port). Nada foi trocado."
            }
            $nginxOnBridge = $true

            # Drenar a API anterior: requisicoes em andamento + fila de gravacao no Access.
            Write-DeployStep "Drenar e parar a API anterior ($port)"
            $null = Invoke-SagraApiDrain -Port $port -MdbTimeoutSec 240 -InflightTimeoutSec 90 -ProdPath $ProdPath
            Stop-SagraApiForDeploy -ProdPath $ProdPath -FreePortTimeoutSec 15
            Start-Sleep -Seconds 1
            if (Test-SagraPortListening -Port $port) {
                throw "Porta $port ainda em uso apos parar $SagraApiServiceName."
            }
            Write-DeployOk "API anterior parada; usuarios seguem na ponte"

            # 3) Ativar current -> release
            Write-DeployStep "3/6 Ativar current"
            & (Join-Path $PSScriptRoot "activate-release.ps1") `
                -ReleaseName $ReleaseName `
                -ProdPath $ProdPath `
                -ConfirmProductionSwitch `
                -SkipHealthCheck

            # 4) Config shared -> release + remover BOM
            Write-DeployStep "4/6 Config (shared + sem BOM)"
            Connect-ReleaseToShared -ReleasePath $targetRelease -SharedRoot $layout.Shared -ProdLocalPath $ProdPath | Out-Null
            Repair-DeployConfigBom -ProdPath $ProdPath -ReleaseName $ReleaseName

            # 5) Subir o servico com a release nova
            Write-DeployStep "5/6 Iniciar API em current\"
            Start-SagraApiForDeploy -CurrentRoot $currentRoot -InteractiveApi:$InteractiveApi

            # 6) Health do servico; o Nginx so volta para $port com ele saudavel
            Write-DeployStep "6/6 Health check"
            $health = Wait-SagraHealthCheck -ProdPath $ProdPath -TimeoutSec $HealthWaitSec `
                -ExpectedRelease $ReleaseName `
                -RequireNetworkProcessUser:$apiServicePresent
            if (-not $health.Ok) {
                Write-DeployErr "Health falhou: $($health.Body)"
                Write-Host "  Logs: shared\logs\api\uvicorn_stderr.log" -ForegroundColor Yellow
                if (Invoke-PublishRollback) {
                    if (Switch-SagraNginxUpstream -Nginx $nginx -Port $port -ExpectedRelease $activeNow -ProdPath $ProdPath -PublicHost $PublicHost) {
                        $nginxOnBridge = $false
                        $null = Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort -Drain
                    }
                } else {
                    Write-DeployErr "$SagraApiServiceName fora do ar; usuarios continuam atendidos pela ponte em $BridgePort (release $ReleaseName)."
                }
                $bridgeUp = $false
                exit 1
            }
            Write-DeployOk "Health: $($health.Body)"

            Write-DeployStep "Nginx -> API nova ($port)"
            if (-not (Switch-SagraNginxUpstream -Nginx $nginx -Port $port -ExpectedRelease $ReleaseName -ProdPath $ProdPath -PublicHost $PublicHost)) {
                Write-DeployErr "Nginx continua na ponte $BridgePort (release $ReleaseName). Usuarios atendidos; publique de novo para concluir."
                $bridgeUp = $false
                exit 1
            }
            $nginxOnBridge = $false
            Write-DeployStep "Drenar e encerrar a ponte"
            if (Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort -Drain) {
                Write-DeployOk "Ponte encerrada"
            } else {
                Write-DeployWarn "Ponte nao encerrou na porta $BridgePort; Nginx ja esta em $port (sem efeito para os usuarios)"
            }
            $bridgeUp = $false
            Write-DeployLog -ProdPath $ProdPath -Message "publicacao sem queda concluida: $ReleaseName"
        } catch {
            $zdErr = $_
            Write-DeployErr "Troca sem queda interrompida: $zdErr"
            Write-ZdLog -ProdPath $ProdPath -Level "ERROR" -Message "interrompida: $zdErr"
            if ($nginxOnBridge) {
                $apiNow = Invoke-ReleaseHealthCheck -Port $port
                if ($apiNow.Ok -and (Switch-SagraNginxUpstream -Nginx $nginx -Port $port -ExpectedRelease ([string]$apiNow.Release) -ProdPath $ProdPath -PublicHost $PublicHost)) {
                    $nginxOnBridge = $false
                } else {
                    Write-DeployErr "Nginx mantido na ponte $BridgePort ($SagraApiServiceName indisponivel). Usuarios atendidos pela ponte."
                    $bridgeUp = $false
                }
            }
            if ($bridgeUp -and -not $nginxOnBridge) {
                $null = Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort -Drain
            }
            throw $zdErr
        }
    } else {
    # 2) Parar API somente se porta em uso
    Write-DeployStep "2/6 API"
    if (-not $restartApi) {
        Write-DeployWarn "API nao selecionada: processo atual sera mantido."
    } elseif (Test-SagraPortListening -Port $port) {
        Write-Host "Porta $port em uso - parando API..."
        Stop-SagraApiForDeploy -ProdPath $ProdPath -FreePortTimeoutSec 5
        Start-Sleep -Seconds 1
        if (Test-SagraPortListening -Port $port) {
            throw "Porta $port ainda em uso. Execute parar-api.bat como Administrador."
        }
        Write-DeployOk "Porta $port livre"
    } else {
        Write-DeployOk "Porta $port ja estava livre - API nao estava rodando"
    }

    # 3) Ativar current -> release
    Write-DeployStep "3/6 Ativar current"
    $null = Update-CurrentPointer -ProdPath $ProdPath -ReleaseName $ReleaseName -ConfirmProductionSwitch

    # 4) Config shared -> release + remover BOM
    Write-DeployStep "4/6 Config (shared + sem BOM)"
    Connect-ReleaseToShared -ReleasePath $targetRelease -SharedRoot $layout.Shared -ProdLocalPath $ProdPath | Out-Null
    Repair-DeployConfigBom -ProdPath $ProdPath -ReleaseName $ReleaseName

    if ($restartApi) {
        # 5) Subir API
        Write-DeployStep "5/6 Iniciar API em current\"
        Start-SagraApiForDeploy -CurrentRoot $currentRoot -InteractiveApi:$InteractiveApi

        # 6) Health check (release + conta de rede quando SAGRA-Api existe)
        Write-DeployStep "6/6 Health check"
        $health = Wait-SagraHealthCheck -ProdPath $ProdPath -TimeoutSec $HealthWaitSec `
        -ExpectedRelease $ReleaseName `
        -RequireNetworkProcessUser:$apiServicePresent
    if (-not $health.Ok) {
        Write-DeployErr "Health falhou: $($health.Body)"
        Write-Host "  Logs: $currentRoot\logs\api\uvicorn_stderr.log" -ForegroundColor Yellow
        Write-Host "  (tambem shared\logs\api\uvicorn_stderr.log se a API for servico)" -ForegroundColor Yellow
        $null = Invoke-PublishRollback
        exit 1
    }
        Write-DeployOk "Health: $($health.Body)"
    } else {
        Write-DeployWarn "API nao reiniciada: processo anterior permanece em execucao. Health da nova versao e rollback automatico nao foram verificados."
        Write-DeployWarn "Frontend e servicos reiniciados podem nao ser compativeis com a API anterior. Reinicie a API para concluir a atualizacao."
    }
    }

    # Atualiza o processo do watchdog para o codigo da nova release enquanto o
    # lock de manutencao ainda esta ativo. Ausencia do servico nao bloqueia deploy.
    $watchdogService = Get-Service -Name "SAGRA-SystemWatchdog" -ErrorAction SilentlyContinue
    if ($watchdogService -and $selectedServices -contains 'watchdog') {
        Write-DeployStep "Atualizar watchdog de disponibilidade"
        try {
            $watchdogCode = Join-Path $currentRoot "system_watchdog_service.py"
            $expectedHash = (Get-FileHash -LiteralPath $watchdogCode -Algorithm SHA256).Hash.ToLowerInvariant()
            $watchdogStartedAfter = (Get-Date).ToUniversalTime()
            if ($watchdogService.Status -eq "Running") {
                Restart-Service -Name $watchdogService.Name -Force -ErrorAction Stop
            } else {
                Start-Service -Name $watchdogService.Name -ErrorAction Stop
            }
            $watchdogService.WaitForStatus("Running", [TimeSpan]::FromSeconds(30))
            $watchdogStatusPath = Join-Path $layout.Shared "run\system_watchdog_status.json"
            $watchdogDeadline = (Get-Date).AddSeconds(60)
            $watchdogUpdated = $false
            do {
                if (Test-Path -LiteralPath $watchdogStatusPath -PathType Leaf) {
                    try {
                        $watchdogStatus = Get-Content -LiteralPath $watchdogStatusPath -Raw -Encoding UTF8 | ConvertFrom-Json
                        $checkedAt = [datetime]::Parse([string]$watchdogStatus.checked_at).ToUniversalTime()
                        if ($checkedAt -ge $watchdogStartedAfter.AddSeconds(-2) -and [string]$watchdogStatus.code_sha256 -eq $expectedHash) {
                            $watchdogUpdated = $true
                            break
                        }
                    } catch {}
                }
                Start-Sleep -Seconds 1
            } while ((Get-Date) -lt $watchdogDeadline)
            if ($watchdogUpdated) {
                Write-DeployOk "Watchdog atualizado e status validado"
            } else {
                Write-DeployWarn "Watchdog iniciou, mas nao confirmou o hash da nova release em 60s; confira status-watchdog-sistema.ps1"
            }
        } catch {
            Write-DeployWarn "Nao foi possivel atualizar o watchdog sem interromper o deploy: $_"
        }
    }

    # Sync, Monitor e Organizador executam codigo de current\; sem restart
    # seguiriam com a release anterior. Falhas so geram aviso: o SystemWatchdog
    # recupera os servicos assim que o lock for removido.
    Write-DeployStep "Atualizar Sync, Monitor e Organizador de e-mail"
    $syncRestartedAfter = (Get-Date).ToUniversalTime()
    $syncRestarted = $false
    if ($selectedServices -contains 'sync') { $syncRestarted = Restart-SagraBackgroundServiceForDeploy -Name "SAGRA-SyncAndamentos" }
    if ($selectedServices -contains 'monitor') { $null = Restart-SagraBackgroundServiceForDeploy -Name "SAGRA-MonitorSyncAndamentos" }
    if ($selectedServices -contains 'email') { $null = Restart-SagraBackgroundServiceForDeploy -Name "SAGRA-OrganizadorEmailSepim" }
    if (Test-Path -LiteralPath (Join-Path $currentRoot "instalar-servico-printq.ps1") -PathType Leaf) {
        Write-DeployStep "Instalar e iniciar monitor PrintQ"
        & (Join-Path $currentRoot "instalar-servico-printq.ps1") -Root $ProdPath -PythonExe $prodPython -Start
    }
    if ($syncRestarted) {
        $syncHeartbeat = Join-Path $currentRoot "logs\sync\sync_heartbeat.json"
        if (Wait-SyncHeartbeatRenewed -HeartbeatPath $syncHeartbeat -StartedAfterUtc $syncRestartedAfter) {
            Write-DeployOk "Sync com processo novo e primeiro ciclo concluido"
        } else {
            Write-DeployWarn "Sync reiniciou, mas nao concluiu ciclo em 120s; confira $syncHeartbeat"
        }
    }
} finally {
    if ($maintenanceEntered) {
        Exit-SystemWatchdogMaintenance -ProdPath $ProdPath
    }
}

Write-DeployLog -ProdPath $ProdPath -Message "publicar-release-prod OK: $ReleaseName"
Write-DeployStep "Concluido"
$releaseMetaPath = Join-Path $targetRelease "RELEASE.txt"
$commitMeta = ""
if (Test-Path -LiteralPath $releaseMetaPath) {
    $commitLine = Select-String -LiteralPath $releaseMetaPath -Pattern '^\s*commit\s*=' | Select-Object -First 1
    if ($commitLine) { $commitMeta = (($commitLine.Line -split '=', 2)[1]).Trim() }
}
$apiAccount = ""
$apiSvc = Get-SagraApiService
if ($apiSvc) {
    $apiAccount = [string](Get-CimInstance Win32_Service -Filter "Name='$SagraApiServiceName'").StartName
}
Write-Host "Release publicada: $currentRoot" -ForegroundColor Green
Write-Host ("  release:       {0}" -f $ReleaseName)
Write-Host ("  commit:        {0}" -f $(if ($commitMeta) { $commitMeta } else { '(n/d)' }))
if ($null -ne $health) {
    Write-Host ("  health.release:{0}" -f $(if ($health.Release) { $health.Release } else { '(n/d)' }))
    Write-Host ("  process_user:  {0}" -f $(if ($health.ProcessUser) { $health.ProcessUser } else { '(n/d)' }))
    Write-Host ("  mdb:           {0}" -f $(if ($health.Mdb) { $health.Mdb } else { '(n/d)' }))
} else {
    Write-Host "  health:        nao verificado (API nao reiniciada)"
}
Write-Host ("  servico API:   {0}" -f $(if ($apiAccount) { "$SagraApiServiceName ($apiAccount)" } else { '(ausente)' }))
Write-Host "Teste: home, login, /papelaria" -ForegroundColor Green
Write-Host "Servicos selecionados: $RestartServices" -ForegroundColor DarkGray
