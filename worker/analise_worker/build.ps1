$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$out = Join-Path $PSScriptRoot 'dist\usuario'
New-Item -ItemType Directory -Force $out | Out-Null
$version = (Select-String -Path agent.py -Pattern '^VERSION = "([\d.]+)"').Matches[0].Groups[1].Value
$tuple = $version.Replace('.', ',') + ',0'
"VSVersionInfo(ffi=FixedFileInfo(filevers=($tuple),prodvers=($tuple),mask=63,flags=0,OS=262148,fileType=1,subtype=0,date=(0,0)),kids=[StringFileInfo([StringTable('040904B0',[StringStruct('ProductName','SagraAnaliseWorker'),StringStruct('FileVersion','$version')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])" | Set-Content -Encoding ascii version.txt
python -m PyInstaller --distpath $out --noconfirm --clean --onefile --name AnaliseAgent --version-file version.txt --paths ../../app/backend --paths ../papelaria_worker --exclude-module tkinter --exclude-module numpy --exclude-module matplotlib --exclude-module pytest --exclude-module pandas --exclude-module IPython --collect-all pymupdf agent.py
if ($LASTEXITCODE) { throw 'Falha ao montar o agente' }
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Web.Extensions.dll "/out:$out\SagraAnalise.exe" Launcher.cs
if ($LASTEXITCODE) { throw 'Falha ao compilar o instalador' }
Copy-Item README.md -Destination $out -Force
& "$out\AnaliseAgent.exe" --self-test
if ($LASTEXITCODE) { throw 'Falha no teste do agente empacotado' }
$hash = (Get-FileHash "$out\AnaliseAgent.exe" -Algorithm SHA256).Hash.ToLowerInvariant()
@{version=$version;sha256=$hash} | ConvertTo-Json | Set-Content "$out\release.json" -Encoding ascii
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Web.Extensions.dll "/out:$out\Instalar.exe" "/resource:$out\AnaliseAgent.exe,AnaliseAgent.exe" "/resource:$out\SagraAnalise.exe,SagraAnalise.exe" "/resource:$out\release.json,release.json" Launcher.cs
if ($LASTEXITCODE) { throw 'Falha ao incorporar o agente no instalador' }
$files = 'Instalar.exe','README.md' | ForEach-Object { Join-Path $out $_ }
python -m zipfile -c "dist\SAGRA-Analise-Worker-$version.zip" @files
if ($LASTEXITCODE) { throw 'Falha ao gerar o ZIP' }
