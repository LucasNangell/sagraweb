#Requires -Version 5.1
<#
.SYNOPSIS
  Instala/atualiza o servico Windows do PWA /arquivo (NSSM). Rodar NO SERVIDOR, como Administrador.

.DESCRIPTION
  Servico CGraf-Arquivo: python server\arquivo_server.py serve (127.0.0.1:8060).
  Conta padrao: NT AUTHORITY\LocalService, com leitura na pasta do app e escrita
  so em config\, dados\ e logs\. Se ARQUIVO_UPLOAD_DIR apontar para um
  compartilhamento de rede, passe -ServiceCredential com uma conta que o acesse.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File "C:\Sistemas CGraf\Arquivo\deploy\instalar-servico-arquivo.ps1" -Start
#>
param(
    [string]$Root = "",
    [string]$ServiceName = "CGraf-Arquivo",
    [string]$PythonExe = "",
    [string]$NssmPath = "",
    [pscredential]$ServiceCredential,
    [switch]$Start
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Execute como Administrador."
}
if ($ServiceName -notmatch '^[A-Za-z0-9_.-]{1,128}$') { throw "Nome de servico invalido." }

if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = [IO.Path]::GetFullPath($Root)
$serverPy = Join-Path $Root "server\arquivo_server.py"
if (-not (Test-Path -LiteralPath $serverPy -PathType Leaf)) { throw "arquivo_server.py nao encontrado em $Root\server." }

function Get-ServiceBinary([string]$Name) {
    $svc = Get-CimInstance Win32_Service -Filter "Name='$Name'" -ErrorAction SilentlyContinue
    if (-not $svc -or -not $svc.PathName) { return $null }
    $path = ([string]$svc.PathName).Trim()
    if ($path.StartsWith('"')) { return $path.Substring(1, $path.IndexOf('"', 1) - 1) }
    return ($path -split '\s+')[0]
}

# --- NSSM: parametro, pasta do app, ou o mesmo NSSM dos servicos do SAGRA.
if (-not $NssmPath) {
    $candidates = @((Join-Path $Root "deploy\tools\nssm.exe"))
    foreach ($svc in @($ServiceName, "SAGRA-SyncAndamentos", "SAGRA-Api", "SAGRA-SystemWatchdog")) {
        $bin = Get-ServiceBinary $svc
        if ($bin -and (Split-Path $bin -Leaf) -ieq "nssm.exe") { $candidates += $bin }
    }
    $cmd = Get-Command nssm.exe -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    $NssmPath = $candidates | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -First 1
}
if (-not $NssmPath) { throw "nssm.exe nao encontrado. Informe -NssmPath." }
$script:nssm = $NssmPath

function Invoke-Nssm([string[]]$Arguments) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $out = & $script:nssm @Arguments 2>&1 | Out-String } finally { $ErrorActionPreference = $prev }
    if ($LASTEXITCODE -ne 0) { throw "NSSM falhou em '$($Arguments[0]) $($Arguments[2])' (codigo $LASTEXITCODE): $out" }
}
function Get-NssmValue([string]$Name, [string]$Key) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $v = (& $script:nssm get $Name $Key 2>$null | Out-String) } finally { $ErrorActionPreference = $prev }
    return ($v -replace '\x00', '').Trim().Trim('"')
}

# --- Python 3.10+ instalado para todos os usuarios (LocalService precisa ler).
if (-not $PythonExe) {
    foreach ($svc in @($ServiceName, "SAGRA-Api", "SAGRA-SyncAndamentos")) {
        if (Get-Service -Name $svc -ErrorAction SilentlyContinue) {
            $candidate = Get-NssmValue $svc "Application"
            if ($candidate -and (Split-Path $candidate -Leaf) -ieq "python.exe" -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
                $PythonExe = $candidate; break
            }
        }
    }
}
if (-not $PythonExe) {
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd) { $PythonExe = $cmd.Source }
}
if (-not $PythonExe -or -not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw "python.exe nao encontrado. Informe -PythonExe." }
$PythonExe = [IO.Path]::GetFullPath($PythonExe)
foreach ($unsafe in @($env:USERPROFILE, $env:LOCALAPPDATA, $env:TEMP)) {
    if ($unsafe -and $PythonExe.StartsWith([IO.Path]::GetFullPath($unsafe), [StringComparison]::OrdinalIgnoreCase) -and -not $ServiceCredential) {
        throw "Python em perfil de usuario ($PythonExe): a conta LocalService nao o le. Use instalacao para todos os usuarios ou -PythonExe."
    }
}
$versionOk = & $PythonExe -c "import sys; print(int(sys.version_info >= (3, 10)))"
if ("$versionOk".Trim() -ne "1") { throw "O servico precisa de Python 3.10 ou mais novo ($PythonExe)." }

# --- Pastas e permissoes.
$dirs = @{
    Config = Join-Path $Root "config"
    Dados  = Join-Path $Root "dados"
    Logs   = Join-Path $Root "logs"
}
foreach ($d in $dirs.Values) { New-Item -ItemType Directory -Path $d -Force | Out-Null }
$envFile = Join-Path $dirs.Config "arquivo.env"
$envExample = Join-Path $dirs.Config "arquivo.env.example"
if (-not (Test-Path -LiteralPath $envFile) -and (Test-Path -LiteralPath $envExample)) {
    Copy-Item -LiteralPath $envExample -Destination $envFile
    Write-Host "Criado $envFile a partir do exemplo."
}

$account = if ($ServiceCredential) { $ServiceCredential.UserName } else { "NT AUTHORITY\LocalService" }
$grantee = if ($ServiceCredential) { $ServiceCredential.UserName } else { "*S-1-5-19" }  # S-1-5-19 = LocalService
function Grant-Acl([string]$Path, [string]$Rights) {
    $out = & icacls.exe $Path /grant "${grantee}:(OI)(CI)$Rights" /T /C /Q 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "icacls falhou em ${Path}: $out" }
}
Grant-Acl $Root "RX"
foreach ($d in $dirs.Values) { Grant-Acl $d "M" }

function Read-EnvValue([string]$File, [string]$Key, [string]$Default) {
    if (Test-Path -LiteralPath $File) {
        foreach ($line in Get-Content -LiteralPath $File -Encoding UTF8) {
            if ($line -match "^\s*$Key\s*=\s*(.+?)\s*$") { return $Matches[1].Trim('"', "'") }
        }
    }
    return $Default
}
$port = [int](Read-EnvValue $envFile "ARQUIVO_PORTA" "8060")
$uploadDir = Read-EnvValue $envFile "ARQUIVO_UPLOAD_DIR" ""
if ($uploadDir -and -not $uploadDir.StartsWith("\\")) {
    New-Item -ItemType Directory -Path $uploadDir -Force | Out-Null
    Grant-Acl $uploadDir "M"
} elseif ($uploadDir -and -not $ServiceCredential) {
    Write-Warning "ARQUIVO_UPLOAD_DIR e um compartilhamento de rede: LocalService nao tem acesso. Reinstale com -ServiceCredential."
}

# --- Servico.
$existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
if ($existing -and $existing.Status -ne "Stopped") {
    Invoke-Nssm @("stop", $ServiceName)
}
if (-not $existing) {
    Invoke-Nssm @("install", $ServiceName, $PythonExe)
}
try {
    $settings = @(
        @("Application", $PythonExe),
        # Caminho relativo a AppDirectory: o PowerShell 5.1 perde aspas internas ao
        # chamar o nssm.exe e "C:\Sistemas CGraf\..." quebraria no espaco.
        @("AppParameters", "server\arquivo_server.py serve"),
        @("AppDirectory", $Root),
        @("DisplayName", "CGraf - Arquivo (/arquivo)"),
        @("Description", "Recebe fotos e arquivos enviados pelo app /arquivo (127.0.0.1:$port, atras do Nginx)."),
        @("Start", "SERVICE_AUTO_START"),
        @("AppStdout", (Join-Path $dirs.Logs "servico-stdout.log")),
        @("AppStderr", (Join-Path $dirs.Logs "servico-stderr.log")),
        @("AppRotateFiles", "1"),
        @("AppRotateBytes", "10485760"),
        @("AppExit", "Default", "Restart"),
        @("AppRestartDelay", "5000"),
        @("AppThrottle", "10000"),
        @("AppStopMethodConsole", "5000")
    )
    foreach ($s in $settings) { Invoke-Nssm (@("set", $ServiceName) + $s) }
    Invoke-Nssm @("set", $ServiceName, "AppEnvironmentExtra", "PYTHONUTF8=1", "PYTHONUNBUFFERED=1", "PYTHONNOUSERSITE=1", "PYTHONDONTWRITEBYTECODE=1")

    if ($ServiceCredential) {
        $secret = $ServiceCredential.GetNetworkCredential().Password
        $null = & $script:nssm set $ServiceName ObjectName $ServiceCredential.UserName $secret 2>&1
        $secret = $null
        if ($LASTEXITCODE -ne 0) { throw "Falha ao definir a conta do servico (confira usuario/senha e 'Logon as a service')." }
    } else {
        # sc.exe "password= """ nao funciona no PowerShell 5.1 (descarta o argumento vazio).
        $svcCim = Get-CimInstance Win32_Service -Filter "Name='$ServiceName'"
        $r = Invoke-CimMethod -InputObject $svcCim -MethodName Change -Arguments @{ StartName = "NT AUTHORITY\LocalService"; StartPassword = "" }
        if ($r.ReturnValue -ne 0) { throw "Falha ao definir a conta LocalService (Win32_Service.Change = $($r.ReturnValue))." }
    }
    $null = & "$env:SystemRoot\System32\sc.exe" failure $ServiceName reset= 86400 actions= restart/5000/restart/10000/restart/30000
} catch {
    if (-not $existing) { & $script:nssm remove $ServiceName confirm 2>$null | Out-Null }
    throw
}
Write-Host "Servico $ServiceName configurado (conta: $account, Python: $PythonExe, porta: $port)."

$users = & $PythonExe $serverPy usuario listar 2>&1 | Out-String
if ($users -match "Nenhum usuario|Nenhum usuário") {
    Write-Warning "Nenhum usuario cadastrado. Crie com: `"$Root\deploy\usuario-arquivo.cmd`" adicionar <nome>"
}

if ($Start) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try { $null = & $script:nssm start $ServiceName 2>&1 } finally { $ErrorActionPreference = $prev }
    $svc = Get-Service -Name $ServiceName
    try { $svc.WaitForStatus("Running", [TimeSpan]::FromSeconds(30)) } catch { }
    $ok = $false
    $deadline = (Get-Date).AddSeconds(30)
    do {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri "http://127.0.0.1:$port/api/health"
            if ($r.StatusCode -eq 200) { $ok = $true; break }
        } catch { Start-Sleep -Seconds 1 }
    } while ((Get-Date) -lt $deadline)
    if (-not $ok) { throw "Servico nao respondeu em http://127.0.0.1:$port/api/health. Veja $($dirs.Logs)." }
    Write-Host "Servico no ar: http://127.0.0.1:$port/api/health"
}
