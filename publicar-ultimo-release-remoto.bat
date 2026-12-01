@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem Publica, a partir do DEV, a release mais recente de releases\ no servidor de producao.
rem Requer WinRM no servidor e conta com privilegio administrativo nele.
rem Na primeira execucao pede a senha e guarda cifrada no perfil do usuario.
rem Uso:
rem   publicar-ultimo-release-remoto.bat
rem   publicar-ultimo-release-remoto.bat -ReleaseName staging_20261127_152233
rem   (sem -ReleaseName publica a release com deploy mais recente, qualquer que seja o nome)
rem   publicar-ultimo-release-remoto.bat -Force            (republica mesmo se ja ativa)
rem   publicar-ultimo-release-remoto.bat -ResetCredential  (pede a senha novamente)
rem   publicar-ultimo-release-remoto.bat -ApiSwitchMode Legacy  (forca a troca tradicional)
rem   publicar-ultimo-release-remoto.bat -ReleaseName NOME -PublisherFileName ensaio-zero-downtime.ps1
rem        (ensaio da troca sem queda: nao muda current nem para a API)
rem
rem Troca da API: por padrao (Auto) SEM QUEDA - a release nova sobe como ponte em 127.0.0.1:8051,
rem o Nginx passa o trafego para ela (reload gracioso, como SYSTEM se preciso), a API antiga e
rem drenada e reiniciada na release nova e o Nginx volta para 8050. Se algum pre-requisito falhar,
rem cai sozinha na troca tradicional (~30 s fora) sem mexer no Nginx.

cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\scripts\publicar-ultimo-release-remoto.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo [ERRO] A publicacao remota falhou. Codigo: %RC%
    pause
)
exit /b %RC%
