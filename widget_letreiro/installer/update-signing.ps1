# Assinatura dos instaladores do SAGRA Letreiro (atualização automática).
#
# O Letreiro só executa um SAGRA-Letreiro-Setup-<versão>.exe da pasta de distribuição
# quando o arquivo <setup>.sig confere com a chave pública embutida no programa
# (src\SagraLetreiro.Core\UpdateSignature.cs). A chave privada fica no repositório de
# chaves CNG do usuário do Windows que gera as releases (nome abaixo) e nunca vai para o Git.
# Se a chave se perder, gere outra com -Init, atualize a chave pública no código e instale
# essa versão manualmente nas estações: as instalações antigas recusam setups com outra chave.
#
# Uso:
#   installer\update-signing.ps1 -Init                      # cria a chave (uma vez) e mostra a pública
#   installer\update-signing.ps1 -PublicKey                 # mostra a chave pública (Base64)
#   installer\update-signing.ps1 -Sign <setup.exe>          # gera <setup.exe>.sig
#
# Mensagem assinada: "SAGRA-Letreiro-Setup|<versão>|<sha256 hex minúsculo do .exe>".
# Assinatura: ECDSA P-256 / SHA-256, formato IEEE P1363 (r||s), gravada em Base64.
[CmdletBinding(DefaultParameterSetName = 'Public')]
param(
    [Parameter(ParameterSetName = 'Init')][switch]$Init,
    [Parameter(ParameterSetName = 'Public')][switch]$PublicKey,
    [Parameter(ParameterSetName = 'Sign', Mandatory = $true)][string]$Sign
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Core

$KeyName = 'SAGRA-Letreiro-Update-Signing'

function Open-SigningKey {
    if (-not [System.Security.Cryptography.CngKey]::Exists($KeyName)) {
        throw "Chave de assinatura '$KeyName' não existe para $env:USERDOMAIN\$env:USERNAME. Rode com -Init (ou restaure o backup)."
    }
    return [System.Security.Cryptography.CngKey]::Open($KeyName)
}

function Get-PublicBlob([System.Security.Cryptography.CngKey]$key) {
    return [Convert]::ToBase64String($key.Export([System.Security.Cryptography.CngKeyBlobFormat]::EccPublicBlob))
}

switch ($PSCmdlet.ParameterSetName) {
    'Init' {
        if ([System.Security.Cryptography.CngKey]::Exists($KeyName)) {
            Write-Host "A chave '$KeyName' já existe."
        }
        else {
            $params = New-Object System.Security.Cryptography.CngKeyCreationParameters
            $params.ExportPolicy = [System.Security.Cryptography.CngExportPolicies]::AllowExport
            $params.KeyUsage = [System.Security.Cryptography.CngKeyUsages]::Signing
            [void][System.Security.Cryptography.CngKey]::Create(
                [System.Security.Cryptography.CngAlgorithm]::ECDsaP256, $KeyName, $params)
            Write-Host "Chave '$KeyName' criada. Ela fica no repositório de chaves deste usuário do Windows."
        }
        $key = Open-SigningKey
        Write-Host "Chave pública (UpdateSignature.PublicKeyBlob):"
        Write-Output (Get-PublicBlob $key)
    }
    'Public' {
        Write-Output (Get-PublicBlob (Open-SigningKey))
    }
    'Sign' {
        $file = (Resolve-Path $Sign).Path
        $name = Split-Path $file -Leaf
        if ($name -notmatch '^SAGRA-Letreiro-Setup-(\d+\.\d+(?:\.\d+){0,2})\.exe$') {
            throw "Nome inesperado para o instalador: $name"
        }
        $version = $Matches[1]
        $sha = [System.Security.Cryptography.SHA256]::Create()
        $stream = [System.IO.File]::OpenRead($file)
        try { $hash = $sha.ComputeHash($stream) } finally { $stream.Dispose(); $sha.Dispose() }
        $hex = -join ($hash | ForEach-Object { $_.ToString('x2') })
        $message = [System.Text.Encoding]::UTF8.GetBytes("SAGRA-Letreiro-Setup|$version|$hex")
        $ecdsa = New-Object System.Security.Cryptography.ECDsaCng (Open-SigningKey)
        $ecdsa.HashAlgorithm = [System.Security.Cryptography.CngAlgorithm]::Sha256
        try { $signature = $ecdsa.SignData($message) } finally { $ecdsa.Dispose() }
        $sigPath = "$file.sig"
        [System.IO.File]::WriteAllText($sigPath, [Convert]::ToBase64String($signature), (New-Object System.Text.UTF8Encoding $false))
        Write-Host "Assinado: $sigPath (v$version, sha256 $hex)"
    }
}
