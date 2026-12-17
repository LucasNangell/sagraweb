$ErrorActionPreference = 'Stop'
$assembly = [Reflection.Assembly]::LoadFile((Resolve-Path worker/analise_worker/dist/usuario/Instalar.exe).Path)
$unpack = $assembly.GetType('Launcher').GetMethod('Unpack',[Reflection.BindingFlags]'Static,NonPublic')
$testRoot = (New-Item -ItemType Directory -Path (Join-Path $PSScriptRoot "../build/test-$([guid]::NewGuid())")).FullName
$unpack.Invoke($null, @($testRoot,'SEFOC-TESTE'))
$config = Get-Content (Join-Path $testRoot 'config.json') -Raw | ConvertFrom-Json
$unpack.Invoke($null, @($testRoot,'SEFOC-TESTE'))
$again = Get-Content (Join-Path $testRoot 'config.json') -Raw | ConvertFrom-Json
if ($config.key.Length -ne 43 -or $config.key -ne $again.key -or !$config.autoEnroll -or $config.incoming -ne '\\cgrafsysvm\s\Archive\AnaliseLab\incoming') { throw 'Configuração incorreta' }
$config | Select-Object name,incoming,updateFolder,autoEnroll
Get-ChildItem $testRoot | Select-Object Name,Length
