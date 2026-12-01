@echo off
chcp 65001 >nul
setlocal EnableExtensions EnableDelayedExpansion

REM ============================================================================
REM SAGRA Web - Build + publicacao em producao (SEM QUEDA)
REM
REM   1) deploy_release.ps1: build completo + releases\staging_AAAAMMDD_HHMMSS no
REM      servidor (current\ nao muda; scripts de deploy do servidor atualizados)
REM   2) Ensaio no servidor (ponte 8051 + reload do Nginx sem mudar config);
REM      se falhar, NADA e publicado
REM   3) publicar-ultimo-release-remoto: troca sem queda (ponte + Nginx + dreno +
REM      rollback automatico); cai na tradicional (~30 s fora) se precisar
REM
REM Uso:
REM   build-e-publicar-producao.bat
REM   build-e-publicar-producao.bat --sem-ensaio
REM   build-e-publicar-producao.bat --dry-run     (so build/pacote, nada no servidor)
REM ============================================================================

set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "DRY_RUN=0"
set "SEM_ENSAIO=0"

:args
if "%~1"=="" goto :args_done
if /I "%~1"=="--help" goto :help
if /I "%~1"=="-h" goto :help
if /I "%~1"=="/?" goto :help
if /I "%~1"=="--dry-run" ( set "DRY_RUN=1" & shift & goto :args )
if /I "%~1"=="--sem-ensaio" ( set "SEM_ENSAIO=1" & shift & goto :args )
echo [ERRO] Argumento desconhecido: %~1
goto :help
:args_done

pushd "%ROOT%" || ( echo [ERRO] Nao foi possivel acessar %ROOT% & pause & exit /b 1 )
call "%ROOT%\deploy\bat\_resolve-dev-tools.cmd"

where pnpm >nul 2>&1
if errorlevel 1 (
    echo [ERRO] pnpm nao encontrado no PATH.
    popd & pause & exit /b 1
)

if "%DRY_RUN%"=="1" (
    echo [DRY-RUN] Gerando pacote de release ^(nada vai para o servidor^)...
    call pnpm package:release
    set "RC=!ERRORLEVEL!"
    popd & pause & exit /b !RC!
)

for /f "usebackq delims=" %%T in (`powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"`) do set "STAMP=%%T"
set "RELEASE=staging_%STAMP%"

echo.
echo  SAGRA Web - Build + publicacao SEM QUEDA
echo  Release: %RELEASE%
echo.

echo [1/3] Build e copia da release para o servidor ^(current\ nao muda^)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\deploy\scripts\deploy_release.ps1" -ReleaseName "%RELEASE%"
if errorlevel 1 (
    echo [ERRO] Deploy da release falhou. Producao nao foi alterada.
    popd & pause & exit /b 1
)

if "%SEM_ENSAIO%"=="1" (
    echo [2/3] Ensaio pulado ^(--sem-ensaio^).
) else (
    echo [2/3] Ensaio da troca sem queda no servidor ^(nao afeta usuarios^)...
    powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\deploy\scripts\publicar-ultimo-release-remoto.ps1" -ReleaseName "%RELEASE%" -PublisherFileName ensaio-zero-downtime.ps1 -TimeoutMin 10
    if errorlevel 1 (
        echo [ERRO] Ensaio falhou: release %RELEASE% NAO foi publicada.
        echo        Para publicar mesmo assim com a troca tradicional:
        echo        publicar-ultimo-release-remoto.bat -ReleaseName %RELEASE% -ApiSwitchMode Legacy
        popd & pause & exit /b 1
    )
)

echo [3/3] Publicando %RELEASE% em producao ^(sem queda^)...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\deploy\scripts\publicar-ultimo-release-remoto.ps1" -ReleaseName "%RELEASE%"
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" (
    echo [ERRO] Publicacao falhou ^(codigo %RC%^). Veja o log no servidor: deploy\logs\publicar-remoto_%RELEASE%_*.log
    pause
    exit /b %RC%
)
echo.
echo Publicacao concluida: %RELEASE%
pause
exit /b 0

:help
echo.
echo Uso:
echo   %~n0                 build + release + ensaio + publicacao sem queda
echo   %~n0 --sem-ensaio    pula o ensaio no servidor
echo   %~n0 --dry-run       so build/pacote ^(nada vai para o servidor^)
echo.
exit /b 0
