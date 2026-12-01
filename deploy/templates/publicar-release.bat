@echo off
chcp 65001 >nul
setlocal EnableExtensions

rem Publicar release no servidor (script unico PROD)
rem Uso:
rem   publicar-release.bat -ReleaseName 20260611_201054 -ConfirmProductionSwitch
rem   publicar-release.bat -ReleaseName NOME -ConfirmProductionSwitch -ApiSwitchMode Legacy
rem
rem Padrao (-ApiSwitchMode Auto): troca SEM QUEDA (ponte 8051 + Nginx + dreno + rollback);
rem se nao for possivel, troca tradicional (~30 s fora). Rode como administrador: o reload
rem do Nginx e feito como SYSTEM numa tarefa agendada temporaria quando necessario.
rem Ensaio sem afetar usuarios: deploy\scripts\ensaio-zero-downtime.ps1 -ReleaseName NOME

cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0deploy\scripts\publicar-release-prod.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" pause
exit /b %RC%
