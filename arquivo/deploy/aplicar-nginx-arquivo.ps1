#Requires -Version 5.1
<#
.SYNOPSIS
  Publica /arquivo no Nginx do servidor. Rodar NO SERVIDOR, como Administrador.

.DESCRIPTION
  1. Copia cgrafsysvm-arquivo-locations.conf para a pasta conf do Nginx.
  2. Inclui "include cgrafsysvm-arquivo-locations.conf;" no server
     cgrafsysvm.camara.leg.br (e, com -IncluirRedeInterna, no da rede interna).
  3. Backup do nginx.conf + nginx -t. Se o teste falhar, restaura tudo.
  4. Reload gracioso (sem queda). Se a conta nao puder sinalizar o NginxService
     (LocalSystem), repete o reload como SYSTEM numa tarefa agendada temporaria.
  Idempotente: rodar de novo so atualiza o include e recarrega.
#>
param(
    [string]$NginxConf = "C:\nginx\conf\nginx.conf",
    [switch]$IncluirRedeInterna,
    [switch]$SemReload
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
if (-not (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Execute como Administrador."
}

$IncludeName = "cgrafsysvm-arquivo-locations.conf"
$source = Join-Path $PSScriptRoot "nginx\$IncludeName"
if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw "Nao encontrei $source." }
$NginxConf = [IO.Path]::GetFullPath($NginxConf)
$confDir = Split-Path -Parent $NginxConf
$prefix = Split-Path -Parent $confDir
$exe = Join-Path $prefix "nginx.exe"
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "nginx.exe nao encontrado em $prefix." }
$target = Join-Path $confDir $IncludeName

function Invoke-Nginx([string[]]$Arguments) {
    $allArgs = @("-p", ($prefix.TrimEnd('\') + '\')) + $Arguments
    Push-Location -LiteralPath $prefix
    $prev = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        $out = (& $exe @allArgs 2>&1 | ForEach-Object { "$_" } | Out-String)
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = $prev; Pop-Location }
    return @{ ExitCode = $code; Output = $out.Trim() }
}

function Invoke-NginxAsSystem([string[]]$Arguments) {
    $task = "CGraf-Arquivo-Nginx-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
    $prefixArg = $prefix.TrimEnd('\').Replace('\', '/') + '/'
    $argText = (@("-p", "`"$prefixArg`"") + $Arguments) -join ' '
    $registered = $false
    try {
        $action = New-ScheduledTaskAction -Execute $exe -Argument $argText -WorkingDirectory $prefix
        $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\SYSTEM" -LogonType ServiceAccount -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
        Register-ScheduledTask -TaskName $task -Action $action -Principal $principal -Settings $settings -Force | Out-Null
        $registered = $true
        Start-ScheduledTask -TaskName $task
        $deadline = (Get-Date).AddSeconds(60)
        do {
            Start-Sleep -Milliseconds 400
            $t = Get-ScheduledTask -TaskName $task
            $info = Get-ScheduledTaskInfo -TaskName $task
            $done = ($t.State -ne "Running") -and ($info.LastTaskResult -ne 267009) -and ($info.LastTaskResult -ne 267011)
        } while (-not $done -and (Get-Date) -lt $deadline)
        if (-not $done) { return -2 }
        return [int]$info.LastTaskResult
    } finally {
        if ($registered) { try { Unregister-ScheduledTask -TaskName $task -Confirm:$false } catch { } }
    }
}

function Add-IncludeToServer([string]$Text, [string]$ServerNamePattern, [string]$Label) {
    $m = [regex]::Match($Text, "(?m)^[ \t]*server_name\s+$ServerNamePattern\s*;[^\r\n]*")
    if (-not $m.Success) { throw "Bloco server de $Label nao encontrado no nginx.conf." }
    $rest = $Text.Substring($m.Index + $m.Length)
    $close = $rest.IndexOf('}')
    $inc = [regex]::Match($rest, "(?m)^([ \t]*)include\s+[^\r\n;]+;")
    if (-not $inc.Success -or ($close -ge 0 -and $inc.Index -gt $close)) {
        throw "Bloco server de $Label sem linhas 'include' (formato inesperado) - aplique manualmente."
    }
    $blockText = if ($close -ge 0) { $rest.Substring(0, $close) } else { $rest }
    if ($blockText -match ("include\s+" + [regex]::Escape($IncludeName) + "\s*;")) {
        Write-Host "  $Label ja inclui $IncludeName."
        return $Text
    }
    $nl = if ($Text.Contains("`r`n")) { "`r`n" } else { "`n" }
    $line = "$($inc.Groups[1].Value)include $IncludeName;  # PWA /arquivo (servico CGraf-Arquivo)$nl"
    $at = $m.Index + $m.Length + $inc.Index
    Write-Host "  Incluindo $IncludeName em $Label."
    return $Text.Insert($at, $line)
}

$stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$original = [IO.File]::ReadAllText($NginxConf)
$backup = "$NginxConf.bak-arquivo-$stamp"
$hadInclude = Test-Path -LiteralPath $target -PathType Leaf
$includeBackup = "$target.bak-$stamp"
if ($hadInclude) { Copy-Item -LiteralPath $target -Destination $includeBackup -Force }

$text = Add-IncludeToServer $original 'cgrafsysvm\.camara\.leg\.br' 'cgrafsysvm.camara.leg.br (internet)'
if ($IncluirRedeInterna) {
    $text = Add-IncludeToServer $text '10\.1\.1\.73\s+cgrafsysvm\.redecamara\.camara\.gov\.br' 'cgrafsysvm.redecamara.camara.gov.br (rede interna)'
}

Copy-Item -LiteralPath $source -Destination $target -Force
if ($text -ne $original) {
    Copy-Item -LiteralPath $NginxConf -Destination $backup -Force
    [IO.File]::WriteAllText($NginxConf, $text, (New-Object Text.UTF8Encoding($false)))
    Write-Host "Backup: $backup"
}

$test = Invoke-Nginx @("-t")
if ($test.ExitCode -ne 0 -or $test.Output -notmatch 'test is successful') {
    Write-Warning "nginx -t falhou; restaurando configuracao anterior."
    if ($text -ne $original) { [IO.File]::WriteAllText($NginxConf, $original, (New-Object Text.UTF8Encoding($false))) }
    if ($hadInclude) { Copy-Item -LiteralPath $includeBackup -Destination $target -Force } else { Remove-Item -LiteralPath $target -Force }
    throw "nginx -t: $($test.Output)"
}
Write-Host "nginx -t OK."

if ($SemReload) { Write-Host "Reload pulado (-SemReload)."; return }
$r = Invoke-Nginx @("-s", "reload")
if ($r.ExitCode -ne 0) {
    Write-Host "Reload direto negado; repetindo como SYSTEM..."
    $code = Invoke-NginxAsSystem @("-s", "reload")
    if ($code -ne 0) { throw "Reload do Nginx falhou (codigo $code). Config valida ja gravada; recarregue manualmente." }
}
Write-Host "Nginx recarregado. Teste: https://cgrafsysvm.camara.leg.br/arquivo/"
