#Requires -RunAsAdministrator
param(
    [Parameter(Mandatory)][string]$Config,
    [Parameter(Mandatory)][ValidatePattern('^[A-Fa-f0-9]{40}$')][string]$Thumbprint,
    [Parameter(Mandatory)][string]$UpdateFolder
)
$ErrorActionPreference = 'Stop'
$settings = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
if ($settings.api -notmatch '^https://' -or $settings.name -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}$' -or
    $settings.key -notmatch '^[A-Za-z0-9_-]{43}$') { throw 'Configuração inválida' }
foreach ($name in 'AnaliseService.exe','AnaliseAgent.exe','update.ps1') {
    $sig = Get-AuthenticodeSignature (Join-Path $PSScriptRoot $name)
    if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Thumbprint -ne $Thumbprint) { throw "Assinatura inválida em $name" }
}
$service = 'SagraAnaliseWorker'
$bin = Join-Path $env:ProgramFiles $service
$data = Join-Path $env:ProgramData $service
if (Get-Service $service -ErrorAction SilentlyContinue) { throw 'Serviço já instalado.' }
foreach ($folder in $bin,$data) {
    if (Test-Path $folder) { throw "Diretório já existente: $folder" }
    New-Item -ItemType Directory -Path $folder | Out-Null
    $access = if ($folder -eq $data) { 'M' } else { 'RX' }
    icacls.exe $folder /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' "*S-1-5-20:(OI)(CI)$access" | Out-Null
    if ($LASTEXITCODE) { throw 'Falha ao proteger a pasta' }
}
Copy-Item "$PSScriptRoot\AnaliseService.exe","$PSScriptRoot\update.ps1" -Destination $bin
Copy-Item "$PSScriptRoot\AnaliseAgent.exe" -Destination $data
foreach ($path in "$bin\AnaliseService.exe","$bin\update.ps1","$data\AnaliseAgent.exe") {
    $localSig = Get-AuthenticodeSignature -LiteralPath $path
    if ($localSig.Status -ne 'Valid' -or $localSig.SignerCertificate.Thumbprint -ne $Thumbprint) { throw 'Cópia inválida' }
}
Copy-Item -LiteralPath $Config -Destination "$data\config.json"
@{folder=$UpdateFolder;thumbprint=$Thumbprint} | ConvertTo-Json | Set-Content -Encoding UTF8 "$bin\policy.json"
New-EventLog -LogName Application -Source $service
New-Service -Name $service -BinaryPathName ('"' + $bin + '\AnaliseService.exe"') -StartupType Manual -DisplayName 'SAGRA - Processamento de Análises'
sc.exe config $service start= delayed-auto obj= 'NT AUTHORITY\NetworkService'
if ($LASTEXITCODE) { throw 'Falha ao registrar o serviço' }
sc.exe failure $service reset= 86400 actions= restart/10000/restart/30000/restart/60000
if ($LASTEXITCODE) { throw 'Falha ao configurar recuperação' }
Start-Service $service
for ($i=0; $i -lt 60; $i++) {
    if (Test-Path "$data\healthy") { Write-Output 'Worker conectado ao SAGRA'; exit 0 }
    Start-Sleep -Seconds 2
}
throw 'Serviço instalado sem confirmação de comunicação. Consulte agent.log.'
