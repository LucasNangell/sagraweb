$ErrorActionPreference = 'Stop'
$policy = Get-Content -Raw (Join-Path $PSScriptRoot 'policy.json') | ConvertFrom-Json
$current = Join-Path $env:ProgramData 'SagraAnaliseWorker\AnaliseAgent.exe'
$pending = "$current.new.exe"
$source = Join-Path $policy.folder 'AnaliseAgent.exe'
if ((Get-Item $source).Length -gt 256MB) { exit 1 }
Copy-Item -LiteralPath $source -Destination $pending -Force
$sig = Get-AuthenticodeSignature $pending
if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Thumbprint -ne $policy.thumbprint) { exit 1 }
$info = (Get-Item $pending).VersionInfo
if ($info.ProductName -ne 'SagraAnaliseWorker' -or
    [version]$info.FileVersion -le [version](Get-Item $current).VersionInfo.FileVersion) { exit 1 }
if ((Test-Path "$current.failed") -and
    (Get-FileHash "$current.failed").Hash -eq (Get-FileHash $pending).Hash) { exit 1 }
exit 0
