#Requires -Version 5.1
<#
.SYNOPSIS
  Copia o /arquivo da maquina DEV para o servidor (\\cgrafsysvm\Sistemas CGraf\Arquivo).

.DESCRIPTION
  Espelha server\, web\ e deploy\. Nunca toca em config\arquivo.env, usuarios.json,
  secret.key, dados\ nem logs\ do servidor. Com -Reiniciar, reinicia o servico
  CGraf-Arquivo via WinRM (codigo Python novo so vale apos reiniciar; o web\ vale na hora).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File arquivo\deploy\publicar-arquivo.ps1 -Reiniciar
#>
param(
    [string]$Destino = "\\cgrafsysvm\Sistemas CGraf\Arquivo",
    [string]$Servidor = "cgrafsysvm",
    [string]$ServiceName = "CGraf-Arquivo",
    [switch]$Reiniciar
)

$ErrorActionPreference = "Stop"
$origem = Split-Path -Parent $PSScriptRoot

$serverPy = Join-Path $origem "server\arquivo_server.py"
$versao = if ((Get-Content -LiteralPath $serverPy -Raw -Encoding UTF8) -match 'VERSION\s*=\s*"([^"]+)"') { $Matches[1] } else { "?" }
Write-Host "Publicando /arquivo $versao em $Destino"

New-Item -ItemType Directory -Path $Destino -Force | Out-Null
foreach ($pasta in @("server", "web", "deploy")) {
    $rcArgs = @((Join-Path $origem $pasta), (Join-Path $Destino $pasta), "/MIR", "/XD", "__pycache__", "/XF", "*.pyc", "/R:2", "/W:2", "/NP", "/NFL", "/NDL", "/NJH")
    & robocopy.exe @rcArgs | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy falhou em $pasta (codigo $LASTEXITCODE)." }
}
$configDestino = Join-Path $Destino "config"
New-Item -ItemType Directory -Path $configDestino -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $origem "config\arquivo.env.example") -Destination $configDestino -Force
Copy-Item -LiteralPath (Join-Path $origem "README.md") -Destination $Destino -Force
Set-Content -LiteralPath (Join-Path $Destino "VERSION.txt") -Value "$versao  publicado em $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') por $env:USERNAME" -Encoding UTF8
Write-Host "Arquivos copiados."

if ($Reiniciar) {
    Write-Host "Reiniciando $ServiceName em $Servidor..."
    $saude = Invoke-Command -ComputerName $Servidor -ArgumentList $ServiceName -ScriptBlock {
        param($nome)
        Restart-Service -Name $nome -ErrorAction Stop
        $fim = (Get-Date).AddSeconds(30)
        do {
            try { return (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri "http://127.0.0.1:8060/api/health").Content }
            catch { Start-Sleep -Seconds 1 }
        } while ((Get-Date) -lt $fim)
        throw "Servico nao respondeu em /api/health apos reiniciar."
    }
    Write-Host "No ar: $saude"
} else {
    Write-Host "Se mudou algo em server\, reinicie o servico $ServiceName (ou rode de novo com -Reiniciar)."
}
