#Requires -Version 5.1
<#
.SYNOPSIS
  Funcoes da publicacao sem queda (dot-source; usado por publicar-release-prod.ps1).

  Ideia: durante a troca, uma API "ponte" da release nova roda em 127.0.0.1:8051 e o
  Nginx manda o trafego para ela (reload gracioso: nenhuma conexao e derrubada).
  O reload roda como SYSTEM (tarefa agendada temporaria) quando a conta nao pode
  sinalizar o NginxService (LocalSystem).
  A API antiga (servico SAGRA-Api, 8050) e drenada (requisicoes em andamento + fila
  de gravacao no Access), parada, a release e ativada, o servico sobe de novo e o
  Nginx volta para 8050. Por fim a ponte e drenada e encerrada.

  Regra de ouro: o Nginx NUNCA fica apontando para uma porta sem API saudavel.

  O upstream do Nginx passa a vir de um include (uma vez, idempotente):
      upstream sagra_backend {
          include sagra-upstream-active.conf;   # contem: server 127.0.0.1:<porta>;
          keepalive 32; ...
      }
#>

$script:SagraUpstreamIncludeName = "sagra-upstream-active.conf"
$script:SagraBridgePidFile = "api-bridge.pid"
$script:SagraAssetsArchiveDirName = "frontend_assets_archive"
$script:SagraNginxReloadNeedsSystem = $false

function Write-ZdLog {
    param([string]$ProdPath, [string]$Message, [string]$Level = "INFO")
    try { Write-DeployLog -ProdPath $ProdPath -Level $Level -Message "[zero-downtime] $Message" } catch { }
}

# ---------------------------------------------------------------- Nginx

function Get-SagraNginxLayout {
    param([string]$NginxConfPath = "")
    $conf = Resolve-DeployNginxConf -NginxConfPath $NginxConfPath
    if (-not $conf -or -not (Test-Path -LiteralPath $conf -PathType Leaf)) { return $null }
    $confDir = Split-Path -Parent $conf
    $prefix = Split-Path -Parent $confDir
    $exe = Join-Path $prefix "nginx.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { return $null }
    return [pscustomobject]@{
        Conf    = $conf
        ConfDir = $confDir
        Prefix  = $prefix
        Exe     = $exe
        Include = Join-Path $confDir $script:SagraUpstreamIncludeName
    }
}

function Invoke-SagraNginx {
    <# Executa nginx.exe com prefixo explicito. Retorna @{ExitCode; Output}. #>
    param([Parameter(Mandatory)]$Nginx, [string[]]$Arguments)
    $prefixArg = ($Nginx.Prefix.TrimEnd('\') + '\')
    $allArgs = @("-p", $prefixArg) + $Arguments
    Push-Location -LiteralPath $Nginx.Prefix
    $prevEap = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        try {
            $out = (& $Nginx.Exe @allArgs 2>&1 | ForEach-Object { "$_" } | Out-String)
            $code = $LASTEXITCODE
        } catch {
            $out = "nginx.exe nao executou: $($_.Exception.Message)"
            $code = -1
        }
    } finally {
        $ErrorActionPreference = $prevEap
        Pop-Location
    }
    return @{ ExitCode = $code; Output = $out.Trim() }
}

function Test-SagraNginxConfig {
    param([Parameter(Mandatory)]$Nginx)
    $r = Invoke-SagraNginx -Nginx $Nginx -Arguments @("-t")
    $ok = ($r.ExitCode -eq 0) -and ($r.Output -match 'test is successful')
    return @{ Ok = $ok; Output = $r.Output }
}

function Invoke-SagraNginxAsSystem {
    <#
      Executa nginx.exe como SYSTEM numa tarefa agendada temporaria (removida ao final).
      O NginxService roda como LocalSystem: o "nginx -s reload" sinaliza o evento
      Global\ngx_reload_<pid>, que so o SYSTEM pode abrir (outra conta, mesmo admin
      elevada, recebe "OpenEvent ... (5: Access is denied)"). Exige admin para registrar.
      Retorna @{ExitCode; Output}.
    #>
    param([Parameter(Mandatory)]$Nginx, [string[]]$Arguments, [int]$TimeoutSec = 60)
    $taskName = "SAGRA-Nginx-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
    # Barra normal: "C:\nginx\" entre aspas viraria \" na linha de comando do nginx.exe.
    $prefixArg = $Nginx.Prefix.TrimEnd('\').Replace('\', '/') + '/'
    $argText = (@("-p", "`"$prefixArg`"") + $Arguments) -join ' '
    $registered = $false
    try {
        $action = New-ScheduledTaskAction -Execute $Nginx.Exe -Argument $argText -WorkingDirectory $Nginx.Prefix
        $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) `
            -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName $taskName -Action $action -Principal $principal -Settings $settings -Force -ErrorAction Stop | Out-Null
        $registered = $true
        Start-ScheduledTask -TaskName $taskName -ErrorAction Stop
        $deadline = (Get-Date).AddSeconds($TimeoutSec)
        do {
            Start-Sleep -Milliseconds 400
            $task = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
            $info = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction Stop
            # 267009 = em execucao; 267011 = ainda nao rodou
            $done = ($task.State -ne "Running") -and ($info.LastTaskResult -ne 267009) -and ($info.LastTaskResult -ne 267011)
        } while (-not $done -and (Get-Date) -lt $deadline)
        if (-not $done) {
            return @{ ExitCode = -2; Output = "nginx $($Arguments -join ' ') como SYSTEM nao terminou em ${TimeoutSec}s" }
        }
        $code = [int]$info.LastTaskResult
        return @{ ExitCode = $code; Output = "nginx $($Arguments -join ' ') como SYSTEM (tarefa temporaria): codigo $code" }
    } catch {
        return @{ ExitCode = -1; Output = "tarefa SYSTEM para o nginx falhou: $($_.Exception.Message)" }
    } finally {
        if ($registered) {
            try { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction Stop } catch { }
        }
    }
}

function Invoke-SagraNginxReload {
    <# Reload gracioso. Tenta direto; se o Windows negar o sinal, repete como SYSTEM. #>
    param([Parameter(Mandatory)]$Nginx)
    $direct = ""
    if (-not $script:SagraNginxReloadNeedsSystem) {
        $r = Invoke-SagraNginx -Nginx $Nginx -Arguments @("-s", "reload")
        if ($r.ExitCode -eq 0) { return @{ Ok = $true; Output = $r.Output; AsSystem = $false } }
        $direct = $r.Output
    }
    $s = Invoke-SagraNginxAsSystem -Nginx $Nginx -Arguments @("-s", "reload")
    if ($s.ExitCode -eq 0) {
        $script:SagraNginxReloadNeedsSystem = $true
        return @{ Ok = $true; Output = $s.Output; AsSystem = $true }
    }
    $lastLines = ($direct -split "`r?`n" | Where-Object { $_ -and $_ -notmatch 'duplicate MIME' } | Select-Object -Last 2) -join ' / '
    return @{ Ok = $false; Output = "direto: $lastLines | $($s.Output)"; AsSystem = $false }
}

function Write-SagraTextNoBom {
    param([string]$Path, [string]$Text)
    $tmp = "$Path.tmp-$PID"
    [System.IO.File]::WriteAllText($tmp, $Text, (New-Object System.Text.UTF8Encoding($false)))
    Move-Item -LiteralPath $tmp -Destination $Path -Force
}

function Get-SagraUpstreamActivePort {
    param([Parameter(Mandatory)]$Nginx)
    if (-not (Test-Path -LiteralPath $Nginx.Include -PathType Leaf)) { return $null }
    $text = [System.IO.File]::ReadAllText($Nginx.Include)
    if ($text -match 'server\s+127\.0\.0\.1:(\d+)\s*;') { return [int]$Matches[1] }
    return $null
}

function Initialize-SagraNginxUpstreamInclude {
    <#
      Troca (uma unica vez) "server 127.0.0.1:<porta>;" do upstream sagra_backend por
      "include sagra-upstream-active.conf;". Backup + nginx -t; restaura se falhar.
      Retorna $true quando o include esta ativo e o Nginx carregou a config.
    #>
    param([Parameter(Mandatory)]$Nginx, [int]$ApiPort = 8050, [string]$ProdPath = "")
    $raw = [System.IO.File]::ReadAllText($Nginx.Conf)
    $blockRx = '(?s)(upstream\s+sagra_backend\s*\{)(.*?)(\})'
    $m = [regex]::Match($raw, $blockRx)
    if (-not $m.Success) {
        Write-DeployWarn "nginx.conf sem 'upstream sagra_backend { }' -- troca sem queda indisponivel"
        return $false
    }
    $body = $m.Groups[2].Value
    if ($body -match ('include\s+' + [regex]::Escape($script:SagraUpstreamIncludeName) + '\s*;')) {
        if (-not (Test-Path -LiteralPath $Nginx.Include -PathType Leaf)) {
            Write-SagraTextNoBom -Path $Nginx.Include -Text ("server 127.0.0.1:{0};`r`n" -f $ApiPort)
        }
        return $true
    }
    $serverRx = '(?m)^(\s*)server\s+127\.0\.0\.1:(\d+)\s*;[^\r\n]*'
    $sm = [regex]::Match($body, $serverRx)
    if (-not $sm.Success -or ([regex]::Matches($body, '(?m)^\s*server\s')).Count -ne 1) {
        Write-DeployWarn "upstream sagra_backend fora do formato esperado (1 linha server 127.0.0.1:porta) -- troca sem queda indisponivel"
        return $false
    }
    $currentPort = [int]$sm.Groups[2].Value
    $indent = $sm.Groups[1].Value
    $newBody = $body.Substring(0, $sm.Index) +
        ("{0}include {1};  # porta ativa (deploy sem queda)" -f $indent, $script:SagraUpstreamIncludeName) +
        $body.Substring($sm.Index + $sm.Length)
    $newRaw = $raw.Substring(0, $m.Groups[2].Index) + $newBody + $raw.Substring($m.Groups[2].Index + $m.Groups[2].Length)

    $backup = "{0}.bak-zero-downtime-{1}" -f $Nginx.Conf, (Get-Date -Format "yyyyMMdd_HHmmss")
    Copy-Item -LiteralPath $Nginx.Conf -Destination $backup -Force
    $hadInclude = Test-Path -LiteralPath $Nginx.Include -PathType Leaf
    $oldInclude = if ($hadInclude) { [System.IO.File]::ReadAllText($Nginx.Include) } else { $null }
    Write-SagraTextNoBom -Path $Nginx.Include -Text ("server 127.0.0.1:{0};`r`n" -f $currentPort)
    Write-SagraTextNoBom -Path $Nginx.Conf -Text $newRaw
    $test = Test-SagraNginxConfig -Nginx $Nginx
    if (-not $test.Ok) {
        Copy-Item -LiteralPath $backup -Destination $Nginx.Conf -Force
        if ($hadInclude) { Write-SagraTextNoBom -Path $Nginx.Include -Text $oldInclude }
        else { Remove-Item -LiteralPath $Nginx.Include -Force -ErrorAction SilentlyContinue }
        Write-DeployWarn "nginx -t falhou com o include; nginx.conf restaurado. $($test.Output)"
        return $false
    }
    $reload = Invoke-SagraNginxReload -Nginx $Nginx
    if (-not $reload.Ok) {
        Copy-Item -LiteralPath $backup -Destination $Nginx.Conf -Force
        if ($hadInclude) { Write-SagraTextNoBom -Path $Nginx.Include -Text $oldInclude }
        else { Remove-Item -LiteralPath $Nginx.Include -Force -ErrorAction SilentlyContinue }
        Write-DeployWarn "nginx -s reload falhou; nginx.conf restaurado (sem efeito no trafego). $($reload.Output)"
        return $false
    }
    Write-DeployOk "Nginx: upstream sagra_backend agora vem de $($script:SagraUpstreamIncludeName) (backup: $backup)"
    Write-ZdLog -ProdPath $ProdPath -Message "nginx.conf convertido para include; backup $backup"
    return $true
}

function Get-SagraNginxHealth {
    <# /health pelo Nginx (location / -> sagra_backend; /sagra/health cai no SPA). Retorna objeto ou $null. #>
    param([string]$PublicHost = "cgrafsysvm.redecamara.camara.gov.br", [int]$TimeoutSec = 5)
    $url = "https://$PublicHost/health?zd=" + [guid]::NewGuid().ToString("N")
    $prevCb = [System.Net.ServicePointManager]::ServerCertificateValidationCallback
    $prevProto = [System.Net.ServicePointManager]::SecurityProtocol
    try {
        [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
        [System.Net.ServicePointManager]::ServerCertificateValidationCallback = { $true }
        $req = [System.Net.HttpWebRequest]::Create($url)
        $req.Timeout = $TimeoutSec * 1000
        $req.KeepAlive = $false
        $req.Headers.Add("Cache-Control", "no-cache")
        $resp = $req.GetResponse()
        try {
            $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
            $body = $reader.ReadToEnd()
        } finally { $resp.Close() }
        return ($body | ConvertFrom-Json)
    } catch {
        return $null
    } finally {
        [System.Net.ServicePointManager]::ServerCertificateValidationCallback = $prevCb
        [System.Net.ServicePointManager]::SecurityProtocol = $prevProto
    }
}

function Wait-SagraNginxServing {
    <#
      Confirma (3 respostas seguidas) que o Nginx entrega a instancia esperada:
      -ExpectedInstance "bridge-..." (ponte) ou "" (servico normal, sem rotulo).
    #>
    param(
        [string]$ExpectedRelease,
        [string]$ExpectedInstance = "",
        [int]$TimeoutSec = 30,
        [string]$PublicHost = "cgrafsysvm.redecamara.camara.gov.br"
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    $streak = 0
    $last = $null
    while ((Get-Date) -lt $deadline) {
        $h = Get-SagraNginxHealth -PublicHost $PublicHost
        $last = $h
        $inst = if ($h -and ($h.PSObject.Properties.Name -contains "instance")) { [string]$h.instance } else { "" }
        $ok = $h -and ([string]$h.status -eq "ok") -and ([string]$h.release -eq $ExpectedRelease) -and ($inst -eq $ExpectedInstance)
        if ($ok) {
            $streak++
            if ($streak -ge 3) { return @{ Ok = $true; Last = $h } }
        } else {
            $streak = 0
        }
        Start-Sleep -Milliseconds 700
    }
    return @{ Ok = $false; Last = $last }
}

function Switch-SagraNginxUpstream {
    <#
      Aponta o upstream para a porta pedida (include + nginx -t + reload gracioso) e
      confirma pelo Nginx. Se algo falhar, restaura a porta anterior e recarrega.
    #>
    param(
        [Parameter(Mandatory)]$Nginx,
        [Parameter(Mandatory)][int]$Port,
        [string]$ExpectedRelease,
        [string]$ExpectedInstance = "",
        [string]$ProdPath = "",
        [string]$PublicHost = "cgrafsysvm.redecamara.camara.gov.br"
    )
    $previous = Get-SagraUpstreamActivePort -Nginx $Nginx
    if (-not $previous) {
        # Sem porta anterior conhecida nao ha para onde voltar: nao mexe.
        Write-DeployErr "Include $($Nginx.Include) ausente ou invalido; troca do Nginx cancelada"
        return $false
    }
    Write-SagraTextNoBom -Path $Nginx.Include -Text ("server 127.0.0.1:{0};`r`n" -f $Port)
    $test = Test-SagraNginxConfig -Nginx $Nginx
    $reload = $null
    if ($test.Ok) { $reload = Invoke-SagraNginxReload -Nginx $Nginx }
    if ($test.Ok -and $reload.Ok) {
        $serving = Wait-SagraNginxServing -ExpectedRelease $ExpectedRelease -ExpectedInstance $ExpectedInstance -PublicHost $PublicHost
        if ($serving.Ok) {
            Write-DeployOk "Nginx -> 127.0.0.1:$Port (confirmado pelo /health via Nginx)"
            Write-ZdLog -ProdPath $ProdPath -Message "nginx upstream -> $Port"
            return $true
        }
        $why = "Nginx nao entregou a instancia esperada (release=$ExpectedRelease instance='$ExpectedInstance'); ultimo: $($serving.Last | ConvertTo-Json -Compress -Depth 3)"
    } elseif (-not $test.Ok) {
        $why = "nginx -t falhou: $($test.Output)"
    } else {
        $why = "nginx -s reload falhou: $($reload.Output)"
    }
    Write-DeployErr $why
    if ($previous) {
        Write-SagraTextNoBom -Path $Nginx.Include -Text ("server 127.0.0.1:{0};`r`n" -f $previous)
        $null = Invoke-SagraNginxReload -Nginx $Nginx
        Write-DeployWarn "Nginx restaurado para 127.0.0.1:$previous"
    }
    Write-ZdLog -ProdPath $ProdPath -Level "ERROR" -Message "troca nginx -> $Port falhou: $why"
    return $false
}

# ---------------------------------------------------------------- API local (dreno/estado)

function Invoke-SagraLocalJson {
    param([int]$Port, [string]$Path, [string]$Method = "GET", [int]$TimeoutSec = 10)
    try {
        $resp = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}{1}" -f $Port, $Path) -Method $Method `
            -UseBasicParsing -TimeoutSec $TimeoutSec -ErrorAction Stop
        $ct = [string]$resp.Headers["Content-Type"]
        if ($ct -notmatch 'json') { return @{ Ok = $false; Status = $resp.StatusCode; Json = $null } }
        return @{ Ok = $true; Status = $resp.StatusCode; Json = ($resp.Content | ConvertFrom-Json) }
    } catch {
        $status = 0
        try { $status = [int]$_.Exception.Response.StatusCode } catch { }
        return @{ Ok = $false; Status = $status; Json = $null; Error = $_.Exception.Message }
    }
}

function Test-SagraApiSupportsDrain {
    param([int]$Port)
    $r = Invoke-SagraLocalJson -Port $Port -Path "/health/deploy" -TimeoutSec 5
    return ($r.Ok -and $r.Json -and ($r.Json.PSObject.Properties.Name -contains "inflight"))
}

function Invoke-SagraApiDrain {
    <#
      Drena a API da porta (requisicoes em andamento + fila MDB + solta agendadores).
      API antiga sem /health/deploy: espera fixa para as requisicoes terminarem.
    #>
    param(
        [int]$Port,
        [int]$MdbTimeoutSec = 600,
        [int]$InflightTimeoutSec = 120,
        [int]$LegacyWaitSec = 20,
        [string]$ProdPath = ""
    )
    if (-not (Test-SagraApiSupportsDrain -Port $Port)) {
        Write-DeployWarn "API em $Port sem /health/deploy (versao anterior): aguardando ${LegacyWaitSec}s para requisicoes em andamento"
        Start-Sleep -Seconds $LegacyWaitSec
        Write-ZdLog -ProdPath $ProdPath -Message "dreno legado em $Port (${LegacyWaitSec}s)"
        return @{ Ok = $true; Legacy = $true }
    }
    $path = "/health/deploy/drain?timeout={0}&inflight_timeout={1}" -f $MdbTimeoutSec, $InflightTimeoutSec
    $r = Invoke-SagraLocalJson -Port $Port -Path $path -Method "POST" -TimeoutSec ($MdbTimeoutSec + $InflightTimeoutSec + 60)
    if (-not $r.Ok -or -not $r.Json) {
        Write-DeployWarn "Dreno em $Port nao respondeu ($($r.Status) $($r.Error)); seguindo"
        Write-ZdLog -ProdPath $ProdPath -Level "WARN" -Message "dreno $Port sem resposta: $($r.Error)"
        return @{ Ok = $false; Legacy = $false }
    }
    $j = $r.Json
    $msg = "Dreno $Port ok=$($j.ok) em andamento=$($j.inflight) fila MDB=$($j.mdb_pending) em $($j.waited_seconds)s"
    if ($j.ok) { Write-DeployOk $msg } else { Write-DeployWarn $msg }
    Write-ZdLog -ProdPath $ProdPath -Message $msg
    return @{ Ok = [bool]$j.ok; Legacy = $false; Result = $j }
}

# ---------------------------------------------------------------- ponte (API temporaria)

function Get-SagraNssmExe {
    $cands = @()
    $cmd = Get-Command nssm.exe -ErrorAction SilentlyContinue
    if ($cmd) { $cands += $cmd.Source }
    $cands += "C:\nssm\nssm.exe"
    foreach ($c in $cands) { if ($c -and (Test-Path -LiteralPath $c -PathType Leaf)) { return $c } }
    return $null
}

function Get-SagraApiServiceEnvironment {
    <# AppEnvironmentExtra do servico SAGRA-Api como hashtable (vazio se indisponivel). #>
    $envMap = [ordered]@{}
    $nssm = Get-SagraNssmExe
    if (-not $nssm) { return $envMap }
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $out = (& $nssm get $SagraApiServiceName AppEnvironmentExtra 2>&1 | Out-String) -replace "\x00", ""
    } finally { $ErrorActionPreference = $prev }
    foreach ($line in ($out -split "`r?`n")) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { $envMap[$Matches[1]] = $Matches[2].Trim() }
    }
    return $envMap
}

function Get-SagraBridgePidPath {
    param([string]$ProdPath)
    $run = Join-Path $ProdPath "shared\run"
    New-Item -ItemType Directory -Path $run -Force | Out-Null
    return (Join-Path $run $script:SagraBridgePidFile)
}

function Stop-SagraBridge {
    <# Encerra a ponte (dreno antes quando ainda responde). #>
    param([string]$ProdPath, [int]$BridgePort = 8051, [switch]$Drain)
    if ($Drain -and (Test-SagraPortListening -Port $BridgePort)) {
        $null = Invoke-SagraApiDrain -Port $BridgePort -MdbTimeoutSec 300 -InflightTimeoutSec 60 -LegacyWaitSec 5 -ProdPath $ProdPath
    }
    $pidPath = Get-SagraBridgePidPath -ProdPath $ProdPath
    if (Test-Path -LiteralPath $pidPath) {
        $bridgePid = 0
        [int]::TryParse(([string](Get-Content -LiteralPath $pidPath -Raw)).Trim(), [ref]$bridgePid) | Out-Null
        if ($bridgePid -gt 0) {
            $p = Get-Process -Id $bridgePid -ErrorAction SilentlyContinue
            if ($p -and $p.ProcessName -match '^python') {
                Stop-Process -Id $bridgePid -Force -ErrorAction SilentlyContinue
            }
        }
        Remove-Item -LiteralPath $pidPath -Force -ErrorAction SilentlyContinue
    }
    # Garantia: nada escutando na porta da ponte (so processos python).
    $deadline = (Get-Date).AddSeconds(15)
    while ((Test-SagraPortListening -Port $BridgePort) -and (Get-Date) -lt $deadline) {
        $conns = Get-NetTCPConnection -LocalPort $BridgePort -State Listen -ErrorAction SilentlyContinue
        foreach ($c in @($conns)) {
            $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue
            if ($p -and $p.ProcessName -match '^python') { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
        }
        Start-Sleep -Milliseconds 500
    }
    return (-not (Test-SagraPortListening -Port $BridgePort))
}

function Start-SagraBridge {
    <#
      Sobe a release alvo em 127.0.0.1:<BridgePort> sem agendadores, com rotulo no /health.
      Espera health ok + release alvo (+ mdb ok quando a API atual reporta mdb ok).
      Retorna @{Ok; Label; Pid; Health; Log}.
    #>
    param(
        [Parameter(Mandatory)][string]$ProdPath,
        [Parameter(Mandatory)][string]$ReleaseName,
        [int]$BridgePort = 8051,
        [string]$RequireMdb = "",
        [int]$TimeoutSec = 150
    )
    $releaseRoot = Join-Path (Join-Path $ProdPath "releases") $ReleaseName
    $backend = Join-Path $releaseRoot "app\backend"
    $python = Resolve-SagraApiPythonExe
    $label = "bridge-" + (Get-Date -Format "yyyyMMddHHmmss")
    $logDir = Join-Path $ProdPath "shared\logs\api"
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $outLog = Join-Path $logDir "bridge_${stamp}_stdout.log"
    $errLog = Join-Path $logDir "bridge_${stamp}_stderr.log"

    $currentRoot = Join-Path $ProdPath "current"
    $svcEnv = Get-SagraApiServiceEnvironment
    $envMap = [ordered]@{}
    foreach ($k in $svcEnv.Keys) {
        # Caminhos do servico apontam para current\ -> usar a release alvo.
        $envMap[$k] = ([string]$svcEnv[$k]) -ireplace [regex]::Escape($currentRoot), $releaseRoot
    }
    $envMap["PYTHONPATH"] = @(
        (Join-Path $releaseRoot "python_pkgs"),
        $backend,
        (Join-Path $releaseRoot "app\services")
    ) -join ";"
    if (-not $envMap.Contains("ENV")) { $envMap["ENV"] = "production" }
    $envMap["PYTHONUTF8"] = "1"
    $envMap["PYTHONUNBUFFERED"] = "1"
    $envMap["PYTHONNOUSERSITE"] = "1"
    $envMap["SAGRA_INSTANCE_LABEL"] = $label
    $envMap["SAGRA_SCHEDULERS_DISABLED"] = "1"

    $saved = @{}
    foreach ($k in $envMap.Keys) {
        $saved[$k] = [Environment]::GetEnvironmentVariable($k, "Process")
        [Environment]::SetEnvironmentVariable($k, [string]$envMap[$k], "Process")
    }
    try {
        $uvicornArgs = @("-m", "uvicorn", "routers.api:app", "--host", "127.0.0.1", "--port", "$BridgePort",
            "--proxy-headers", "--forwarded-allow-ips", "127.0.0.1,10.1.1.73")
        $proc = Start-Process -FilePath $python -ArgumentList $uvicornArgs -WorkingDirectory $backend `
            -WindowStyle Hidden -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
    } finally {
        foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k], "Process") }
    }
    Set-Content -LiteralPath (Get-SagraBridgePidPath -ProdPath $ProdPath) -Value $proc.Id -Encoding ASCII
    Write-Host "Ponte: pid=$($proc.Id) porta=$BridgePort rotulo=$label"
    Write-Host "  logs: $errLog"

    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    $last = $null
    while ((Get-Date) -lt $deadline) {
        if ($proc.HasExited) {
            $last = "processo da ponte saiu (exit $($proc.ExitCode))"
            break
        }
        $h = Invoke-ReleaseHealthCheck -Port $BridgePort -ExpectedRelease $ReleaseName
        if ($h.Ok) {
            $raw = $null
            try { $raw = $h.Body | ConvertFrom-Json } catch { }
            $inst = if ($raw -and ($raw.PSObject.Properties.Name -contains "instance")) { [string]$raw.instance } else { "" }
            if ($inst -ne $label) {
                $last = "health sem rotulo da ponte ($inst)"
            } elseif ($RequireMdb -and $h.Mdb -ne $RequireMdb) {
                $last = "mdb=$($h.Mdb) (esperado $RequireMdb)"
            } else {
                Write-DeployOk "Ponte saudavel: release=$($h.Release) mdb=$($h.Mdb) user=$($h.ProcessUser)"
                Write-ZdLog -ProdPath $ProdPath -Message "ponte $label pid=$($proc.Id) saudavel em $BridgePort"
                return @{ Ok = $true; Label = $label; Pid = $proc.Id; Health = $h; Log = $errLog }
            }
        } else {
            $last = $h.Body
        }
        Start-Sleep -Seconds 2
    }
    Write-DeployErr "Ponte nao ficou saudavel: $last"
    if (Test-Path -LiteralPath $errLog) {
        Write-Host "--- ultimas linhas de $errLog ---" -ForegroundColor Yellow
        Get-Content -LiteralPath $errLog -Tail 25 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "  $_" }
    }
    $null = Stop-SagraBridge -ProdPath $ProdPath -BridgePort $BridgePort
    Write-ZdLog -ProdPath $ProdPath -Level "ERROR" -Message "ponte $label falhou: $last"
    return @{ Ok = $false; Label = $label; Pid = $proc.Id; Health = $null; Log = $errLog; Error = $last }
}

# ---------------------------------------------------------------- assets antigos

function Save-SagraFrontendAssetsArchive {
    <#
      Copia os assets da release ativa para shared\frontend_assets_archive\assets
      (so os que faltam) e apaga do arquivo os copiados ha mais de RetentionDays.
      Quem estava com o sistema aberto continua carregando os chunks antigos.
    #>
    param([string]$ProdPath, [string]$ActiveRelease, [int]$RetentionDays = 30)
    try {
        if (-not $ActiveRelease) { return }
        $src = Join-Path $ProdPath "releases\$ActiveRelease\app\frontend\assets"
        if (-not (Test-Path -LiteralPath $src -PathType Container)) { return }
        $dest = Join-Path $ProdPath "shared\$($script:SagraAssetsArchiveDirName)\assets"
        New-Item -ItemType Directory -Path $dest -Force | Out-Null
        $copied = 0
        Get-ChildItem -LiteralPath $src -File -Recurse | ForEach-Object {
            $rel = $_.FullName.Substring($src.Length).TrimStart('\')
            $target = Join-Path $dest $rel
            if (-not (Test-Path -LiteralPath $target)) {
                $dir = Split-Path -Parent $target
                if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
                Copy-Item -LiteralPath $_.FullName -Destination $target -Force
                (Get-Item -LiteralPath $target).CreationTime = Get-Date
                $copied++
            }
        }
        $cut = (Get-Date).AddDays(-$RetentionDays)
        $removed = 0
        Get-ChildItem -LiteralPath $dest -File -Recurse | Where-Object { $_.CreationTime -lt $cut } | ForEach-Object {
            Remove-Item -LiteralPath $_.FullName -Force -ErrorAction SilentlyContinue
            $removed++
        }
        Write-DeployOk "Assets da release $ActiveRelease guardados para abas abertas ($copied novos, $removed antigos removidos)"
    } catch {
        Write-DeployWarn "Nao foi possivel guardar assets antigos (abas abertas podem recarregar): $_"
    }
}
