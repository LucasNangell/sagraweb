#Requires -Version 5.1
<#
.SYNOPSIS
  Ensaio da publicacao sem queda NO SERVIDOR, sem afetar usuarios:
  - NAO altera nginx.conf, NAO para o SAGRA-Api, NAO muda current.
  - Faz UM reload gracioso do Nginx com a configuracao atual (sem mudanca) para provar
    que a conta consegue recarregar o NginxService (direto ou como SYSTEM). Nenhuma
    conexao cai num reload. -SemReloadNginx pula esse item.
  - Sobe a ponte da release em 127.0.0.1:<BridgePort> (sem agendadores), valida health
    (release, rotulo, MDB), rotas de dreno, assets antigos, e encerra a ponte.
  - Valida que o nginx.conf atual aceita o include (so leitura + nginx -t do arquivo real).

  Pelo DEV (roda com a sua conta numa tarefa agendada, como a publicacao):
    powershell -File deploy\scripts\publicar-ultimo-release-remoto.ps1 `
      -ReleaseName <release> -PublisherFileName ensaio-zero-downtime.ps1
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$ReleaseName,
    [string]$ProdPath = "",
    [switch]$ConfirmProductionSwitch,
    [string]$RestartServices = "",
    [int]$BridgePort = 8051,
    [string]$PublicHost = "cgrafsysvm.redecamara.camara.gov.br",
    [switch]$SemReloadNginx
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
. "$PSScriptRoot\deploy-common.ps1"
. "$PSScriptRoot\deploy-zero-downtime.ps1"

$ProdPath = Resolve-DeployProdPath -ProdPath $ProdPath
Assert-SafeReleaseName -ReleaseName $ReleaseName
$port = Get-SagraApiPort -ProdPath $ProdPath
$activeNow = Get-ActiveReleaseName $ProdPath
$releasePath = Join-Path (Join-Path $ProdPath 'releases') $ReleaseName
Assert-PublishReleasePolicy -ProdPath $ProdPath -ReleaseName $ReleaseName
Test-ReleaseIntegrity -ReleasePath $releasePath
$manifestHash = (Get-FileHash -LiteralPath (Join-Path $releasePath 'RELEASE-INTEGRITY.json')).Hash
$failures = New-Object System.Collections.Generic.List[string]
function Assert-Ensaio([bool]$Cond, [string]$What) {
    if ($Cond) { Write-DeployOk $What } else { Write-DeployErr "FALHOU: $What"; $failures.Add($What) }
}

Write-DeployStep "Ensaio sem queda - release $ReleaseName (ativa: $activeNow, API $port, ponte $BridgePort)"

# 1) Nginx: so leitura
$nginx = Get-SagraNginxLayout
Assert-Ensaio ([bool]$nginx) "Nginx encontrado ($($nginx.Exe))"
if ($nginx) {
    $t = Test-SagraNginxConfig -Nginx $nginx
    Assert-Ensaio $t.Ok "nginx -t na configuracao atual"
    $raw = [System.IO.File]::ReadAllText($nginx.Conf)
    $m = [regex]::Match($raw, '(?s)upstream\s+sagra_backend\s*\{(.*?)\}')
    $body = if ($m.Success) { $m.Groups[1].Value } else { "" }
    $hasInclude = $body -match 'include\s+sagra-upstream-active\.conf\s*;'
    $oneServer = ([regex]::Matches($body, '(?m)^\s*server\s')).Count -eq 1 -and ($body -match 'server\s+127\.0\.0\.1:\d+\s*;')
    Assert-Ensaio ($hasInclude -or $oneServer) "upstream sagra_backend convertivel para include (include ja ativo: $hasInclude)"
    if ($t.Ok -and -not $SemReloadNginx) {
        $rl = Invoke-SagraNginxReload -Nginx $nginx
        Assert-Ensaio $rl.Ok "Reload do Nginx sem mudar configuracao (como SYSTEM: $($rl.AsSystem)) $($rl.Output)"
        Start-Sleep -Seconds 2
    }
}
$viaNginx = Get-SagraNginxHealth -PublicHost $PublicHost
Assert-Ensaio ($viaNginx -and [string]$viaNginx.status -eq "ok") "Health pelo Nginx (https://$PublicHost/health): release=$($viaNginx.release)"

# 2) API atual
$old = Invoke-ReleaseHealthCheck -Port $port
Assert-Ensaio $old.Ok "API atual em $port saudavel (release=$($old.Release) mdb=$($old.Mdb) user=$($old.ProcessUser))"
Write-Host "  API atual tem /health/deploy: $(Test-SagraApiSupportsDrain -Port $port)"

# 3) Ponte
Assert-Ensaio (-not (Test-SagraPortListening -Port $BridgePort)) "Porta da ponte $BridgePort livre"
Save-SagraFrontendAssetsArchive -ProdPath $ProdPath -ActiveRelease $activeNow
$requireMdb = if ($old.Mdb -eq "ok") { "ok" } else { "" }
$started = Get-Date
$bridge = Start-SagraBridge -ProdPath $ProdPath -ReleaseName $ReleaseName -BridgePort $BridgePort -RequireMdb $requireMdb
Assert-Ensaio $bridge.Ok ("Ponte saudavel em {0:N0}s (mdb exigido: '{1}')" -f ((Get-Date) - $started).TotalSeconds, $requireMdb)
try {
    if ($bridge.Ok) {
        $st = Invoke-SagraLocalJson -Port $BridgePort -Path "/health/deploy"
        Assert-Ensaio ($st.Ok -and -not $st.Json.draining) "GET /health/deploy na ponte (inflight=$($st.Json.inflight))"
        Assert-Ensaio ($st.Ok -and -not $st.Json.scheduler.leader) "Ponte NAO roda agendadores (leader=$($st.Json.scheduler.leader))"

        # Assets: um chunk da release ativa (arquivo morto) e um da release nova.
        $oldAssets = Join-Path $ProdPath "releases\$activeNow\app\frontend\assets"
        $newAssets = Join-Path $ProdPath "releases\$ReleaseName\app\frontend\assets"
        $oldOnly = Get-ChildItem -LiteralPath $oldAssets -File -Filter *.js -ErrorAction SilentlyContinue |
            Where-Object { -not (Test-Path -LiteralPath (Join-Path $newAssets $_.Name)) } | Select-Object -First 1
        if ($oldOnly) {
            try {
                $r = Invoke-WebRequest -Uri "http://127.0.0.1:$BridgePort/sagra/assets/$($oldOnly.Name)" -UseBasicParsing -TimeoutSec 10
                Assert-Ensaio ($r.StatusCode -eq 200) "Chunk antigo $($oldOnly.Name) servido pela release nova (arquivo morto)"
            } catch { Assert-Ensaio $false "Chunk antigo $($oldOnly.Name) servido pela release nova: $($_.Exception.Message)" }
        } else {
            Write-DeployWarn "Nenhum chunk exclusivo da release ativa para testar o arquivo morto"
        }
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$BridgePort/sagra/" -UseBasicParsing -TimeoutSec 10
            Assert-Ensaio ($r.StatusCode -eq 200 -and $r.Content -match 'id="root"') "SPA (index) servido pela ponte"
        } catch { Assert-Ensaio $false "SPA (index) servido pela ponte: $($_.Exception.Message)" }

        # Rotas de deploy nao podem aparecer com cabecalho de proxy.
        try {
            $r = Invoke-WebRequest -Uri "http://127.0.0.1:$BridgePort/health/deploy" -Headers @{ "X-Forwarded-For" = "10.1.2.3" } -UseBasicParsing -TimeoutSec 5
            Assert-Ensaio $false "/health/deploy com X-Forwarded-For deveria dar 404 (veio $($r.StatusCode))"
        } catch {
            $code = 0; try { $code = [int]$_.Exception.Response.StatusCode } catch { }
            Assert-Ensaio ($code -eq 404) "/health/deploy com X-Forwarded-For -> 404"
        }

        $d = Invoke-SagraApiDrain -Port $BridgePort -MdbTimeoutSec 60 -InflightTimeoutSec 30 -ProdPath $ProdPath
        Assert-Ensaio ($d.Ok -and -not $d.Legacy) "Dreno da ponte (ok=$($d.Ok))"
    }
} finally {
    $stopped = Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort
    Assert-Ensaio $stopped "Ponte encerrada (porta $BridgePort livre)"
}

$after = Invoke-ReleaseHealthCheck -Port $port
Assert-Ensaio ($after.Ok -and $after.Release -eq $old.Release) "API atual intacta depois do ensaio (release=$($after.Release))"
$viaNginx2 = Get-SagraNginxHealth -PublicHost $PublicHost
Assert-Ensaio ($viaNginx2 -and [string]$viaNginx2.release -eq [string]$old.Release -and -not ($viaNginx2.PSObject.Properties.Name -contains "instance")) "Nginx segue na API atual"

Write-Host ""
if ($failures.Count -gt 0) {
    Write-DeployErr "ENSAIO COM $($failures.Count) FALHA(S): $($failures -join ' | ')"
    exit 1
}
if ((Get-ActiveReleaseName $ProdPath) -ne $activeNow -or
    (Get-FileHash -LiteralPath (Join-Path $releasePath 'RELEASE-INTEGRITY.json')).Hash -ne $manifestHash) {
    throw 'A release ativa ou o pacote mudou durante o ensaio. Reexecute o ensaio.'
}
[ordered]@{ manifestHash = $manifestHash; activeRelease = [string]$activeNow } | ConvertTo-Json |
    Set-Content -LiteralPath (Join-Path $releasePath 'RELEASE-REHEARSAL.json') -Encoding UTF8
Write-DeployOk "ENSAIO OK - publicacao sem queda pronta para esta release"
exit 0
