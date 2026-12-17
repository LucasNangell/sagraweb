param([string]$Certificate)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$out = Join-Path $PSScriptRoot 'dist'
New-Item -ItemType Directory -Force $out | Out-Null
$version = (Select-String -Path agent.py -Pattern '^VERSION = "([\d.]+)"').Matches[0].Groups[1].Value
$tuple = $version.Replace('.', ',') + ',0'
"VSVersionInfo(ffi=FixedFileInfo(filevers=($tuple),prodvers=($tuple),mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('ProductName','SagraAnaliseWorker'),StringStruct('FileVersion','$version')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])" | Set-Content -Encoding ascii version.txt
python -m PyInstaller --noconfirm --clean --onefile --name AnaliseAgent --version-file version.txt --paths ../../app/backend --paths ../papelaria_worker --exclude-module tkinter --exclude-module numpy --exclude-module matplotlib --exclude-module pytest --exclude-module pandas --exclude-module IPython --collect-all pymupdf agent.py
if ($LASTEXITCODE) { throw 'Falha ao montar o agente' }
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /reference:System.ServiceProcess.dll /out:dist\AnaliseService.exe Service.cs
if ($LASTEXITCODE) { throw 'Falha ao compilar o serviço' }
Copy-Item install.ps1,update.ps1 -Destination $out -Force
& "$out\AnaliseAgent.exe" --self-test
if ($LASTEXITCODE) { throw 'Falha no teste do agente empacotado' }
if ($Certificate) {
    $cert = Get-Item "Cert:\CurrentUser\My\$Certificate"
    foreach ($file in Get-ChildItem "$out\*" -Include *.exe,*.ps1) {
        $signed = Set-AuthenticodeSignature -FilePath $file.FullName -Certificate $cert -HashAlgorithm SHA256
        if ($signed.Status -ne 'Valid') { throw "Assinatura inválida em $file" }
    }
}
