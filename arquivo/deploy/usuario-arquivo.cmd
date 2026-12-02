@echo off
rem Gerencia usuarios do /arquivo. Rodar no servidor, como Administrador.
rem   usuario-arquivo.cmd listar
rem   usuario-arquivo.cmd adicionar joao
rem   usuario-arquivo.cmd senha joao        (troca a senha e desconecta os aparelhos)
rem   usuario-arquivo.cmd desativar joao  /  ativar joao  /  remover joao
setlocal
set "ROOT=%~dp0.."
set "PY=%ARQUIVO_PYTHON%"
if not defined PY (
    for /f "tokens=2,*" %%A in ('reg query "HKLM\SYSTEM\CurrentControlSet\Services\CGraf-Arquivo\Parameters" /v Application 2^>nul ^| find "Application"') do set "PY=%%B"
)
if not defined PY (
    for /f "delims=" %%P in ('where python 2^>nul') do if not defined PY set "PY=%%P"
)
if not defined PY (
    echo Python nao encontrado. Defina ARQUIVO_PYTHON=C:\caminho\python.exe
    exit /b 1
)
"%PY%" "%ROOT%\server\arquivo_server.py" usuario %*
