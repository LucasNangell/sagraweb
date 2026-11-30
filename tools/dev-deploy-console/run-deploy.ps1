# Executado somente pelo console DEV. Nao ativa current.
param(
    [Parameter(Mandatory=$true)][string]$ReleaseName,
    [switch]$BuildWorker,
    [switch]$BuildFolderOpener
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
Set-Location $root
$npmPath = Join-Path $env:APPDATA 'npm'
if (Test-Path $npmPath) { $env:PATH = "$npmPath;$env:PATH" }
& powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -File (Join-Path $root 'deploy\scripts\deploy_release.ps1') -ReleaseName $ReleaseName -ExcludeDevModels
if ($LASTEXITCODE -ne 0) { throw "Deploy falhou ($LASTEXITCODE)." }

if ($BuildWorker) {
    Write-Host 'Compilando e validando o worker de papelaria...'
    Push-Location (Join-Path $root 'worker\papelaria_worker')
    try {
        & python -m pytest tests/ -q
        if ($LASTEXITCODE -ne 0) { throw 'Testes do worker falharam.' }
        & python -m PyInstaller papelaria_worker.spec --noconfirm --clean
        if ($LASTEXITCODE -ne 0) { throw 'Build do worker falhou.' }
        $exe = Join-Path (Get-Location) 'dist\SAGRA-Papelaria-Worker.exe'
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Executavel do worker nao encontrado.' }
        $p = Start-Process -FilePath $exe -ArgumentList '--test-connection' -WindowStyle Hidden -Wait -PassThru
        if ($p.ExitCode -ne 0) { throw "Teste do worker falhou ($($p.ExitCode))." }
        $workerDest = 'I:\Transferencia\_Temp1\SAGRA-Papelaria-Worker.exe'
        Copy-Item -LiteralPath $exe -Destination $workerDest -Force
        Write-Host "Worker atualizado: $workerDest"
    } finally { Pop-Location }
}
if ($BuildFolderOpener) {
    Write-Host 'Compilando Folder Opener...'
    Push-Location (Join-Path $root 'app\services')
    try {
        & python -m PyInstaller SAGRA-FolderOpener.spec --noconfirm --clean
        if ($LASTEXITCODE -ne 0) { throw 'Build do Folder Opener falhou.' }
        $exe = Join-Path (Get-Location) 'dist\SAGRA-FolderOpener.exe'
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw 'Executavel do Folder Opener nao encontrado.' }
        $localDist = Join-Path $root 'local_services\dist'
        New-Item -ItemType Directory -Path $localDist -Force | Out-Null
        Copy-Item -LiteralPath $exe -Destination (Join-Path $localDist 'SAGRA-FolderOpener.exe') -Force
    } finally { Pop-Location }
}
# O pacote cria o diretorio vazio. Inclui o executavel existente mesmo quando
# sua recompilacao nao foi solicitada, para preservar o download na release.
$folderExe = Join-Path $root 'local_services\dist\SAGRA-FolderOpener.exe'
if (Test-Path -LiteralPath $folderExe -PathType Leaf) {
    $prodRoot = '\\cgrafsysvm\Sistemas CGraf\Sagra Web'
    $releaseDist = Join-Path $prodRoot "releases\$ReleaseName\local_services\dist"
    if (-not (Test-Path -LiteralPath $releaseDist -PathType Container)) { throw "Distribuicao da release nao encontrada: $releaseDist" }
    Copy-Item -LiteralPath $folderExe -Destination (Join-Path $releaseDist 'SAGRA-FolderOpener.exe') -Force
    Write-Host 'Folder Opener incluido na release preparada.'
} else { Write-Warning 'Folder Opener nao encontrado; download do executavel nao estara disponivel nesta release.' }
Write-Host 'Deploy concluido. A release ainda nao foi publicada.'
