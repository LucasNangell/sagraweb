# Instala/atualiza o monitor PrintQ via NSSM, usando as credenciais EWS.
#Requires -Version 5.1
param(
    [Parameter(Mandatory=$true)][string]$Root,
    [string]$NssmPath = "",
    [string]$PythonExe = "",
    [string]$RuntimeRoot = "",
    [string]$ServiceName = "",
    [string]$SyncServiceName = "SAGRA-SyncAndamentos",
    [ValidateSet("production", "development")][string]$Environment = "production",
    [pscredential]$ServiceCredential,
    [switch]$Start,
    [switch]$CheckOnly
)
$ErrorActionPreference = "Stop"
$Root = [IO.Path]::GetFullPath($Root)
if (-not $ServiceName) { $ServiceName = if ($Environment -eq 'development') { 'SAGRA-PrintQMonitor-Dev' } else { 'SAGRA-PrintQMonitor' } }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Execute como Administrador."
}
if ($ServiceName -notmatch '^[A-Za-z0-9_.-]{1,128}$' -or $SyncServiceName -notmatch '^[A-Za-z0-9_.-]{1,128}$') { throw "Nome de servico invalido." }
$runtime = if ($RuntimeRoot) { [IO.Path]::GetFullPath($RuntimeRoot) } elseif ($Environment -eq "production") { Join-Path $Root "current" } else { $Root }
$worker = Join-Path $runtime "printq_monitor_service.py"
if (-not (Test-Path -LiteralPath $worker -PathType Leaf)) { throw "Monitor PrintQ nao encontrado em $runtime." }
$sync = Get-CimInstance Win32_Service -Filter "Name='$SyncServiceName'" -ErrorAction SilentlyContinue

function Same-Account([string]$Left, [string]$Right) {
    if ($Left -ieq $Right) { return $true }
    try {
        $a = (New-Object Security.Principal.NTAccount($Left)).Translate([Security.Principal.SecurityIdentifier]).Value
        $b = (New-Object Security.Principal.NTAccount($Right)).Translate([Security.Principal.SecurityIdentifier]).Value
        return $a -eq $b
    } catch { return $false }
}
function Read-EnvValue([string]$File, [string]$Key) {
    foreach ($line in Get-Content -LiteralPath $File -Encoding UTF8) {
        if ($line -match '^\s*#' -or $line -notmatch '^\s*([^=]+?)\s*=\s*(.*)$') { continue }
        if ($Matches[1].Trim() -ne $Key) { continue }
        $value = $Matches[2].Trim()
        if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'")))) { $value = $value.Substring(1, $value.Length - 2) }
        return $value
    }
    return $null
}
function Invoke-Nssm([string[]]$Arguments) {
    $result = & $script:nssm @Arguments 2>&1 | Out-String
    if ($LASTEXITCODE -ne 0) { throw "NSSM falhou na operacao $($Arguments[0]) (codigo $LASTEXITCODE): $result" }
}

function Normalize-NssmPath([string]$Value) {
    return ($Value -replace '\x00', '').Trim().Trim('"')
}

function Start-PrintqService([string]$Name, [string]$LogDir) {
    # NSSM pode escrever SERVICE_START_PENDING no stderr enquanto o SCM inicia.
    # Aguarde o estado real antes de decidir que houve falha.
    $previousErrorPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = 'Continue'
        $null = & $script:nssm start $Name 2>&1
    } finally {
        $ErrorActionPreference = $previousErrorPreference
    }
    $service = Get-Service -Name $Name
    try { $service.WaitForStatus('Running', [TimeSpan]::FromSeconds(60)) } catch { }
    $service.Refresh()
    if ($service.Status -ne 'Running') { throw "Monitor PrintQ nao iniciou. Confira os logs em $LogDir." }
}

function Resolve-PrintqCredential([bool]$NeedsCredential, [pscredential]$Provided, [string]$EnvFile) {
    if ($Provided -or -not $NeedsCredential) { return $Provided }
    $user = Read-EnvValue $EnvFile "EWS_USERNAME"
    if (-not $user) { $user = Read-EnvValue $EnvFile "EWS_USER" }
    $password = Read-EnvValue $EnvFile "EWS_PASSWORD"
    if (-not $user -or -not $password) {
        throw "Credenciais EWS ausentes. Configure EWS_USERNAME e EWS_PASSWORD ou forneca -ServiceCredential."
    }
    return New-Object System.Management.Automation.PSCredential($user, (ConvertTo-SecureString $password -AsPlainText -Force))
}

function Ensure-PrintqServicePresent([string]$Name, [string]$Python, [pscredential]$Credential, [string]$EnvFile) {
    # Um serviço marcado para exclusão pode desaparecer ao terminar a parada.
    $service = Get-CimInstance Win32_Service -Filter "Name='$Name'" -ErrorAction Stop
    if ($service) { return [pscustomobject]@{ Existing = $true; Credential = $Credential } }
    $Credential = Resolve-PrintqCredential -NeedsCredential $true -Provided $Credential -EnvFile $EnvFile
    Invoke-Nssm -Arguments @('install', $Name, $Python)
    return [pscustomobject]@{ Existing = $false; Credential = $Credential }
}

$existing = Get-Service -Name $ServiceName -ErrorAction SilentlyContinue
$existingInfo = if ($existing) { Get-CimInstance Win32_Service -Filter "Name='$ServiceName'" -ErrorAction Stop } else { $null }
$existingAccount = if ($existingInfo) { [string]$existingInfo.StartName } else { "" }
$systemAccounts = @('LocalSystem', 'NT AUTHORITY\SYSTEM', 'NT AUTHORITY\LocalService', 'NT AUTHORITY\NetworkService')
$needsCredential = -not $existing -or -not $existingAccount -or $existingAccount -in $systemAccounts
$ServiceCredential = Resolve-PrintqCredential -NeedsCredential $needsCredential -Provided $ServiceCredential -EnvFile (Join-Path $runtime 'config\.env')
if (-not $NssmPath) {
    $candidate = if ($sync) { ([string]$sync.PathName).Trim() } else { '' }
    if ($candidate.StartsWith('"')) { $candidate = $candidate.Substring(1, $candidate.IndexOf('"', 1) - 1) } else { $candidate = ($candidate -split '\s+')[0] }
    if ($candidate -and (Split-Path $candidate -Leaf) -ieq 'nssm.exe') { $NssmPath = $candidate }
}
if (-not $NssmPath) {
    foreach ($candidate in @((Join-Path $runtime 'deploy\tools\nssm.exe'), (Join-Path $runtime 'tools\nssm.exe'))) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $NssmPath = $candidate; break }
    }
    if (-not $NssmPath) { $command = Get-Command nssm.exe -ErrorAction SilentlyContinue; if ($command) { $NssmPath = $command.Source } }
}
if (-not $NssmPath -or -not (Test-Path -LiteralPath $NssmPath -PathType Leaf)) { throw "NSSM nao encontrado. Informe -NssmPath." }
$script:nssm = $NssmPath
if (-not $PythonExe) {
    $PythonExe = Normalize-NssmPath (& $script:nssm get SAGRA-Api Application 2>$null | Out-String)
    if (-not $PythonExe) { $PythonExe = (Get-Command python.exe -ErrorAction Stop).Source }
}
if (-not (Test-Path -LiteralPath $PythonExe -PathType Leaf)) { throw "Python do servico nao encontrado." }
if ($CheckOnly) { Write-Host "Preflight do monitor PrintQ concluido."; return }
$logDir = if ($Environment -eq "production") { Join-Path $Root "shared\logs\printq" } else { Join-Path $Root "logs\printq" }
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
if ($existing -and $existing.Status -ne "Stopped") { Invoke-Nssm -Arguments @("stop", $ServiceName) }
if ($existing) { $existing.Dispose() }
$serviceState = Ensure-PrintqServicePresent -Name $ServiceName -Python $PythonExe -Credential $ServiceCredential -EnvFile (Join-Path $runtime 'config\.env')
$existing = $serviceState.Existing
$ServiceCredential = $serviceState.Credential
try {
    if ($ServiceCredential) {
        $secret = $ServiceCredential.GetNetworkCredential().Password
        $null = & $script:nssm set $ServiceName ObjectName $ServiceCredential.UserName $secret 2>&1
        $secret = $null
        if ($LASTEXITCODE -ne 0) { throw "Falha ao configurar a conta do servico PrintQ." }
    }
    $serviceInfo = Get-CimInstance Win32_Service -Filter "Name='$ServiceName'" -ErrorAction Stop
    if (-not $serviceInfo) { throw "Servico PrintQ nao encontrado apos instalacao ou parada." }
    $account = [string]$serviceInfo.StartName
    if (-not $account -or $account -in $systemAccounts) { throw "O monitor PrintQ exige uma conta com acesso de rede." }
    if ($ServiceCredential -and -not (Same-Account $account $ServiceCredential.UserName)) { throw "A conta configurada difere da credencial informada." }
    $pythonPath = @((Join-Path $runtime 'python_pkgs'), (Join-Path $runtime 'app\backend'), (Join-Path $runtime 'app\services')) -join ';'
    $settings = @(
        @('Application', $PythonExe), @('AppParameters', 'printq_monitor_service.py'), @('AppDirectory', $runtime),
        @('DisplayName', 'SAGRA - Monitor PrintQ'), @('Start', 'SERVICE_AUTO_START'),
        @('AppStdout', (Join-Path $logDir 'stdout.log')), @('AppStderr', (Join-Path $logDir 'stderr.log')),
        @('AppRotateFiles', '1'), @('AppRotateBytes', '10485760'), @('AppExit', 'Default', 'Restart'),
        @('AppRestartDelay', '5000'), @('AppThrottle', '20000'), @('AppStopMethodConsole', '5000')
    )
    foreach ($setting in $settings) { Invoke-Nssm -Arguments (@('set', $ServiceName) + $setting) }
    Invoke-Nssm -Arguments @('set', $ServiceName, 'AppEnvironmentExtra', "PYTHONPATH=$pythonPath", "ENV=$Environment", 'PYTHONUTF8=1', 'PYTHONUNBUFFERED=1', 'PYTHONNOUSERSITE=1')
    & "$env:SystemRoot\System32\sc.exe" failure $ServiceName reset= 86400 actions= restart/5000/restart/10000/restart/30000 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Falha ao configurar recuperacao do servico." }
    if ($Start) {
        $startedAt = [DateTimeOffset]::UtcNow.ToString('yyyy-MM-ddTHH:mm:ss.ffffffzzz')
        Start-PrintqService -Name $ServiceName -LogDir $logDir
        $oldPythonPath = $env:PYTHONPATH
        $oldNoUser = $env:PYTHONNOUSERSITE
        $oldEnv = $env:ENV
        try {
            $env:PYTHONPATH = $pythonPath
            $env:PYTHONNOUSERSITE = '1'
            $env:ENV = $Environment
            $deadline = (Get-Date).AddSeconds(60)
            $ready = $false
            do {
                & $PythonExe $worker --check-since $startedAt 2>$null
                if ($LASTEXITCODE -eq 0) { $ready = $true; break }
                Start-Sleep -Seconds 2
            } while ((Get-Date) -lt $deadline)
            if (-not $ready) { throw "Monitor PrintQ iniciou, mas nao confirmou uma leitura e gravacao no banco. Confira $logDir." }
        } finally {
            $env:PYTHONPATH = $oldPythonPath
            $env:PYTHONNOUSERSITE = $oldNoUser
            $env:ENV = $oldEnv
        }
    }
} catch {
    if (-not $existing) { & $script:nssm remove $ServiceName confirm 2>$null | Out-Null }
    throw
}
Write-Host "Monitor PrintQ configurado com conta de rede."
